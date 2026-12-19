"""Spike code on a trial branch, not part of the fix run: what does a session that calls skills and
starts sub-agents send, and what does its log hold?

A scripted stand-in for the API drives one restricted headless session of Claude Code through a call of
the `simplify` skill, four sub-agents started at once, a call of the `code-review` skill and a report. No
model answers and nothing is spent. For every request the session and its sub-agents send, it records the
path, the query, the header names, the beta values, the body's field names, the model and the tools, and
asks the fix run's own key proxy rules (`infra/agent_api.py`) whether the request would pass today.

    python3 infra/spike_record_session.py <claude binary> <empty folder> <out folder> [direct|proxy]

`direct` sends the session straight to the stand-in, so every request is seen. `proxy` puts the real
`KeyProxy` between them, as the fix run does, and prints the proxy's own log.

It records no header's value but `anthropic-beta`, `anthropic-version`, `user-agent` and `x-app`, and no
message content but the opening words of a conversation. Standard library only.

Three settings change the script, each read from the environment. `SPIKE_VARIANT` is `fork`, which has
the forked skill call the report tool it is offered, `silent`, which has the session end without a
report, or `nested`, which has one sub-agent call the review. `SPIKE_LEVEL` is the level `code-review`
is called at. `SPIKE_ENV` is a JSON object of more names for the session's environment, such as
`{"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}`.
"""

from __future__ import annotations

import collections
import hashlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import agent_api
import agent_runner

SHOWN_HEADERS = ("anthropic-beta", "anthropic-version", "user-agent", "x-app")
# Every bundled skill of Claude Code 2.1.337 but the two the fix run may call.
OTHER_SKILLS = (
    "deep-research",
    "dataviz",
    "update-config",
    "verify",
    "debug",
    "batch",
    "fewer-permission-prompts",
    "doctor",
    "loop",
    "schedule",
    "claude-api",
    "workflow-authoring",
    "run",
    "run-skill-generator",
    "plugin-authoring",
)
PROMPT = "Run the scripted steps."


def report(by: str) -> dict[str, str]:
    """A report the fix run's schema takes, which says who made it."""
    return {
        "outcome": "cannot_reproduce",
        "summary": f"A scripted report from {by}. Nothing was changed.",
        "first_test": "",
        "title": f"Scripted, from {by}",
    }


# `fork` has the forked skill call the report tool it is offered too, and `silent` has the session end
# without a report of its own, to see whose report the result then holds.
VARIANT = os.environ.get("SPIKE_VARIANT", "")
SUB_AGENTS = 4


def first_text(system: object) -> str:
    """The opening words of a request's system prompt, to tell one kind of conversation from another."""
    if isinstance(system, str):
        return system
    if isinstance(system, list):
        for block in system:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                return block["text"]
    return ""


class Recorder:
    """The stand-in. `requests` holds one record a request, in the order they came."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self.calls = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> Recorder:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def call(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.calls += 1
            return {"type": "tool_use", "id": f"toolu_spike{self.calls:04d}", "name": name, "input": given}

    def script(self, tools: list[str], answered: int, opening: str) -> list[dict[str, Any]]:
        """What the stand-in answers: the main conversation's next step, or a sub-agent's one command."""
        text = [{"type": "text", "text": "Nothing to report."}]
        forked = agent_api.STRUCTURED in tools and PROMPT not in opening
        if forked and "fork" in VARIANT and answered == 1:
            return [self.call(agent_api.STRUCTURED, report("the forked skill"))]
        if "nested" in VARIANT:
            # The session starts one sub-agent, and the sub-agent calls the review skill.
            if agent_api.STRUCTURED in tools and PROMPT in opening:
                if answered == 0:
                    agent = "Agent" if "Agent" in tools else "Task"
                    given = {
                        "description": "Nested review",
                        "subagent_type": "general-purpose",
                        "prompt": "NESTED: run the review.",
                    }
                    return [self.call(agent, given)]
                return [self.call(agent_api.STRUCTURED, report("the session"))] if answered == 1 else text
            if "NESTED" in opening and answered == 0:
                return [
                    self.call(
                        "Skill", {"skill": "code-review", "args": os.environ.get("SPIKE_LEVEL", "medium")}
                    )
                ]
            return text
        if agent_api.STRUCTURED not in tools or forked:
            # A sub-agent, a forked skill or a housekeeping request. One with a shell runs one command.
            if "Bash" in tools and answered == 0:
                return [self.call("Bash", {"command": "true", "description": "Do nothing"})]
            return text
        agent = "Agent" if "Agent" in tools else "Task"
        if answered == 0:
            return [self.call("Skill", {"skill": "simplify"})]
        if answered == 1:
            return [
                self.call(
                    agent,
                    {
                        "description": f"Scripted review {n}",
                        "subagent_type": "general-purpose",
                        "prompt": "Say that there is nothing to report.",
                    },
                )
                for n in range(1, SUB_AGENTS + 1)
            ]
        if answered == 1 + SUB_AGENTS:
            return [
                self.call("Skill", {"skill": "code-review", "args": os.environ.get("SPIKE_LEVEL", "low")})
            ]
        if answered == 2 + SUB_AGENTS and "silent" not in VARIANT:
            return [self.call(agent_api.STRUCTURED, report("the session"))]
        return text

    def handler(self) -> type[BaseHTTPRequestHandler]:
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:
                pass

            def answer(self, status: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                with api.lock:
                    api.requests.append({"method": self.command, "path": urlsplit(self.path).path})
                self.answer(404, {"type": "error", "error": {"type": "not_found_error", "message": "no"}})

            def do_POST(self) -> None:
                length = self.headers.get("Content-Length", "")
                body = self.rfile.read(int(length)) if length.isdigit() else b""
                try:
                    asked = json.loads(body)
                except ValueError:
                    asked = None
                if not isinstance(asked, dict):
                    asked = {}
                split = urlsplit(self.path)
                messages = asked.get("messages") if isinstance(asked.get("messages"), list) else []
                offered = asked.get("tools") if isinstance(asked.get("tools"), list) else []
                tools = [tool.get("name") for tool in offered if isinstance(tool, dict)]
                kinds = sorted(
                    {str(tool.get("type")) for tool in offered if isinstance(tool, dict) and "type" in tool}
                )
                betas = [
                    value.strip()
                    for header in self.headers.get_all("anthropic-beta", [])
                    for value in header.split(",")
                    if value.strip()
                ]
                block_types = collections.Counter(str(block.get("type")) for block in agent_api.blocks(asked))
                opening = first_text(asked.get("system"))
                answered = agent_api.tool_results(messages)
                first = messages[0].get("content") if messages and isinstance(messages[0], dict) else None
                first_user = first if isinstance(first, str) else json.dumps(first)
                record = {
                    "method": "POST",
                    "path": split.path,
                    "query": split.query,
                    "header_names": sorted(name.lower() for name in self.headers),
                    "shown_headers": {name: self.headers.get(name) for name in SHOWN_HEADERS},
                    "betas": betas,
                    "fields": sorted(asked),
                    "model": asked.get("model"),
                    "stream": asked.get("stream"),
                    "max_tokens": asked.get("max_tokens"),
                    "tools": tools,
                    "tool_types": kinds,
                    "thinking": asked.get("thinking"),
                    "output_config": asked.get("output_config"),
                    "context_management": asked.get("context_management"),
                    "metadata_keys": sorted(asked["metadata"])
                    if isinstance(asked.get("metadata"), dict)
                    else None,
                    "messages": len(messages),
                    "tool_results": answered,
                    "block_types": dict(block_types),
                    "system_opening": opening[:70],
                    "system_hash": hashlib.sha256(opening.encode()).hexdigest()[:8],
                    "main": agent_api.STRUCTURED in tools and PROMPT in first_user,
                    "forked": agent_api.STRUCTURED in tools and PROMPT not in first_user,
                    "first_user": first_user[:60],
                    "bytes": len(body),
                    # What the fix run's proxy would do with it today.
                    "excess": agent_api.excess(asked),
                    "model_passes": isinstance(asked.get("model"), str)
                    and (
                        asked["model"] == agent_runner.MODEL
                        or asked["model"].startswith(agent_api.SMALL_MODELS)
                    ),
                    "query_passes": split.query in agent_api.QUERIES,
                    "betas_dropped": [value for value in betas if value not in agent_api.PASSED_BETAS],
                }
                with api.lock:
                    api.requests.append(record)
                if split.path == "/v1/messages/count_tokens":
                    self.answer(200, {"input_tokens": 10})
                    return
                if split.path != "/v1/messages":
                    self.answer(404, {"type": "error", "error": {"type": "not_found_error", "message": "no"}})
                    return
                blocks = api.script(tools, answered, first_user)
                stop = "tool_use" if blocks[0]["type"] == "tool_use" else "end_turn"
                message = {
                    "id": f"msg_spike{len(api.requests):04d}",
                    "type": "message",
                    "role": "assistant",
                    "model": asked.get("model") or "scripted",
                    "stop_sequence": None,
                    "usage": {
                        "input_tokens": 10,
                        "output_tokens": 20,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 0,
                    },
                }
                if not asked.get("stream"):
                    self.answer(200, {**message, "content": blocks, "stop_reason": stop})
                    return
                events: list[tuple[str, dict[str, Any]]] = [
                    ("message_start", {"message": {**message, "content": [], "stop_reason": None}})
                ]
                for index, block in enumerate(blocks):
                    if block["type"] == "text":
                        start: dict[str, Any] = {"type": "text", "text": ""}
                        delta: dict[str, Any] = {"type": "text_delta", "text": block["text"]}
                    else:
                        start = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
                        delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
                    events += [
                        ("content_block_start", {"index": index, "content_block": start}),
                        ("content_block_delta", {"index": index, "delta": delta}),
                        ("content_block_stop", {"index": index}),
                    ]
                events += [
                    (
                        "message_delta",
                        {
                            "delta": {"stop_reason": stop, "stop_sequence": None},
                            "usage": {"output_tokens": 20},
                        },
                    ),
                    ("message_stop", {}),
                ]
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("cache-control", "no-cache")
                self.send_header("connection", "close")
                self.end_headers()
                for name, fields in events:
                    self.wfile.write(agent_api.sse(name, {"type": name, **fields}))
                self.wfile.flush()
                self.close_connection = True

        return Handler


def session_flags(turns: int) -> list[str]:
    """The fix run's flags, with the two tools added and the session held to the two skills."""
    flags = agent_runner.flags(turns)
    values = {
        "--tools": [*agent_runner.TOOLS, "Skill", "Agent"],
        "--allowedTools": [*agent_runner.TOOLS, "Skill(simplify)", "Skill(code-review)", "Agent"],
        "--disallowedTools": [*agent_runner.DISALLOWED_TOOLS, *(f"Skill({name})" for name in OTHER_SKILLS)],
    }
    for name, value in values.items():
        flags[flags.index(name) + 1] = ",".join(value)
    return flags


def log_summary(log: str) -> None:
    """What the session's own log holds: its init messages, its kinds of message and its tool calls."""
    kinds: collections.Counter[str] = collections.Counter()
    for line in log.splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            kinds["not JSON"] += 1
            continue
        kinds[f"{message.get('type')}/{message.get('subtype')}"] += 1
        if message.get("type") == "system" and message.get("subtype") == "init":
            print("  init: version", message.get("claude_code_version"), "tools", message.get("tools"))
            print(
                "  init: apiKeySource",
                message.get("apiKeySource"),
                "permissionMode",
                message.get("permissionMode"),
            )
        body = message.get("message") if isinstance(message.get("message"), dict) else {}
        content = body.get("content")
        for block in content if isinstance(content, list) else ():
            if isinstance(block, dict) and block.get("type") == "tool_use":
                where = "in a sub-agent" if message.get("parent_tool_use_id") else "in the session"
                given = block.get("input") if isinstance(block.get("input"), dict) else {}
                named = {
                    key: given[key] for key in ("skill", "args", "subagent_type", "command") if key in given
                }
                print(f"  tool call {where}: {block.get('name')} {json.dumps(named)}")
        if message.get("type") == "system" and message.get("subtype") not in ("init", "thinking_tokens"):
            keys = sorted(key for key in message if key not in ("uuid", "session_id", "written_at"))
            print(f"  system/{message.get('subtype')}: fields {keys}")
        if message.get("type") == "result":
            shown = {key: message.get(key) for key in ("subtype", "is_error", "num_turns", "total_cost_usd")}
            print(
                "  result:",
                json.dumps(shown),
                "denials:",
                json.dumps(message.get("permission_denials"))[:300],
            )
            print("  result's report:", json.dumps(message.get("structured_output"))[:200])
    print("  kinds of message:", dict(sorted(kinds.items())))
    started = [json.loads(line) for line in log.splitlines() if '"task_started"' in line]
    agents = [m for m in started if m.get("subtype") == "task_started"]
    print(
        f"  STATS inits={kinds['system/init']} results={sum(v for k, v in kinds.items() if k.startswith('result/'))} "
        f"tasks={len(agents)} in_background={sum(bool(m.get('is_backgrounded')) for m in agents)}"
    )


def main() -> int:
    binary, workdir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    mode = sys.argv[4] if len(sys.argv) > 4 else "direct"
    assert binary.is_file(), binary
    assert workdir.is_dir() and not any(workdir.iterdir()), "the working folder must be empty"
    assert mode in ("direct", "proxy"), mode
    out.mkdir(parents=True, exist_ok=True)
    with Recorder() as recorder:
        proxy = None
        address = recorder.address
        if mode == "proxy":
            proxy = agent_api.KeyProxy(
                "a-key-of-the-spike",
                (agent_runner.MODEL,),
                upstream=agent_api.Upstream("127.0.0.1", recorder.port, tls=False),
            )
            proxy.__enter__()
            address = proxy.address
        # The fix run's names for the session, and what this laptop needs to start the binary at all.
        env = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR", "LANG") if name in os.environ}
        env.update(dict(agent_runner.session_env(address)))
        # More names for the session, as a JSON object, to try a setting of Claude Code's.
        env.update(json.loads(os.environ.get("SPIKE_ENV", "{}")))
        try:
            done = subprocess.run(
                [str(binary), *session_flags(30)],
                input=PROMPT,
                capture_output=True,
                text=True,
                cwd=workdir,
                env=env,
                timeout=300,
                check=False,
            )
        finally:
            if proxy is not None:
                proxy.__exit__()
    (out / f"session-{mode}.jsonl").write_text(done.stdout, encoding="utf-8")
    (out / f"requests-{mode}.json").write_text(json.dumps(recorder.requests, indent=1), encoding="utf-8")
    print(f"mode {mode}: exit {done.returncode}, {len(recorder.requests)} requests reached the stand-in")
    if done.stderr.strip():
        print("  stderr's first line:", done.stderr.strip().splitlines()[0][:200])
    posts = [request for request in recorder.requests if request.get("method") == "POST"]
    for number, request in enumerate(recorder.requests, 1):
        if request.get("method") != "POST":
            print(f"  {number}. {request.get('method')} {request.get('path')}")
            continue
        who = (
            "session"
            if request["main"]
            else "forked skill"
            if request["forked"]
            else f"other {request['system_hash']}"
        )
        refused = [
            why
            for why in (
                request["excess"],
                None if request["model_passes"] else f"model {request['model']}",
                None if request["query_passes"] else f"query {request['query']}",
            )
            if why
        ]
        print(
            f"  {number}. {request['path']}?{request['query']} {who} model={request['model']} "
            f"tools={len(request['tools'])} messages={request['messages']} "
            f"{'REFUSED TODAY: ' + '; '.join(refused) if refused else 'passes'}"
        )
    print("  models:", dict(collections.Counter(str(request["model"]) for request in posts)))
    print("  fields:", sorted({field for request in posts for field in request["fields"]}))
    print(
        "  fields the proxy doesn't pass:",
        sorted({f for r in posts for f in r["fields"]} - agent_api.PASSED_FIELDS),
    )
    print("  beta values:", sorted({beta for request in posts for beta in request["betas"]}))
    print(
        "  beta values the proxy drops:",
        sorted({beta for request in posts for beta in request["betas_dropped"]}),
    )
    print("  queries:", sorted({request["query"] for request in posts}))
    print(
        "  kinds of tool with a type:", sorted({kind for request in posts for kind in request["tool_types"]})
    )
    names = {name for request in posts for name in request["header_names"]}
    held = {
        "x-api-key",
        "authorization",
        "host",
        "content-length",
        "connection",
        "accept-encoding",
        "anthropic-beta",
    }
    print("  headers the proxy doesn't pass on:", sorted(n for n in names - held if not agent_api.passed(n)))
    print("  key headers sent (names only):", sorted(names & {"x-api-key", "authorization"}))
    print("  conversations by opening words:")
    for (digest, opening, tools), count in collections.Counter(
        (r["system_hash"], r["system_opening"], ",".join(r["tools"])) for r in posts
    ).items():
        print(f"    {count} x {digest} {opening!r} tools: {tools[:160]}")
    print("  the session's log:")
    log_summary(done.stdout)
    if proxy is not None:
        print("  the proxy's log:")
        for line in proxy.lines:
            print("   ", line)
        print("  the proxy dropped:", proxy.dropped)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
