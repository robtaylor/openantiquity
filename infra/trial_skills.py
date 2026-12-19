"""Spike code on a trial branch, not part of the fix run: a scripted session with skills, in the sandbox.

For the spike "Can the fix run's session call a skill and start sub-agents through the key proxy". A
scripted stand-in for the API drives one restricted headless session of Claude Code through a call of the
`simplify` skill, four sub-agents started at once, a call of the `code-review` skill, a call of a skill the
session is denied, one sub-agent that calls `code-review` itself, and a report. No model answers and
nothing is spent. The session's requests go through the fix run's own key proxy.

    /usr/bin/python3 trial_skills.py                      on GitHub's runner, after `agent_runner.py check`
    python3 trial_skills.py <claude binary> <empty folder>     on a laptop, with no sandbox

It prints what the session's init message names, what its log holds and what each request carried, and
exits 1 when any of it isn't what the design in Decision 0061 relies on. It records no header's value but
`anthropic-beta`, `anthropic-version`, `user-agent` and `x-app`, and prints no message's content but the
opening words of a tool's result.
"""

from __future__ import annotations

import collections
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
THE_TWO = ("simplify", "code-review")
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
DENIED = "dataviz"
# The sub-agent tool is asked for as `Agent`, and the init message names it `Task`.
INIT_TOOLS = frozenset({*agent_runner.TOOLS, "Skill", "Task", agent_api.STRUCTURED})
# Sub-agents then run one after another in the session's own turn, so the log holds one init message.
EXTRA_ENVIRONMENT = (("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", "1"),)
PROMPT = "Run the scripted steps."
NESTED = "NESTED: run the review."
SUB_AGENTS = 4
LEVEL = "medium"
KEY = "a-made-up-key-for-the-trial"
TURNS = 30
LIMIT_SECONDS = 240
# Four sub-agents, the review's fork, the sub-agent that calls the review, and that review's fork.
TASKS = SUB_AGENTS + 3
# Each of those but the sub-agent that calls the review runs one command. The log holds the commands
# of the first five: it has no message of a conversation two levels down, the second fork's.
COMMANDS = SUB_AGENTS + 1
REPORT = {
    "outcome": "cannot_reproduce",
    "summary": "A scripted report from the session. Nothing was changed.",
    "first_test": "",
    "title": "Scripted, from the session",
}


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

    def __enter__(self) -> Recorder:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def call(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.calls += 1
            return {"type": "tool_use", "id": f"toolu_trial{self.calls:04d}", "name": name, "input": given}

    def script(self, tools: list[str], answered: int, opening: str) -> list[dict[str, Any]]:
        """The next step of whichever conversation asks: the session's, the reviewing sub-agent's, or
        any other's, which runs one command when it has a shell."""
        text = [{"type": "text", "text": "Nothing to report."}]
        agent = "Agent" if "Agent" in tools else "Task"
        review = {"skill": "code-review", "args": LEVEL}
        if agent_api.STRUCTURED in tools and PROMPT in opening:
            steps = {
                0: [self.call("Skill", {"skill": "simplify"})],
                1: [
                    self.call(
                        agent,
                        {
                            "description": f"Scripted review {n}",
                            "subagent_type": "general-purpose",
                            "prompt": "Say that there is nothing to report.",
                        },
                    )
                    for n in range(1, SUB_AGENTS + 1)
                ],
                1 + SUB_AGENTS: [self.call("Skill", review)],
                2 + SUB_AGENTS: [self.call("Skill", {"skill": DENIED})],
                3 + SUB_AGENTS: [
                    self.call(
                        agent,
                        {
                            "description": "Nested review",
                            "subagent_type": "general-purpose",
                            "prompt": NESTED,
                        },
                    )
                ],
                4 + SUB_AGENTS: [self.call(agent_api.STRUCTURED, REPORT)],
            }
            return steps.get(answered, text)
        if NESTED in opening:
            return [self.call("Skill", review)] if answered == 0 else text
        if "Bash" in tools and answered == 0:
            return [self.call("Bash", {"command": "true", "description": "Do nothing"})]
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
                messages: list[Any] = asked["messages"] if isinstance(asked.get("messages"), list) else []
                offered: list[Any] = asked["tools"] if isinstance(asked.get("tools"), list) else []
                tools = [str(tool.get("name")) for tool in offered if isinstance(tool, dict)]
                betas = [
                    value.strip()
                    for header in self.headers.get_all("anthropic-beta", [])
                    for value in header.split(",")
                    if value.strip()
                ]
                answered = agent_api.tool_results(messages)
                first = messages[0].get("content") if messages and isinstance(messages[0], dict) else None
                opening = first if isinstance(first, str) else json.dumps(first)
                model = asked.get("model")
                who = (
                    "the session"
                    if agent_api.STRUCTURED in tools and PROMPT in opening
                    else "the reviewing sub-agent"
                    if NESTED in opening
                    else "a forked skill"
                    if "Agent" in tools and "DeferredToolPlaceholder" not in tools
                    else "a sub-agent"
                )
                refused = [
                    why
                    for why in (
                        agent_api.excess(asked),
                        None
                        if isinstance(model, str)
                        and (model == agent_runner.MODEL or model.startswith(agent_api.SMALL_MODELS))
                        else f"the model {model!r}",
                        None if split.query in agent_api.QUERIES else f"the query {split.query!r}",
                    )
                    if why
                ]
                record = {
                    "method": "POST",
                    "path": split.path,
                    "query": split.query,
                    "who": who,
                    "header_names": sorted(name.lower() for name in self.headers),
                    "shown_headers": {name: self.headers.get(name) for name in SHOWN_HEADERS},
                    "betas": betas,
                    "fields": sorted(asked),
                    "model": model,
                    "tools": tools,
                    "tool_types": sorted(
                        {
                            str(tool.get("type"))
                            for tool in offered
                            if isinstance(tool, dict) and "type" in tool
                        }
                    ),
                    "messages": len(messages),
                    "tool_results": answered,
                    "proxys_key": self.headers.get("x-api-key") == KEY,
                    "refused": refused,
                    "betas_dropped": [value for value in betas if value not in agent_api.PASSED_BETAS],
                }
                with api.lock:
                    api.requests.append(record)
                    number = len(api.requests)
                if split.path == "/v1/messages/count_tokens":
                    self.answer(200, {"input_tokens": 10})
                    return
                if split.path != "/v1/messages":
                    self.answer(404, {"type": "error", "error": {"type": "not_found_error", "message": "no"}})
                    return
                blocks = api.script(tools, answered, opening)
                stop = "tool_use" if blocks[0]["type"] == "tool_use" else "end_turn"
                message = {
                    "id": f"msg_trial{number:04d}",
                    "type": "message",
                    "role": "assistant",
                    "model": model or "scripted",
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
        "--allowedTools": [*agent_runner.TOOLS, *(f"Skill({name})" for name in THE_TWO), "Agent"],
        "--disallowedTools": [*agent_runner.DISALLOWED_TOOLS, *(f"Skill({name})" for name in OTHER_SKILLS)],
    }
    for name, value in values.items():
        flags[flags.index(name) + 1] = ",".join(value)
    return flags


def shown(text: object, what: str) -> None:
    """Print something the session's side wrote, quoted as the fix run quotes it."""
    print(agent_runner.quoted(str(text), what))


def log_faults(data: bytes) -> list[str]:
    """Print what the session's log holds, and give what in it isn't what the design relies on."""
    faults: list[str] = []
    inits: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    started: list[dict[str, Any]] = []
    calls: dict[str, tuple[str, str, dict[str, Any]]] = {}
    outputs: list[tuple[str, str]] = []
    for line in agent_runner.said(data).splitlines():
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(message, dict):
            continue
        if agent_runner.is_init(message):
            inits.append(message)
        elif message.get("type") == "result":
            results.append(message)
        elif message.get("type") == "system" and message.get("subtype") == "task_started":
            started.append(message)
        where = "a sub-agent" if message.get("parent_tool_use_id") else "the session"
        for block in agent_runner.blocks(message):
            if not isinstance(block, dict):
                continue
            if message.get("type") == "assistant" and block.get("type") == "tool_use":
                given: dict[str, Any] = block["input"] if isinstance(block.get("input"), dict) else {}
                named = {key: given[key] for key in ("skill", "args", "subagent_type") if key in given}
                calls[str(block.get("id"))] = (where, str(block.get("name")), named)
            elif message.get("type") == "user" and block.get("type") == "tool_result":
                content = block.get("content")
                text = (
                    content
                    if isinstance(content, str)
                    else " ".join(
                        str(part.get("text", "")) for part in content or [] if isinstance(part, dict)
                    )
                )
                outputs.append((str(block.get("tool_use_id")), text))

    for init in inits:
        kept = (
            "claude_code_version",
            "model",
            "apiKeySource",
            "permissionMode",
            "tools",
            "mcp_servers",
            "skills",
            "agents",
        )
        shown(json.dumps({key: init.get(key) for key in kept}), "init")
    if len(inits) != 1:
        faults.append(f"The log holds {len(inits)} init messages, not one.")
    else:
        [init] = inits
        tools = init.get("tools")
        if not isinstance(tools, list) or set(tools) != INIT_TOOLS:
            faults.append("The session's tools aren't the six, the two added and the schema's.")
        skills = init.get("skills")
        named = {str(skill) for skill in skills} if isinstance(skills, list) else set()
        known = {*THE_TWO, *OTHER_SKILLS}
        # A session signed in with a key isn't offered `schedule`, so fewer than the seventeen is no
        # fault. One the deny rules don't name is.
        print(f"  skills named: {len(named)}; of the seventeen, not named: {sorted(known - named)}")
        if not named >= set(THE_TWO) or named - known:
            faults.append(
                "The init message's skills lack one of the two, or hold one the deny rules don't name: "
                f"{len(named - known)} unknown."
            )
        if init.get("mcp_servers") != [] or init.get("permissionMode") != "default":
            faults.append(
                "The session's MCP servers or its permission mode aren't what the fix run asks for."
            )

    for result in results:
        kept = ("subtype", "is_error", "num_turns", "stop_reason", "terminal_reason")
        shown(json.dumps({key: result.get(key) for key in kept}), "result")
        denials = result.get("permission_denials")
        denied = [
            (each.get("tool_name"), each.get("tool_input"))
            for each in (denials if isinstance(denials, list) else [])
            if isinstance(each, dict)
        ]
        shown(json.dumps(denied), "denied")
    if (
        len(results) != 1
        or results[0].get("subtype") != "success"
        or results[0].get("structured_output") != REPORT
    ):
        faults.append("The session didn't end with one result, a success holding the session's own report.")

    by_call = dict(outputs)
    said: dict[tuple[str, str, str], list[str]] = collections.defaultdict(list)
    for use, (where, name, named) in calls.items():
        text = by_call.get(use, "")
        said[(where, name, str(named.get("skill", "")))].append(text)
        if name != "Bash":
            shown(f"{where} called {name} {json.dumps(named)} -> {text[:90]!r}", "call")
    expected = {
        ("the session", "Skill", "simplify"): "Launching skill: simplify",
        ("the session", "Skill", "code-review"): "completed (forked execution)",
        ("the session", "Skill", DENIED): "blocked by permission rules",
        ("a sub-agent", "Skill", "code-review"): "completed (forked execution)",
    }
    for key, words in expected.items():
        texts = said.get(key, [])
        if len(texts) != 1 or words not in texts[0]:
            faults.append(
                f"{key[0]}'s call of the skill {key[2]} didn't end once with {words!r}: {len(texts)} results."
            )
    agents = said.get(("the session", "Agent", ""), []) + said.get(("the session", "Task", ""), [])
    if len(agents) != SUB_AGENTS + 1 or not all("Nothing to report." in text for text in agents):
        faults.append(
            f"The session's {len(agents)} sub-agents didn't each answer, {SUB_AGENTS + 1} expected."
        )
    commands = said.get(("a sub-agent", "Bash", ""), [])
    shown(json.dumps(sorted(set(commands))), "what the sub-agents' commands printed")
    if len(commands) != COMMANDS:
        faults.append(f"The log holds {len(commands)} commands of sub-agents, {COMMANDS} expected.")
    if said.get(("the session", "Bash", "")):
        faults.append("The session ran a command of its own, which the script doesn't hold.")

    background = sum(bool(task.get("is_backgrounded")) for task in started)
    depths = sorted(str(task.get("spawn_depth")) for task in started)
    print(f"  tasks started: {len(started)}, in the background: {background}, depths: {depths}")
    if len(started) != TASKS or background:
        faults.append(
            f"{len(started)} tasks started and {background} in the background, {TASKS} and 0 expected."
        )
    return faults


def request_faults(requests: list[dict[str, Any]], proxy: agent_api.KeyProxy) -> list[str]:
    """Print what the stand-in was asked, and give what the proxy refuses, drops or didn't key."""
    faults: list[str] = []
    posts = [request for request in requests if request.get("method") == "POST"]
    for number, request in enumerate(requests, 1):
        if request.get("method") != "POST":
            print(f"  {number}. {request.get('method')} {request.get('path')}")
            continue
        print(
            f"  {number}. {request['path']}?{request['query']} from {request['who']}, model {request['model']}, "
            f"{len(request['tools'])} tools, {request['messages']} messages"
        )
        if request["refused"]:
            faults.append(f"Request {number} holds what the proxy refuses: {'; '.join(request['refused'])}.")
        if not request["proxys_key"]:
            faults.append(f"Request {number} reached the stand-in without the proxy's key.")
    print("  models:", dict(collections.Counter(str(request["model"]) for request in posts)))
    print("  fields:", sorted({field for request in posts for field in request["fields"]}))
    print("  beta values:", sorted({beta for request in posts for beta in request["betas"]}))
    print(
        "  kinds of tool with a type:", sorted({kind for request in posts for kind in request["tool_types"]})
    )
    for who, tools in sorted({(request["who"], ",".join(request["tools"])) for request in posts}):
        print(f"  tools of {who}: {tools}")
    shown(json.dumps(sorted({json.dumps(request["shown_headers"]) for request in posts})), "headers")
    dropped = sorted({beta for request in posts for beta in request["betas_dropped"]})
    if dropped or proxy.dropped:
        faults.append(f"Beta values the proxy doesn't pass on: {sorted({*dropped, *proxy.dropped})}.")
    if not posts:
        faults.append("No request reached the stand-in.")
    for line in proxy.lines:
        shown(line, "proxy")
    return faults


def main() -> int:
    local = len(sys.argv) == 3
    with (
        Recorder() as recorder,
        agent_api.KeyProxy(
            KEY, (agent_runner.MODEL,), agent_api.Upstream("127.0.0.1", recorder.port, tls=False)
        ) as proxy,
    ):
        env = (*agent_runner.session_env(proxy.address), *EXTRA_ENVIRONMENT)
        if local:
            # A laptop: no sandbox, so this says only that the script plays as written.
            binary, folder = Path(sys.argv[1]), Path(sys.argv[2])
            assert binary.is_file(), binary
            assert folder.is_dir() and not any(folder.iterdir()), "the working folder must be empty"
            kept = {
                name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR", "LANG") if name in os.environ
            }
            done = subprocess.run(
                [str(binary), *session_flags(TURNS)],
                input=PROMPT.encode(),
                capture_output=True,
                cwd=folder,
                env={**kept, **dict(env)},
                timeout=LIMIT_SECONDS,
                check=False,
            )
            status, out = done.returncode, done.stdout
        else:
            ended = agent_runner.boxed(
                [agent_runner.CLAUDE, *session_flags(TURNS)],
                env=env,
                limit=LIMIT_SECONDS,
                stdin=PROMPT.encode(),
                out_max=16 * 1024 * 1024,
            )
            agent_runner.shown("The scripted session with skills and sub-agents", ended)
            status, out = (1 if ended.ran_out else ended.status), ended.out
        faults = [] if status == 0 else [f"Claude Code ended with status {status}."]
        print(f"The session's log is {len(out)} bytes.")
        faults += log_faults(out)
        faults += request_faults(recorder.requests, proxy)
    for fault in faults:
        print(agent_runner.quoted(fault, "FAULT"))
    if faults:
        print(f"{len(faults)} differences from what the design relies on.", file=sys.stderr)
        return 1
    print(
        "The session called both skills, was refused a third, started its sub-agents and reported, "
        "with one init message and nothing the proxy refuses or drops."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
