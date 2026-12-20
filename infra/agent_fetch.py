# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""What the fix run's agent fetches the web through: a front that bounds what is asked.

`Front` listens on 127.0.0.1 at a port the system picks, on the runner's side of the fix run's sandbox,
where the agent's commands reach it. It takes one kind of request, `GET /fetch?url=<address>`, with the
address percent-encoded, and answers any other path with a 404 and any other method with a 405.

It sends every request on through an HTTP proxy at the address it is given, and connects nowhere else.
In the fix run that is Stripe's Smokescreen on 127.0.0.2, which resolves the name and decides what address
may be reached (Decision 0062, point 2). So the front holds no rule about addresses of its own: it looks up
no name and checks no range. An `http` address goes to the proxy as an absolute address, and an `https`
one as a CONNECT tunnel, inside which the front makes TLS and verifies the site's certificate itself.

What it bounds is what is asked (points 3 and 4):

- The address is `http` or `https`, names a host and no user, holds no control character, and is at most
  `URL_MAX` characters as given and as sent. A name outside ASCII is sent in IDNA's form, and a path or
  query outside printable ASCII is percent-encoded. A fragment is dropped. Otherwise the answer is 400.
- It sends GET with `User-Agent`, `Accept: */*`, `Accept-Encoding: identity` and the `Host` HTTP/1.1 needs,
  and nothing else: no header, cookie or body of the caller's choosing, and nothing kept between requests.
- It follows a redirect itself, at most `REDIRECTS_MAX`, each target held to the rules above and sent
  through the proxy again.
- A run gets `FETCHES_MAX` fetches, a fetch being one request of the agent's whatever its redirects. A
  fetch reads at most `FETCH_MAX_BYTES` of body. A run reads at most `RUN_MAX_BYTES` in all, counted
  wherever bytes are read in the clear: every answer of the proxy's and of a plain site, and inside a
  tunnel the bytes TLS hands over, heads, interim answers and redirects' answers included. TLS's
  handshake and its own records aren't counted; the deadline bounds them. Two
  requests to one host start at least `HOST_GAP_SECONDS` apart, redirects included, a host's two
  spellings, such as with and without its trailing dot, counted as one. A whole fetch, its wait for its
  turn and its redirects included, ends by `DEADLINE_SECONDS`. One fetch runs at a time, and the front
  holds at most `CONNECTIONS_MAX` connections from the agent open; another is closed unanswered.

A page fetched comes back as 200 with its body as it came, whatever the site's status, so a site's 404 or
403 is an answer the agent sees. `X-Fetched-Status` holds the site's status, `X-Fetched-Content-Type` its
content type cut to printable ASCII and `CONTENT_TYPE_MAX` characters, and `X-Fetched-Url` the address
fetched last. A fetch refused has a status of the front's own and one line of text from `REASONS`, which
holds nothing from the site or the proxy: 400 a bad address, 429 past the count of fetches or the run's
bytes, 413 a body past the fetch's cap (no part of it is given, so a cut-off page is never taken for a
whole one), 502 the proxy's refusal, a failed connection, a bad certificate, a redirect to a bad address
or an answer cut short, 504 past the deadline, 508 a redirect past the count, and 500 a fault of the
front's own, whose kind alone is kept in `faults`.

The front tells the proxy's own answers by `PROXY_ERROR_HEADER`, which Smokescreen puts on every answer it
makes itself and takes off a site's. On the plain path such an answer with a 407, for an address it
denies, is the proxy's refusal, and with any other status a failed connection; an answer without the
header is the site's, a 407 included. A CONNECT answered 407 is a refusal, and with any other status but
200 a failed connection. Behind a proxy that doesn't send the header, a refused plain request would come
back as a page with the proxy's status. Smokescreen takes the header off a site's answer, so a site can't
forge it there; behind a proxy that didn't, a site sending it would read as a failed connection.

`records` holds one dict for each request sent on, a hop, in order: `fetch`, the fetch's number in the
run; `url`, the address sent; `host`; `status`, the site's, or None when no site answered; `bytes`, the
body's bytes read; and `refused`, None or the hop's line from `REASONS`. A request refused before any hop,
such as a bad address, has no record. Every value but the numbers is the agent's or a stranger's text:
each string is printable ASCII and at most `RECORD_TEXT_MAX` characters, so it can be printed in a log,
but it is still to be quoted wherever it is shown. `hosts()` gives the hosts a site answered from, each
once, in the order first seen.

`infra/agent_runner.py` is to start this beside the key proxy. Standard library only.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import ipaddress
import re
import socket
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import quote, unquote_to_bytes, urljoin, urlsplit

PATH = "/fetch"
USER_AGENT = "OpenAntiquity-issue-agent (+https://openantiquity.org)"
FETCHES_MAX = 100
FETCH_MAX_BYTES = 50 * 1000 * 1000
RUN_MAX_BYTES = 200 * 1000 * 1000
HOST_GAP_SECONDS = 1.0
DEADLINE_SECONDS = 120.0
REDIRECTS_MAX = 5
REDIRECTS = frozenset({301, 302, 303, 307, 308})
URL_MAX = 2000
HOST_MAX = 253
CONTENT_TYPE_MAX = 200
RECORD_TEXT_MAX = URL_MAX
CONNECTIONS_MAX = 32
FAULTS_MAX = 50
# What Smokescreen puts on every answer of its own, and takes off a site's.
PROXY_ERROR_HEADER = "X-Smokescreen-Error"
# A declared length longer than this is past any cap, and isn't read as a number.
LENGTH_DIGITS_MAX = 20
# How long a read from the agent's command may wait for its next bytes.
READ_TIMEOUT_SECONDS = 30
CHUNK_BYTES = 65536
# How often the server looks for its shutdown, which is how long leaving its `with` can take.
POLL_SECONDS = 0.05

# Characters left as they are in a path or a query: printable ASCII, `%` among them, so an escape the
# address already holds stays one. Anything else, such as a space or a letter outside ASCII, is encoded.
KEPT = "".join(chr(code) for code in range(0x21, 0x7F))
# What no address may hold: every control character, C1 among them, and the two separators Unicode adds.
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")
NAME = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*")
# What a redirect's location may not hold, as bytes: a control byte. Bytes from 0x80 are UTF-8's, and are
# percent-encoded.
CONTROL_BYTES = re.compile(b"[\x00-\x1f\x7f]")
LITERAL = re.compile(r"[0-9a-f:.]+")
NOT_PRINTABLE = re.compile("[^\x20-\x7e]")

BAD_ADDRESS = (
    "The fetcher fetches an http or https address with a host and no user, of at most 2000 characters."
)
BAD_REQUEST = "The fetcher takes GET /fetch?url=<percent-encoded address> and nothing else."
NOT_FOUND = "The fetcher has one path, /fetch."
NOT_ALLOWED = "The fetcher takes GET alone."
TOO_MANY_FETCHES = "The run has used up its count of fetches."
RUN_TOO_BIG = "The run has used up the bytes it may fetch."
TOO_BIG = "The page is larger than the fetcher reads for one fetch, so none of it is given."
PROXY_REFUSED = "The proxy refused the address."
NO_CONNECTION = "The fetcher couldn't get an answer from the site through the proxy."
NO_PROXY = "The fetcher couldn't reach its proxy."
BAD_CERTIFICATE = "The site's TLS certificate didn't verify."
BAD_REDIRECT = "The site redirected to an address the fetcher won't fetch."
CUT_SHORT = "The site's answer ended before its stated length."
TOO_LATE = "The fetch ran past its deadline."
TOO_MANY_REDIRECTS = "The site redirected more times than the fetcher follows."
FAILED = "The fetcher failed."
REASONS = (
    BAD_ADDRESS,
    BAD_REQUEST,
    NOT_FOUND,
    NOT_ALLOWED,
    TOO_MANY_FETCHES,
    RUN_TOO_BIG,
    TOO_BIG,
    PROXY_REFUSED,
    NO_CONNECTION,
    NO_PROXY,
    BAD_CERTIFICATE,
    BAD_REDIRECT,
    CUT_SHORT,
    TOO_LATE,
    TOO_MANY_REDIRECTS,
    FAILED,
)
assert all(len(reason) <= RECORD_TEXT_MAX and not NOT_PRINTABLE.search(reason) for reason in REASONS)


class RefusedError(Exception):
    """A fetch not done, or not given back: the front's own status, and its line from `REASONS`."""

    def __init__(self, status: int, reason: str) -> None:
        assert reason in REASONS, "a refusal's words are the front's own"
        super().__init__(reason)
        self.status = status
        self.reason = reason


@dataclass(frozen=True)
class Address:
    """An address as the front sends it: every part plain ASCII, with nothing of the caller's left in it
    that a request line or a header could be split by."""

    scheme: str
    host: str
    port: int | None
    target: str

    @property
    def written(self) -> str:
        """The host as an address writes it: in brackets when it is an IPv6 literal."""
        return f"[{self.host}]" if ":" in self.host else self.host

    @property
    def authority(self) -> str:
        return self.written if self.port is None else f"{self.written}:{self.port}"

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.authority}{self.target}"


def host_of(raw: str) -> str:
    """The host in the one form sent, recorded and paced: an IPv6 literal in its short form, or as the IPv4
    address it maps, a name in lower case, in IDNA's form outside ASCII, and without its trailing dot.
    RefusedError if odd."""
    if ":" in raw:
        if not LITERAL.fullmatch(raw):
            raise RefusedError(400, BAD_ADDRESS)
        try:
            literal = ipaddress.IPv6Address(raw)
        except ValueError:
            raise RefusedError(400, BAD_ADDRESS) from None
        return str(literal.ipv4_mapped or literal)
    if not raw.isascii():
        try:
            raw = raw.encode("idna").decode("ascii")
        except UnicodeError:
            raise RefusedError(400, BAD_ADDRESS) from None
    host = raw.lower().removesuffix(".")
    if len(host) > HOST_MAX or not NAME.fullmatch(host):
        raise RefusedError(400, BAD_ADDRESS)
    return host


def checked(given: str) -> Address:
    """`given` as the front would send it, or a refusal with a 400. What it gives is printable ASCII
    within `URL_MAX`, so a record may hold its address and host as they are."""
    if not given or len(given) > URL_MAX or CONTROL.search(given) or given != given.strip():
        raise RefusedError(400, BAD_ADDRESS)
    try:
        parts = urlsplit(given)
        port = parts.port
    except ValueError:
        raise RefusedError(400, BAD_ADDRESS) from None
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or not parts.hostname or port == 0:
        raise RefusedError(400, BAD_ADDRESS)
    target = quote(parts.path or "/", safe=KEPT)
    if parts.query:
        target += "?" + quote(parts.query, safe=KEPT)
    address = Address(parts.scheme, host_of(parts.hostname), port, target)
    if len(address.url) > URL_MAX:
        raise RefusedError(400, BAD_ADDRESS)
    assert not NOT_PRINTABLE.search(address.url), "an address sent is printable ASCII"
    assert len(address.url) <= RECORD_TEXT_MAX, "an address sent fits a record"
    return address


def printable(text: str, limit: int) -> str:
    """`text` with every character outside printable ASCII dropped, cut to `limit`."""
    return NOT_PRINTABLE.sub("", text)[:limit].strip()


@dataclass(frozen=True)
class Fetched:
    status: int
    content_type: str | None
    url: str
    body: bytearray


class Counted(io.RawIOBase):
    """A socket's bytes as read, each added to the run's total, refused once the total is past the cap.
    Over TLS it counts the bytes TLS hands over, not the handshake's or TLS's own records."""

    def __init__(self, connection: socket.socket, front: Front) -> None:
        self.connection = connection
        self.front = front

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        got = self.connection.recv_into(buffer)
        self.front.count(got)
        return got


class Counting:
    """What `http.client` is given in place of a socket, so every byte it reads is counted. It closes
    nothing: the hop closes the socket."""

    def __init__(self, connection: socket.socket, front: Front) -> None:
        self.connection = connection
        self.front = front

    def sendall(self, data: Any) -> None:
        self.connection.sendall(data)

    def makefile(self, mode: str, *given: Any, **named: Any) -> io.BufferedReader:
        assert mode == "rb", "http.client reads an answer as bytes"
        return io.BufferedReader(Counted(self.connection, self.front))

    def close(self) -> None:
        pass


class Watch:
    """A fetch's deadline, on the real clock. When it passes, the connection in use is shut, which ends
    any read or write on it however slowly the far side sends."""

    def __init__(self, seconds: float) -> None:
        self.end = time.monotonic() + seconds
        self.lock = threading.Lock()
        self.fired = False
        self.current: socket.socket | None = None
        self.timer = threading.Timer(seconds, self.fire)
        self.timer.daemon = True
        self.timer.start()

    def remaining(self) -> float:
        return max(self.end - time.monotonic(), 0.0)

    @property
    def expired(self) -> bool:
        return self.fired or self.remaining() <= 0

    def fire(self) -> None:
        with self.lock:
            self.fired = True
            if self.current is not None:
                shut(self.current)

    def hold(self, connection: socket.socket) -> None:
        """Watch `connection`, by a copy of its descriptor, which TLS's wrapping doesn't take over."""
        with self.lock:
            self.release()
            self.current = connection.dup()
            if self.fired:
                shut(self.current)

    def release(self) -> None:
        if self.current is not None:
            self.current.close()
            self.current = None

    def stop(self) -> None:
        self.timer.cancel()
        with self.lock:
            self.release()


def shut(connection: socket.socket) -> None:
    with contextlib.suppress(OSError):
        connection.shutdown(socket.SHUT_RDWR)


def server(connections_max: int) -> type[ThreadingHTTPServer]:
    """A server that holds at most `connections_max` connections open, and closes another at once,
    unanswered."""
    slots = threading.BoundedSemaphore(connections_max)

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def process_request(self, request: Any, client_address: Any) -> None:
            if not slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except BaseException:
                # No thread started, so none will give the slot back.
                slots.release()
                raise

        def process_request_thread(self, request: Any, client_address: Any) -> None:
            try:
                super().process_request_thread(request, client_address)
            finally:
                slots.release()

    return Server


class Front:
    """Listens on 127.0.0.1 at a port the system picks, and fetches through the proxy at `proxy`.

    `context` makes and verifies TLS inside a tunnel; the default verifies against the system's roots.
    The bounds default to the module's constants, and tests lower them through the constructor. The
    deadline runs on the real clock. `clock` and `sleep` time the gap between requests to a host alone,
    so tests can pace without waiting. `records` is described in the module's docstring: read it once
    the session is over, or under `lock`.
    """

    def __init__(
        self,
        proxy: tuple[str, int],
        *,
        user_agent: str = USER_AGENT,
        context: ssl.SSLContext | None = None,
        fetches_max: int = FETCHES_MAX,
        fetch_max_bytes: int = FETCH_MAX_BYTES,
        run_max_bytes: int = RUN_MAX_BYTES,
        host_gap_seconds: float = HOST_GAP_SECONDS,
        deadline_seconds: float = DEADLINE_SECONDS,
        redirects_max: int = REDIRECTS_MAX,
        connections_max: int = CONNECTIONS_MAX,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        assert user_agent, "the User-Agent is given"
        assert not NOT_PRINTABLE.search(user_agent), "the User-Agent is printable ASCII"
        assert min(fetches_max, fetch_max_bytes, run_max_bytes, redirects_max) >= 0, "a bound is negative"
        assert host_gap_seconds >= 0, "the gap between requests to a host is negative"
        assert deadline_seconds > 0, "the deadline is positive"
        assert connections_max > 0, "the front takes a connection"
        self.proxy = proxy
        self.user_agent = user_agent
        self.context = context or ssl.create_default_context()
        self.fetches_max = fetches_max
        self.fetch_max_bytes = fetch_max_bytes
        self.run_max_bytes = run_max_bytes
        self.host_gap_seconds = host_gap_seconds
        self.deadline_seconds = deadline_seconds
        self.redirects_max = redirects_max
        self.clock = clock
        self.sleep = sleep
        self.records: list[dict[str, Any]] = []
        # The kind of each fault of the front's own, a class's name, at most `FAULTS_MAX`.
        self.faults: list[str] = []
        self.lock = threading.Lock()
        # Held by the one fetch that runs.
        self.turn = threading.Lock()
        self.fetches = 0
        self.total_bytes = 0
        # When the last request to each host started, by `clock`. Touched only while `turn` is held.
        self.started: dict[str, float] = {}
        self.server = server(connections_max)(("127.0.0.1", 0), self.handler())
        self.thread = threading.Thread(target=self.server.serve_forever, args=(POLL_SECONDS,), daemon=True)

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> Front:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def fault(self, fault: BaseException) -> None:
        with self.lock:
            if len(self.faults) < FAULTS_MAX:
                self.faults.append(type(fault).__name__)

    def count(self, got: int) -> None:
        """Add `got` bytes read to the run's total, and refuse once it is past the cap."""
        with self.lock:
            self.total_bytes += got
            over = self.total_bytes > self.run_max_bytes
        if over:
            raise RefusedError(429, RUN_TOO_BIG)

    def hosts(self) -> list[str]:
        """The hosts a site answered from, each once, in the order first seen."""
        with self.lock:
            return list(dict.fromkeys(r["host"] for r in self.records if r["status"] is not None))

    def fetch(self, given: str) -> Fetched:
        """Fetch `given`, following its redirects, or raise `RefusedError`."""
        address = checked(given)
        with self.lock:
            self.fetches += 1
            number = self.fetches
            if number > self.fetches_max:
                raise RefusedError(429, TOO_MANY_FETCHES)
            if self.total_bytes >= self.run_max_bytes:
                raise RefusedError(429, RUN_TOO_BIG)
        watch = Watch(self.deadline_seconds)
        try:
            if not self.turn.acquire(timeout=watch.remaining()):
                raise RefusedError(504, TOO_LATE)
            try:
                for hop in range(self.redirects_max + 1):
                    record: dict[str, Any] = {
                        "fetch": number,
                        "url": address.url,
                        "host": address.host,
                        "status": None,
                        "bytes": 0,
                        "refused": None,
                    }
                    try:
                        self.pace(address.host, watch)
                        answer = self.hop(address, watch, record)
                        if isinstance(answer, Fetched):
                            return answer
                        if hop == self.redirects_max:
                            raise RefusedError(508, TOO_MANY_REDIRECTS)
                        address = self.redirected(address, answer)
                    except RefusedError as refusal:
                        record["refused"] = refusal.reason
                        raise
                    except Exception as fault:
                        # Its words may be a site's or the agent's, so only its kind is kept.
                        record["refused"] = FAILED
                        self.fault(fault)
                        raise RefusedError(500, FAILED) from None
                    finally:
                        with self.lock:
                            self.records.append(record)
                raise AssertionError("the loop returns or raises")
            finally:
                self.turn.release()
        finally:
            watch.stop()

    @staticmethod
    def redirected(address: Address, location: str) -> Address:
        """The address a location leads to. `http.client` reads a header as Latin-1, so the location is
        taken back to its bytes, and a byte outside ASCII, which is UTF-8's, is percent-encoded."""
        try:
            raw = location.encode("latin-1")
        except UnicodeEncodeError:
            raise RefusedError(502, BAD_REDIRECT) from None
        # Looked for before `urljoin`, because `urlsplit` drops a tab, CR or LF silently.
        if CONTROL_BYTES.search(raw):
            raise RefusedError(502, BAD_REDIRECT)
        try:
            return checked(urljoin(address.url, quote(raw.strip(b" "), safe=KEPT)))
        except (RefusedError, ValueError):
            raise RefusedError(502, BAD_REDIRECT) from None

    def pace(self, host: str, watch: Watch) -> None:
        """Wait until the host's gap has passed, or refuse when the wait wouldn't fit in the deadline."""
        now = self.clock()
        last = self.started.get(host)
        start = now if last is None else max(now, last + self.host_gap_seconds)
        if start - now >= watch.remaining():
            raise RefusedError(504, TOO_LATE)
        if start > now:
            self.sleep(start - now)
        self.started[host] = start

    def hop(self, address: Address, watch: Watch, record: dict[str, Any]) -> Fetched | str:
        """One request through the proxy: the page, or the redirect's location."""
        try:
            connection = socket.create_connection(self.proxy, timeout=max(watch.remaining(), 0.001))
        except TimeoutError:
            raise RefusedError(504, TOO_LATE) from None
        except OSError:
            raise RefusedError(502, NO_PROXY) from None
        # The socket the request goes over: the connection itself, or the TLS made over it, which takes
        # over its descriptor, so both are closed.
        used = connection
        try:
            watch.hold(connection)
            if address.scheme == "https":
                self.tunnel(connection, address)
                used = self.context.wrap_socket(connection, server_hostname=address.host)
            return self.ask(Counting(used, self), address, watch, record)
        except ssl.SSLCertVerificationError:
            raise RefusedError(502, BAD_CERTIFICATE) from None
        except (OSError, http.client.HTTPException):
            if watch.expired:
                raise RefusedError(504, TOO_LATE) from None
            raise RefusedError(502, NO_CONNECTION) from None
        finally:
            used.close()
            connection.close()

    def ask(
        self, connection: Counting, address: Address, watch: Watch, record: dict[str, Any]
    ) -> Fetched | str:
        # Inside a tunnel the site is asked for its path; the proxy is asked for the whole address.
        target = address.target if address.scheme == "https" else address.url
        request = http.client.HTTPConnection(address.written, address.port)
        request.sock = connection
        # Given `Host` and `Accept-Encoding`, `http.client` adds neither, and for a GET with no body it
        # adds no length: these four are all that is sent.
        headers = {
            "Host": address.authority,
            "User-Agent": self.user_agent,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        }
        request.request("GET", target, headers=headers)
        reply = request.getresponse()
        if address.scheme == "http" and reply.getheader(PROXY_ERROR_HEADER) is not None:
            raise RefusedError(502, PROXY_REFUSED if reply.status == 407 else NO_CONNECTION)
        record["status"] = reply.status
        if reply.status in REDIRECTS and (location := reply.getheader("Location")) is not None:
            return location
        declared = reply.getheader("Content-Length", "")
        # `int` refuses a number past 4,300 digits, and no length past 20 fits under a cap, so a longer one
        # is refused before it is read as a number.
        long = len(declared) > LENGTH_DIGITS_MAX
        if declared.isascii() and declared.isdigit() and (long or int(declared) > self.fetch_max_bytes):
            raise RefusedError(413, TOO_BIG)
        body = self.read(reply, watch, record)
        content_type = reply.getheader("Content-Type")
        fetched_type = None if content_type is None else printable(content_type, CONTENT_TYPE_MAX)
        return Fetched(reply.status, fetched_type, address.url, body)

    def tunnel(self, connection: socket.socket, address: Address) -> None:
        """Ask the proxy for a tunnel to the site. Its answer's words are read and not kept."""
        authority = f"{address.written}:{address.port or 443}"
        lines = (
            f"CONNECT {authority} HTTP/1.1",
            f"Host: {authority}",
            f"User-Agent: {self.user_agent}",
            "",
            "",
        )
        connection.sendall("\r\n".join(lines).encode("ascii"))
        # `HTTPResponse` uses its socket's `makefile` alone, which `Counting` gives.
        answer = http.client.HTTPResponse(cast(socket.socket, Counting(connection, self)), method="CONNECT")
        try:
            answer.begin()
            status = answer.status
        finally:
            # Closes the reader alone; the connection stays open for TLS.
            answer.close()
        if status == 407:
            raise RefusedError(502, PROXY_REFUSED)
        if status != 200:
            raise RefusedError(502, NO_CONNECTION)

    def read(self, reply: http.client.HTTPResponse, watch: Watch, record: dict[str, Any]) -> bytearray:
        """The body, whole, or a refusal: past the fetch's cap, past the deadline, or cut short. The run's
        bytes are counted by `Counted`, as `http.client` reads them."""
        body = bytearray()
        while chunk := reply.read1(CHUNK_BYTES):
            body += chunk
            record["bytes"] = len(body)
            if len(body) > self.fetch_max_bytes:
                raise RefusedError(413, TOO_BIG)
        # A connection the deadline shut reads as an ending, so it is looked for before the body is given.
        if watch.expired:
            raise RefusedError(504, TOO_LATE)
        if reply.length:
            raise RefusedError(502, CUT_SHORT)
        return body

    def handler(self) -> type[BaseHTTPRequestHandler]:
        front = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = READ_TIMEOUT_SECONDS

            def log_message(self, format: str, *args: object) -> None:
                pass

            def log_error(self, format: str, *args: Any) -> None:
                pass

            def parse_request(self) -> bool:
                """Answer every method but GET here, whatever its name, before `http.server` looks for
                a `do_` method to run."""
                if not super().parse_request():
                    return False
                if self.command != "GET":
                    self.not_get()
                    return False
                return True

            def answer(self, status: int, headers: list[tuple[str, str]], body: bytes | bytearray) -> None:
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                if self.command != "HEAD":
                    with contextlib.suppress(OSError):
                        self.wfile.write(body)

            def refuse(self, status: int, reason: str) -> None:
                self.answer(status, [("Content-Type", "text/plain; charset=utf-8")], f"{reason}\n".encode())

            def ours(self) -> bool:
                return self.path.startswith("/") and urlsplit(self.path).path == PATH

            def not_get(self) -> None:
                if self.ours():
                    self.refuse(405, NOT_ALLOWED)
                else:
                    self.refuse(404, NOT_FOUND)

            def given(self) -> str:
                """The address asked for: the query's one field, `url`, read by hand, as `parse_qsl`
                would read a `+` as a space."""
                name, equals, value = urlsplit(self.path).query.partition("=")
                if name != "url" or not equals or "&" in value:
                    raise RefusedError(400, BAD_REQUEST)
                # `http.server` reads the request line as Latin-1, so the value is taken back to the
                # bytes the agent sent, raw or percent-encoded, and read as UTF-8.
                try:
                    return unquote_to_bytes(value.encode("latin-1")).decode("utf-8")
                except UnicodeError:
                    raise RefusedError(400, BAD_REQUEST) from None

            def do_GET(self) -> None:
                if not self.ours():
                    self.refuse(404, NOT_FOUND)
                    return
                try:
                    fetched = front.fetch(self.given())
                except RefusedError as refusal:
                    self.refuse(refusal.status, refusal.reason)
                    return
                except Exception as fault:
                    # Its words may be a site's or the agent's, so only its kind is kept.
                    front.fault(fault)
                    self.refuse(500, FAILED)
                    return
                headers = [
                    ("Content-Type", "application/octet-stream"),
                    ("X-Fetched-Status", str(fetched.status)),
                    ("X-Fetched-Url", fetched.url),
                ]
                if fetched.content_type is not None:
                    headers.append(("X-Fetched-Content-Type", fetched.content_type))
                self.answer(200, headers, fetched.body)

        return Handler
