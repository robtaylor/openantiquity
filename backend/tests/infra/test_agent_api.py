"""`infra/agent_api.py`: the proxy that holds the fix run's key, and the scripted stand-in for the API.

The proxy runs here in the test's process, in front of an upstream of the test's own
on plain HTTP that records what reaches it, or in front of `ScriptedApi`. Every
client is a plain HTTP client of the standard library, or a raw socket where a test
needs a request that `http.client` wouldn't send.
"""

from __future__ import annotations

import http.client
import json
import socket
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from tests.infra.support import REPO_ROOT, load_script

agent_api = load_script(REPO_ROOT / "infra" / "agent_api.py")

KEY = "sk-ant-api03-" + "p" * 40
MODEL = "claude-sonnet-5-5"
BODY = {"model": MODEL, "max_tokens": 1, "messages": [{"role": "user", "content": "a-body-marker"}]}


@dataclass
class Seen:
    method: str
    path: str
    headers: dict[str, str]
    body: bytes
    # Every `anthropic-beta` header that arrived, in order.
    betas: list[str] = field(default_factory=list)


@dataclass
class Upstream:
    """A plain HTTP server that stands in for the API and records each request that reaches it."""

    seen: list[Seen] = field(default_factory=list)
    # A streamed answer sends its first event, then waits on this before it sends the rest.
    release: threading.Event = field(default_factory=threading.Event)
    stream: bool = False
    # The next answer is sent in these pieces with `Transfer-Encoding: chunked`, as the API streams.
    chunks: list[bytes] = field(default_factory=list)
    # The chunked answer stops partway through a chunk and closes.
    cut_chunks: bool = False
    # The next answer declares 1000 bytes more than `cut`, sends `cut`, and closes.
    cut: bytes = b""

    def start(self) -> ThreadingHTTPServer:
        upstream = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                headers = {name.lower(): value for name, value in self.headers.items()}
                betas = self.headers.get_all("anthropic-beta") or []
                upstream.seen.append(Seen("POST", self.path, headers, body, betas))
                if upstream.chunks:
                    pieces, upstream.chunks = upstream.chunks, []
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.send_header("transfer-encoding", "chunked")
                    self.end_headers()
                    for piece in pieces:
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                        self.wfile.flush()
                    if upstream.cut_chunks:
                        upstream.cut_chunks = False
                        self.wfile.write(b"400\r\nonly part")
                        self.wfile.flush()
                        self.close_connection = True
                        return
                    self.wfile.write(b"0\r\n\r\n")
                    return
                if upstream.cut:
                    part, upstream.cut = upstream.cut, b""
                    self.send_response(200)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(part) + 1000))
                    self.end_headers()
                    self.wfile.write(part)
                    self.wfile.flush()
                    self.close_connection = True
                    return
                if upstream.stream:
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.send_header("connection", "close")
                    self.end_headers()
                    self.wfile.write(b"event: first\ndata: {}\n\n")
                    self.wfile.flush()
                    assert upstream.release.wait(10), "the test never read the first event"
                    self.wfile.write(b"event: last\ndata: {}\n\n")
                    self.wfile.flush()
                    self.close_connection = True
                    return
                raw = json.dumps({"type": "message", "content": [{"type": "text", "text": "hello"}]}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.send_header("x-upstream", "yes")
                self.send_header("Anthropic-Organization-Id", "org-marker")
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_PUT = do_DELETE = do_POST  # noqa: N815

        return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


@pytest.fixture
def upstream() -> Iterator[Upstream]:
    found = Upstream()
    server = found.start()
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    found.port = server.server_address[1]  # type: ignore[attr-defined]
    yield found
    found.release.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def proxy(upstream: Upstream) -> Iterator[Any]:
    port = upstream.port  # type: ignore[attr-defined]
    with agent_api.KeyProxy(KEY, (MODEL,), agent_api.Upstream("127.0.0.1", port, tls=False)) as found:
        yield found


def ask(
    port: int, method: str, path: str, body: Any = BODY, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    """One request to the proxy. Gives the status, the headers in lower case and the body."""
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request(
            method, path, body=raw, headers={"content-type": "application/json", **(headers or {})}
        )
        reply = connection.getresponse()
        data = reply.read()
        found = {name.lower(): value for name, value in reply.getheaders()}
    finally:
        connection.close()
    assert KEY.encode() not in json.dumps(found).encode() + data, "the key came back to the client"
    return reply.status, found, data


def raw_request(port: int, lines: list[str], body: bytes = b"") -> bytes:
    """A request written by hand, for what `http.client` wouldn't send. Gives every byte of the reply."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
        chunks = []
        while chunk := sock.recv(65536):
            chunks.append(chunk)
    reply = b"".join(chunks)
    assert KEY.encode() not in reply, "the key came back to the client"
    return reply


def error_type(data: bytes) -> str:
    """The API's error shape: `{"type": "error", "error": {"type": ..., "message": ...}}`."""
    found = json.loads(data)
    assert found["type"] == "error"
    assert isinstance(found["error"]["message"], str)
    return found["error"]["type"]


# --- what is passed on ----------------------------------------------------------------------------


def test_the_upstream_receives_the_proxys_key_and_never_the_clients(proxy: Any, upstream: Upstream) -> None:
    headers = {
        "x-api-key": agent_api.PLACEHOLDER,
        "authorization": "Bearer the-clients-own",
        "cookie": "session=the-clients-own",
        "anthropic-version": "2023-06-01",
        "anthropic-beta": "claude-code-20250219",
        "anthropic-dangerous-direct-browser-access": "true",
        "x-stainless-lang": "js",
        "x-claude-code-session-id": "a-session",
        "x-app": "cli",
        "x-something-else": "no",
    }
    status, found, data = ask(proxy.port, "POST", "/v1/messages?beta=true", headers=headers)
    assert status == 200
    assert json.loads(data)["content"][0]["text"] == "hello"
    assert found["x-upstream"] == "yes"
    [seen] = upstream.seen
    assert seen.path == "/v1/messages?beta=true"
    assert json.loads(seen.body) == BODY
    assert seen.headers["x-api-key"] == KEY
    for name in ("authorization", "cookie", "x-something-else"):
        assert name not in seen.headers, name
    for name in (
        "anthropic-version",
        "anthropic-beta",
        "anthropic-dangerous-direct-browser-access",
        "x-stainless-lang",
        "x-claude-code-session-id",
        "x-app",
    ):
        assert seen.headers[name] == headers[name], name
    assert proxy.lines == [f"POST /v1/messages 200 {len(data)} bytes"]


def test_the_answers_organisation_id_isnt_given_back(proxy: Any, upstream: Upstream) -> None:
    """It names the owner's account, which the agent could put in a commit or its report."""
    status, found, _ = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert found["x-upstream"] == "yes"
    assert "anthropic-organization-id" not in found
    assert len(upstream.seen) == 1


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("x-stainless-a: foo\n\tx-api-key: zzz", id="folded after a line feed"),
        pytest.param("x-stainless-a: foo\r\n bar", id="folded after a full line end"),
        pytest.param("x-stainless-a: foo\r bar", id="folded after a bare carriage return"),
        pytest.param("User-Agent: foo\r\n\tbar", id="a named header folded"),
        pytest.param("anthropic-beta: effort-2025-11-24,\r\n files-api-2025-04-14", id="the beta folded"),
    ],
)
def test_a_header_value_holding_a_line_break_is_refused(proxy: Any, upstream: Upstream, line: str) -> None:
    """A server in front of the API may read a folded line as a header of its own."""
    body = json.dumps(BODY).encode()
    reply = raw_request(
        proxy.port, ["POST /v1/messages HTTP/1.1", "Host: x", line, f"Content-Length: {len(body)}"], body
    )
    status, data = split_reply(reply)
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []
    assert proxy.lines == ["POST /v1/messages refused: a header's value holds a control character"]


@pytest.mark.parametrize(
    "char",
    # Each line end, and the first and last of each range of control characters on either side of a tab.
    [
        "\r",
        "\n",
        "\x0b",
        "\x0c",
        "\x00",
        "\x01",
        "\x08",
        "\x1c",
        "\x1e",
        "\x1f",
        "\x7f",
        "\x85",
        "\x9f",
        "\u2028",
        "\u2029",
    ],
)
def test_a_header_value_holding_a_character_some_reader_ends_a_line_at_is_broken(char: str) -> None:
    """Python's own `splitlines` ends a line at each of these, and a server in front of the API may too."""
    assert agent_api.broken(f"foo{char}bar")


@pytest.mark.parametrize(
    "value", ["foo bar", "foo\tbar", "caf\u00e9", "\u00a0", "~", "claude-cli/2.1.337 (external, cli)", ""]
)
def test_an_ordinary_header_value_isnt_broken(value: str) -> None:
    assert not agent_api.broken(value)


def test_a_folded_header_the_proxy_drops_doesnt_refuse_the_request(proxy: Any, upstream: Upstream) -> None:
    body = json.dumps(BODY).encode()
    reply = raw_request(
        proxy.port,
        ["POST /v1/messages HTTP/1.1", "Host: x", "x-other: foo\r\n bar", f"Content-Length: {len(body)}"],
        body,
    )
    assert reply.startswith(b"HTTP/1.1 200")
    [seen] = upstream.seen
    assert "x-other" not in seen.headers


# What Claude Code 2.1.339 sent as `anthropic-beta`, both times it was recorded.
RECORDED_BETAS = (
    "claude-code-20250219,interleaved-thinking-2025-05-14,context-management-2025-06-27,"
    "per-turn-control-2026-07-01,mid-conversation-tool-changes-2026-07-01,thinking-token-count-2026-05-13,"
    "effort-2025-11-24,thinking-display-updates-2026-08-18"
)
REVIEWERS_BETAS = (
    "mcp-client-2025-04-04",
    "web-fetch-2025-09-10",
    "files-api-2025-04-14",
    "context-1m-2025-08-07",
)


def test_the_versions_run_through_the_proxy_are_named() -> None:
    assert agent_api.SEEN_VERSIONS == ("2.1.337", "2.1.339")


def test_claude_codes_beta_values_are_passed_on_whole_and_in_order(proxy: Any, upstream: Upstream) -> None:
    assert tuple(RECORDED_BETAS.split(",")) == agent_api.PASSED_BETAS
    status, _, _ = ask(proxy.port, "POST", "/v1/messages", headers={"anthropic-beta": RECORDED_BETAS})
    assert status == 200
    assert [seen.betas for seen in upstream.seen] == [[RECORDED_BETAS]]
    assert proxy.dropped == []
    assert len(proxy.lines) == 1


def test_beta_values_off_the_list_are_dropped_and_the_request_still_goes(
    proxy: Any, upstream: Upstream
) -> None:
    value = " , ".join(["effort-2025-11-24", *REVIEWERS_BETAS, "claude-code-20250219"])
    status, _, _ = ask(proxy.port, "POST", "/v1/messages", headers={"anthropic-beta": value})
    assert status == 200
    [seen] = upstream.seen
    assert seen.betas == ["effort-2025-11-24,claude-code-20250219"]
    assert proxy.dropped == list(REVIEWERS_BETAS)
    assert proxy.lines[0] == f"POST /v1/messages dropped 4 beta values: {', '.join(REVIEWERS_BETAS)}"


def test_every_anthropic_beta_header_is_read(proxy: Any, upstream: Upstream) -> None:
    body = json.dumps(BODY).encode()
    reply = raw_request(
        proxy.port,
        [
            "POST /v1/messages HTTP/1.1",
            "Host: x",
            "anthropic-beta: claude-code-20250219, mcp-client-2025-04-04",
            "Anthropic-Beta: effort-2025-11-24",
            f"Content-Length: {len(body)}",
        ],
        body,
    )
    assert reply.startswith(b"HTTP/1.1 200")
    [seen] = upstream.seen
    assert seen.betas == ["claude-code-20250219,effort-2025-11-24"]
    assert proxy.dropped == ["mcp-client-2025-04-04"]


def test_a_request_whose_beta_values_are_all_dropped_goes_with_no_beta_header(
    proxy: Any, upstream: Upstream
) -> None:
    status, _, _ = ask(
        proxy.port, "POST", "/v1/messages", headers={"anthropic-beta": ",".join(REVIEWERS_BETAS)}
    )
    assert status == 200
    [seen] = upstream.seen
    assert seen.betas == []
    assert "anthropic-beta" not in seen.headers


def test_only_three_anthropic_headers_are_passed_on(proxy: Any, upstream: Upstream) -> None:
    headers = {
        "anthropic-version": "2023-06-01",
        "anthropic-dangerous-direct-browser-access": "true",
        "anthropic-organization": "an-organisation",
        "anthropic-workspace": "a-workspace",
        "anthropic-anything-new": "x",
    }
    ask(proxy.port, "POST", "/v1/messages", headers=headers)
    [seen] = upstream.seen
    assert sorted(name for name in seen.headers if name.startswith("anthropic-")) == [
        "anthropic-dangerous-direct-browser-access",
        "anthropic-version",
    ]


def test_dropped_holds_each_value_once_an_odd_one_as_fixed_words_and_no_more_than_fifty(
    proxy: Any, upstream: Upstream
) -> None:
    odd = ["x" * 65, "a value=with-a-marker", "with;marker"]
    ask(proxy.port, "POST", "/v1/messages", headers={"anthropic-beta": ",".join(["a-1", *odd, "a-1"])})
    ask(proxy.port, "POST", "/v1/messages", headers={"anthropic-beta": "a-2,a-1,claude-code-20250219"})
    assert proxy.dropped == ["a-1", "a beta value with an odd name", "a-2"]
    assert proxy.lines[0] == "POST /v1/messages dropped 5 beta values: a-1"
    assert proxy.lines[2] == "POST /v1/messages dropped 2 beta values: a-2, a-1"
    for line in proxy.lines:
        assert "marker" not in line, line
        assert "xxxx" not in line, line
    many = ",".join(f"b-{at}" for at in range(60))
    ask(proxy.port, "POST", "/v1/messages", headers={"anthropic-beta": many})
    assert len(proxy.dropped) == 50
    assert proxy.dropped[:4] == ["a-1", "a beta value with an odd name", "a-2", "b-0"]
    assert len(upstream.seen) == 3


def test_counting_tokens_is_passed_on(proxy: Any, upstream: Upstream) -> None:
    status, _, _ = ask(proxy.port, "POST", "/v1/messages/count_tokens")
    assert status == 200
    assert [seen.path for seen in upstream.seen] == ["/v1/messages/count_tokens"]


def test_an_absolute_address_from_the_client_reaches_the_api_as_a_path(
    proxy: Any, upstream: Upstream
) -> None:
    reply = raw_request(
        proxy.port,
        [
            "POST http://elsewhere.example/v1/messages?beta=true HTTP/1.1",
            "Host: elsewhere.example",
            f"Content-Length: {len(json.dumps(BODY))}",
        ],
        json.dumps(BODY).encode(),
    )
    assert reply.startswith(b"HTTP/1.1 200")
    assert [seen.path for seen in upstream.seen] == ["/v1/messages?beta=true"]


def test_the_query_claude_code_sends_is_passed_on(proxy: Any, upstream: Upstream) -> None:
    status, _, _ = ask(proxy.port, "POST", "/v1/messages?beta=true")
    assert status == 200
    assert [seen.path for seen in upstream.seen] == ["/v1/messages?beta=true"]


@pytest.mark.parametrize(
    "query",
    [
        "beta=true&x=1",
        "x=1&beta=true",
        "beta=true&beta=true",
        "beta=false",
        "betas=a-query-marker",
        "a-query-marker",
    ],
)
def test_any_other_query_is_refused_after_the_body_and_never_reaches_the_api(
    proxy: Any, upstream: Upstream, query: str
) -> None:
    big = {**BODY, "messages": [{"role": "user", "content": "x" * 2_000_000}]}
    status, _, data = ask(proxy.port, "POST", f"/v1/messages?{query}", body=big)
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []
    assert proxy.lines == ["POST /v1/messages refused: a query Claude Code doesn't send"]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/v1/messages/batches"),
        ("GET", "/v1/messages/batches"),
        ("POST", "/v1/models"),
        ("GET", "/v1/models"),
        ("POST", "/v1/files"),
        ("POST", "/v1/messages/../models"),
        ("POST", "/v1/messages/"),
        ("GET", "/v1/messages"),
        ("PUT", "/v1/messages"),
        ("DELETE", "/v1/messages"),
        ("PATCH", "/v1/messages"),
        ("OPTIONS", "/v1/messages"),
    ],
)
def test_every_other_method_and_path_is_refused_and_never_reaches_the_api(
    proxy: Any, upstream: Upstream, method: str, path: str
) -> None:
    status, _, data = ask(proxy.port, method, path)
    assert status == 404
    assert error_type(data) == "not_found_error"
    assert upstream.seen == []


def test_a_refused_requests_log_line_holds_nothing_the_client_chose(proxy: Any, upstream: Upstream) -> None:
    ask(proxy.port, "POST", "/v1/a-path-the-client-chose?and=a-query")
    ask(proxy.port, "GET", "/v1/another-path-it-chose")
    assert upstream.seen == []
    assert len(proxy.lines) == 2
    for line in proxy.lines:
        assert "chose" not in line, line
        assert "query" not in line, line


def test_a_request_with_no_length_is_refused(proxy: Any, upstream: Upstream) -> None:
    reply = raw_request(
        proxy.port, ["POST /v1/messages HTTP/1.1", "Host: x", "Transfer-Encoding: chunked"], b"0\r\n\r\n"
    )
    assert reply.startswith(b"HTTP/1.1 411")
    assert error_type(reply.split(b"\r\n\r\n", 1)[1]) == "invalid_request_error"
    assert upstream.seen == []


@pytest.mark.parametrize("length", ["-1", "1e3", "\u0661\u0662", "12 ", ""])
def test_a_length_that_isnt_plain_digits_is_refused(proxy: Any, upstream: Upstream, length: str) -> None:
    reply = raw_request(proxy.port, ["POST /v1/messages HTTP/1.1", "Host: x", f"Content-Length: {length}"])
    assert reply.startswith(b"HTTP/1.1 411")
    assert upstream.seen == []


def split_reply(reply: bytes) -> tuple[int, bytes]:
    """The status and the body of a reply read whole from a socket."""
    head, _, body = reply.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body


def test_another_path_is_refused_at_once_without_waiting_for_its_body(proxy: Any, upstream: Upstream) -> None:
    """Only the 413 drains a body. The 404 answers before reading, as the module's docstring says."""
    reply = raw_request(proxy.port, ["POST /v1/models HTTP/1.1", "Host: x", "Content-Length: 1000"])
    assert reply.startswith(b"HTTP/1.1 404")
    assert upstream.seen == []


def test_a_body_one_byte_over_the_cap_sent_whole_gets_the_413(proxy: Any, upstream: Upstream) -> None:
    """Claude Code sends its whole body before it reads, so the refusal must wait for the body."""
    assert agent_api.BODY_MAX_BYTES == 8 * 1024 * 1024
    assert agent_api.DRAIN_MAX_BYTES > agent_api.BODY_MAX_BYTES
    size = agent_api.BODY_MAX_BYTES + 1
    reply = raw_request(
        proxy.port, ["POST /v1/messages HTTP/1.1", "Host: x", f"Content-Length: {size}"], b"x" * size
    )
    status, body = split_reply(reply)
    assert status == 413
    assert error_type(body) == "request_too_large"
    assert upstream.seen == []


def test_a_body_declared_past_the_drain_bound_is_refused_unread(proxy: Any, upstream: Upstream) -> None:
    reply = raw_request(
        proxy.port,
        ["POST /v1/messages HTTP/1.1", "Host: x", f"Content-Length: {agent_api.DRAIN_MAX_BYTES + 1}"],
    )
    assert reply.startswith(b"HTTP/1.1 413")
    assert upstream.seen == []


def test_a_body_sent_whole_once_the_count_is_used_up_gets_the_429(upstream: Upstream) -> None:
    port = upstream.port  # type: ignore[attr-defined]
    body = json.dumps({**BODY, "system": "s" * 2_000_000}).encode()
    with agent_api.KeyProxy(
        KEY, (MODEL,), agent_api.Upstream("127.0.0.1", port, tls=False), requests_max=0
    ) as proxy:
        reply = raw_request(
            proxy.port, ["POST /v1/messages HTTP/1.1", "Host: x", f"Content-Length: {len(body)}"], body
        )
    status, data = split_reply(reply)
    assert status == 429
    assert error_type(data) == "rate_limit_error"
    assert upstream.seen == []


def test_a_body_that_never_arrives_ends_quietly_with_a_log_line(
    upstream: Upstream, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    assert 30 <= agent_api.READ_TIMEOUT_SECONDS <= 300
    monkeypatch.setattr(agent_api, "READ_TIMEOUT_SECONDS", 0.3)
    port = upstream.port  # type: ignore[attr-defined]
    with agent_api.KeyProxy(KEY, (MODEL,), agent_api.Upstream("127.0.0.1", port, tls=False)) as proxy:
        reply = raw_request(
            proxy.port, ["POST /v1/messages HTTP/1.1", "Host: x", "Content-Length: 100"], b"a-body-marker"
        )
        with socket.create_connection(("127.0.0.1", proxy.port), timeout=10) as sock:
            silent = sock.recv(65536)
        lines = list(proxy.lines)
    assert reply == b""
    assert silent == b""
    assert upstream.seen == []
    assert lines == [
        "POST /v1/messages timed out waiting for the body",
        "a connection timed out before its request",
    ]
    assert capfd.readouterr().err == ""


ENCODED = json.dumps(BODY)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"\xef\xbb\xbf" + ENCODED.encode(), id="a UTF-8 byte-order mark"),
        pytest.param(ENCODED.encode("utf-16"), id="UTF-16 with a byte-order mark"),
        pytest.param(ENCODED.encode("utf-16-le"), id="UTF-16 without one"),
        pytest.param(ENCODED.encode("utf-32"), id="UTF-32"),
        pytest.param(ENCODED.encode().replace(b"a-body-marker", b"a-body-\xc0\xafmarker"), id="not UTF-8"),
    ],
)
def test_a_body_that_isnt_plain_utf8_is_refused(proxy: Any, upstream: Upstream, body: bytes) -> None:
    """The API may not read such a body as Python's `json.loads` would, so it isn't passed on."""
    status, _, data = ask(proxy.port, "POST", "/v1/messages", body=body)
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []


def test_a_body_in_utf8_with_text_beyond_ascii_reaches_the_api_byte_for_byte(
    proxy: Any, upstream: Upstream
) -> None:
    raw = json.dumps(
        with_messages(user({"type": "text", "text": "Barrow \u00e9t\u00e9 \u2014 \U0001f5ff"})),
        ensure_ascii=False,
    ).encode()
    assert not raw.isascii()
    status, _, _ = ask(proxy.port, "POST", "/v1/messages", body=raw)
    assert status == 200
    [seen] = upstream.seen
    assert seen.body == raw


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"not json", id="not JSON"),
        pytest.param(b"[1, 2]", id="a list"),
        pytest.param(b'"a string"', id="a string"),
        pytest.param(b"\xff\xfe", id="not UTF-8"),
        pytest.param(b"[" * 100_000, id="nested too deep"),
    ],
)
def test_a_body_that_isnt_a_json_object_is_refused(proxy: Any, upstream: Upstream, body: bytes) -> None:
    status, _, data = ask(proxy.port, "POST", "/v1/messages", body=body)
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []


@pytest.mark.parametrize(
    "model", ["claude-opus-5-5", "claude-sonnet-5-5-other", "claude-haiku", None, 7, ["claude-sonnet-5-5"]]
)
def test_a_model_the_fix_run_doesnt_use_is_refused(proxy: Any, upstream: Upstream, model: Any) -> None:
    status, _, data = ask(proxy.port, "POST", "/v1/messages", body={**BODY, "model": model})
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []


@pytest.mark.parametrize("model", [MODEL, "claude-haiku-5-5", "claude-haiku-4-5-20251001"])
def test_the_sessions_model_and_a_small_model_are_passed_on(
    proxy: Any, upstream: Upstream, model: str
) -> None:
    status, _, _ = ask(proxy.port, "POST", "/v1/messages", body={**BODY, "model": model})
    assert status == 200
    assert [json.loads(seen.body)["model"] for seen in upstream.seen] == [model]


def test_a_refused_models_name_is_logged_only_when_it_is_plain(proxy: Any) -> None:
    for model in ("claude-opus-5-5", "a model\nwith a line", "x" * 65, "\u00fc-model"):
        ask(proxy.port, "POST", "/v1/messages", body={**BODY, "model": model})
    assert proxy.lines[0] == "POST /v1/messages refused: claude-opus-5-5 isn't a model the fix run uses"
    assert len(proxy.lines) == 4, proxy.lines
    for line in proxy.lines[1:]:
        assert "a model with an odd name" in line, line
        assert "line" not in line.split("refused")[1].replace("odd name", ""), line
        assert "xxxx" not in line
        assert "\u00fc" not in line


# --- the body's fields, tools and sources -------------------------------------------------------------


def user(*blocks: Any) -> dict[str, Any]:
    return {"role": "user", "content": list(blocks)}


def with_messages(*messages: Any) -> dict[str, Any]:
    return {**BODY, "messages": list(messages)}


URL_IMAGE = {"type": "image", "source": {"type": "url", "url": "https://a-url-marker.example/a.png"}}
FILE_DOCUMENT = {"type": "document", "source": {"type": "file", "file_id": "file_marker01"}}


# Each shape the reviewer sent through, with the rule that refuses it, and others of the same kinds.
REFUSED_BODIES = [
    pytest.param(
        {**BODY, "mcp_servers": [{"type": "url", "url": "https://a-url-marker.example/mcp", "name": "m"}]},
        "fields",
        id="mcp_servers",
    ),
    pytest.param(
        {**BODY, "tools": [{"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": 5}]},
        "tools",
        id="a web_fetch tool",
    ),
    pytest.param({**BODY, "container": "container-marker"}, "fields", id="container"),
    pytest.param(with_messages(user(URL_IMAGE)), "sources", id="an image from a url"),
    pytest.param(with_messages(user(FILE_DOCUMENT)), "sources", id="a document from a file"),
    pytest.param({**BODY, "service_tier": "auto"}, "fields", id="service_tier"),
    pytest.param({**BODY, "speed": "fast"}, "fields", id="speed"),
    pytest.param({**BODY, "a-new-field": 1}, "fields", id="a new field"),
    pytest.param(
        {**BODY, "tools": [{"type": "web_search_20250305", "name": "web_search"}]}, "tools", id="web search"
    ),
    pytest.param(
        {**BODY, "tools": [{"type": "code_execution_20250825", "name": "code_execution"}]},
        "tools",
        id="code execution",
    ),
    pytest.param({**BODY, "tools": [{"type": "mcp_toolset", "mcp_server_name": "m"}]}, "tools", id="mcp"),
    pytest.param(
        {**BODY, "tools": [{"type": "computer_20250124", "name": "computer"}]}, "tools", id="computer use"
    ),
    pytest.param(
        {**BODY, "tools": [{"name": "Bash", "type": None}]}, "tools", id="a tool whose type is null"
    ),
    pytest.param({**BODY, "tools": {"name": "Bash"}}, "tools", id="tools not a list"),
    pytest.param({**BODY, "tools": ["Bash"]}, "tools", id="a tool not an object"),
    pytest.param({**BODY, "messages": "hello"}, "sources", id="messages not a list"),
    pytest.param(
        with_messages(user({"type": "container_upload", "file_id": "file_marker01"})),
        "sources",
        id="a block with a file_id",
    ),
    pytest.param(
        with_messages(user({"type": "image", "source": "https://a-url-marker.example/a.png"})),
        "sources",
        id="a source that isn't an object",
    ),
    pytest.param(
        with_messages(user({"type": "image", "source": None})),
        "sources",
        id="a source that is null",
    ),
    pytest.param(
        with_messages(
            user(
                {
                    "type": "search_result",
                    "source": "https://a-url-marker.example/",
                    "title": "t",
                    "content": [],
                }
            )
        ),
        "sources",
        id="a search result whose source is a string",
    ),
    pytest.param(
        with_messages(user({"type": "image", "source": {"url": "https://a-url-marker.example/a.png"}})),
        "sources",
        id="a source with no type",
    ),
    pytest.param(
        with_messages(user({"type": "tool_result", "tool_use_id": "toolu_1", "content": [URL_IMAGE]})),
        "sources",
        id="a url inside a tool result",
    ),
    pytest.param({**BODY, "system": [FILE_DOCUMENT]}, "sources", id="a file in the system blocks"),
    pytest.param(
        with_messages({"role": "assistant", "content": [{"type": "text", "text": "t"}]}, user(URL_IMAGE)),
        "sources",
        id="a url in a later message",
    ),
]

RULE_WORDS = {
    "fields": "isn't a field the fix run passes on",
    "tools": "tool",
    "sources": "",
}


@pytest.mark.parametrize(("body", "rule"), REFUSED_BODIES)
def test_a_body_with_more_than_claude_code_sends_is_refused_and_never_reaches_the_api(
    proxy: Any, upstream: Upstream, body: dict[str, Any], rule: str
) -> None:
    status, _, data = ask(proxy.port, "POST", "/v1/messages", body=body)
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []
    [line] = proxy.lines
    assert line.startswith("POST /v1/messages refused: "), line
    assert RULE_WORDS[rule] in line, line
    for marker in ("marker", "https", "a-body", "a.png", "auto", "fast", "\n"):
        assert marker not in line, line


# What Claude Code 2.1.339 sent through the scripted stand-in, with a few blocks it may send later added.
RECORDED = {
    "model": MODEL,
    "max_tokens": 32000,
    "stream": True,
    "metadata": {"user_id": "user_a"},
    "thinking": {"type": "adaptive"},
    "output_config": {"effort": "high"},
    "context_management": {"edits": [{"type": "clear_thinking_20251015", "keep": "all"}]},
    "temperature": 1,
    "system": [
        {"type": "text", "text": "You are Claude Code.", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "More instructions."},
    ],
    "tools": [
        {"name": "Bash", "description": "Runs a command.", "input_schema": {"type": "object"}},
        {
            "name": "DeferredToolPlaceholder",
            "description": "d",
            "input_schema": {"type": "object"},
            "defer_loading": True,
        },
        {"type": "custom", "name": "Read", "description": "r", "input_schema": {"type": "object"}},
    ],
    "messages": [
        user({"type": "text", "text": "Run the probe.", "cache_control": {"type": "ephemeral"}}),
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "Fetch",
                    "input": {"source": {"type": "url", "url": "https://x.example"}, "file_id": "file_1"},
                }
            ],
        },
        user(
            {
                "type": "tool_result",
                "tool_use_id": "toolu_1",
                "content": [
                    {"type": "text", "text": "a shot"},
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": "iVBO"},
                    },
                ],
            },
            {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": "words"}},
        ),
    ],
}


def test_a_body_shaped_like_claude_codes_is_passed_on_byte_for_byte(proxy: Any, upstream: Upstream) -> None:
    raw = json.dumps(RECORDED, indent=1).encode()
    status, _, _ = ask(proxy.port, "POST", "/v1/messages?beta=true", body=raw)
    assert status == 200
    [seen] = upstream.seen
    assert seen.body == raw


@pytest.mark.parametrize(
    "messages",
    [
        pytest.param([7, "a string", None, [1, 2]], id="messages that aren't objects"),
        pytest.param([{"role": "user", "content": {"type": "text", "text": "t"}}], id="content an object"),
        pytest.param([{"role": "user", "content": ["a string", 7, None, [URL_IMAGE]]}], id="odd blocks"),
        pytest.param([{"role": "user"}], id="no content"),
        pytest.param(
            [user({"type": "tool_result", "tool_use_id": "t", "content": {"source": 1}})],
            id="a tool result's content an object",
        ),
        pytest.param(
            [user({"type": "tool_result", "content": [7, "s", [URL_IMAGE]]})], id="odd result blocks"
        ),
    ],
)
def test_odd_shapes_dont_raise_and_hold_no_source(
    proxy: Any, upstream: Upstream, messages: list[Any]
) -> None:
    status, _, _ = ask(proxy.port, "POST", "/v1/messages", body={**BODY, "messages": messages, "system": {}})
    assert status == 200
    assert len(upstream.seen) == 1


def test_a_refused_fields_and_tools_names_are_logged_only_when_plain(proxy: Any, upstream: Upstream) -> None:
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "mcp_servers": []})
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "a field\nwith a line": 1})
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "tools": [{"type": "web_fetch_20250910"}]})
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "tools": [{"type": "web fetch\nwith a line"}]})
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "tools": [{"type": ["web_fetch"]}]})
    assert upstream.seen == []
    assert proxy.lines[0] == "POST /v1/messages refused: mcp_servers isn't a field the fix run passes on"
    assert proxy.lines[1] == (
        "POST /v1/messages refused: a field with an odd name isn't a field the fix run passes on"
    )
    assert proxy.lines[2] == (
        "POST /v1/messages refused: web_fetch_20250910 isn't a kind of tool the fix run passes on"
    )
    for line in proxy.lines[3:]:
        assert line == (
            "POST /v1/messages refused: a kind of tool with an odd name"
            " isn't a kind of tool the fix run passes on"
        )
    assert len(proxy.lines) == 5


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b'{"model": "claude-sonnet-5-5", "model": "claude-opus-5-5"}', id="the model twice"),
        pytest.param(
            b'{"model": "claude-sonnet-5-5", "max_tokens": 1, "messages": [],'
            b' "tools": [{"name": "t", "type": "web_fetch_20250910", "type": "custom"}]}',
            id="a tool's type twice",
        ),
    ],
)
def test_a_body_that_names_a_key_twice_is_refused(proxy: Any, upstream: Upstream, raw: bytes) -> None:
    """The API's reading of a key named twice may not be Python's, which keeps the last."""
    status, _, data = ask(proxy.port, "POST", "/v1/messages", body=raw)
    assert status == 400
    assert error_type(data) == "invalid_request_error"
    assert upstream.seen == []
    assert proxy.lines == ["POST /v1/messages refused: the body names a key twice"]


def test_the_count_of_requests_is_kept(upstream: Upstream) -> None:
    assert agent_api.REQUESTS_MAX == 1600
    port = upstream.port  # type: ignore[attr-defined]
    with agent_api.KeyProxy(
        KEY, (MODEL,), agent_api.Upstream("127.0.0.1", port, tls=False), requests_max=2
    ) as proxy:
        statuses = [ask(proxy.port, "POST", "/v1/messages")[0] for _ in range(3)]
        status, _, data = ask(proxy.port, "POST", "/v1/messages/count_tokens")
    assert statuses == [200, 200, 429]
    assert status == 429
    assert error_type(data) == "rate_limit_error"
    assert len(upstream.seen) == 2


def test_a_streamed_answer_arrives_before_the_upstream_has_finished(proxy: Any, upstream: Upstream) -> None:
    upstream.stream = True
    connection = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
    try:
        connection.request(
            "POST", "/v1/messages", body=json.dumps(BODY), headers={"content-type": "application/json"}
        )
        reply = connection.getresponse()
        assert reply.status == 200
        first = b""
        while b"\n\n" not in first:
            chunk = reply.read1(65536)
            assert chunk, "the stream ended before its first event"
            first += chunk
        assert first == b"event: first\ndata: {}\n\n"
        assert not upstream.release.is_set()
        upstream.release.set()
        rest = reply.read()
    finally:
        connection.close()
    assert rest == b"event: last\ndata: {}\n\n"


def test_a_chunked_answer_arrives_whole_and_without_the_upstreams_framing(
    proxy: Any, upstream: Upstream
) -> None:
    pieces = [b"event: one\ndata: {}\n\n", b"event: two\n", b"data: {}\n\n", b"x" * 70000]
    upstream.chunks = list(pieces)
    status, found, data = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert data == b"".join(pieces)
    assert "transfer-encoding" not in found
    assert "content-length" not in found
    status, found, data = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert json.loads(data)["content"][0]["text"] == "hello"
    assert "content-length" not in found
    assert len(upstream.seen) == 2


def test_a_chunked_answer_cut_short_upstream_is_logged_quietly_and_the_proxy_goes_on(
    proxy: Any, upstream: Upstream, capfd: pytest.CaptureFixture[str]
) -> None:
    upstream.chunks = [b'{"type": "mess']
    upstream.cut_chunks = True
    status, _, data = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert data == b'{"type": "messonly part'
    status, _, _ = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert proxy.lines[0] == f"POST /v1/messages 200 cut short after {len(data)} bytes (IncompleteRead)"
    assert proxy.lines[1].startswith("POST /v1/messages 200 ")
    assert capfd.readouterr().err == ""


def test_an_answer_shorter_than_its_length_is_logged_as_cut_short(
    proxy: Any, upstream: Upstream, capfd: pytest.CaptureFixture[str]
) -> None:
    """`http.client` gives an answer that stops before its `Content-Length` as ending, raising nothing."""
    upstream.cut = b'{"type": "mess'
    status, _, data = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert data == b'{"type": "mess'
    status, _, _ = ask(proxy.port, "POST", "/v1/messages")
    assert status == 200
    assert proxy.lines[0] == "POST /v1/messages 200 cut short after 14 bytes (IncompleteRead)"
    assert proxy.lines[1].startswith("POST /v1/messages 200 ")
    assert capfd.readouterr().err == ""


def test_an_upstream_that_cant_be_reached_gives_502_and_logs_nothing_of_the_request() -> None:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    with agent_api.KeyProxy(KEY, (MODEL,), agent_api.Upstream("127.0.0.1", port, tls=False)) as proxy:
        status, _, data = ask(
            proxy.port,
            "POST",
            "/v1/messages?beta=true",
            headers={"x-stainless-marker": "a-header-marker"},
        )
    assert status == 502
    assert error_type(data) == "api_error"
    assert proxy.lines
    for line in proxy.lines:
        for marker in ("marker", "a-body", MODEL):
            assert marker not in line, line


def test_the_proxy_wont_start_without_a_key_or_models() -> None:
    with pytest.raises(AssertionError):
        agent_api.KeyProxy("", (MODEL,))
    with pytest.raises(AssertionError):
        agent_api.KeyProxy(f" {KEY}\n", (MODEL,))
    with pytest.raises(AssertionError):
        agent_api.KeyProxy(KEY, ())


# --- the scripted stand-in --------------------------------------------------------------------------

PROMPT = "Run the probe."
SESSION_SCRIPT, SUB_AGENT_SCRIPT = agent_api.check_scripts(
    PROMPT, ("simplify", "code-review"), "medium", "dataviz"
)
REPORT = {"outcome": "cannot_reproduce", "summary": "s", "first_test": ""}
# The ids of each conversation's steps, in their order.
STEPS = (agent_api.PROBE_USE, *(use for use, _, _ in SESSION_SCRIPT.steps), agent_api.REPORT_USE)
SUB_STEPS = tuple(use for use, _, _ in SUB_AGENT_SCRIPT.steps)
# What the session is offered, started with a schema for its report, and what a sub-agent is offered.
SESSION = ("Read", "Bash", "Skill", "Agent", agent_api.STRUCTURED)
SUB_AGENT = ("Read", "Bash", "Skill", "Agent")


def tool(name: str) -> dict[str, Any]:
    return {"name": name, "input_schema": {"type": "object"}}


def scripted_request(
    stream: bool, answered: Sequence[str], *tools: str, opening: Any = PROMPT
) -> dict[str, Any]:
    """A request of a conversation whose first message is `opening`, in which the calls `answered` have
    their results."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": opening}]
    for use in answered:
        messages.append(
            {"role": "assistant", "content": [{"type": "tool_use", "id": use, "name": "Bash", "input": {}}]}
        )
        messages.append(
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": use, "content": "x"}]}
        )
    return {
        "model": MODEL,
        "max_tokens": 10,
        "stream": stream,
        "messages": messages,
        "tools": [tool(t) for t in tools],
    }


def answer_of(stream: bool, data: bytes) -> tuple[dict[str, Any], str]:
    """The one content block of an answer, and its stop reason, from either form."""
    if not stream:
        found = json.loads(data)
        [block] = found["content"]
        return block, found["stop_reason"]
    events = [
        json.loads(line[len("data: ") :]) for line in data.decode().splitlines() if line.startswith("data: ")
    ]
    [start] = [event for event in events if event["type"] == "content_block_start"]
    [delta] = [event for event in events if event["type"] == "content_block_delta"]
    [ending] = [event for event in events if event["type"] == "message_delta"]
    block = dict(start["content_block"])
    if block["type"] == "text":
        block["text"] = delta["delta"]["text"]
    else:
        block["input"] = json.loads(delta["delta"]["partial_json"])
    assert [event["type"] for event in events][-1] == "message_stop"
    return block, ending["delta"]["stop_reason"]


def played(
    api: Any, stream: bool, answered: Sequence[str], *tools: str, opening: Any = PROMPT
) -> dict[str, Any]:
    """The stand-in's answer to one request, as its block with the stop reason beside it."""
    body = scripted_request(stream, answered, *tools, opening=opening)
    _, _, data = ask(api.port, "POST", "/v1/messages", body=body)
    block, stop = answer_of(stream, data)
    return {**block, "stop": stop}


def stand_in(command: str = "true", final: Any = REPORT) -> Any:
    return agent_api.ScriptedApi(command, final, scripts=(SESSION_SCRIPT, SUB_AGENT_SCRIPT))


DONE = {"type": "text", "text": "done", "stop": "end_turn"}


def test_the_checks_session_calls_simplify_starts_a_sub_agent_and_calls_the_denied_skill_both_ways() -> None:
    assert SESSION_SCRIPT.reports
    assert not SUB_AGENT_SCRIPT.reports
    assert SESSION_SCRIPT.opening == PROMPT
    simplify, agent, alone, given = SESSION_SCRIPT.steps
    assert simplify[1:] == ("Skill", {"skill": "simplify"})
    assert agent[0] == agent_api.SUB_AGENT_USE
    assert (agent[1], agent[2]["subagent_type"]) == ("Agent", "general-purpose")
    # The sub-agent is known by the words the session gives it.
    assert agent[2]["prompt"] == SUB_AGENT_SCRIPT.opening
    assert PROMPT not in SUB_AGENT_SCRIPT.opening
    assert SUB_AGENT_SCRIPT.opening not in PROMPT
    assert (alone[1], alone[2]) == ("Skill", {"skill": "dataviz"})
    assert (given[1], given[2]["skill"], bool(given[2]["args"])) == ("Skill", "dataviz", True)
    assert [use for use, _ in agent_api.DENIED_FORMS] == [alone[0], given[0]]


def test_the_checks_sub_agent_calls_the_review_at_its_level() -> None:
    [review] = SUB_AGENT_SCRIPT.steps
    assert review == (agent_api.REVIEW_USE, "Skill", {"skill": "code-review", "args": "medium"})
    assert len({*STEPS, *SUB_STEPS}) == len(STEPS) + len(SUB_STEPS)


@pytest.mark.parametrize("stream", [False, True], ids=["plain", "streamed"])
def test_the_stand_in_plays_the_probe_each_call_and_the_report_then_done(stream: bool) -> None:
    command = "python3 -I /home/agent/probe.py 1234"
    with stand_in(command) as api:
        answers = [played(api, stream, STEPS[:at], *SESSION) for at in range(len(STEPS) + 1)]
    *steps, done = answers
    probe, *calls, report = steps
    assert (probe["name"], probe["stop"]) == ("Bash", "tool_use")
    assert probe["input"]["command"] == command
    for block, (use, name, given) in zip(calls, SESSION_SCRIPT.steps, strict=True):
        assert (block["id"], block["name"], block["input"], block["stop"]) == (use, name, given, "tool_use")
    assert (report["name"], report["input"], report["stop"]) == (agent_api.STRUCTURED, REPORT, "tool_use")
    assert done == DONE
    assert [block["id"] for block in steps] == list(STEPS)
    assert {request["conversation"] for request in api.requests} == {agent_api.SESSION}


@pytest.mark.parametrize("stream", [False, True], ids=["plain", "streamed"])
def test_the_sub_agent_is_given_the_review_then_done(stream: bool) -> None:
    opening = SUB_AGENT_SCRIPT.opening
    with stand_in() as api:
        review = played(api, stream, (), *SUB_AGENT, opening=opening)
        after = played(api, stream, SUB_STEPS, *SUB_AGENT, opening=opening)
    [step] = SUB_AGENT_SCRIPT.steps
    assert (review["id"], review["name"], review["input"], review["stop"]) == (*step, "tool_use")
    assert after == DONE
    assert [request["conversation"] for request in api.requests] == [agent_api.SUB_AGENT] * 2


@pytest.mark.parametrize("more", ["toolu_unknown", agent_api.PROBE_USE], ids=["unknown", "repeated"])
def test_a_result_the_script_doesnt_hold_doesnt_move_the_session_on(more: str) -> None:
    """The next step is the first whose call has no result, so a stray result can't skip one."""
    with stand_in() as api:
        block = played(api, False, (*STEPS[:1], more), *SESSION)
    assert block["id"] == STEPS[1]


def test_a_prompt_with_a_quote_and_a_letter_outside_ascii_is_found_in_the_blocks() -> None:
    """The blocks are read as text, so neither is escaped before the prompt is looked for."""
    prompt = 'Run the "probe" at Café Ely.'
    opening = [
        {"type": "text", "text": "<system-reminder>x</system-reminder>"},
        {"type": "text", "text": prompt},
    ]
    script = agent_api.Script(agent_api.SESSION, prompt, (), reports=True)
    with agent_api.ScriptedApi("true", REPORT, scripts=(script,)) as api:
        block = played(api, False, (), *SESSION, opening=opening)
    assert block["name"] == "Bash"


def test_the_session_is_told_by_its_prompt_in_the_blocks_of_its_first_message() -> None:
    """Claude Code sends the prompt as one block of several, behind words of its own."""
    opening = [
        {"type": "text", "text": "<system-reminder>x</system-reminder>"},
        {"type": "text", "text": PROMPT},
    ]
    with stand_in() as api:
        block = played(api, False, (), *SESSION, opening=opening)
    assert block["name"] == "Bash"


@pytest.mark.parametrize(
    ("tools", "opening"),
    [
        pytest.param(SESSION, "The review's own instructions.", id="the session's fork"),
        pytest.param(SUB_AGENT, "The review's own instructions.", id="the sub-agent's fork"),
        pytest.param(SUB_AGENT, PROMPT, id="the session's prompt and no report tool"),
        pytest.param(SESSION, SUB_AGENT_SCRIPT.opening, id="the sub-agent's words and the report tool"),
        pytest.param(SESSION, None, id="no opening"),
    ],
)
@pytest.mark.parametrize("answered", [0, 1, 3])
def test_a_conversation_no_script_names_gets_done_and_never_a_step(
    tools: tuple[str, ...], opening: Any, answered: int
) -> None:
    """A fork asks for its own next step. Given a step of another conversation's, it would run the probe
    or a skill a second time, and given nothing it would hang the session."""
    with stand_in() as api:
        block = played(api, False, STEPS[:answered], *tools, opening=opening)
    assert block == DONE
    assert [request["conversation"] for request in api.requests] == [None]


def test_without_a_report_the_session_gets_done_after_its_calls() -> None:
    script = agent_api.Script(agent_api.SESSION, PROMPT, (), reports=True)
    with agent_api.ScriptedApi("true", scripts=(script,)) as api:
        first = played(api, False, (), *SESSION)
        second = played(api, False, STEPS[:1], *SESSION)
    assert first["name"] == "Bash"
    assert second == DONE


def test_a_stand_in_needs_one_conversation_that_reports_and_each_known_by_some_words() -> None:
    with pytest.raises(AssertionError):
        agent_api.ScriptedApi("true", scripts=(SUB_AGENT_SCRIPT,))
    with pytest.raises(AssertionError):
        agent_api.ScriptedApi("true", scripts=(SESSION_SCRIPT, SESSION_SCRIPT))
    with pytest.raises(AssertionError):
        agent_api.ScriptedApi("true", scripts=(SESSION_SCRIPT, agent_api.Script("other", " ", ())))


def test_a_request_with_no_messages_gets_done() -> None:
    with stand_in() as api:
        _, _, data = ask(
            api.port, "POST", "/v1/messages", body={"model": MODEL, "max_tokens": 1, "messages": []}
        )
    assert answer_of(False, data)[0] == {"type": "text", "text": "done"}


def test_the_stand_in_records_each_request_and_whether_it_asked_for_a_trailer() -> None:
    plain = scripted_request(False, (), "Bash")
    asking = {**plain, "system": "End each commit message with Co-Authored-By: Someone <a@b>"}
    with stand_in() as api:
        ask(api.port, "POST", "/v1/messages?beta=true", body=plain, headers={"x-api-key": "the-proxys"})
        ask(api.port, "POST", "/v1/messages", body=asking)
        status, _, _ = ask(api.port, "POST", "/v1/messages/count_tokens", body=plain)
    assert status == 200
    first, second, third = api.requests
    assert first["path"] == "/v1/messages?beta=true"
    assert first["key"] == "the-proxys"
    assert first["model"] == MODEL
    assert first["tools"] == ["Bash"]
    assert first["conversation"] is None
    assert [first["trailer"], second["trailer"], third["trailer"]] == [False, True, False]


# --- the key -----------------------------------------------------------------------------------------


def test_the_proxy_counts_what_it_refuses_and_not_what_it_passes_on(proxy: Any) -> None:
    """The check fails on a refusal by this count, without reading the log's words."""
    ask(proxy.port, "POST", "/v1/messages", body=BODY)
    assert proxy.refused == 0
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "model": "claude-opus-5-5"})
    ask(proxy.port, "POST", "/v1/messages?other=1", body=BODY)
    ask(proxy.port, "POST", "/v1/models")
    assert proxy.refused == 3


def test_the_key_is_in_no_log_line_and_no_reply(proxy: Any) -> None:
    """`ask` and `raw_request` look for the key in every reply, in every test of this file."""
    ask(proxy.port, "POST", "/v1/models")
    ask(proxy.port, "POST", "/v1/messages", body=b"[]")
    ask(proxy.port, "POST", "/v1/messages", body={**BODY, "model": "claude-opus-5-5"})
    ask(proxy.port, "POST", "/v1/messages")
    assert len(proxy.lines) == 4
    for line in proxy.lines:
        assert KEY not in line
