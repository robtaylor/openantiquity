"""`infra/agent_fetch.py`: the front that bounds what the fix run's agent may fetch from the web.

The front runs here in the test's process, in front of the stand-in proxy of
`agent_fetch_support`, which forwards only to origins on loopback that the test names. The
addresses under `.test` don't resolve, so a site is reached only through the proxy, and each origin
also marks a request that didn't come from one of the proxy's connections. Nothing reaches the
network. The gap between requests to a host runs on a fake clock that moves only when the front
sleeps. The deadline always runs on the real clock, so its tests wait about half a second each.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fetch_support import (
    Certificate,
    FakeTime,
    Origin,
    StandInProxy,
    ask,
    ask_raw,
    close_delimited,
    continue_flood,
    held,
    make_certificate,
    origins,
    raw_answer,
    raw_head,
    trickle,
)
from tests.infra.agent_runner_support import assert_starts_and_signals_no_other
from tests.infra.support import REPO_ROOT, free_port, load_script

agent_fetch = load_script(REPO_ROOT / "infra" / "agent_fetch.py")

PAGE = (200, [("Content-Type", "text/html; charset=utf-8")], b"<p>a page</p>")
PRINTABLE = {chr(code) for code in range(0x20, 0x7F)}
# The headers every request to a site carries, from a front made with `user_agent="test-agent/1"`.
SENT_HEADERS = {
    "host": "origin.test",
    "user-agent": "test-agent/1",
    "accept": "*/*",
    "accept-encoding": "identity",
}
# Letters outside ASCII, made here so the source holds none.
E_ACUTE, U_UMLAUT = chr(0xE9), chr(0xFC)


def by_name(headers: list[tuple[str, str]]) -> dict[str, str]:
    """Headers by their lower-case names, each named once."""
    named = {name.lower(): value for name, value in headers}
    assert len(named) == len(headers), "a header was sent twice"
    return named


@pytest.fixture(autouse=True)
def records_hold_their_shape(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every record a front makes in a test passes `record_of`, the shape the runner holds it to."""
    made: list[Any] = []
    real = agent_fetch.Front.__init__

    def kept(self: Any, *given: Any, **named: Any) -> None:
        real(self, *given, **named)
        made.append(self)

    monkeypatch.setattr(agent_fetch.Front, "__init__", kept)
    yield
    for each in made:
        for record in each.records:
            assert agent_fetch.record_of(record) == record, record
            assert list(record) == list(agent_fetch.RECORD_FIELDS)


def test_hosts_of_gives_each_host_a_site_answered_from_once_in_order() -> None:
    def record(host: str, status: int | None) -> dict[str, Any]:
        return {
            "fetch": 1,
            "url": f"http://{host}/",
            "host": host,
            "status": status,
            "bytes": 0,
            "refused": None,
        }

    records = [record("b.test", 200), record("a.test", None), record("a.test", 404), record("b.test", 301)]
    assert agent_fetch.hosts_of(records) == ["b.test", "a.test"]


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        "x",
        {"fetch": 1},
        {"fetch": 1, "url": "u", "host": "h", "status": None, "bytes": 0, "refused": "no"},
    ],
)
def test_record_of_refuses_what_isnt_a_record(value: object) -> None:
    assert agent_fetch.record_of(value) is None


@pytest.fixture
def proxy() -> Iterator[StandInProxy]:
    with StandInProxy() as running:
        yield running


@pytest.fixture
def fake() -> FakeTime:
    return FakeTime()


@pytest.fixture
def origin(proxy: StandInProxy) -> Iterator[Origin]:
    with origins(proxy, 1) as (one,):
        proxy.site("origin.test:80", one)
        yield one


@pytest.fixture
def other(proxy: StandInProxy) -> Iterator[Origin]:
    with origins(proxy, 1) as (one,):
        proxy.site("other.test:80", one)
        yield one


@pytest.fixture(scope="session")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> Certificate:
    made = make_certificate(tmp_path_factory.mktemp("certificate"))
    if made is None:
        pytest.skip("openssl isn't on the path, so no certificate can be made for the https tests")
    return made


def front(proxy: StandInProxy, fake: FakeTime, **given: Any) -> Any:
    return agent_fetch.Front(proxy=proxy.address, clock=fake.clock, sleep=fake.sleep, **given)


# The request the front takes


@pytest.mark.parametrize(
    "url",
    [
        "ftp://origin.test/file",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "origin.test/page",
        "http:///no-host",
        "http://user:secret@origin.test/",
        "http://user@origin.test/",
        "http://origin.test/" + "a" * 2000,
        "http://origin.test:0/",
        "http://origin.test:99999/",
        "http://origin.test:http/",
        "http://origin.test/\r\nX-Evil: 1",
        "http://origin.test/a\tb",
        "http://origin\x00.test/",
        " http://origin.test/",
        "http://bad host.test/",
        "http://bad!host.test/",
        "http://[::1%25eth0]/",
        "http://" + E_ACUTE + "a" * 70 + ".test/",
        "",
    ],
)
def test_a_bad_address_is_refused_unfetched(proxy: StandInProxy, fake: FakeTime, url: str) -> None:
    with front(proxy, fake) as running:
        answer = ask(running.port, url)
    assert answer.status == 400
    assert proxy.asked == []
    assert running.records == []
    assert "\r" not in answer.text
    assert "X-Evil" not in answer.text


@pytest.mark.parametrize(
    "target",
    [
        "/fetch",
        "/fetch?",
        "/fetch?address=http%3A%2F%2Forigin.test%2F",
        "/fetch?url=http%3A%2F%2Forigin.test%2F&url=http%3A%2F%2Fother.test%2F",
        "/fetch?url=http%3A%2F%2Forigin.test%2F&extra=1",
        "/fetch?url=http%3A%2F%2Forigin.test%2F%FF",
    ],
)
def test_the_query_must_be_one_address(proxy: StandInProxy, fake: FakeTime, target: str) -> None:
    with front(proxy, fake) as running:
        assert ask(running.port, target=target).status == 400
    assert proxy.asked == []


@pytest.mark.parametrize(
    "target", ["/", "/fetch/", "/other?url=http%3A%2F%2Forigin.test%2F", "/FETCH?url=x", "/fetch;x?url=x"]
)
def test_any_other_path_is_not_found(proxy: StandInProxy, fake: FakeTime, target: str) -> None:
    with front(proxy, fake) as running:
        answer = ask(running.port, target=target)
    assert answer.status == 404
    assert answer.headers["Connection"] == "close"
    assert proxy.asked == []


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "HEAD", "OPTIONS", "PATCH", "BREW"])
def test_any_other_method_is_not_allowed(proxy: StandInProxy, fake: FakeTime, method: str) -> None:
    with front(proxy, fake) as running:
        answer = ask(running.port, method=method, target="/fetch?url=http%3A%2F%2Forigin.test%2F")
    assert answer.status == 405
    assert answer.headers["Connection"] == "close"
    assert proxy.asked == []


@pytest.mark.parametrize("method", ["POST", "HEAD", "BREW"])
def test_another_method_elsewhere_is_not_found(proxy: StandInProxy, fake: FakeTime, method: str) -> None:
    with front(proxy, fake) as running:
        answer = ask(running.port, method=method, target="/other")
    assert answer.status == 404
    assert answer.headers["Connection"] == "close"


def test_an_absolute_address_in_the_request_line_is_not_found(proxy: StandInProxy, fake: FakeTime) -> None:
    with front(proxy, fake) as running:
        target = f"http://127.0.0.1:{running.port}/fetch?url=http%3A%2F%2Forigin.test%2F"
        assert ask(running.port, target=target).status == 404


# What is sent, and where


def test_a_page_comes_back_as_it_came(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/page?q=1"] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/page?q=1#part")
    assert answer.status == 200
    assert answer.body == b"<p>a page</p>"
    assert answer.headers["X-Fetched-Status"] == "200"
    assert answer.headers["X-Fetched-Content-Type"] == "text/html; charset=utf-8"
    assert answer.headers["X-Fetched-Url"] == "http://origin.test/page?q=1"
    assert [each.path for each in origin.asked] == ["/page?q=1"]


def test_plain_http_goes_to_the_proxy_as_an_absolute_address(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/page"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, "http://origin.test/page").status == 200
    (asked,) = proxy.asked
    assert (asked.method, asked.target) == ("GET", "http://origin.test/page")
    assert origin.direct == []
    assert len(origin.asked) == 1


def test_the_headers_sent_are_exactly_the_fixed_set(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/page"] = PAGE
    with front(proxy, fake, user_agent="test-agent/1") as running:
        assert ask(running.port, "http://origin.test/page").status == 200
    (asked,) = proxy.asked
    assert by_name(asked.headers) == SENT_HEADERS


def test_the_project_user_agent_is_the_default() -> None:
    assert agent_fetch.USER_AGENT == "OpenAntiquity-issue-agent (+https://openantiquity.org)"


def test_an_origin_reached_directly_is_caught_by_the_stand_in(proxy: StandInProxy, origin: Origin) -> None:
    """The check of every other test means something: a request that skips the proxy is marked."""
    origin.routes["/page"] = PAGE
    with socket.create_connection(("127.0.0.1", origin.port), timeout=5) as direct:
        direct.sendall(b"GET /page HTTP/1.1\r\nHost: origin.test\r\nConnection: close\r\n\r\n")
        assert direct.recv(12).startswith(b"HTTP/1.")
    assert [each.path for each in origin.direct] == ["/page"]


def test_a_literal_address_still_goes_through_the_proxy(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    proxy.site(f"127.0.0.1:{origin.port}", origin)
    origin.routes["/page"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, f"http://127.0.0.1:{origin.port}/page").status == 200
    assert [each.target for each in proxy.asked] == [f"http://127.0.0.1:{origin.port}/page"]
    assert origin.direct == []
    assert len(origin.asked) == 1


def test_a_name_outside_ascii_is_sent_as_idna(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    proxy.site("xn--bcher-kva.test:80", origin)
    origin.routes["/caf%C3%A9%20au%20lait"] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, f"http://b{U_UMLAUT}cher.test/caf{E_ACUTE} au lait")
    assert answer.status == 200
    assert answer.headers["X-Fetched-Url"] == "http://xn--bcher-kva.test/caf%C3%A9%20au%20lait"
    assert proxy.asked[0].target == "http://xn--bcher-kva.test/caf%C3%A9%20au%20lait"


def test_a_site_s_404_and_403_are_answers(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/gone"] = (403, [("Content-Type", "text/plain")], b"go away")
    with front(proxy, fake) as running:
        missing = ask(running.port, "http://origin.test/missing")
        gone = ask(running.port, "http://origin.test/gone")
    assert (missing.status, missing.headers["X-Fetched-Status"], missing.body) == (
        200,
        "404",
        b"no such page",
    )
    assert (gone.status, gone.headers["X-Fetched-Status"], gone.body) == (200, "403", b"go away")


def test_a_chunked_answer_and_one_that_ends_with_its_connection_come_back_whole(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    def chunked(handler: Any) -> None:
        handler.wfile.write(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n"
        )
        handler.close_connection = True

    origin.routes["/chunked"] = chunked
    origin.routes["/unbounded"] = close_delimited(b"x" * 5000)
    with front(proxy, fake) as running:
        assert ask(running.port, "http://origin.test/chunked").body == b"abcde"
        assert ask(running.port, "http://origin.test/unbounded").body == b"x" * 5000


def test_an_answer_cut_short_is_not_passed_off_as_whole(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    def cut(handler: Any) -> None:
        handler.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nonly part")
        handler.close_connection = True

    origin.routes["/cut"] = cut
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/cut")
    assert answer.status == 502
    assert "only part" not in answer.text


# https


@pytest.fixture
def tls_origin(proxy: StandInProxy, certificate: Certificate) -> Iterator[Origin]:
    with origins(proxy, 1, tls=certificate.server()) as (one,):
        proxy.site("origin.test:443", one)
        yield one


def test_https_goes_through_a_tunnel_with_verified_tls(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin, certificate: Certificate
) -> None:
    tls_origin.routes["/secure?x=1"] = PAGE
    with front(proxy, fake, context=certificate.client(), user_agent="test-agent/1") as running:
        answer = ask(running.port, "https://origin.test/secure?x=1")
    assert answer.status == 200
    assert answer.body == b"<p>a page</p>"
    assert answer.headers["X-Fetched-Url"] == "https://origin.test/secure?x=1"
    (connect,) = proxy.asked
    assert (connect.method, connect.target) == ("CONNECT", "origin.test:443")
    assert by_name(connect.headers) == {
        "host": "origin.test:443",
        "user-agent": "test-agent/1",
    }
    (asked,) = tls_origin.asked
    assert asked.via_proxy
    assert asked.path == "/secure?x=1"
    assert by_name(asked.headers) == SENT_HEADERS


def test_https_refuses_a_certificate_it_does_not_trust(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin
) -> None:
    tls_origin.routes["/secure"] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, "https://origin.test/secure")
    assert answer.status == 502
    assert "certificate" in answer.text
    assert tls_origin.asked == []
    assert running.records[0]["refused"] is not None


def test_a_tunnel_refused_with_a_403_is_a_failed_connection(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin, certificate: Certificate
) -> None:
    proxy.refuse_connect = True
    with front(proxy, fake, context=certificate.client()) as running:
        answer = ask(running.port, "https://origin.test/secure")
    assert answer.status == 502
    assert answer.text == agent_fetch.NO_CONNECTION + "\n"
    assert tls_origin.asked == []
    assert running.records[0]["status"] is None


def test_a_407_to_a_tunnel_is_the_proxy_s_refusal(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin, certificate: Certificate
) -> None:
    proxy.refused.add("origin.test:443")
    with front(proxy, fake, context=certificate.client()) as running:
        answer = ask(running.port, "https://origin.test/secure")
    assert answer.status == 502
    assert answer.text == agent_fetch.PROXY_REFUSED + "\n"
    assert "denied" not in answer.text
    assert "X-Evil" not in answer.text
    assert tls_origin.asked == []


def test_https_follows_a_redirect_through_a_new_tunnel(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin, certificate: Certificate
) -> None:
    proxy.site("other.test:443", tls_origin)
    tls_origin.routes["/old"] = (301, [("Location", "https://other.test/new")], b"")
    tls_origin.routes["/new"] = PAGE
    with front(proxy, fake, context=certificate.client()) as running:
        answer = ask(running.port, "https://origin.test/old")
    assert answer.status == 200
    assert answer.headers["X-Fetched-Url"] == "https://other.test/new"
    assert [each.target for each in proxy.asked] == ["origin.test:443", "other.test:443"]


# The proxy refuses


def test_the_proxy_s_407_on_plain_http_is_a_refusal(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    proxy.refused.add("origin.test:80")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/page")
    assert answer.status == 502
    assert "proxy" in answer.text
    assert "denied" not in answer.text
    assert "X-Evil" not in answer.text
    assert origin.asked == []
    (record,) = running.records
    assert record["status"] is None
    assert record["refused"] is not None


def test_an_address_the_proxy_does_not_know_is_refused(proxy: StandInProxy, fake: FakeTime) -> None:
    with front(proxy, fake) as running:
        assert ask(running.port, "http://metadata.test/latest").status == 502


def test_a_proxy_that_is_not_there_is_a_failed_connection(fake: FakeTime) -> None:
    with socket.socket() as placeholder:
        placeholder.bind(("127.0.0.1", 0))
        closed = placeholder.getsockname()
    with agent_fetch.Front(proxy=closed, clock=fake.clock, sleep=fake.sleep) as running:
        answer = ask(running.port, "http://origin.test/page")
    assert answer.status == 502


# Redirects


def test_redirects_are_followed_through_the_proxy(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, other: Origin
) -> None:
    origin.routes["/a"] = (301, [("Location", "/b")], b"")
    origin.routes["/b"] = (302, [("Location", "http://other.test/c")], b"moved")
    other.routes["/c"] = (303, [("Location", "d?x=1")], b"")
    other.routes["/d?x=1"] = (307, [("Location", "//origin.test/e")], b"")
    origin.routes["/e"] = (308, [("Location", "http://origin.test/f#frag")], b"")
    origin.routes["/f"] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert other.direct == []
    assert answer.status == 200
    assert answer.headers["X-Fetched-Url"] == "http://origin.test/f"
    assert [each.target for each in proxy.asked] == [
        "http://origin.test/a",
        "http://origin.test/b",
        "http://other.test/c",
        "http://other.test/d?x=1",
        "http://origin.test/e",
        "http://origin.test/f",
    ]
    assert origin.direct == []
    assert [record["status"] for record in running.records] == [301, 302, 303, 307, 308, 200]
    assert {record["fetch"] for record in running.records} == {1}


def test_the_sixth_redirect_is_not_followed(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    for step in range(10):
        origin.routes[f"/{step}"] = (302, [("Location", f"/{step + 1}")], b"")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/0")
    assert answer.status == 508
    assert len(proxy.asked) == 6
    assert [each.path for each in origin.asked] == ["/0", "/1", "/2", "/3", "/4", "/5"]
    assert running.records[-1]["refused"] is not None


@pytest.mark.parametrize(
    "location",
    [
        "file:///etc/passwd",
        "ftp://origin.test/x",
        "http://user:pw@origin.test/x",
        "javascript:alert(1)",
        "http://origin.test/" + "a" * 2000,
    ],
)
def test_a_redirect_to_an_address_it_would_refuse_is_refused(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, location: str
) -> None:
    origin.routes["/a"] = (302, [("Location", location)], b"")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 502
    assert len(proxy.asked) == 1
    assert "passwd" not in answer.text
    assert running.records[-1]["refused"] is not None


def test_a_redirect_the_proxy_refuses_never_reaches_its_site(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    with origins(proxy, 1) as (inside,):
        proxy.site("inside.test:80", inside)
        proxy.refused.add("inside.test:80")
        inside.routes["/secret"] = PAGE
        origin.routes["/a"] = (302, [("Location", "http://inside.test/secret")], b"")
        with front(proxy, fake) as running:
            answer = ask(running.port, "http://origin.test/a")
        assert inside.asked == []
    assert answer.status == 502
    assert "proxy" in answer.text
    first, second = running.records
    assert (first["status"], first["refused"]) == (302, None)
    assert second["host"] == "inside.test"
    assert second["status"] is None
    assert second["refused"] is not None


def test_a_redirect_with_no_location_is_an_answer(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/a"] = (302, [], b"nowhere")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert (answer.status, answer.headers["X-Fetched-Status"], answer.body) == (200, "302", b"nowhere")


# Header splitting


def test_a_content_type_cannot_split_or_break_a_header(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/folded"] = raw_answer(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n X-Evil: 1", b"body"
    )
    origin.routes["/wide"] = raw_answer(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/\xe2\x80\xa8html\x7f\x85", b"body"
    )
    origin.routes["/long"] = raw_answer(b"HTTP/1.1 200 OK\r\nContent-Type: text/" + b"x" * 5000, b"body")
    with front(proxy, fake) as running:
        folded = ask(running.port, "http://origin.test/folded")
        wide = ask(running.port, "http://origin.test/wide")
        long = ask(running.port, "http://origin.test/long")
    for answer in (folded, wide, long):
        assert answer.status == 200
        assert answer.body == b"body"
        assert "X-Evil" not in answer.headers
        value = answer.headers["X-Fetched-Content-Type"]
        assert set(value) <= PRINTABLE
        assert len(value) <= agent_fetch.CONTENT_TYPE_MAX
    assert folded.headers["X-Fetched-Content-Type"].startswith("text/html")
    assert wide.headers["X-Fetched-Content-Type"] == "text/html"


@pytest.mark.parametrize(
    "location",
    [b"/b\r\n X-Evil: 1", b"/b\r\n\tX-Evil: 1", b"/b\x00c", b"/b\x7fc"],
)
def test_a_location_cannot_split_a_header(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, location: bytes
) -> None:
    origin.routes["/a"] = raw_answer(b"HTTP/1.1 302 Found\r\nLocation: " + location)
    origin.routes["/b"] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 502
    assert "X-Evil" not in answer.headers
    assert "X-Evil" not in answer.text
    assert len(proxy.asked) == 1


# Caps


def test_past_the_count_of_fetches_a_fetch_is_refused(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/a"] = (302, [("Location", "/b")], b"")
    origin.routes["/b"] = PAGE
    with front(proxy, fake, fetches_max=2) as running:
        assert ask(running.port, "http://origin.test/a").status == 200
        assert ask(running.port, "http://origin.test/b").status == 200
        third = ask(running.port, "http://origin.test/b")
        assert ask(running.port, "ftp://origin.test/").status == 400
    assert third.status == 429
    assert "fetches" in third.text
    assert len(proxy.asked) == 3


def test_a_body_past_the_fetch_cap_is_refused_and_the_next_is_fetched(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/declared"] = (200, [], b"y" * 2000)
    origin.routes["/unbounded"] = close_delimited(b"x" * 5000)
    origin.routes["/small"] = PAGE
    with front(proxy, fake, fetch_max_bytes=1000) as running:
        declared = ask(running.port, "http://origin.test/declared")
        unbounded_answer = ask(running.port, "http://origin.test/unbounded")
        small = ask(running.port, "http://origin.test/small")
    assert declared.status == 413
    assert unbounded_answer.status == 413
    assert "xxxx" not in unbounded_answer.text
    assert small.status == 200
    assert small.body == b"<p>a page</p>"
    assert running.records[0]["bytes"] == 0
    assert all(record["refused"] for record in running.records[:2])


def test_past_the_run_s_bytes_a_fetch_is_refused(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    # About 110 bytes of head and 1000 of body each: the first fits under 1600, the second doesn't.
    origin.routes["/page"] = (200, [], b"z" * 1000)
    with front(proxy, fake, run_max_bytes=1600) as running:
        first = ask(running.port, "http://origin.test/page")
        second = ask(running.port, "http://origin.test/page")
        third = ask(running.port, "http://origin.test/page")
        bad = ask(running.port, "ftp://origin.test/")
    assert first.status == 200
    assert second.status == 429
    assert third.status == 429
    assert bad.status == 400
    assert len(proxy.asked) == 2
    assert "zzzz" not in second.text


def test_the_bounds_are_the_plan_s() -> None:
    assert agent_fetch.FETCHES_MAX == 100
    assert agent_fetch.FETCH_MAX_BYTES == 50 * 1000 * 1000
    assert agent_fetch.RUN_MAX_BYTES == 200 * 1000 * 1000
    assert agent_fetch.HOST_GAP_SECONDS == 1.0
    assert agent_fetch.DEADLINE_SECONDS == 120.0
    assert agent_fetch.REDIRECTS_MAX == 5
    assert agent_fetch.URL_MAX == 2000


# Pacing


def test_requests_to_one_host_are_a_second_apart(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/a"] = (302, [("Location", "/b")], b"")
    origin.routes["/b"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, "http://origin.test/a").status == 200
        assert ask(running.port, "http://origin.test/b").status == 200
    assert fake.slept == [pytest.approx(1.0), pytest.approx(1.0)]


def test_requests_to_different_hosts_do_not_wait(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, other: Origin
) -> None:
    origin.routes["/a"] = PAGE
    other.routes["/a"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, "http://origin.test/a").status == 200
        assert ask(running.port, "http://other.test/a").status == 200
    assert fake.slept == []


def test_the_wait_counts_from_the_last_start(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/a"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, "http://origin.test/a").status == 200
        fake.sleep(0.75)
        assert ask(running.port, "http://origin.test/a").status == 200
        fake.sleep(5)
        assert ask(running.port, "http://origin.test/a").status == 200
    assert fake.slept == [0.75, pytest.approx(0.25), 5]


def test_a_wait_past_the_deadline_is_not_slept(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/a"] = PAGE
    with front(proxy, fake, host_gap_seconds=30, deadline_seconds=10) as running:
        assert ask(running.port, "http://origin.test/a").status == 200
        late = ask(running.port, "http://origin.test/a")
    assert late.status == 504
    assert fake.slept == []
    assert len(origin.asked) == 1


# The deadline, on the real clock


def test_a_stalled_fetch_ends_at_the_deadline(proxy: StandInProxy, origin: Origin) -> None:
    proxy.stall.add("stall.test:80")
    origin.routes["/a"] = PAGE
    with agent_fetch.Front(proxy=proxy.address, deadline_seconds=0.5) as running:
        stalled = ask(running.port, "http://stall.test/a")
        after = ask(running.port, "http://origin.test/a")
    assert stalled.status == 504
    assert after.status == 200
    assert running.records[0]["refused"] is not None


def test_a_slow_body_ends_at_the_deadline(proxy: StandInProxy, origin: Origin) -> None:
    release = threading.Event()
    origin.routes["/slow"] = trickle(release)
    with agent_fetch.Front(proxy=proxy.address, deadline_seconds=0.5) as running:
        answer = ask(running.port, "http://origin.test/slow")
    release.set()
    assert answer.status == 504
    assert "start" not in answer.text


def test_a_slow_body_inside_a_tunnel_ends_at_the_deadline(
    proxy: StandInProxy, tls_origin: Origin, certificate: Certificate
) -> None:
    release = threading.Event()
    tls_origin.routes["/slow"] = trickle(release)
    with agent_fetch.Front(
        proxy=proxy.address, context=certificate.client(), deadline_seconds=0.5
    ) as running:
        answer = ask(running.port, "https://origin.test/slow")
    release.set()
    assert answer.status == 504
    assert running.records[0]["status"] == 200
    assert running.records[0]["refused"] is not None


def test_fetches_queued_behind_a_stall_each_end_within_a_deadline_of_arriving(proxy: StandInProxy) -> None:
    """One fetch at a time: the second waits its turn behind a stalled first, inside its own deadline."""
    deadline = 0.5
    proxy.stall.add("stall.test:80")
    taken: dict[str, tuple[int, float]] = {}

    def timed(name: str, port: int) -> None:
        began = time.monotonic()
        status = ask(port, "http://stall.test/a").status
        taken[name] = (status, time.monotonic() - began)

    with agent_fetch.Front(proxy=proxy.address, deadline_seconds=deadline, host_gap_seconds=0) as running:
        first = threading.Thread(target=timed, args=("first", running.port))
        first.start()
        assert proxy.stalled.wait(5)
        timed("second", running.port)
        first.join(10)
    assert set(taken) == {"first", "second"}
    for status, seconds in taken.values():
        assert status == 504
        # Had the second waited its turn outside its deadline, it would take nearly two.
        assert seconds < deadline + 0.25


# Two at once


def test_one_fetch_runs_at_a_time(proxy: StandInProxy, fake: FakeTime, origin: Origin, other: Origin) -> None:
    release, reached = threading.Event(), threading.Event()
    origin.routes["/slow"] = held(release, reached, b"slow")
    other.routes["/fast"] = PAGE
    bodies: dict[str, bytes] = {}

    def fetch(name: str, port: int, url: str) -> None:
        bodies[name] = ask(port, url).body

    with front(proxy, fake) as running:
        first = threading.Thread(target=fetch, args=("slow", running.port, "http://origin.test/slow"))
        second = threading.Thread(target=fetch, args=("fast", running.port, "http://other.test/fast"))
        first.start()
        assert reached.wait(5)
        second.start()
        second.join(0.3)
        assert other.asked == []
        release.set()
        first.join(10)
        second.join(10)
    assert bodies == {"slow": b"slow", "fast": b"<p>a page</p>"}


# Records and hosts


def test_each_hop_is_recorded(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/a"] = (301, [("Location", "/b")], b"")
    origin.routes["/b"] = (200, [], b"q" * 42)
    with front(proxy, fake) as running:
        ask(running.port, "http://origin.test/a")
        ask(running.port, "http://origin.test/missing")
    assert running.records == [
        {
            "fetch": 1,
            "url": "http://origin.test/a",
            "host": "origin.test",
            "status": 301,
            "bytes": 0,
            "refused": None,
        },
        {
            "fetch": 1,
            "url": "http://origin.test/b",
            "host": "origin.test",
            "status": 200,
            "bytes": 42,
            "refused": None,
        },
        {
            "fetch": 2,
            "url": "http://origin.test/missing",
            "host": "origin.test",
            "status": 404,
            "bytes": 12,
            "refused": None,
        },
    ]


def test_records_are_bounded_and_plain(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    proxy.refused.add("origin.test:80")
    with front(proxy, fake) as running:
        ask(running.port, "http://origin.test/" + E_ACUTE * 600)
        ask(running.port, "http://origin.test/" + "a" * 1980)
    assert len(running.records) == 1
    for record in running.records:
        assert set(record) == {"fetch", "url", "host", "status", "bytes", "refused"}
        for value in record.values():
            if isinstance(value, str):
                assert len(value) <= agent_fetch.RECORD_TEXT_MAX
                assert set(value) <= PRINTABLE


def test_the_hosts_are_those_fetched_from_in_first_seen_order(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, other: Origin
) -> None:
    other.routes["/a"] = (302, [("Location", "http://origin.test/a")], b"")
    with front(proxy, fake) as running:
        ask(running.port, "http://other.test/a")
        ask(running.port, "http://origin.test/b")
        ask(running.port, "http://denied.test/c")
        ask(running.port, "ftp://never.test/")
    assert running.hosts() == ["other.test", "origin.test"]


def test_a_certificate_file_is_never_left_in_the_repository() -> None:
    tests = Path(__file__).resolve().parent
    assert not list(tests.glob("*.pem"))


# Found by review: a site's or the agent's odd input must never drop the connection unanswered


@pytest.mark.parametrize("location", [b"http://[", b"//[x", b"http://a]/", b"http://[zz]/"])
def test_a_malformed_location_is_a_bad_redirect(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, location: bytes
) -> None:
    origin.routes["/a"] = raw_answer(b"HTTP/1.1 302 Found\r\nLocation: " + location)
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 502
    assert answer.text == agent_fetch.BAD_REDIRECT + "\n"
    assert running.records[-1]["refused"] == agent_fetch.BAD_REDIRECT


class Breaking:
    """Stands in for a TLS context, and fails as no real one should, with words of its own."""

    def wrap_socket(self, *given: Any, **named: Any) -> Any:
        raise RuntimeError("secret words")


def test_an_unexpected_fault_in_a_fetch_is_a_500_with_no_words_of_its_own(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    proxy.site("origin.test:443", origin)
    with front(proxy, fake, context=Breaking()) as running:
        answer = ask(running.port, "https://origin.test/a")
        after = ask(running.port, "http://origin.test/a")
    assert answer.status == 500
    assert answer.text == agent_fetch.FAILED + "\n"
    assert running.records[0]["refused"] == agent_fetch.FAILED
    assert running.faults == ["RuntimeError"]
    assert "secret words" not in answer.text
    assert "secret words" not in repr(running.records)
    assert after.status == 200


def test_an_unexpected_fault_outside_the_fetch_is_a_500(
    proxy: StandInProxy, fake: FakeTime, monkeypatch: pytest.MonkeyPatch
) -> None:
    def breaking(given: str) -> Any:
        raise RuntimeError("secret words")

    with front(proxy, fake) as running:
        monkeypatch.setattr(running, "fetch", breaking)
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 500
    assert answer.text == agent_fetch.FAILED + "\n"
    assert running.faults == ["RuntimeError"]


def test_the_faults_kept_are_bounded(
    proxy: StandInProxy, fake: FakeTime, monkeypatch: pytest.MonkeyPatch
) -> None:
    def breaking(given: str) -> Any:
        raise RuntimeError("secret words")

    with front(proxy, fake) as running:
        monkeypatch.setattr(running, "fetch", breaking)
        for _ in range(agent_fetch.FAULTS_MAX + 5):
            assert ask(running.port, "http://origin.test/a").status == 500
    assert running.faults == ["RuntimeError"] * agent_fetch.FAULTS_MAX


def test_a_length_too_long_to_read_as_a_number_is_past_the_cap(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/a"] = raw_head(b"HTTP/1.1 200 OK\r\nContent-Length: " + b"9" * 5000, b"body")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 413
    assert answer.text == agent_fetch.TOO_BIG + "\n"


@pytest.mark.parametrize(
    ("location", "path"),
    [
        (b"/caf\xc3\xa9", "/caf%C3%A9"),
        (b"/a\xe2\x80\x93b", "/a%E2%80%93b"),
        (b"/b\xe2\x80\xa8c", "/b%E2%80%A8c"),
    ],
)
def test_a_location_in_utf_8_is_followed_as_its_bytes(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, location: bytes, path: str
) -> None:
    origin.routes["/a"] = raw_answer(b"HTTP/1.1 302 Found\r\nLocation: " + location)
    origin.routes[path] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 200
    assert answer.headers["X-Fetched-Url"] == "http://origin.test" + path
    assert [each.path for each in origin.asked] == ["/a", path]


@pytest.mark.parametrize(
    ("target", "path"),
    [
        ("/fetch?url=http://origin.test/c++/", "/c++/"),
        ("/fetch?url=http%3A%2F%2Forigin.test%2Fc%2B%2B%2F", "/c++/"),
        ("/fetch?url=http://origin.test/s?q=a+b", "/s?q=a+b"),
    ],
)
def test_a_plus_in_the_address_stays_a_plus(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, target: str, path: str
) -> None:
    origin.routes[path] = PAGE
    with front(proxy, fake) as running:
        answer = ask(running.port, target=target)
    assert answer.status == 200
    assert [each.path for each in origin.asked] == [path]


@pytest.mark.parametrize(
    "target", ["/fetch?url=http%3A%2F%2Forigin.test%2F%ff", "/fetch?url", "/fetch?x=a", "/fetch?url=a&x=b"]
)
def test_the_hand_read_query_still_refuses_what_it_should(
    proxy: StandInProxy, fake: FakeTime, target: str
) -> None:
    with front(proxy, fake) as running:
        answer = ask(running.port, target=target)
    assert answer.status == 400
    assert proxy.asked == []


def test_a_site_s_own_407_is_a_page(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    origin.routes["/a"] = (407, [("Content-Type", "text/plain")], b"the site says 407")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 200
    assert answer.headers["X-Fetched-Status"] == "407"
    assert answer.body == b"the site says 407"
    assert running.hosts() == ["origin.test"]


@pytest.mark.parametrize("url", ["http://gone.test/a", "https://gone.test/a"])
def test_the_proxy_s_own_failure_is_a_failed_connection(
    proxy: StandInProxy, fake: FakeTime, url: str
) -> None:
    proxy.unreachable.update({"gone.test:80", "gone.test:443"})
    with front(proxy, fake) as running:
        answer = ask(running.port, url)
    assert answer.status == 502
    assert answer.text == agent_fetch.NO_CONNECTION + "\n"
    assert "unreachable-marker" not in answer.text
    assert running.records[0]["status"] is None
    assert running.hosts() == []


def test_a_name_with_a_trailing_dot_is_the_same_host(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/a"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, "http://origin.test./a").status == 200
        assert ask(running.port, "http://origin.test/a").status == 200
        assert ask(running.port, "http://origin.test../a").status == 400
        assert ask(running.port, "http://./a").status == 400
    assert fake.slept == [pytest.approx(1.0)]
    assert [record["host"] for record in running.records] == ["origin.test", "origin.test"]
    assert [each.target for each in proxy.asked] == ["http://origin.test/a", "http://origin.test/a"]


def test_an_ipv6_literal_spelt_two_ways_is_one_host(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    proxy.site(f"::1:{origin.port}", origin)
    origin.routes["/a"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, f"http://[0:0:0:0:0:0:0:1]:{origin.port}/a").status == 200
        assert ask(running.port, f"http://[::1]:{origin.port}/a").status == 200
    assert fake.slept == [pytest.approx(1.0)]
    assert [record["host"] for record in running.records] == ["::1", "::1"]
    assert running.hosts() == ["::1"]


def test_endless_100_continue_answers_count_against_the_run(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    release = threading.Event()
    origin.routes["/a"] = continue_flood(release)
    began = time.monotonic()
    # `http.client` gives up after 100 interim answers, about 2,500 bytes here, so the cap sits below.
    with front(proxy, fake, run_max_bytes=1000, deadline_seconds=5) as running:
        answer = ask(running.port, "http://origin.test/a")
    release.set()
    assert answer.status == 429
    assert time.monotonic() - began < 3
    assert running.records[0]["refused"] == agent_fetch.RUN_TOO_BIG
    assert running.faults == []


def test_a_huge_head_counts_against_the_run(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    """Ninety headers of 60,000 bytes each are within what `http.client` reads, and over the run's cap."""
    head = b"HTTP/1.1 200 OK" + b"".join(b"\r\nX-Pad-%d: %s" % (n, b"p" * 60_000) for n in range(90))
    origin.routes["/a"] = raw_head(head, b"body")
    with front(proxy, fake, run_max_bytes=100_000) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 429
    assert running.records[0]["refused"] == agent_fetch.RUN_TOO_BIG
    assert running.faults == []


def test_the_heads_of_a_redirect_chain_count_against_the_run(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    for step in range(5):
        origin.routes[f"/{step}"] = (302, [("Location", f"/{step + 1}"), ("X-Pad", "p" * 1000)], b"")
    origin.routes["/5"] = PAGE
    with front(proxy, fake, run_max_bytes=2500) as running:
        answer = ask(running.port, "http://origin.test/0")
    assert answer.status == 429
    assert answer.text == agent_fetch.RUN_TOO_BIG + "\n"
    assert running.records[-1]["refused"] == agent_fetch.RUN_TOO_BIG
    assert running.faults == []
    assert len(running.records) < 6


def test_connections_past_the_bound_are_closed_unanswered(proxy: StandInProxy, fake: FakeTime) -> None:
    with front(proxy, fake, connections_max=2) as running:
        held = [socket.create_connection(("127.0.0.1", running.port), timeout=5) for _ in range(2)]
        try:
            with socket.create_connection(("127.0.0.1", running.port), timeout=2) as third:
                try:
                    closed = third.recv(1) == b""
                except ConnectionResetError:
                    closed = True
            assert closed
            held.pop().close()
            answered = None
            for _ in range(40):
                try:
                    answered = ask(running.port, target="/")
                    break
                except (ConnectionError, http.client.HTTPException):
                    threading.Event().wait(0.05)
            assert answered is not None
            assert answered.status == 404
        finally:
            for each in held:
                each.close()


# Found by a second review: other spellings, and what TLS does to the run's count


def test_raw_utf_8_in_the_request_line_is_read_as_utf_8(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/caf%C3%A9"] = PAGE
    with front(proxy, fake) as running:
        answer = ask_raw(running.port, b"/fetch?url=http://origin.test/caf\xc3\xa9")
    assert answer.status == 200
    assert [each.path for each in origin.asked] == ["/caf%C3%A9"]


def test_a_raw_and_an_encoded_name_are_one_host(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    proxy.site("xn--bcher-kva.test:80", origin)
    origin.routes["/a"] = PAGE
    with front(proxy, fake) as running:
        raw = ask_raw(running.port, b"/fetch?url=http://b\xc3\xbccher.test/a")
        encoded = ask_raw(running.port, b"/fetch?url=http://b%C3%BCcher.test/a")
    assert (raw.status, encoded.status) == (200, 200)
    assert [record["host"] for record in running.records] == ["xn--bcher-kva.test"] * 2
    assert fake.slept == [pytest.approx(1.0)]


@pytest.mark.parametrize(
    "target", [b"/fetch?url=http://origin.test/caf\xe9", b"/fetch?url=http%3A%2F%2Forigin.test%2F%ff"]
)
def test_bytes_that_are_not_utf_8_are_refused(proxy: StandInProxy, fake: FakeTime, target: bytes) -> None:
    with front(proxy, fake) as running:
        answer = ask_raw(running.port, target)
    assert answer.status == 400
    assert proxy.asked == []


def test_an_ipv4_mapped_literal_is_its_ipv4_host(proxy: StandInProxy, fake: FakeTime, origin: Origin) -> None:
    proxy.site(f"127.0.0.1:{origin.port}", origin)
    origin.routes["/a"] = PAGE
    with front(proxy, fake) as running:
        assert ask(running.port, f"http://127.0.0.1:{origin.port}/a").status == 200
        assert ask(running.port, f"http://[::ffff:127.0.0.1]:{origin.port}/a").status == 200
    assert fake.slept == [pytest.approx(1.0)]
    assert [record["host"] for record in running.records] == ["127.0.0.1", "127.0.0.1"]
    assert running.hosts() == ["127.0.0.1"]


def test_a_tunnelled_body_past_the_run_s_cap_is_refused(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin, certificate: Certificate
) -> None:
    tls_origin.routes["/big"] = (200, [], b"t" * 5000)
    with front(proxy, fake, context=certificate.client(), run_max_bytes=2000) as running:
        answer = ask(running.port, "https://origin.test/big")
    assert answer.status == 429
    assert running.records[0]["refused"] == agent_fetch.RUN_TOO_BIG
    assert running.faults == []


def test_a_tunnelled_head_counts_against_the_run(
    proxy: StandInProxy, fake: FakeTime, tls_origin: Origin, certificate: Certificate
) -> None:
    head = b"HTTP/1.1 200 OK" + b"".join(b"\r\nX-Pad-%d: %s" % (n, b"p" * 60_000) for n in range(90))
    tls_origin.routes["/a"] = raw_head(head, b"body")
    with front(proxy, fake, context=certificate.client(), run_max_bytes=100_000) as running:
        answer = ask(running.port, "https://origin.test/a")
    assert answer.status == 429
    assert running.records[0]["refused"] == agent_fetch.RUN_TOO_BIG
    assert running.records[0]["bytes"] == 0
    assert running.faults == []


def test_a_site_sending_the_proxy_s_header_reads_as_a_failed_connection(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    """Smokescreen takes the header off a site's answer. Behind a proxy that didn't, the front takes such
    an answer for the proxy's, which loses the page and shows no host: the safe side."""
    origin.routes["/a"] = (200, [(agent_fetch.PROXY_ERROR_HEADER, "forged")], b"a page with a forged header")
    with front(proxy, fake) as running:
        answer = ask(running.port, "http://origin.test/a")
    assert answer.status == 502
    assert answer.text == agent_fetch.NO_CONNECTION + "\n"
    assert running.records[0]["status"] is None
    assert running.hosts() == []


# The command line: `serve`, which the runner starts as a service, and `get`, which the agent's command runs

SCRIPT = REPO_ROOT / "infra" / "agent_fetch.py"
PY = sys.executable


def test_the_front_hands_each_record_on_as_its_hop_ends(
    proxy: StandInProxy, fake: FakeTime, origin: Origin
) -> None:
    origin.routes["/a"] = PAGE
    handed: list[dict[str, Any]] = []
    with front(proxy, fake, on_record=handed.append) as running:
        assert ask(running.port, "http://origin.test/a").status == 200
        assert ask(running.port, "http://nowhere.test/").status == 502
    assert handed == running.records
    assert [record["refused"] for record in handed] == [None, agent_fetch.PROXY_REFUSED]


@contextlib.contextmanager
def serving(proxy: StandInProxy, *given: str) -> Iterator[subprocess.Popen[bytes]]:
    """`agent_fetch.py serve` as the runner starts it, in front of the stand-in proxy, with no
    environment but `PATH`."""
    host, port = proxy.address
    argv = [PY, "-I", str(SCRIPT), "serve", *(given or ("--proxy", f"{host}:{port}"))]
    process = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={"PATH": os.environ["PATH"]},
    )
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=30)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None and not stream.closed:
                stream.close()


def test_serve_prints_its_port_then_each_record_and_ends_when_its_input_does(
    proxy: StandInProxy, origin: Origin
) -> None:
    origin.routes["/a"] = PAGE
    with serving(proxy) as process:
        assert process.stdout is not None
        assert process.stdin is not None
        first = json.loads(process.stdout.readline())
        assert list(first) == ["port"]
        port = first["port"]
        assert ask(port, "http://origin.test/a").status == 200
        record = json.loads(process.stdout.readline())
        assert record == {
            "fetch": 1,
            "url": "http://origin.test/a",
            "host": "origin.test",
            "status": 200,
            "bytes": len(PAGE[2]),
            "refused": None,
        }
        assert ask(port, "http://nowhere.test/").status == 502
        refused = json.loads(process.stdout.readline())
        assert (refused["fetch"], refused["status"], refused["refused"]) == (
            2,
            None,
            agent_fetch.PROXY_REFUSED,
        )
        process.stdin.close()
        assert process.wait(timeout=10) == 0
        assert process.stdout.read() == b""
        assert process.stderr is not None
        assert process.stderr.read() == b""


@pytest.mark.parametrize(
    "proxy_given", ["localhost:4750", "127.0.0.2", "127.0.0.2:0", "127.0.0.2:99999", "127.0.0.2:x", ":4750"]
)
def test_serve_takes_the_proxy_as_an_address_and_a_port(proxy: StandInProxy, proxy_given: str) -> None:
    with serving(proxy, "--proxy", proxy_given) as process:
        out, err = process.communicate(timeout=30)
    assert process.returncode == 2
    assert out == b""
    assert b"proxy" in err


def get(url: str, file: Path, front_url: str | None, **more: str) -> subprocess.CompletedProcess[str]:
    """`agent_fetch.py get`, as the agent's `web-fetch` runs it, with `AGENT_FETCH_URL` set to
    `front_url`, or not set."""
    env = {"PATH": os.environ["PATH"], **more}
    if front_url is not None:
        env["AGENT_FETCH_URL"] = front_url
    return subprocess.run(
        [PY, "-I", str(SCRIPT), "get", url, str(file)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )


def test_get_writes_a_page_as_it_came_and_says_what_it_was(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, tmp_path: Path
) -> None:
    body = bytes(range(256)) * 4
    origin.routes["/a?b=1&c=2"] = (200, [("Content-Type", "application/octet-stream")], body)
    saved = tmp_path / "page"
    # A proxy setting of the environment doesn't reach the front's one address.
    with front(proxy, fake) as running:
        done = get(
            "http://origin.test/a?b=1&c=2#part", saved, running.address, HTTP_PROXY="http://127.0.0.1:9"
        )
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.splitlines() == [
        "status: 200",
        "content-type: application/octet-stream",
        "url: http://origin.test/a?b=1&c=2",
        f"bytes: {len(body)}",
    ]
    assert saved.read_bytes() == body
    assert [asked.path for asked in origin.asked] == ["/a?b=1&c=2"]


def test_get_gives_a_sites_own_status_and_no_content_type_when_it_sent_none(
    proxy: StandInProxy, fake: FakeTime, origin: Origin, tmp_path: Path
) -> None:
    saved = tmp_path / "page"
    with front(proxy, fake) as running:
        done = get("http://origin.test/missing", saved, running.address)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[:2] == ["status: 404", "content-type: text/plain"]
    assert saved.read_bytes() == b"no such page"
    origin.routes["/bare"] = (200, [], b"bare")
    with front(proxy, fake) as running:
        done = get("http://origin.test/bare", saved, running.address)
    assert done.stdout.splitlines()[1] == "content-type:"


def test_get_says_the_fronts_refusal_and_writes_nothing(
    proxy: StandInProxy, fake: FakeTime, tmp_path: Path
) -> None:
    saved = tmp_path / "page"
    with front(proxy, fake) as running:
        done = get("http://nowhere.test/", saved, running.address)
        bad = get("ftp://nowhere.test/", saved, running.address)
    assert (done.returncode, done.stdout, done.stderr) == (1, "", f"refused: {agent_fetch.PROXY_REFUSED}\n")
    assert (bad.returncode, bad.stdout, bad.stderr) == (1, "", f"refused: {agent_fetch.BAD_ADDRESS}\n")
    assert not saved.exists()


def test_get_refuses_an_address_that_isnt_text_as_the_front_would(tmp_path: Path) -> None:
    # An argument that isn't UTF-8 reaches Python with a surrogate in it, which can't be sent on.
    done = get("http://origin.test/\udcff", tmp_path / "page", f"http://127.0.0.1:{free_port()}")
    assert (done.returncode, done.stdout, done.stderr) == (1, "", f"refused: {agent_fetch.BAD_ADDRESS}\n")
    assert not (tmp_path / "page").exists()


def test_get_with_no_front_listening_says_so_in_one_line(tmp_path: Path) -> None:
    port = free_port()
    done = get("http://origin.test/", tmp_path / "page", f"http://127.0.0.1:{port}")
    assert done.returncode == 2
    assert done.stdout == ""
    assert len(done.stderr.splitlines()) == 1
    assert not (tmp_path / "page").exists()


@pytest.mark.parametrize(
    "front_url",
    [
        None,
        "",
        "http://localhost:4000",
        "https://127.0.0.1:4000",
        "http://127.0.0.1:4000/",
        "http://127.0.0.1",
        "http://127.0.0.1:0",
        "http://127.0.0.1:99999",
        "http://127.0.0.2:4000",
        "http://127.0.0.1:4000\n",
    ],
)
def test_get_takes_the_front_at_127_0_0_1_alone(tmp_path: Path, front_url: str | None) -> None:
    done = get("http://origin.test/", tmp_path / "page", front_url)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.splitlines() == ["AGENT_FETCH_URL isn't the fetcher's address, http://127.0.0.1:PORT."]


def test_the_front_starts_and_signals_no_process() -> None:
    """It runs on the runner's side with no process of its own to start, and connects to the proxy and
    to the front alone."""
    assert assert_starts_and_signals_no_other(SCRIPT.read_text(), []) == []
