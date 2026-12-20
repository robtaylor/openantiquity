"""Stand-ins for `test_agent_fetch.py`: a proxy, origins on loopback, a throwaway certificate and a clock.

Nothing here reaches the network. Every server binds 127.0.0.1 at a port the system picks. The
stand-in proxy forwards only to the origins a test gives it, by the name and port in the address, so
an address under `.test` reaches an origin only through it: the names don't resolve.
"""

from __future__ import annotations

import contextlib
import http.client
import shutil
import socket
import socketserver
import ssl
import subprocess
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

# How long a stand-in waits on anything before it gives up, so a broken test fails and doesn't hang.
PATIENCE_SECONDS = 10


class Quiet:
    """Prints nothing when a handler fails, as a TLS handshake the front abandons does."""

    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass


class QuietHTTPServer(Quiet, ThreadingHTTPServer):
    pass


class QuietTCPServer(Quiet, socketserver.ThreadingTCPServer):
    pass


@dataclass
class Asked:
    """One request an origin was sent: its path, its headers as they came, and whether it came
    through the proxy, by the port it came from."""

    path: str
    headers: list[tuple[str, str]]
    via_proxy: bool


# A route's answer: a status, headers and a body, or a callable that writes the whole answer itself.
Route = tuple[int, list[tuple[str, str]], bytes] | Callable[[BaseHTTPRequestHandler], None]


@dataclass
class Origin:
    """A site on loopback. `routes` maps a path, with its query, to an answer; any other path is a 404
    with a short body. `asked` records each request. A request that didn't come through `proxy`'s
    outbound connections is marked, so a test can show the front never reached a site itself."""

    proxy: StandInProxy | None = None
    tls: ssl.SSLContext | None = None
    routes: dict[str, Route] = field(default_factory=dict)
    asked: list[Asked] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    server: QuietHTTPServer | None = None

    @property
    def port(self) -> int:
        assert self.server is not None
        return self.server.server_address[1]

    @property
    def direct(self) -> list[Asked]:
        return [each for each in self.asked if not each.via_proxy]

    def start(self) -> Origin:
        origin = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self) -> None:
                if origin.tls is not None:
                    self.request = origin.tls.wrap_socket(self.request, server_side=True)
                super().setup()

            def finish(self) -> None:
                # The server closes the socket it accepted, which TLS's wrapping has taken over.
                try:
                    super().finish()
                finally:
                    self.request.close()

            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                came_from = self.client_address[1]
                via = origin.proxy is not None and came_from in origin.proxy.outbound_ports
                with origin.lock:
                    origin.asked.append(Asked(self.path, list(self.headers.items()), via))
                route = origin.routes.get(self.path)
                if callable(route):
                    route(self)
                    return
                status, headers, body = route or (404, [("Content-Type", "text/plain")], b"no such page")
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                if not any(name.lower() == "content-length" for name, _ in headers):
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = QuietHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def stop(self) -> None:
        assert self.server is not None
        self.server.shutdown()
        self.server.server_close()


@dataclass
class ProxyAsked:
    """One request the proxy was sent: its first line's method and target, and its headers."""

    method: str
    target: str
    headers: list[tuple[str, str]]


class StandInProxy:
    """An HTTP proxy at `address`, on loopback, that takes an absolute-URI GET or a CONNECT, and forwards
    only to `sites`, which maps `name:port` to a loopback port. It answers 407 for any other address, as
    Smokescreen does for one it denies, and for an address in `refused`, and 502 for an address in
    `unreachable`, as Smokescreen does for a name that doesn't resolve; both carry Smokescreen's
    `X-Smokescreen-Error` and a body that must never reach the agent. `refuse_connect` answers every
    CONNECT with a 403. `stall` holds a request for an address in it until the test ends, and sets
    `stalled` when it does. `asked` records each request, and `outbound_ports` the local port of each
    connection it opened to an origin."""

    def __init__(self, address: tuple[str, int] = ("127.0.0.1", 0)) -> None:
        self.sites: dict[str, int] = {}
        self.refused: set[str] = set()
        self.unreachable: set[str] = set()
        self.stall: set[str] = set()
        self.refuse_connect = False
        self.asked: list[ProxyAsked] = []
        self.outbound_ports: set[int] = set()
        self.lock = threading.Lock()
        self.released = threading.Event()
        self.stalled = threading.Event()
        proxy = self

        class Handler(socketserver.StreamRequestHandler):
            timeout = PATIENCE_SECONDS

            def handle(self) -> None:
                proxy.serve(self.connection, self.rfile)

        self.server = QuietTCPServer(address, Handler)

    @property
    def address(self) -> tuple[str, int]:
        host, port = self.server.server_address[:2]
        return (str(host), port)

    def __enter__(self) -> StandInProxy:
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.released.set()
        self.server.shutdown()
        self.server.server_close()

    def site(self, authority: str, origin: Origin) -> None:
        self.sites[authority] = origin.port

    def serve(self, client: socket.socket, rfile: Any) -> None:
        first = rfile.readline(65537).decode("latin-1").rstrip("\r\n")
        headers: list[tuple[str, str]] = []
        while (line := rfile.readline(65537)) not in (b"\r\n", b"\n", b""):
            name, _, value = line.decode("latin-1").partition(":")
            headers.append((name, value.strip()))
        method, target, _ = [*first.split(" "), "", ""][:3]
        with self.lock:
            self.asked.append(ProxyAsked(method, target, headers))
        if method == "CONNECT":
            authority = target
        else:
            parts = urlsplit(target)
            authority = f"{parts.hostname}:{parts.port or 80}"
        if authority in self.stall:
            self.stalled.set()
            self.released.wait(PATIENCE_SECONDS)
            return
        port = self.sites.get(authority)
        if method == "CONNECT" and self.refuse_connect:
            client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return
        if authority in self.unreachable:
            client.sendall(
                b"HTTP/1.1 502 Bad Gateway\r\nX-Smokescreen-Error: unreachable-marker\r\n"
                b"Content-Length: 18\r\n\r\nunreachable-marker"
            )
            return
        if port is None or authority in self.refused:
            client.sendall(
                b"HTTP/1.1 407 Proxy Authentication Required\r\nX-Smokescreen-Error: denied\r\n"
                b"Content-Length: 17\r\n\r\ndenied\r\nX-Evil: 1"
            )
            return
        upstream = socket.create_connection(("127.0.0.1", port), timeout=PATIENCE_SECONDS)
        with self.lock:
            self.outbound_ports.add(upstream.getsockname()[1])
        try:
            if method == "CONNECT":
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                pump = threading.Thread(target=copy, args=(rfile, upstream), daemon=True)
                pump.start()
                copy(upstream.makefile("rb"), client)
                pump.join(PATIENCE_SECONDS)
                return
            parts = urlsplit(target)
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            lines = [f"GET {path} HTTP/1.1"] + [f"{name}: {value}" for name, value in headers]
            upstream.sendall(("\r\n".join([*lines, "Connection: close", "", ""])).encode("latin-1"))
            copy(upstream.makefile("rb"), client)
        finally:
            upstream.close()


def copy(source: Any, sink: socket.socket) -> None:
    """Copy bytes from a file to a socket until the file ends, then end the socket's writing side."""
    with contextlib.suppress(OSError):
        while chunk := source.read1(65536):
            sink.sendall(chunk)
    with contextlib.suppress(OSError):
        sink.shutdown(socket.SHUT_WR)


@dataclass(frozen=True)
class Certificate:
    """A throwaway self-signed certificate for the names it was made for, made at test time."""

    cert: Path
    key: Path

    def server(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert, self.key)
        return context

    def client(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=str(self.cert))


def make_certificate(
    folder: Path, names: tuple[str, ...] = ("origin.test", "other.test")
) -> Certificate | None:
    """A certificate for `names`, the first its common name, or None when `openssl` isn't on the path."""
    openssl = shutil.which("openssl")
    if openssl is None:
        return None
    cert, key = folder / "cert.pem", folder / "key.pem"
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-subj",
            f"/CN={names[0]}",
            "-addext",
            "subjectAltName=" + ",".join(f"DNS:{name}" for name in names),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return Certificate(cert, key)


class FakeTime:
    """A clock that moves only when `sleep` is called, and the sleeps asked of it."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []
        self.lock = threading.Lock()

    def clock(self) -> float:
        with self.lock:
            return self.now

    def sleep(self, seconds: float) -> None:
        with self.lock:
            self.slept.append(seconds)
            self.now += seconds


@dataclass(frozen=True)
class Answer:
    status: int
    headers: http.client.HTTPMessage
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8")


def ask(port: int, url: str | None = None, *, method: str = "GET", target: str | None = None) -> Answer:
    """Ask the front on `port` to fetch `url`, or send `method` to `target` as given."""
    if target is None:
        assert url is not None
        target = "/fetch?url=" + quote(url, safe="")
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=PATIENCE_SECONDS * 3)
    try:
        connection.request(method, target)
        reply = connection.getresponse()
        return Answer(reply.status, reply.headers, reply.read())
    finally:
        connection.close()


def ask_raw(port: int, target: bytes) -> Answer:
    """Ask the front on `port` with `target` as raw bytes in the request line, as a client such as curl
    sends an address it wasn't asked to percent-encode."""
    with socket.create_connection(("127.0.0.1", port), timeout=PATIENCE_SECONDS * 3) as connection:
        connection.sendall(b"GET " + target + b" HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        reply = http.client.HTTPResponse(connection, method="GET")
        reply.begin()
        try:
            return Answer(reply.status, reply.headers, reply.read())
        finally:
            reply.close()


@contextmanager
def origins(
    proxy: StandInProxy | None, count: int, tls: ssl.SSLContext | None = None
) -> Iterator[list[Origin]]:
    """`count` origins on loopback. With no proxy, as when the proxy runs in another process, none of
    their requests is marked as the proxy's."""
    started = [Origin(proxy=proxy, tls=tls).start() for _ in range(count)]
    try:
        yield started
    finally:
        for origin in started:
            origin.stop()


def raw_answer(head: bytes, body: bytes = b"") -> Callable[[BaseHTTPRequestHandler], None]:
    """A route that writes `head`, its status line and headers as given with no blank line, then the
    body, and closes, so a test can send what `send_header` wouldn't."""

    def write(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(head + b"\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        handler.close_connection = True

    return write


def close_delimited(body: bytes) -> Callable[[BaseHTTPRequestHandler], None]:
    """A route whose body has no stated length and ends when the connection closes."""

    def write(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + body)
        handler.close_connection = True

    return write


def trickle(release: threading.Event) -> Callable[[BaseHTTPRequestHandler], None]:
    """A route that sends its head and the first bytes of a body, then nothing until `release`."""

    def write(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nstart")
        handler.wfile.flush()
        release.wait(PATIENCE_SECONDS)

    return write


def held(
    release: threading.Event, reached: threading.Event, body: bytes
) -> Callable[[BaseHTTPRequestHandler], None]:
    """A route that sets `reached` when it is asked, and answers `body` once `release` is set."""

    def write(handler: BaseHTTPRequestHandler) -> None:
        reached.set()
        release.wait(PATIENCE_SECONDS)
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))

    return write


def raw_head(head: bytes, body: bytes = b"") -> Callable[[BaseHTTPRequestHandler], None]:
    """A route that writes `head`, its status line and headers exactly as given, a blank line, then the
    body, and closes."""

    def write(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(head + b"\r\n\r\n" + body)
        handler.close_connection = True

    return write


def continue_flood(release: threading.Event) -> Callable[[BaseHTTPRequestHandler], None]:
    """A route that answers `100 Continue` again and again and never a final answer, until `release`
    or until the far side goes."""

    def write(handler: BaseHTTPRequestHandler) -> None:
        with contextlib.suppress(OSError):
            while not release.is_set():
                handler.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n" * 40)
                handler.wfile.flush()
        handler.close_connection = True

    return write
