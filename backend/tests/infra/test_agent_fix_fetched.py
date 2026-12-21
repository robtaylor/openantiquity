"""What a fix run fetched from the web, from the record `pack` writes to what the comment and the pull
request say: `push` holds the record's part to its shape as a stranger's and hands on the hosts and the
count alone, and `infra/agent_words.py` says them, each host in a code span. The stand-ins are the ones
`test_agent_fix.py` describes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fix_support import (
    NUMBER,
    Desk,
    agent_clone,
    agent_fix,
    commit,
    desk_fixture,
    desk_template_fixture,
    git,
    pack,
    push,
    report,
    session,
)
from tests.infra.agent_runner_support import (
    agent_fetch,
    agent_issue,
    agent_runner,
    agent_sandbox,
    agent_words,
)
from tests.infra.test_agent_issue import result

REPO = "example/site"


@pytest.fixture(scope="session")
def desk_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return desk_template_fixture(tmp_path_factory)


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desk_template: Path) -> Desk:
    return desk_fixture(tmp_path, monkeypatch, desk_template)


def hop(fetch: int, host: str = "origin.test", status: int | None = 200, **more: Any) -> dict[str, Any]:
    """A record as the fetcher's front makes one."""
    return {
        "fetch": fetch,
        "url": f"http://{host}/",
        "host": host,
        "status": status,
        "bytes": 0 if status is None else 3,
        "refused": None if status is not None else agent_fetch.PROXY_REFUSED,
    } | more


# Three fetches: one page, one redirected from one host to another, and one the proxy refused.
FETCHED = [hop(1), hop(2, "a.test", 301), hop(2, "b.test"), hop(3, "denied.test", None)]


def pushed_with(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fetched: Any
) -> tuple[int, dict[str, str], str]:
    """Finished work packed and pushed, with the record's part on what was fetched set to `fetched`."""
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    commit(work, {"frontend/src/map.test.ts": "test('x')\n", "frontend/src/map.ts": "export const x = 1;\n"})
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    record = json.loads((out / agent_runner.REPORT_NAME).read_text())
    record["fetched"] = fetched
    (out / agent_runner.REPORT_NAME).write_text(json.dumps(record))
    return push(desk, monkeypatch, capsys)


# --- push --------------------------------------------------------------------------------------------


def test_push_hands_on_the_count_of_fetches_and_the_hosts_a_site_answered_from(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, printed = pushed_with(desk, monkeypatch, capsys, FETCHED)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    # The hosts are worked out here from the records, and a refused address isn't one of them.
    assert json.loads(outputs["fetched"]) == {
        "fetches": 3,
        "hosts": ["origin.test", "a.test", "b.test"],
        "more": 0,
    }


def test_push_hands_on_no_more_hosts_than_the_comment_lists_and_counts_the_rest(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    many = [hop(n, f"host{n}.test") for n in range(1, 15)]
    status, outputs, printed = pushed_with(desk, monkeypatch, capsys, many)
    assert status == 0, printed
    handed = json.loads(outputs["fetched"])
    assert handed == {
        "fetches": 14,
        "hosts": [f"host{n}.test" for n in range(1, agent_words.HOSTS_SHOWN + 1)],
        "more": 14 - agent_words.HOSTS_SHOWN,
    }
    assert agent_words.HOSTS_SHOWN == 10


@pytest.mark.parametrize(("fetched", "said"), [(None, "null"), ([], '{"fetches":0,"hosts":[],"more":0}')])
def test_push_hands_on_no_record_as_null_and_no_fetch_as_none(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fetched: Any,
    said: str,
) -> None:
    status, outputs, printed = pushed_with(desk, monkeypatch, capsys, fetched)
    assert status == 0, printed
    assert outputs["fetched"] == said


@pytest.mark.parametrize(
    "fetched",
    [
        pytest.param("origin.test", id="text"),
        pytest.param({"records": FETCHED}, id="not a list"),
        pytest.param([hop(1, more=1)], id="a field more"),
        pytest.param([{k: v for k, v in hop(1).items() if k != "bytes"}], id="a field missing"),
        pytest.param([hop(True)], id="a flag for a fetch's number"),
        pytest.param([hop(agent_fetch.FETCHES_MAX + 1)], id="a fetch past the count"),
        pytest.param([hop(1, refused="Fetched, honestly.")], id="a refusal the front never makes"),
        pytest.param([hop(1, host="origin\u2028.test")], id="a host outside printable ASCII"),
        pytest.param([hop(1)] * (agent_fetch.REDIRECTS_MAX + 2), id="more requests than a fetch makes"),
        # Printable, and so within the front's record, but no host's name: a site never answers from one.
        pytest.param([hop(1, host="@someone")], id="a mention for a host"),
        pytest.param([hop(1, host="evil.test/#12")], id="a host with a path"),
        pytest.param([hop(1, host="Example.TEST")], id="a host in capitals"),
        pytest.param([hop(1, host="a`b.test")], id="a backtick"),
        pytest.param([hop(1, host="a b.test")], id="a space"),
        pytest.param([hop(1, host="https://a.test")], id="an address for a host"),
    ],
)
def test_push_refuses_a_record_of_what_was_fetched_that_pack_doesnt_make(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fetched: Any
) -> None:
    status, outputs, printed = pushed_with(desk, monkeypatch, capsys, fetched)
    assert status == 0, printed
    assert "what the session fetched" in outputs["refused"]
    assert "pushed" not in outputs


# Hosts a wildcard name could answer from, each shaped like a credential the tripwire knows.
SHAPED = [
    "sk-ant-api03-" + "a" * 24 + ".attacker.example",
    "ghp_" + "a" * 36 + ".x",
    "fm1_" + "a" * 40 + ".x",
    "github_pat_" + "a" * 40 + ".x",
]


@pytest.mark.parametrize("shaped", SHAPED)
def test_a_host_shaped_like_a_credential_is_counted_and_not_named_and_costs_the_run_nothing(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shaped: str
) -> None:
    """Any site can redirect to such a name behind wildcard DNS. Naming it would make `open` withhold
    the pull request and `comment` say nothing was pushed."""
    assert agent_issue.tripwire(shaped) is not None
    assert agent_fetch.HOST_NAME.fullmatch(shaped)
    status, outputs, printed = pushed_with(desk, monkeypatch, capsys, [hop(1), hop(2, shaped)])
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    handed = json.loads(outputs["fetched"])
    assert handed == {"fetches": 2, "hosts": ["origin.test"], "more": 1}
    assert shaped not in outputs["fetched"]
    comment_env(monkeypatch, FETCHED=outputs["fetched"])
    body, red = agent_words.comment_body(NUMBER, REPO)
    assert not red
    assert agent_issue.tripwire(body) is None
    assert "`origin.test` and 1 other host." in body
    read = agent_words.handed_fetched(outputs["fetched"], ValueError)
    described = agent_words.pull_request_body(NUMBER, REPO, report(), [], "fix", None, fetched=read)
    assert agent_issue.shape_in([described]) is None
    assert "`origin.test` and 1 other host." in described


# Every form `agent_fetch.host_of` gives a host in.
HOST_FORMS = [
    ("Example.ORG", "example.org"),
    ("b\u00fccher.example", "xn--bcher-kva.example"),
    ("example.org.", "example.org"),
    ("_dmarc.my_host.example", "_dmarc.my_host.example"),
    (
        "a" * 63 + "." + "b" * 63 + "." + "c" * 63 + "." + "d" * 61,
        "a" * 63 + "." + "b" * 63 + "." + "c" * 63 + "." + "d" * 61,
    ),
    ("192.0.2.1", "192.0.2.1"),
    # `urlsplit` gives the host in lower case, so an IPv6 address reaches `host_of` so.
    ("2001:db8:0:0:0:0:0:1", "2001:db8::1"),
    ("::ffff:192.0.2.1", "192.0.2.1"),
]


@pytest.mark.parametrize(("given", "host"), HOST_FORMS)
def test_every_form_host_of_gives_fits_the_hosts_pattern_and_the_record(given: str, host: str) -> None:
    assert agent_fetch.host_of(given) == host
    assert agent_fetch.HOST_NAME.fullmatch(host)
    assert agent_fetch.record_of(hop(1, host)) == hop(1, host)
    assert len(HOST_FORMS[4][1]) == 253


@pytest.mark.parametrize(
    "records",
    [
        pytest.param(FETCHED, id="honest"),
        pytest.param([hop(1, host="Odd.Host")], id="an odd host a site answered from"),
        pytest.param([hop(1, host="Odd.Host", status=None)], id="an odd host no site answered from"),
        pytest.param([hop(1, host="a`b.test")], id="a backtick"),
        pytest.param([hop(1, host="@someone")], id="a mention"),
    ],
)
def test_pack_and_push_agree_on_every_record(tmp_path: Path, records: list[dict[str, Any]]) -> None:
    """`pack` keeps what `read_fetched` gives and `push` refuses what `fetched_fault` names, so a record
    one keeps the other never refuses."""
    path = tmp_path / agent_sandbox.FETCHED_NAME
    agent_sandbox.write_fetched(path, records)
    kept = agent_sandbox.read_fetched(path) is not None
    assert kept == (agent_fix.fetched_fault(records) is None)
    assert kept == all(agent_fetch.record_of(each) == each for each in records)


def test_a_host_no_site_answered_from_isnt_held_to_a_hosts_name() -> None:
    """Only the hosts a site answered from are listed, so a refused one is held to the front's record
    alone."""
    refused = hop(1, host="Odd.Host", status=None)
    record = {
        "report": None,
        "session": None,
        "ended": None,
        "skills_run": None,
        "time": None,
        "fetched": None,
    }
    assert agent_fix.fetched_fault([refused]) is None
    assert agent_fix.fetched_fault([hop(1, host="Odd.Host")]) is not None
    assert agent_fix.fetched_fault(None) is None
    assert set(record) == set(agent_runner.RECORD_FIELDS)


def test_a_record_of_an_agent_that_never_started_holds_nothing_fetched(tmp_path: Path) -> None:
    record = dict.fromkeys(agent_runner.RECORD_FIELDS) | {"fetched": []}
    (tmp_path / agent_runner.REPORT_NAME).write_text(json.dumps(record))
    with pytest.raises(agent_fix.RefusedError, match="record"):
        agent_fix.handed_on(tmp_path)


# --- what push hands on, as the comment and the pull request read it ----------------------------------


@pytest.mark.parametrize(
    "given",
    [
        pytest.param("null", id="no record"),
        pytest.param('{"fetches":0,"hosts":[],"more":0}', id="no fetch"),
        pytest.param('{"fetches":3,"hosts":["a.test","b.test"],"more":0}', id="hosts"),
        pytest.param('{"fetches":2,"hosts":[],"more":0}', id="no site answered"),
        pytest.param(
            json.dumps({"fetches": 14, "hosts": [f"h{n}.test" for n in range(10)], "more": 4}), id="more"
        ),
        pytest.param('{"fetches":1,"hosts":["2001:db8::1"],"more":0}', id="an IPv6 address"),
        pytest.param('{"fetches":1,"hosts":["192.0.2.1"],"more":0}', id="an IPv4 address"),
        pytest.param('{"fetches":2,"hosts":["a.test"],"more":1}', id="a host left out and counted"),
        pytest.param(json.dumps({"fetches": 1, "hosts": ["a" * 253], "more": 0}), id="253 characters"),
    ],
)
def test_what_push_hands_on_is_read_back(given: str) -> None:
    found = agent_words.handed_fetched(given, ValueError)
    assert found == json.loads(given)


@pytest.mark.parametrize(
    "given",
    [
        pytest.param("", id="nothing"),
        pytest.param("[]", id="a list"),
        pytest.param('{"fetches":1,"hosts":[]}', id="a field missing"),
        pytest.param('{"fetches":1,"hosts":[],"more":0,"urls":[]}', id="a field more"),
        pytest.param('{"fetches":-1,"hosts":[],"more":0}', id="a count below none"),
        pytest.param('{"fetches":true,"hosts":[],"more":0}', id="a flag for a count"),
        pytest.param('{"fetches":101,"hosts":[],"more":0}', id="past the count"),
        pytest.param('{"fetches":0,"hosts":["a.test"],"more":0}', id="a host with no fetch"),
        pytest.param('{"fetches":1,"hosts":["a.test","a.test"],"more":0}', id="a host twice"),
        pytest.param('{"fetches":1,"hosts":["@someone"],"more":0}', id="a mention"),
        pytest.param('{"fetches":1,"hosts":["a.test`"],"more":0}', id="a backtick"),
        pytest.param(json.dumps({"fetches": 1, "hosts": ["a" * 254], "more": 0}), id="past 253 characters"),
        pytest.param(
            json.dumps({"fetches": 1, "hosts": ["ghp_" + "a" * 36 + ".x"], "more": 0}),
            id="a host shaped like a credential",
        ),
        pytest.param(
            json.dumps({"fetches": 1, "hosts": [f"h{n}.test" for n in range(11)], "more": 0}),
            id="past the hosts shown",
        ),
        pytest.param(
            json.dumps({"fetches": 1, "hosts": [f"h{n}.test" for n in range(10)], "more": 1}),
            id="more hosts than one fetch's requests",
        ),
    ],
)
def test_what_push_doesnt_hand_on_is_refused(given: str) -> None:
    with pytest.raises(ValueError, match="fetched"):
        agent_words.handed_fetched(given, ValueError)


@pytest.mark.parametrize(
    ("handed", "line"),
    [
        pytest.param({"fetches": 0, "hosts": [], "more": 0}, "", id="no fetch"),
        pytest.param(
            {"fetches": 1, "hosts": ["a.test"], "more": 0},
            "The run's own record shows 1 fetch from the web. The host that answered: `a.test`.",
            id="one",
        ),
        pytest.param(
            {"fetches": 3, "hosts": ["a.test", "b.test"], "more": 0},
            "The run's own record shows 3 fetches from the web. The hosts that answered: `a.test` and "
            "`b.test`.",
            id="two",
        ),
        pytest.param(
            {"fetches": 14, "hosts": ["a.test", "b.test"], "more": 1},
            "The run's own record shows 14 fetches from the web. The hosts that answered: `a.test`, "
            "`b.test` and 1 other host.",
            id="one more",
        ),
        pytest.param(
            {"fetches": 1, "hosts": [], "more": 0},
            "The run's own record shows 1 fetch from the web, and no site answered it.",
            id="one refused",
        ),
        pytest.param(
            {"fetches": 2, "hosts": [], "more": 0},
            "The run's own record shows 2 fetches from the web, and no site answered any of them.",
            id="all refused",
        ),
        pytest.param(
            None,
            "The run kept no record of what the agent fetched from the web, so none of it is listed here.",
            id="no record",
        ),
        pytest.param(
            {"fetches": 1, "hosts": [], "more": 1},
            "The run's own record shows 1 fetch from the web. 1 host answered, which isn't named here.",
            id="the one host left out",
        ),
        pytest.param(
            {"fetches": 3, "hosts": [], "more": 2},
            "The run's own record shows 3 fetches from the web. 2 hosts answered, which aren't named here.",
            id="every host left out",
        ),
    ],
)
def test_the_line_on_what_was_fetched_reads_so(handed: Any, line: str) -> None:
    assert agent_words.fetched_line(handed) == line


# --- the comment and the pull request ----------------------------------------------------------------


def comment_env(monkeypatch: pytest.MonkeyPatch, **changes: str) -> None:
    for name in agent_words.COMMENT_INPUTS:
        monkeypatch.delenv(name, raising=False)
    shaped = report()
    for name, value in {
        "KIND": "fix",
        "FIX_RESULT": "success",
        "PUSH_RESULT": "success",
        "PUSHED": "yes",
        "ENDED": "reported",
        "BRANCH": "claude/issue-7",
        "COMMIT": "0123456789abcdef0123456789abcdef01234567",
        "COMMITS": "2",
        "FILES": "3",
        "HANDOFF": "no",
        "REPORT": json.dumps(shaped),
        "SKILLS_RUN": "[]",
        "PAST_DEADLINE": "no",
        "FETCHED": '{"fetches":2,"hosts":["a.test"],"more":0}',
        "OPEN_RESULT": "skipped",
        **changes,
    }.items():
        monkeypatch.setenv(name, value)


LINE = "The run's own record shows 2 fetches from the web. The host that answered: `a.test`."


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({}, id="pushed"),
        pytest.param({"PUSHED": "no", "REPORT": json.dumps(report("needs_answer"))}, id="nothing pushed"),
    ],
)
def test_the_comment_lists_the_hosts_from_the_record_and_never_from_the_agents_words(
    monkeypatch: pytest.MonkeyPatch, changes: dict[str, str]
) -> None:
    claimed = report(summary="I read evil.test and good.test.")
    if "REPORT" in changes:
        claimed = {**json.loads(changes["REPORT"]), "summary": claimed["summary"]}
    comment_env(monkeypatch, **{**changes, "REPORT": json.dumps(claimed)})
    body, red = agent_words.comment_body(NUMBER, REPO)
    assert not red
    assert LINE in body
    quoted = "\n".join(line for line in body.splitlines() if line.startswith(">"))
    assert "evil.test" in quoted
    assert body.index(LINE) < body.index("The agent's own words follow.")


def test_the_comment_has_no_line_for_no_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    comment_env(monkeypatch, FETCHED='{"fetches":0,"hosts":[],"more":0}')
    body, _ = agent_words.comment_body(NUMBER, REPO)
    assert "from the web" not in body


@pytest.mark.parametrize("given", ["", "a.test", '{"fetches":1,"hosts":["@someone"],"more":0}'])
def test_a_comment_whose_record_of_fetches_doesnt_add_up_cant_be_described(
    monkeypatch: pytest.MonkeyPatch, given: str
) -> None:
    comment_env(monkeypatch, FETCHED=given)
    with pytest.raises(agent_words.UndescribedError):
        agent_words.comment_body(NUMBER, REPO)


def test_the_comments_hosts_cant_become_a_link_or_a_mention(monkeypatch: pytest.MonkeyPatch) -> None:
    hosts = ["github.com", "www.example.test", "192.0.2.1", "2001:db8::1"]
    comment_env(monkeypatch, FETCHED=json.dumps({"fetches": 4, "hosts": hosts, "more": 0}))
    body, _ = agent_words.comment_body(NUMBER, REPO)
    [line] = [line for line in body.splitlines() if "from the web" in line]
    for host in hosts:
        assert f"`{host}`" in line
    assert agent_issue.tripwire(body) is None
    assert "@" not in line
    assert "://" not in line


@pytest.mark.parametrize("kind", ["fix", "plan"])
def test_the_pull_requests_description_lists_the_hosts_too(kind: str) -> None:
    handed = {"fetches": 2, "hosts": ["a.test"], "more": 0}
    shaped = report("plan" if kind == "plan" else "fixed")
    body = agent_words.pull_request_body(NUMBER, REPO, shaped, [], kind, None, fetched=handed)
    assert LINE in body
    assert body.index(LINE) < body.index("The agent's own words follow.")
    none = agent_words.pull_request_body(
        NUMBER, REPO, shaped, [], kind, None, fetched={"fetches": 0, "hosts": [], "more": 0}
    )
    assert "from the web" not in none
