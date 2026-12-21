# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""What the fix run's session is told is the API: a proxy that holds the key, or a scripted stand-in.

`KeyProxy` is the one place that holds the API key during a fix run, on the runner's side.

The agent's session is told the API is at this proxy's address on 127.0.0.1 and is given a placeholder for
a key. The proxy passes on a request for a message, or for a count of its tokens, and nothing else. It
puts the real key on, and sends it to the API over TLS. So the key is in no process of the agent's, and
what a steered agent can do with the account is what such a request can do: ask one of the models the
proxy passes on, with the body's fields, tools and content sources and the headers and beta values below,
while the session lasts and for no more than the count of requests here. That isn't a bound on spending
beyond the count: one request may still ask for up to the model's largest answer, and the count is 1,600.

It passes nothing else on: no other path (batches and hosted agents would go on spending after the run); no
query but the one Claude Code sends (`QUERIES`); no body that isn't a JSON object in UTF-8 with no byte-order
mark, names a key twice, or names a model it doesn't pass on; no body with a field outside `PASSED_FIELDS`, a
tool the API would run on its own servers (one with a `type` other than "custom"), or a content block that
names a file or a source other than data in the request (`SOURCES`), which would have the API fetch an
address, reach an MCP server or read a file the client chose; no header outside a short list, and no request
in which one of those or `anthropic-beta` holds a line break or another control character; no
`anthropic-beta` value outside
`PASSED_BETAS`, which are dropped while the request goes on, and listed in `dropped`; and no request once the
count is used up. Of the API's answer it gives back every header but those of one connection and the account's
organisation id. Most refusals come after the body is read, and a body over the cap is read and thrown away up
to `DRAIN_MAX_BYTES` before its 413, so a client that sends its body first sees the refusal. The 404 for
another path or method and the 411 for a request with no length answer at once, unread. Its log is one line a
request, with one more for dropped beta values, and holds nothing the client chose but the name, made of plain
characters, of a refused model, field or kind of tool, or of a dropped beta value.

`ScriptedApi` needs no key and reaches nothing. It plays a script in each conversation it knows: in the
session's own, one Bash call, the calls it is given, such as a skill's or a sub-agent's, and its scripted
report when it has one, and in a sub-agent's, the calls given for it. It answers every other request, a
skill's fork's among them, with the word "done", so Claude Code itself can be made to run one known command
and use its tools, with no model and no spending, before the key is loaded.

`infra/agent_runner.py` and `infra/agent_check.py` import this file from beside themselves. Standard
library only.
"""

from __future__ import annotations

import http.client
import json
import re
import ssl
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

PATHS = frozenset({"/v1/messages", "/v1/messages/count_tokens"})
# The versions of Claude Code whose requests have been run through this proxy. 2.1.339 ran the short scripted
# session the lists below were recorded from. 2.1.337, the version the workflow pinned at the time, ran a
# plain session and a forced compaction against a stand-in for the API, and nothing was refused. A version
# not here may send what the lists don't hold, so changing the pin means a new recording.
SEEN_VERSIONS = ("2.1.337", "2.1.339")
# The queries passed on: none, and the one both versions sent with every request. A query is the
# client's to choose like the body, and what another one would ask of the API isn't known.
QUERIES = ("", "beta=true")
# The headers passed on as they come: what Claude Code sends, less the key, the host, the hop-by-hop headers
# and `anthropic-beta`. Of the `anthropic-` headers, Claude Code 2.1.339 sent these two and `anthropic-beta`,
# and 2.1.337's sessions went through with them.
PASSED_HEADERS = (
    "accept",
    "content-type",
    "user-agent",
    "x-app",
    "anthropic-version",
    "anthropic-dangerous-direct-browser-access",
)
PASSED_PREFIXES = ("x-stainless-", "x-claude-code-")
# `anthropic-beta` is passed on with only these values, the ones Claude Code 2.1.339 sent, in the order
# they came. A beta value can change what a request does or costs on its own, so any other is dropped,
# and the request goes without it. 2.1.337 sends one more with a compaction request,
# `fallback-credit-2026-06-01`. It is dropped knowingly: what it grants on the account isn't known, and with
# it dropped the compaction went on and the session reached its result.
BETA = "anthropic-beta"
PASSED_BETAS = (
    "claude-code-20250219",
    "interleaved-thinking-2025-05-14",
    "context-management-2025-06-27",
    "per-turn-control-2026-07-01",
    "mid-conversation-tool-changes-2026-07-01",
    "thinking-token-count-2026-05-13",
    "effort-2025-11-24",
    "thinking-display-updates-2026-08-18",
)
ODD_BETA = "a beta value with an odd name"
DROPPED_MAX = 50
# The reply's headers not given back, in lower case: those that describe one connection and not the answer,
# and the organisation id, which names the owner's account and which the agent could write into its work.
NOT_RETURNED = frozenset(
    {
        "anthropic-organization-id",
        "connection",
        "content-length",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
# The body's fields Claude Code sends, and those of the same kind it may send in a later version. Every other
# field is refused: some, such as `mcp_servers` and `container`, have the API reach out or keep state on the
# account's side, and a new one may do anything.
PASSED_FIELDS = frozenset(
    {
        "model",
        "messages",
        "system",
        "tools",
        "tool_choice",
        "max_tokens",
        "metadata",
        "stream",
        "thinking",
        "output_config",
        "context_management",
        "temperature",
        "top_p",
        "top_k",
        "stop_sequences",
    }
)
# The kinds of a content block's `source` passed on: data in the request itself. A `url` source has the API
# fetch an address the client chose, and a `file` source, like any block with a `file_id`, reads a file the
# key's workspace holds.
SOURCES = ("base64", "text")
BODY_MAX_BYTES = 8 * 1024 * 1024
# A body over the cap is read and thrown away up to this bound before it is refused, so a client that sends
# its body before it reads, as Claude Code does, gets the refusal and not a broken connection. The bound is
# four times the cap, far more than Claude Code sends, so an honest body that is too big is answered in
# words. Past the bound the connection is refused and closed unread.
DRAIN_MAX_BYTES = 32 * 1024 * 1024
# How long a read from the client may wait for its next bytes. Claude Code on this machine writes a whole
# request at once over the loopback, so it never waits on itself for anything like a minute; a client that
# declares a body and never sends it gives up its thread after this.
READ_TIMEOUT_SECONDS = 60
REQUESTS_MAX = 1600
# A small model Claude Code may ask for housekeeping, whatever model the session runs on.
SMALL_MODELS = "claude-haiku-"
PLAIN_NAME = re.compile(r"[A-Za-z0-9._-]{1,64}")
UPSTREAM_TIMEOUT_SECONDS = 600
PLACEHOLDER = "the-runner-holds-the-key"
# How often a server looks for its shutdown, which is how long leaving its `with` can take.
POLL_SECONDS = 0.05


@dataclass(frozen=True)
class Upstream:
    host: str
    port: int
    tls: bool

    def connect(self) -> http.client.HTTPConnection:
        if self.tls:
            return http.client.HTTPSConnection(
                self.host, self.port, timeout=UPSTREAM_TIMEOUT_SECONDS, context=ssl.create_default_context()
            )
        return http.client.HTTPConnection(self.host, self.port, timeout=UPSTREAM_TIMEOUT_SECONDS)


API = Upstream("api.anthropic.com", 443, tls=True)


class NamedTwiceError(ValueError):
    """A JSON object names a key twice. Python keeps the last; the API may not, so it isn't passed on."""


def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise NamedTwiceError
    return found


def plain(value: object, otherwise: str) -> str:
    """`value` when it is a name made of plain characters, for a log line, and `otherwise` if not."""
    return value if isinstance(value, str) and PLAIN_NAME.fullmatch(value) else otherwise


def blocks(asked: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Every content block of the body that could carry a source: each entry of `system` and of each
    message's `content` when it is a list, and each entry of a `tool_result` block's `content` when that
    is a list. Nothing deeper, so a `tool_use` block's `input` isn't looked into. Other shapes are passed
    over."""
    lists = [asked.get("system")] + [
        message.get("content") for message in asked.get("messages") or () if isinstance(message, dict)
    ]
    for entries in lists:
        if not isinstance(entries, list):
            continue
        for block in entries:
            if not isinstance(block, dict):
                continue
            yield block
            inner = block.get("content") if block.get("type") == "tool_result" else None
            if isinstance(inner, list):
                yield from (entry for entry in inner if isinstance(entry, dict))


def excess(asked: dict[str, Any]) -> str | None:
    """Why a body holds more than Claude Code sends, in words for the log, or None when it doesn't.

    The words hold nothing the client chose but a field's or a tool's kind's name made of plain characters.
    """
    for key in asked:
        if key not in PASSED_FIELDS:
            return f"{plain(key, 'a field with an odd name')} isn't a field the fix run passes on"
    tools = asked.get("tools", [])
    if not isinstance(tools, list) or not all(isinstance(tool, dict) for tool in tools):
        return "the tools aren't a list of objects"
    for tool in tools:
        # A tool the API runs on its own servers has a `type` of its own; one Claude Code runs has none.
        if "type" in tool and tool["type"] != "custom":
            kind = plain(tool["type"], "a kind of tool with an odd name")
            return f"{kind} isn't a kind of tool the fix run passes on"
    if not isinstance(asked.get("messages", []), list):
        return "the messages aren't a list"
    for block in blocks(asked):
        source = block.get("source")
        named = isinstance(source, dict) and source.get("type") in SOURCES
        if "file_id" in block or ("source" in block and not named):
            return "a content block has a source or a file the fix run doesn't pass on"
    return None


def passed(name: str) -> bool:
    lowered = name.lower()
    return lowered in PASSED_HEADERS or lowered.startswith(PASSED_PREFIXES)


# What a header's value may not hold: every control character but a tab, and the two separators
# Unicode adds. Some reader ends a line at each of them.
BROKEN = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029]")


def broken(value: str) -> bool:
    """Whether a header's value holds a line break or another control character. `http.server` keeps a
    folded line in the value it gives, and `http.client` sends it on, where a server in front of the API
    may read it as a header."""
    return BROKEN.search(value) is not None


class KeyProxy:
    """Listens on 127.0.0.1 at a port the system picks. `lines` is the log, one line a request with no
    content, `dropped` the distinct beta values dropped from the requests passed on, and `refused` how
    many requests it refused."""

    def __init__(
        self, key: str, models: tuple[str, ...], upstream: Upstream = API, requests_max: int = REQUESTS_MAX
    ) -> None:
        assert key, "the proxy must be given a key"
        assert key == key.strip(), "the key has whitespace around it"
        assert models, "the proxy must be told which models it passes on"
        self.key = key
        self.models = models
        self.upstream = upstream
        self.requests_max = requests_max
        self.lines: list[str] = []
        # The distinct beta values dropped, in the order first seen, each a plain name or `ODD_BETA`.
        self.dropped: list[str] = []
        self.lock = threading.Lock()
        self.count = 0
        self.refused = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, args=(POLL_SECONDS,), daemon=True)

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> KeyProxy:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def note(self, line: str) -> None:
        with self.lock:
            self.lines.append(line)

    def admit(self) -> bool:
        with self.lock:
            self.count += 1
            return self.count <= self.requests_max

    def drop(self, path: str, values: list[str]) -> None:
        """Keep and log the beta values a request had dropped: plain names, and how many in all."""
        if not values:
            return
        named = [plain(value, ODD_BETA) for value in values]
        listed = ", ".join(dict.fromkeys(name for name in named if name != ODD_BETA))
        with self.lock:
            for name in named:
                if name not in self.dropped and len(self.dropped) < DROPPED_MAX:
                    self.dropped.append(name)
        many = "value" if len(values) == 1 else "values"
        self.note(f"POST {path} dropped {len(values)} beta {many}" + (f": {listed}" if listed else ""))

    def passes(self, model: object) -> bool:
        return isinstance(model, str) and (model in self.models or model.startswith(SMALL_MODELS))

    def handler(self) -> type[BaseHTTPRequestHandler]:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            # Every read from the client gives up after this, and the handler's thread with it.
            timeout = READ_TIMEOUT_SECONDS

            def log_message(self, format: str, *args: object) -> None:
                pass

            def log_error(self, format: str, *args: Any) -> None:
                # `BaseHTTPRequestHandler` ends a read of the request's first lines that times out
                # here, with the exception as the one argument. Its other errors hold the client's words.
                if args and isinstance(args[0], TimeoutError):
                    proxy.note("a connection timed out before its request")

            def timed_out(self, path: str) -> None:
                """Give up on a client that stopped sending its body, with a log line and no answer."""
                proxy.note(f"POST {path} timed out waiting for the body")
                self.close_connection = True

            def read_body(self, path: str, length: int) -> bytes | None:
                """The body, or None, with a log line, when the client stops sending it for too long."""
                try:
                    return self.rfile.read(length)
                except TimeoutError:
                    self.timed_out(path)
                    return None

            def drain(self, path: str, length: int) -> bool:
                """Read and throw away `length` bytes of body. False when the client stopped sending."""
                left = length
                try:
                    while left and (chunk := self.rfile.read(min(left, 65536))):
                        left -= len(chunk)
                except TimeoutError:
                    self.timed_out(path)
                    return False
                return True

            def refuse(self, status: int, kind: str, message: str, line: str | None = None) -> None:
                """Answer in the API's error shape, and log `line`, or the method, the path when it is
                one the proxy passes on, and the status. Nothing else the client chose is logged."""
                path = urlsplit(self.path).path
                where = path if path in PATHS else "a path the proxy doesn't pass on"
                # Logged and counted before the answer goes, so a client that has its answer finds both.
                with proxy.lock:
                    proxy.refused += 1
                proxy.note(line or f"{self.command} {where} refused {status}")
                raw = json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.send_header("connection", "close")
                self.end_headers()
                self.wfile.write(raw)
                self.close_connection = True

            def do_GET(self) -> None:
                self.refuse(
                    404, "not_found_error", "The fix run's proxy passes on requests for a message only."
                )

            do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_GET  # noqa: N815

            def do_POST(self) -> None:
                path = urlsplit(self.path).path
                if path not in PATHS:
                    self.do_GET()
                    return
                declared = self.headers.get("Content-Length", "")
                if not declared.isascii() or not declared.isdigit():
                    # With no length the proxy can't tell where the body ends, so it can't read it through
                    # before it answers: a client that is still sending may see the connection close.
                    self.refuse(411, "invalid_request_error", "The fix run's proxy needs a Content-Length.")
                    return
                length = int(declared)
                if length > BODY_MAX_BYTES:
                    if length <= DRAIN_MAX_BYTES and not self.drain(path, length):
                        return
                    self.refuse(
                        413, "request_too_large", "The request is larger than the fix run's proxy passes on."
                    )
                    return
                admitted = proxy.admit()
                body = self.read_body(path, length)
                if body is None:
                    return
                if not admitted:
                    self.refuse(429, "rate_limit_error", "The fix run has used up its count of requests.")
                    return
                try:
                    # Strictly UTF-8 and parsed as text: `json.loads` given bytes would also read UTF-16 or
                    # UTF-32, or skip a byte-order mark, which the API may not. A mark left in the text is
                    # refused by the parser. The bytes sent on are still the client's own.
                    asked = json.loads(body.decode("utf-8"), object_pairs_hook=once)
                except NamedTwiceError:
                    self.refuse(
                        400,
                        "invalid_request_error",
                        "The fix run's proxy doesn't pass on a body that names a key twice.",
                        f"POST {path} refused: the body names a key twice",
                    )
                    return
                except (ValueError, RecursionError):
                    asked = None
                if not isinstance(asked, dict):
                    self.refuse(
                        400, "invalid_request_error", "The fix run's proxy passes on a JSON object only."
                    )
                    return
                if not proxy.passes(asked.get("model")):
                    named = plain(asked.get("model"), "a model with an odd name")
                    self.refuse(
                        400,
                        "invalid_request_error",
                        "The fix run's proxy doesn't pass on that model.",
                        f"POST {path} refused: {named} isn't a model the fix run uses",
                    )
                    return
                if (why := excess(asked)) is not None:
                    self.refuse(
                        400,
                        "invalid_request_error",
                        "The fix run's proxy passes on only the fields, tools and sources Claude Code sends.",
                        f"POST {path} refused: {why}",
                    )
                    return
                query = urlsplit(self.path).query
                if query not in QUERIES:
                    self.refuse(
                        400,
                        "invalid_request_error",
                        "The fix run's proxy passes on no query but beta=true.",
                        f"POST {path} refused: a query Claude Code doesn't send",
                    )
                    return
                if any(
                    broken(value)
                    for name, value in self.headers.items()
                    if passed(name) or name.lower() == BETA
                ):
                    self.refuse(
                        400,
                        "invalid_request_error",
                        "The fix run's proxy doesn't pass on a header whose value holds a control character.",
                        f"POST {path} refused: a header's value holds a control character",
                    )
                    return
                headers = {name: value for name, value in self.headers.items() if passed(name)}
                betas = [
                    value.strip() for header in self.headers.get_all(BETA, []) for value in header.split(",")
                ]
                kept = [value for value in betas if value in PASSED_BETAS]
                if kept:
                    headers[BETA] = ",".join(kept)
                proxy.drop(path, [value for value in betas if value and value not in PASSED_BETAS])
                headers["x-api-key"] = proxy.key
                headers["accept-encoding"] = "identity"
                headers["connection"] = "close"
                connection = proxy.upstream.connect()
                try:
                    try:
                        # The path and the query alone: an absolute address from the client isn't passed on.
                        target = f"{path}?{query}" if query else path
                        connection.request("POST", target, body=body, headers=headers)
                        reply = connection.getresponse()
                    except (OSError, http.client.HTTPException) as fault:
                        # The fault's own text is left out: nothing of the request goes to the log.
                        kind = type(fault).__name__
                        self.refuse(502, "api_error", f"The fix run's proxy couldn't reach the API ({kind}).")
                        return
                    self.send_response_only(reply.status, reply.reason)
                    for name, value in reply.getheaders():
                        if name.lower() not in NOT_RETURNED:
                            self.send_header(name, value)
                    self.send_header("connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    sent = 0
                    try:
                        while chunk := reply.read1(65536):
                            self.wfile.write(chunk)
                            self.wfile.flush()
                            sent += len(chunk)
                    except (OSError, http.client.HTTPException) as fault:
                        kind = type(fault).__name__
                        proxy.note(f"POST {path} {reply.status} cut short after {sent} bytes ({kind})")
                        return
                    if reply.length:
                        # `read1` ends an answer that stops before its `Content-Length` without raising.
                        proxy.note(
                            f"POST {path} {reply.status} cut short after {sent} bytes (IncompleteRead)"
                        )
                        return
                    proxy.note(f"POST {path} {reply.status} {sent} bytes")
                finally:
                    connection.close()

        return Handler


def sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


def opening(messages: list[Any]) -> str:
    """The first message's text: its content when that is a string, else the text of its text blocks."""
    first = messages[0].get("content") if messages and isinstance(messages[0], dict) else None
    if isinstance(first, str):
        return first
    blocks = first if isinstance(first, list) else []
    return "\n".join(
        block["text"]
        for block in blocks
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
    )


def answered_uses(messages: list[Any]) -> set[str]:
    """The ids of the calls that a `tool_result` block in `messages` answers."""
    return {
        block["tool_use_id"]
        for message in messages
        if isinstance(message, dict) and isinstance(message.get("content"), list)
        for block in message["content"]
        if isinstance(block, dict)
        and block.get("type") == "tool_result"
        and isinstance(block.get("tool_use_id"), str)
    }


# The tool Claude Code offers when it is started with a schema for its last answer.
STRUCTURED = "StructuredOutput"
# The words Claude Code's own instructions use when they ask for a trailer on commits.
TRAILER = b"Co-Authored-By"
# The ids of the scripted Bash call and of the scripted report, so the session's own result of each can be
# told from any other.
PROBE_USE, REPORT_USE = "toolu_scripted01", "toolu_scripted02"
# A step of a script: the call's id, its tool's name and its input.
Step = tuple[str, str, dict[str, Any]]


@dataclass(frozen=True)
class Script:
    """One conversation's steps, and how the stand-in knows the conversation: its first message holds
    `opening`, and it is offered `STRUCTURED` when it `reports` and not otherwise. The one that reports
    is the session's own, and its steps run between the probe and the report."""

    name: str
    opening: str
    steps: tuple[Step, ...]
    reports: bool = False


# The sandbox check's conversations, and the ids of the calls the check reads back.
SESSION, SUB_AGENT = "the session", "the sub-agent"
SUB_AGENT_USE, REVIEW_USE = "toolu_scriptedagent", "toolu_scriptedreview"
# The denied skill's two calls, each by the form of its deny rule it tries.
DENIED_FORMS = (("toolu_scripteddenied", "alone"), ("toolu_scripteddeniedargs", "with arguments"))


def check_scripts(prompt: str, skills: Sequence[str], level: str, denied: str) -> tuple[Script, Script]:
    """The sandbox check's two conversations. The session's calls the first skill, starts one sub-agent,
    and calls `denied` alone and with arguments, as its deny rule is written both ways. The sub-agent
    calls the second skill at `level`, as the real session's sub-agent runs the review."""
    told = "Scripted sub-agent: call the review."
    agent = {"description": "Scripted", "subagent_type": "general-purpose", "prompt": told}
    (alone, _), (given, _) = DENIED_FORMS
    session = (
        ("toolu_scriptedsimplify", "Skill", {"skill": skills[0]}),
        (SUB_AGENT_USE, "Agent", agent),
        (alone, "Skill", {"skill": denied}),
        (given, "Skill", {"skill": denied, "args": "scripted"}),
    )
    review = ((REVIEW_USE, "Skill", {"skill": skills[1], "args": level}),)
    return Script(SESSION, prompt, session, reports=True), Script(SUB_AGENT, told, review)


class ScriptedApi:
    """Plays a script in each conversation one of `scripts` names, a step a request, and answers "done"
    once its steps have run. The session's, the one that reports, is a Bash call of `command`, its steps,
    then `final` as the structured answer when there is one.

    A conversation no script names, such as a skill's fork, opens with the skill's own words. It asks for
    its own next step and gets "done", which ends it: one left unanswered would hang the session, and one
    given another's steps would run the probe or a skill a second time.

    `requests` holds, for each request, its path, the key it came with, its model and tools, whether it
    carried Claude Code's instruction to add a trailer to commits, and the name of the conversation's
    script, or None.
    """

    def __init__(
        self, command: str, final: dict[str, Any] | None = None, *, scripts: Sequence[Script]
    ) -> None:
        assert [script.reports for script in scripts].count(True) == 1, "the session's script reports"
        assert all(script.opening.strip() for script in scripts), "a conversation is told by its words"
        assert len({script.name for script in scripts}) == len(scripts), "each script has its own name"
        self.command = command
        self.final = final
        self.scripts = scripts
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, args=(POLL_SECONDS,), daemon=True)

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> ScriptedApi:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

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
                    api.requests.append({"method": self.command, "path": self.path})
                self.answer(
                    404, {"type": "error", "error": {"type": "not_found_error", "message": "not here"}}
                )

            def do_POST(self) -> None:
                length = self.headers.get("Content-Length", "")
                body = self.rfile.read(int(length)) if length.isdigit() else b""
                try:
                    request = json.loads(body)
                except ValueError:
                    request = None
                if not isinstance(request, dict):
                    request = {}
                messages = request.get("messages")
                if not isinstance(messages, list):
                    messages = []
                offered = request.get("tools")
                if not isinstance(offered, list):
                    offered = []
                tools = [tool.get("name") for tool in offered if isinstance(tool, dict)]
                first = opening(messages)
                script = next(
                    (
                        each
                        for each in api.scripts
                        if each.opening in first and (STRUCTURED in tools) == each.reports
                    ),
                    None,
                )
                with api.lock:
                    api.requests.append(
                        {
                            "method": "POST",
                            "path": self.path,
                            "key": self.headers.get("x-api-key"),
                            "model": request.get("model"),
                            "tools": tools,
                            "messages": len(messages),
                            "trailer": TRAILER in body,
                            "conversation": script.name if script else None,
                        }
                    )
                path = urlsplit(self.path).path
                if path == "/v1/messages/count_tokens":
                    self.answer(200, {"input_tokens": 10})
                    return
                if path != "/v1/messages":
                    self.answer(
                        404, {"type": "error", "error": {"type": "not_found_error", "message": "not here"}}
                    )
                    return
                block: dict[str, Any] = {"type": "text", "text": "done"}
                stop = "end_turn"
                if script is not None:
                    steps = list(script.steps)
                    if script.reports:
                        probe = {"command": api.command, "description": "Run the probe"}
                        steps.insert(0, (PROBE_USE, "Bash", probe))
                        if api.final is not None:
                            steps.append((REPORT_USE, STRUCTURED, api.final))
                    # The first step whose call has no result, so a result the script doesn't hold, or
                    # one given twice, can't move the session on past a step it never took.
                    answered = answered_uses(messages)
                    if left := [step for step in steps if step[0] not in answered]:
                        use, name, given = left[0]
                        block = {"type": "tool_use", "id": use, "name": name, "input": given}
                        stop = "tool_use"
                usage = {
                    "input_tokens": 10,
                    "output_tokens": 20,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                }
                message = {
                    "id": "msg_scripted01",
                    "type": "message",
                    "role": "assistant",
                    "model": request.get("model") or "scripted",
                    "stop_sequence": None,
                    "usage": usage,
                }
                if not request.get("stream"):
                    self.answer(200, {**message, "content": [block], "stop_reason": stop})
                    return
                if block["type"] == "text":
                    start: dict[str, Any] = {"type": "text", "text": ""}
                    delta: dict[str, Any] = {"type": "text_delta", "text": block["text"]}
                else:
                    start = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
                    delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
                events = (
                    ("message_start", {"message": {**message, "content": [], "stop_reason": None}}),
                    ("content_block_start", {"index": 0, "content_block": start}),
                    ("content_block_delta", {"index": 0, "delta": delta}),
                    ("content_block_stop", {"index": 0}),
                    (
                        "message_delta",
                        {
                            "delta": {"stop_reason": stop, "stop_sequence": None},
                            "usage": {"output_tokens": 20},
                        },
                    ),
                    ("message_stop", {}),
                )
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("cache-control", "no-cache")
                self.send_header("connection", "close")
                self.end_headers()
                for name, fields in events:
                    self.wfile.write(sse(name, {"type": name, **fields}))
                self.wfile.flush()
                self.close_connection = True

        return Handler
