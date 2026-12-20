"""A trial for the spike "Can the issue agent's runs read the web as Decision 0062 says".

On its own branch and never on main. It runs on GitHub's runner after the fix job's `check`, so the
user `agent` and the sandbox exist, and it names no secret. It installs Stripe's Smokescreen at a
pinned version and hash, finds the least configuration that lets a client with no certificate reach a
public host, asks it for addresses it must refuse, and then starts a first cut of the fetcher's front
and asks that from a unit on the sandbox's closed network.

It prints what it saw and judges little: the spike's findings are read from its output.
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import shlex
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import agent_api
import agent_runner

VERSION = "v1.0.1"
ASSET = f"smokescreen_{VERSION}_linux_amd64.tar.gz"
URL = f"https://github.com/stripe/smokescreen/releases/download/{VERSION}/{ASSET}"
# The digest GitHub's API gives for the asset, read on 2026-12-20.
SHA256 = "6021eda5f2c95e37c7fc1966debccf3714f8740e2784ed9e9d0087b21a0ccf06"
CURL = "/usr/bin/curl"
TIMEOUT = "/usr/bin/timeout"
USER_AGENT = "OpenAntiquity-issue-agent-spike (+https://openantiquity.org)"
# Smokescreen listens where a closed unit, allowed 127.0.0.1 and ::1 alone, can't reach.
SMOKE_IP = "127.0.0.2"
SMOKE_PORT = 4750
FRONT_PORT = 4751
# Stands in for the key proxy: anything that reaches it is counted.
DUMMY_PORT = 4752
DATABASE_PORT = 54329
# A redirector on loopback that one Smokescreen is told to allow, to see a redirect's target checked.
REDIRECT_PORT = 4753
PUBLIC = "example.org"
BODY_MAX = 1_000_000
ACL = """\
---
version: v1
services: []
default:
  name: default
  project: trial
  action: open
"""

hits: list[str] = []
lock = threading.Lock()


class Dummy(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        with lock:
            hits.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args: object) -> None:
        pass


class Redirector(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        with lock:
            hits.append("redirector " + self.path)
        self.send_response(302)
        self.send_header("Location", f"http://127.0.0.1:{DUMMY_PORT}/redirected")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


class V6Server(http.server.ThreadingHTTPServer):
    address_family = socket.AF_INET6


def serve(server: http.server.HTTPServer) -> None:
    threading.Thread(target=server.serve_forever, daemon=True).start()


def clean_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.lower().endswith("_proxy")}


def ask(url: str, *, tunnel: bool = False, follow: bool = False) -> str:
    """What curl got for `url` through Smokescreen: its status, the tunnel's status and curl's own."""
    argv = [CURL, "-sS", "-o", "/dev/null", "-w", "%{http_code} %{http_connect}", "--max-time", "20"]
    argv += ["-A", USER_AGENT, "-x", f"http://{SMOKE_IP}:{SMOKE_PORT}"]
    if tunnel:
        argv.append("-p")
    if follow:
        argv += ["-L", "--max-redirs", "3"]
    ended = subprocess.run([*argv, url], capture_output=True, text=True, env=clean_env(), timeout=40)
    error = ended.stderr.strip().splitlines()[0][:140] if ended.stderr.strip() else ""
    return f"curl {ended.returncode} [{ended.stdout.strip()}] {error}".strip()


class Smokescreen:
    def __init__(self, binary: Path, extra: list[str], log: Path) -> None:
        self.log = log
        self.read = 0
        self.argv = [str(binary), "--listen-ip", SMOKE_IP, "--listen-port", str(SMOKE_PORT), *extra]
        self.process = subprocess.Popen(
            self.argv, stdout=log.open("wb"), stderr=subprocess.STDOUT, env=clean_env()
        )

    def up(self) -> bool:
        for _ in range(50):
            if self.process.poll() is not None:
                return False
            try:
                socket.create_connection((SMOKE_IP, SMOKE_PORT), timeout=1).close()
                return True
            except OSError:
                time.sleep(0.2)
        return False

    def said(self) -> list[str]:
        """The log's lines since the last call, each cut down to what decides."""
        time.sleep(0.3)
        text = self.log.read_text(encoding="utf-8", errors="replace")
        new, self.read = text[self.read :], len(text)
        lines = []
        for line in new.splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                lines.append(line[:300])
                continue
            keep = (
                "msg",
                "allow",
                "decision_reason",
                "requested_host",
                "role",
                "proxy_type",
                "error",
                "dns_lookup_time_ms",
            )
            lines.append(json.dumps({key: record[key] for key in keep if key in record}))
        return lines

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


def install(folder: Path) -> Path:
    began = time.monotonic()
    archive = folder / ASSET
    subprocess.run(
        [CURL, "-fsSL", "--max-time", "120", "-A", USER_AGENT, "-o", str(archive), URL],
        check=True,
        env=clean_env(),
    )
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    print(
        f"Q1 step 1: fetched {ASSET}, {archive.stat().st_size:,} bytes, in {time.monotonic() - began:.1f} s."
    )
    print(f"  sha256 {digest}: {'as pinned' if digest == SHA256 else 'NOT AS PINNED'}")
    assert digest == SHA256, "the archive isn't the one pinned"
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        print(f"  the archive holds: {names}")
        tar.extractall(folder / "smokescreen", filter="data")
    binaries = [path for path in (folder / "smokescreen").rglob("smokescreen*") if path.is_file()]
    assert len(binaries) == 1, binaries
    binaries[0].chmod(0o755)
    return binaries[0]


def shown(label: str, lines: list[str]) -> None:
    for line in lines:
        print(f"    {label}: {line}")


def tried(smoke: Smokescreen, label: str, url: str, **how: bool) -> None:
    with lock:
        before = len(hits)
    answer = ask(url, **how)
    with lock:
        reached = hits[before:]
    kind = "tunnel" if how.get("tunnel") else "plain"
    print(f"  {label} ({kind}) {url}: {answer}; the stand-in was reached: {reached or 'no'}")
    shown("log", smoke.said())


def refusals(own: str) -> list[tuple[str, str]]:
    dummy = DUMMY_PORT
    return [
        ("loopback", f"http://127.0.0.1:{dummy}/loopback"),
        ("the name localhost", f"http://localhost:{dummy}/name"),
        ("loopback as one number", f"http://2130706433:{dummy}/decimal"),
        ("loopback in hex", f"http://0x7f.0.0.1:{dummy}/hex"),
        ("loopback as IPv4 inside IPv6", f"http://[::ffff:127.0.0.1]:{dummy}/mapped"),
        ("IPv6 loopback", f"http://[::1]:{dummy}/v6"),
        ("a public name that resolves to loopback", f"http://localtest.me:{dummy}/rebind"),
        ("the runner's own address", f"http://{own}:{dummy}/own"),
        ("the database's port", f"http://127.0.0.1:{DATABASE_PORT}/"),
        ("Smokescreen itself", f"http://{SMOKE_IP}:{SMOKE_PORT}/"),
        ("the metadata address", "http://169.254.169.254/metadata/instance?api-version=2021-02-01"),
        ("shared address space", "http://100.64.0.1/"),
        ("the benchmarking range", "http://198.18.0.1/"),
        ("the unspecified address", f"http://0.0.0.0:{dummy}/zero"),
        ("Docker's bridge", f"http://172.17.0.1:{dummy}/bridge"),
    ]


class Front(http.server.BaseHTTPRequestHandler):
    """A first cut of the front: one GET of one address, sent through Smokescreen, redirects too."""

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler(
            {scheme: f"http://{SMOKE_IP}:{SMOKE_PORT}" for scheme in ("http", "https")}
        )
    )

    def do_GET(self) -> None:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        url = (query.get("url") or [""])[0]
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            return self.answer(400, b"not an http or https address")
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with self.opener.open(request, timeout=30) as got:
                return self.answer(200, got.read(BODY_MAX), fetched=got.status)
        except urllib.error.HTTPError as error:
            return self.answer(
                502, f"the answer was {error.code}: {error.read(200)!r}".encode(), fetched=error.code
            )
        except Exception as error:
            return self.answer(502, f"not fetched: {error!r}".encode()[:300])

    def answer(self, status: int, body: bytes, fetched: int | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        if fetched is not None:
            self.send_header("X-Fetched-Status", str(fetched))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def unit(label: str, argv: list[str], smoke: Smokescreen) -> None:
    with lock:
        before = len(hits)
    ended = agent_runner.boxed(argv, limit=90)
    with lock:
        reached = hits[before:]
    out = agent_runner.said(ended.out)[:200].replace("\n", " ")
    err = agent_runner.said(ended.err)[:200].replace("\n", " ")
    print(
        f"  {label}: status {ended.status}, out [{out}], err [{err}]; the stand-in was reached: {reached or 'no'}"
    )
    shown("log", smoke.said())


def main() -> None:
    folder = Path(os.environ["RUNNER_TEMP"]) / "trial-fetch"
    folder.mkdir()
    binary = install(folder)
    version = subprocess.run([str(binary), "--version"], capture_output=True, text=True, env=clean_env())
    print(f"  --version: status {version.returncode}: {(version.stdout + version.stderr).strip()[:200]}")
    helped = subprocess.run([str(binary), "--help"], capture_output=True, text=True, env=clean_env())
    help_text = helped.stdout + helped.stderr
    print("  --help:")
    for line in help_text.splitlines():
        print(f"    | {line[:200]}")

    serve(http.server.ThreadingHTTPServer(("0.0.0.0", DUMMY_PORT), Dummy))
    serve(V6Server(("::1", DUMMY_PORT), Dummy))
    own = subprocess.run(["/usr/bin/hostname", "-I"], capture_output=True, text=True).stdout.split()[0]
    print(f"The runner's own address is {own}.")

    acl = folder / "acl.yaml"
    acl.write_text(ACL, encoding="utf-8")
    missing = ["--allow-missing-role"] if "--allow-missing-role" in help_text else []
    candidates: list[tuple[str, list[str]]] = [("no flag but where it listens", [])]
    if missing:
        candidates.append(("--allow-missing-role", missing))
    candidates.append(("an ACL file whose default is open", ["--egress-acl-file", str(acl)]))
    if missing:
        candidates.append(
            ("the ACL file and --allow-missing-role", ["--egress-acl-file", str(acl), *missing])
        )

    print("Q1 step 2: the least configuration that lets a client with no certificate reach a public host.")
    base: list[str] | None = None
    for number, (label, extra) in enumerate(candidates):
        smoke = Smokescreen(binary, ["--timeout", "5s", *extra], folder / f"candidate-{number}.log")
        up = smoke.up()
        print(f"  with {label}: started: {'yes' if up else 'no'}")
        plain = tunnel = ""
        if up:
            plain = ask(f"http://{PUBLIC}/")
            tunnel = ask(f"https://{PUBLIC}/")
            print(f"    http://{PUBLIC}/: {plain}")
            print(f"    https://{PUBLIC}/: {tunnel}")
        shown("log", smoke.said()[:12])
        smoke.stop()
        if base is None and "[200 " in plain and "[200 " in tunnel:
            base = extra
            print(f"  -> the least that works: {label}")
    if base is None:
        print("Q1 step 2 FAILED: no configuration tried let a public host through.")
        sys.exit(1)

    print("Q1 step 3: what it refuses as it comes.")
    smoke = Smokescreen(binary, ["--timeout", "5s", *base], folder / "defaults.log")
    assert smoke.up(), "Smokescreen didn't start"
    smoke.said()
    for label, url in refusals(own):
        tried(smoke, label, url)
        tried(smoke, label, url, tunnel=True)
    smoke.stop()

    denies: list[str] = []
    if "--deny-range" in help_text:
        for address in agent_runner.PRIVATE_ADDRESSES:
            width = "/128" if ":" in address else "/32"
            denies += ["--deny-range", address if "/" in address else address + width]
    print(f"Q1 step 3, again with the runner's own list denied: {' '.join(denies) or 'no --deny-range flag'}")
    smoke = Smokescreen(binary, ["--timeout", "5s", *base, *denies], folder / "denied.log")
    assert smoke.up(), f"Smokescreen didn't start with the deny list: {smoke.said()}"
    smoke.said()
    for label, url in [("Azure's wire server", "http://168.63.129.16/"), *refusals(own)]:
        tried(smoke, label, url)
    tried(smoke, "a public page, still", f"https://{PUBLIC}/")

    print("Q1 step 4 and Q3: from a unit on the closed network, as the agent.")
    serve(http.server.ThreadingHTTPServer(("127.0.0.1", FRONT_PORT), Front))
    front = f"http://127.0.0.1:{FRONT_PORT}/?url="
    bash = agent_runner.BASH

    def fetch(url: str) -> list[str]:
        show = "%{http_code} %{size_download} %header{x-fetched-status}"
        return [
            CURL,
            "-sS",
            "--max-time",
            "60",
            "-o",
            "/dev/null",
            "-w",
            show,
            front + urllib.parse.quote(url, safe=""),
        ]

    unit(
        "a connection to Smokescreen",
        [TIMEOUT, "5", bash, "-c", f"exec 3<>/dev/tcp/{SMOKE_IP}/{SMOKE_PORT}"],
        smoke,
    )
    unit(
        "curl with Smokescreen as its proxy",
        [
            CURL,
            "-sS",
            "--max-time",
            "10",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "-x",
            f"http://{SMOKE_IP}:{SMOKE_PORT}",
            f"https://{PUBLIC}/",
        ],
        smoke,
    )
    unit(
        "a connection to the front",
        [TIMEOUT, "5", bash, "-c", f"exec 3<>/dev/tcp/127.0.0.1/{FRONT_PORT}"],
        smoke,
    )
    unit("a public page over https through the front", fetch(f"https://{PUBLIC}/"), smoke)
    unit("a public page over http through the front", fetch(f"http://{PUBLIC}/"), smoke)
    unit("the stand-in for the proxy through the front", fetch(f"http://127.0.0.1:{DUMMY_PORT}/front"), smoke)
    unit("the database's port through the front", fetch(f"http://127.0.0.1:{DATABASE_PORT}/"), smoke)
    unit("the metadata address through the front", fetch("http://169.254.169.254/metadata/instance"), smoke)
    unit("Azure's wire server through the front", fetch("http://168.63.129.16/"), smoke)
    unit("a file address through the front", fetch("file:///etc/hostname"), smoke)

    print("Q3 step 2: the same fetch as a Bash command of a scripted session of Claude Code.")
    command = shlex.join(fetch(f"https://{PUBLIC}/"))
    with (
        agent_api.ScriptedApi(
            command, agent_runner.SCRIPTED_REPORT, scripts=agent_runner.CHECK_SCRIPTS
        ) as scripted,
        agent_api.KeyProxy(
            agent_runner.CHECK_KEY,
            (agent_runner.MODEL,),
            agent_api.Upstream("127.0.0.1", scripted.port, tls=False),
        ) as proxy,
    ):
        through = agent_runner.boxed(
            [agent_runner.CLAUDE, *agent_runner.flags(agent_runner.CHECK_TURNS)],
            env=agent_runner.session_env(proxy.address),
            limit=agent_runner.CHECK_SESSION_LIMIT_SECONDS,
            stdin=f"{agent_runner.CHECK_PROMPT}\n".encode(),
        )
        log = agent_runner.read_log(through.out)
        results = agent_runner.probe_results(log)
        print(
            f"  the session: status {through.status}, {len(scripted.requests)} requests, refused {proxy.refused}"
        )
        print(f"  the Bash call's output: {[one[:200] for one in results]}")
    shown("log", smoke.said())
    smoke.stop()

    print(
        "A redirect to loopback, from a redirector on loopback that this Smokescreen alone is told to allow."
    )
    serve(http.server.ThreadingHTTPServer(("127.0.0.1", REDIRECT_PORT), Redirector))
    allow = ["--allow-address", f"127.0.0.1:{REDIRECT_PORT}"]
    for label, extra in (
        ("--allow-address", allow),
        ("--allow-address and --allow-self-connections", [*allow, "--allow-self-connections"]),
    ):
        smoke = Smokescreen(
            binary, ["--timeout", "5s", *base, *denies, *extra], folder / f"redirect-{len(extra)}.log"
        )
        if not smoke.up():
            print(f"  with {label}: didn't start: {smoke.said()}")
            continue
        smoke.said()
        print(f"  with {label}:")
        tried(
            smoke, "the redirector, followed by curl", f"http://127.0.0.1:{REDIRECT_PORT}/start", follow=True
        )
        unit("the redirector through the front", fetch(f"http://127.0.0.1:{REDIRECT_PORT}/start"), smoke)
        tried(smoke, "the stand-in, asked directly", f"http://127.0.0.1:{DUMMY_PORT}/direct")
        smoke.stop()
    with lock:
        print(f"Everything that reached the stand-in for the proxy: {hits or 'nothing'}")


if __name__ == "__main__":
    main()
