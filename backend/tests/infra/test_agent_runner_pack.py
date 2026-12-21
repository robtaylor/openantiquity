"""`infra/agent_runner.py pack` and its reading of the session's log, through the stand-ins
`test_agent_runner.py` describes.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_runner_support import (
    FIX_SKILLS,
    FIX_TOOLS,
    PY,
    SHA,
    agent_rules,
    agent_runner,
    agent_sandbox,
    agent_time,
    answer,
    call,
    denied,
    fix_init,
    git,
    home_fixture,
    lines,
    machine_fixture,
    run,
    step_seconds,
    units_seconds,
)
from tests.infra.support import (
    LocalMachine,
    init,
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return home_fixture(tmp_path)


@pytest.fixture
def machine(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalMachine]:
    yield from machine_fixture(home, tmp_path, monkeypatch)


# --- reading the session's log --------------------------------------------------------------------


def test_the_log_is_read_in_one_pass_for_its_inits_its_results_and_each_tools_results() -> None:
    use = {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "x"}}
    other = {"type": "tool_use", "id": "toolu_2", "name": "Read", "input": {}}
    log = agent_runner.read_log(
        lines(
            fix_init(),
            b"not json",
            b"[1, 2]",
            b"\xff\xfe",
            {"type": "assistant", "message": {"content": [use, other]}},
            {
                "type": "user",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "a"}]},
            },
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_2",
                            "content": [{"type": "text", "text": "b"}],
                        }
                    ]
                },
            },
            {"type": "result", "subtype": "error_max_turns"},
            {"type": "result", "subtype": "success", "structured_output": {"outcome": "fixed"}},
        )
    )
    assert log.count == 6
    assert log.inits == [fix_init()]
    assert [result["subtype"] for result in log.results] == ["error_max_turns", "success"]
    assert log.report == {"outcome": "fixed"}
    assert log.outputs == [("toolu_1", "a"), ("toolu_2", "b")]


def test_an_empty_log_has_no_session() -> None:
    log = agent_runner.read_log(b"")
    assert (log.count, log.inits, log.results, log.report) == (0, [], [], None)
    assert agent_runner.session_of(log) is None


def test_a_log_with_neither_an_init_nor_a_result_has_no_session() -> None:
    # A session that never started is never handed on shaped as a refusal.
    log = agent_runner.read_log(lines({"type": "assistant", "message": {"content": []}}, {"type": "user"}))
    assert log.count == 2
    assert agent_runner.session_of(log) is None


def test_the_sessions_set_up_is_read_from_its_one_init() -> None:
    one = agent_runner.read_log(lines(fix_init(extra="x")))
    assert agent_runner.session_of(one) == {
        "tools": FIX_TOOLS,
        "mcp_servers": [],
        "permissionMode": "default",
        "skills": FIX_SKILLS,
    }
    two = agent_runner.read_log(lines(init(), init()))
    assert agent_runner.session_of(two) == agent_runner.NO_ONE_INIT
    assert set(agent_runner.NO_ONE_INIT) == {"tools", "mcp_servers", "permissionMode", "skills"}
    assert set(agent_runner.NO_ONE_INIT.values()) == {None}
    none = agent_runner.read_log(lines({"type": "result"}))
    assert agent_runner.session_of(none) == agent_runner.NO_ONE_INIT


# --- which of the two skills ran ------------------------------------------------------------------


def skill_call(use: str, skill: Any, parent: str | None = None, **more: Any) -> dict[str, Any]:
    """An assistant message calling the Skill tool, the session's own or, with `parent`, a sub-agent's."""
    return call(use, "Skill", {"skill": skill, **more}, parent)


def test_a_call_ran_when_a_result_that_isnt_an_error_answered_it_and_no_result_lists_it_as_denied() -> None:
    results = [denied("toolu_d"), {"type": "result", "permission_denials": "not a list"}]
    assert agent_rules.ran_uses({"toolu_a", "toolu_d"}, results) == {"toolu_a"}
    assert agent_rules.ran_uses(set(), results) == set()


SUB_AGENT = {
    "type": "assistant",
    "message": {"content": [{"type": "tool_use", "id": "toolu_a", "name": "Agent", "input": {}}]},
}
# What the spike saw: `simplify` launched in the session, and `code-review` run as a fork by a sub-agent.
BOTH_RAN = [
    skill_call("toolu_s", "simplify"),
    answer("toolu_s", "Launching skill: simplify"),
    SUB_AGENT,
    skill_call("toolu_r", "code-review", parent="toolu_a", args="medium"),
    answer("toolu_r", "Skill code-review completed (forked execution).", parent="toolu_a"),
    answer("toolu_a", "Findings."),
]


@pytest.mark.parametrize(
    ("messages", "ran"),
    [
        pytest.param(BOTH_RAN, ["simplify", "code-review"], id="the session's and a sub-agent's"),
        pytest.param(list(reversed(BOTH_RAN)), ["simplify", "code-review"], id="in the order SKILLS gives"),
        pytest.param(
            [skill_call("toolu_r", "code-review"), answer("toolu_r", "done")],
            ["code-review"],
            id="a review the session called itself",
        ),
        pytest.param(
            [*BOTH_RAN, skill_call("toolu_s2", "simplify"), answer("toolu_s2", "Launching skill: simplify")],
            ["simplify", "code-review"],
            id="a skill called twice is named once",
        ),
        pytest.param(
            [skill_call("toolu_s", "/simplify"), answer("toolu_s", "Launching skill: simplify")],
            ["simplify"],
            id="a name given with its slash",
        ),
        pytest.param([skill_call("toolu_s", "simplify")], [], id="a call with no result"),
        pytest.param(
            [
                skill_call("toolu_s", "simplify"),
                answer("toolu_s", "Launching skill: simplify", is_error=True),
            ],
            [],
            id="a result that is an error",
        ),
        pytest.param(
            [
                skill_call("toolu_r", "code-review", parent="toolu_a"),
                answer("toolu_r", "Skill execution blocked by permission rules", "toolu_a", is_error=True),
            ],
            [],
            id="a sub-agent's call that was blocked",
        ),
        pytest.param(
            [
                skill_call("toolu_s", "simplify"),
                answer("toolu_s", "Launching skill: simplify"),
                denied("toolu_s"),
            ],
            [],
            id="a call the result message says was denied",
        ),
        pytest.param(
            [skill_call("toolu_d", "dataviz"), answer("toolu_d", "Launching skill: dataviz")],
            [],
            id="another skill",
        ),
        pytest.param(
            [skill_call("toolu_s", ["simplify"]), answer("toolu_s", "Launching skill: simplify")],
            [],
            id="a name that isn't text",
        ),
        pytest.param(
            [
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {
                                "type": "tool_use",
                                "id": "toolu_b",
                                "name": "Bash",
                                "input": {"skill": "simplify"},
                            }
                        ]
                    },
                },
                answer("toolu_b", "Launching skill: simplify"),
            ],
            [],
            id="another tool's call",
        ),
        pytest.param(
            [
                {
                    "type": "assistant",
                    "message": {
                        "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "simplify"}}]
                    },
                },
                {"type": "user", "message": {"content": [{"type": "tool_result", "content": "Launching"}]}},
            ],
            [],
            id="a call and a result with no id",
        ),
        pytest.param(
            [
                answer("toolu_s", "Launching skill: simplify"),
                {"type": "user", "message": {"content": "simplify"}},
            ],
            [],
            id="a result with no call",
        ),
        pytest.param([], [], id="an empty log"),
    ],
)
def test_the_log_says_which_of_the_two_skills_ran_by_its_calls_and_their_results(
    messages: list[Any], ran: list[str]
) -> None:
    """A skill ran when a call of it, the session's own or a sub-agent's, has a result that is neither an
    error nor one the result message names as denied. The agent's words are never read for it."""
    log = agent_runner.read_log(lines(fix_init(), *messages))
    assert log.skills_run == ran


# --- pack -----------------------------------------------------------------------------------------


def make_work(home: Path) -> str:
    """The agent's clone in its home, at a first commit. Gives that commit."""
    work = home / "work"
    git(home, "init", "-q", "-b", "main", str(work))
    (work / "a.txt").write_text("a\n")
    git(work, "add", "a.txt")
    git(work, "commit", "-q", "-m", "Start")
    return git(work, "rev-parse", "HEAD")


def write_log(tmp_path: Path, messages: list[Any] | None, note: str | None = None) -> None:
    """The session's log, and the note `session` leaves when its unit returns, on the runner's side."""
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    folder.mkdir(parents=True, exist_ok=True)
    if messages is not None:
        (folder / "session.jsonl").write_text("".join(json.dumps(m) + "\n" for m in messages))
    if note is not None:
        (folder / "ended").write_text(note)


def out_of(tmp_path: Path) -> Path:
    return tmp_path / "runner-temp" / "agent-fix-out"


def record_of(tmp_path: Path) -> Any:
    return json.loads((out_of(tmp_path) / "report.json").read_text())


def test_pack_bundles_the_agents_commits_and_records_its_report(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha = make_work(home)
    work = home / "work"
    (work / "b.txt").write_text("b\n")
    git(work, "add", "b.txt")
    git(work, "commit", "-q", "-m", "More")
    report = {"outcome": "fixed", "summary": "Done.", "first_test": ""}
    write_log(
        tmp_path,
        [fix_init(), {"type": "result", "subtype": "success", "structured_output": report}],
        note="returned",
    )
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    out = out_of(tmp_path)
    assert sorted(path.name for path in out.iterdir()) == ["report.json", "work.bundle"]
    assert (
        git(work, "bundle", "list-heads", str(out / "work.bundle"))
        == f"{git(work, 'rev-parse', 'HEAD')} HEAD"
    )
    assert record_of(tmp_path) == {
        "report": report,
        "session": {"tools": FIX_TOOLS, "mcp_servers": [], "permissionMode": "default", "skills": FIX_SKILLS},
        "ended": "reported",
        "skills_run": [],
        "time": None,
        "fetched": None,
    }
    hooks = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]
    assert [each.argv[:7] for each in machine.units if each.argv[0] == "/usr/bin/git"] == [
        ["/usr/bin/git", "-C", str(work), *hooks],
        ["/usr/bin/git", "-C", str(work), *hooks],
    ]
    assert machine.units[-1].argv == [
        "/usr/bin/head",
        "-c",
        str(agent_runner.BUNDLE_MAX_BYTES + 1),
        f"{home}/work.bundle",
    ]
    for each in machine.units:
        assert set(agent_sandbox.NETWORK["closed"]) <= set(each.properties)
    # Writing the bundle and reading it back get the longer limit, and every other unit the short one.
    limits = {
        ("bundle" if "bundle" in each.argv else Path(each.argv[0]).name, prop.removeprefix("RuntimeMaxSec="))
        for each in machine.units
        for prop in each.properties
        if prop.startswith("RuntimeMaxSec=")
    }
    assert limits == {("test", "30"), ("git", "30"), ("bundle", "120"), ("head", "120")}


def test_pack_reads_no_more_of_the_bundle_than_one_byte_past_the_cap(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(agent_runner, "BUNDLE_MAX_BYTES", 50)
    sha = make_work(home)
    work = home / "work"
    (work / "b.txt").write_text("b\n" * 1000)
    git(work, "add", "b.txt")
    git(work, "commit", "-q", "-m", "More")
    write_log(tmp_path, [fix_init()])
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert (out_of(tmp_path) / "work.bundle").stat().st_size == 51


@pytest.mark.parametrize(
    ("messages", "session", "ended"),
    [
        pytest.param(None, None, None, id="no log"),
        pytest.param([], None, None, id="an empty log"),
        pytest.param(
            [{"type": "assistant", "message": {"content": []}}], None, None, id="no init, no result"
        ),
        pytest.param(
            [{"type": "result", "structured_output": {}}],
            agent_runner.NO_ONE_INIT,
            "limit",
            id="no init",
        ),
    ],
)
def test_pack_without_a_session_bundles_nothing(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    messages: Any,
    session: Any,
    ended: str | None,
) -> None:
    sha = make_work(home)
    (home / "work" / "b.txt").write_text("b\n")
    git(home / "work", "add", "b.txt")
    git(home / "work", "commit", "-q", "-m", "Committed by something other than a session")
    write_log(tmp_path, messages)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    # With no session to read the agent never started, and the record says so in all six.
    assert record_of(tmp_path) == {
        "report": None,
        "session": session,
        "ended": ended,
        "skills_run": None if session is None else [],
        "time": None,
        "fetched": None,
    }
    assert ("the agent never started" in printed) == (session is None)
    assert not (out_of(tmp_path) / "work.bundle").exists()


def test_pack_with_no_commit_to_start_from_records_that_the_agent_never_started(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    make_work(home)
    write_log(tmp_path, [fix_init()])
    monkeypatch.delenv("SHA", raising=False)
    status, printed = run(monkeypatch, capsys, ["pack"])
    assert status == 0, printed
    assert record_of(tmp_path) == {
        "report": None,
        "session": None,
        "ended": None,
        "skills_run": None,
        "time": None,
        "fetched": None,
    }
    assert "no commit to start from" in printed
    assert machine.units == []


def test_pack_with_no_user_agent_records_that_the_agent_never_started(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    machine.answers["/usr/bin/id -u agent"] = (1, "")
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=SHA)
    assert status == 0, printed
    assert record_of(tmp_path) == {
        "report": None,
        "session": None,
        "ended": None,
        "skills_run": None,
        "time": None,
        "fetched": None,
    }
    assert "There is no user agent" in printed
    assert machine.units == []


def test_pack_with_no_clone_records_that_the_agent_never_started(
    machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(tmp_path, [fix_init()])
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=SHA)
    assert status == 0, printed
    assert record_of(tmp_path) == {
        "report": None,
        "session": None,
        "ended": None,
        "skills_run": None,
        "time": None,
        "fetched": None,
    }
    assert "There is no clone" in printed
    assert len(machine.units) == 1


@pytest.mark.parametrize("count", ["", "3x", "-1", "\u0663", "1 2"])
def test_a_count_of_commits_that_isnt_digits_is_a_plain_error(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    count: str,
) -> None:
    (home / "work" / ".git").mkdir(parents=True)
    write_log(tmp_path, [fix_init()])
    script = tmp_path / "count.py"
    script.write_text(f"import sys\nsys.stdout.write({count!r})\n")
    machine.programs[agent_sandbox.GIT] = [PY, str(script)]
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=SHA)
    assert status == 1
    assert "isn't a count" in printed
    assert not (out_of(tmp_path) / "report.json").exists()


REPORT = {"outcome": "fixed", "summary": "Done.", "first_test": ""}
SUCCESS = {"type": "result", "subtype": "success", "is_error": False, "structured_output": REPORT}


@pytest.mark.parametrize(
    ("messages", "note", "ended"),
    [
        pytest.param([fix_init(), SUCCESS], "returned", "reported", id="reported"),
        pytest.param([fix_init(), SUCCESS], None, "reported", id="reported, step ended before it said"),
        pytest.param(
            [fix_init(), {**SUCCESS, "subtype": "error_max_turns"}],
            "returned",
            "error",
            id="a result that isn't a success",
        ),
        pytest.param(
            [fix_init(), {**SUCCESS, "is_error": True}],
            "returned",
            "error",
            id="a success that is an error",
        ),
        pytest.param(
            [fix_init(), {**SUCCESS, "structured_output": None}],
            "returned",
            "error",
            id="no report",
        ),
        pytest.param([fix_init(), fix_init(), SUCCESS], "returned", "error", id="two inits"),
        pytest.param([fix_init()], "returned", "error", id="no result"),
        pytest.param([fix_init()], "limit", "limit", id="ran out of time"),
        pytest.param([fix_init()], "fault", "error", id="a fault and no result"),
        pytest.param([fix_init(), SUCCESS], "fault", "error", id="a fault outranks a report"),
        pytest.param([fix_init()], None, "limit", id="step ended before it could say"),
        pytest.param(
            [fix_init(), {**SUCCESS, "subtype": "error_during_execution"}],
            "limit",
            "limit",
            id="ran out of time with a result",
        ),
    ],
)
def test_pack_records_how_the_session_ended_and_a_report_only_when_it_reported(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    messages: list[Any],
    note: str | None,
    ended: str,
) -> None:
    sha = make_work(home)
    write_log(tmp_path, messages, note)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    record = record_of(tmp_path)
    assert set(record) == {"report", "session", "ended", "skills_run", "time", "fetched"}
    assert record["ended"] == ended
    assert record["report"] == (REPORT if ended == "reported" else None)
    assert record["session"] is not None


@pytest.mark.parametrize(
    ("messages", "note", "ran"),
    [
        pytest.param([fix_init(), *BOTH_RAN, SUCCESS], "returned", ["simplify", "code-review"], id="both"),
        pytest.param([fix_init(), *BOTH_RAN[:2], SUCCESS], "returned", ["simplify"], id="no review"),
        pytest.param([fix_init(), *BOTH_RAN], "limit", ["simplify", "code-review"], id="at the time limit"),
        pytest.param([fix_init(), SUCCESS], "returned", [], id="neither"),
    ],
)
def test_pack_records_which_of_the_two_skills_the_log_shows_ran(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    messages: list[Any],
    note: str,
    ran: list[str],
) -> None:
    sha = make_work(home)
    write_log(tmp_path, messages, note)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert record_of(tmp_path)["skills_run"] == ran
    named = " and ".join(ran) or "neither"
    assert f"Of the two skills, the session's log shows {named} ran." in printed


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "agent"


def test_pack_records_and_shows_where_the_sessions_time_went_from_the_runners_times(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """From the made-up log `test_agent_time.py` reads, and the times a runner would have noted for it."""
    sha = make_work(home)
    write_log(tmp_path, None, "returned")
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    (folder / "session.jsonl").write_bytes((FIXTURES / "timed-session.jsonl").read_bytes())
    (folder / agent_time.TIMES_NAME).write_text((FIXTURES / "timed-session-times.json").read_text())
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    times = json.loads((FIXTURES / "timed-session-times.json").read_text())
    # The turns are the log's last result's, as `read_log` reads it.
    expected = agent_time.summary(
        (FIXTURES / "timed-session.jsonl").read_bytes(), times["seconds"], times["lines"], 17
    )
    assert record_of(tmp_path)["time"] == expected
    assert expected["seconds"] == 1200
    assert expected["turns"] == 17
    assert "\n".join(agent_time.shown(expected)) in printed
    for text in (
        "::error::",
        "##[error]",
        "secret",
        "tests -q",
        "backend",
        "example",
        "Ignore",
        "FOO",
        "check .",
    ):
        assert text not in printed, text
        assert text not in json.dumps(record_of(tmp_path)["time"]), text


@pytest.mark.parametrize("times", [None, "not json"], ids=["no times", "times that can't be read"])
def test_pack_without_the_runners_times_records_no_time_and_says_so(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    times: str | None,
) -> None:
    sha = make_work(home)
    write_log(tmp_path, [fix_init(), SUCCESS], "returned")
    if times is not None:
        (tmp_path / "runner-temp" / "agent-fix-session" / agent_time.TIMES_NAME).write_text(times)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert record_of(tmp_path)["time"] is None
    assert "There is no record of when the session's lines arrived, so none of its time." in printed


def test_pack_stops_a_unit_left_running_and_then_packs_the_work(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha = make_work(home)
    (home / "work" / "b.txt").write_text("b\n")
    git(home / "work", "add", "b.txt")
    git(home / "work", "commit", "-q", "-m", "More")
    write_log(tmp_path, [fix_init()])
    machine.lingering = ["agent-fix-77-3.service"]
    machine.left = ["4242"]
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert machine.stopped == ["agent-fix-77-3.service"]
    listing = [argv for argv in machine.calls if argv[:2] == [agent_sandbox.SYSTEMCTL, "list-units"]]
    assert listing == [
        [agent_sandbox.SYSTEMCTL, "list-units", "--all", "--plain", "--no-legend", "--full", "agent-fix-*"]
    ]
    first_unit = next(at for at, argv in enumerate(machine.calls) if argv[1:2] == [agent_sandbox.SYSTEMD_RUN])
    stop = machine.calls.index(
        [agent_sandbox.SUDO, agent_sandbox.SYSTEMCTL, "stop", "agent-fix-77-3.service"]
    )
    assert stop < first_unit
    assert record_of(tmp_path)["ended"] == "limit"
    assert (out_of(tmp_path) / "work.bundle").exists()
    # With a unit to stop, the wait for its processes and every unit of its own, `pack` fits its step.
    waits = agent_sandbox.STOP_WAIT_SECONDS + agent_runner.PACK_WAIT_SECONDS
    assert waits + units_seconds(machine) + 60 <= step_seconds("pack")


def test_pack_waits_for_a_process_that_goes_a_moment_after_its_unit_is_stopped(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha = make_work(home)
    write_log(tmp_path, [fix_init()])
    machine.lingering = ["agent-fix-77-3.service"]
    machine.left = ["4242"]
    machine.goes_after = 1
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert machine.left == []
    assert record_of(tmp_path)["ended"] == "limit"


def test_pack_raises_and_writes_no_record_when_a_process_of_the_agents_wont_go(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(agent_runner, "PACK_WAIT_SECONDS", 0.5)
    make_work(home)
    write_log(tmp_path, [fix_init()])
    machine.lingering = ["agent-fix-77-3.service"]
    machine.left = ["4242"]
    machine.goes_after = None
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=SHA)
    assert status == 1
    assert "still alive" in printed
    assert not (out_of(tmp_path) / "report.json").exists()
    assert machine.units == []


def test_pack_writes_no_record_when_the_agents_commits_cant_be_bundled(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A record with no bundle beside it would have `push` say the agent committed nothing."""
    sha = make_work(home)
    work = home / "work"
    (work / "b.txt").write_text("b\n")
    git(work, "add", "b.txt")
    git(work, "commit", "-q", "-m", "More")
    write_log(tmp_path, [fix_init(), SUCCESS], note="returned")
    # The bundle is read back with `head`, which fails here.
    script = tmp_path / "fails.py"
    script.write_text("import sys\nsys.exit(3)\n")
    machine.programs[agent_sandbox.HEAD] = [PY, str(script)]
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 1
    assert "head" in printed
    assert not (out_of(tmp_path) / "report.json").exists()


def test_pack_ignores_a_listed_name_that_isnt_one_of_its_units(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha = make_work(home)
    write_log(tmp_path, [fix_init()])
    machine.lingering = ["agent-fix-x.service", "##[error]odd"]
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert machine.stopped == []


@pytest.mark.parametrize(
    ("name", "made"),
    [
        pytest.param(
            "summary", lambda *_: {"seconds": -1, "in_tools": 0, "turns": None, "longest": []}, id="unfit"
        ),
        pytest.param("summary", None, id="summary raises"),
        pytest.param("read_times", None, id="reading raises"),
        pytest.param("shown", None, id="showing raises"),
    ],
)
def test_no_fault_in_the_sessions_time_costs_the_work_its_record(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    made: Any,
) -> None:
    def raises(*_: Any) -> Any:
        raise RuntimeError("::error::a fault with the session's text")

    sha = make_work(home)
    write_log(tmp_path, [fix_init(), SUCCESS], "returned")
    agent_time.write_times(
        tmp_path / "runner-temp" / "agent-fix-session" / agent_time.TIMES_NAME, 0, [1, 2], 3
    )
    monkeypatch.setattr(agent_time, name, made or raises)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    record = record_of(tmp_path)
    assert record["time"] is None
    assert record["ended"] == "reported"
    assert record["report"] == REPORT
    assert "The session's time couldn't be made into a record, so none of it is recorded." in printed
    assert "::error::" not in printed


def test_a_flood_of_lines_notes_no_more_times_than_the_cap_and_the_log_is_copied_whole(
    tmp_path: Path,
) -> None:
    import io
    import threading

    flood = b"\n" * (agent_time.TIMES_MAX + 5000) + b"the end\n"
    arrived: list[float] = []
    log = tmp_path / "log"
    with log.open("wb") as sink:
        agent_sandbox.drain(io.BytesIO(flood), sink, [], len(flood), threading.Event(), arrived)
    assert len(arrived) == agent_time.TIMES_MAX
    assert log.read_bytes() == flood


# --- what the session fetched -----------------------------------------------------------------------


def hop(fetch: int, host: str = "origin.test", status: int | None = 200, **more: Any) -> dict[str, Any]:
    """A record as the fetcher's front makes one."""
    return {
        "fetch": fetch,
        "url": f"http://{host}/",
        "host": host,
        "status": status,
        "bytes": 0 if status is None else 3,
        "refused": None if status is not None else agent_sandbox.agent_fetch.PROXY_REFUSED,
    } | more


FETCHED = [hop(1), hop(2, "a.test", 301), hop(2, "b.test"), hop(3, "denied.test", None)]


def write_fetched(tmp_path: Path, given: Any) -> None:
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / agent_sandbox.FETCHED_NAME).write_text(given if isinstance(given, str) else json.dumps(given))


def test_pack_records_what_the_session_fetched_and_says_how_much_in_numbers_alone(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha = make_work(home)
    write_log(tmp_path, [fix_init(), SUCCESS], "returned")
    write_fetched(tmp_path, FETCHED)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert record_of(tmp_path)["fetched"] == FETCHED
    said = "The fetcher's record holds 4 requests, for 3 fetches, with 3 hosts a site answered from."
    assert said in printed
    assert "origin.test" not in printed


def test_pack_records_no_fetch_as_an_empty_list(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sha = make_work(home)
    write_log(tmp_path, [fix_init(), SUCCESS], "returned")
    write_fetched(tmp_path, [])
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert record_of(tmp_path)["fetched"] == []
    assert "The fetcher's record holds no request." in printed


NO_FETCHED = "The record of what the session fetched couldn't be read, so none of it is recorded."


@pytest.mark.parametrize(
    "given",
    [
        pytest.param(None, id="no file"),
        pytest.param("not json", id="not JSON"),
        pytest.param({"records": FETCHED}, id="not a list"),
        pytest.param([hop(1, more=1)], id="a field more"),
        pytest.param([hop(0)], id="no fetch's number"),
        pytest.param([hop(1, refused="::error::x")], id="a refusal the front doesn't make"),
        pytest.param([hop(1)] * 7, id="more requests for one fetch than its redirects allow"),
        pytest.param([hop(n % 100 + 1) for n in range(601)], id="more records than the fetcher keeps"),
    ],
)
def test_no_fault_in_what_the_session_fetched_costs_the_work_its_record(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    given: Any,
) -> None:
    sha = make_work(home)
    write_log(tmp_path, [fix_init(), SUCCESS], "returned")
    if given is not None:
        write_fetched(tmp_path, given)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    record = record_of(tmp_path)
    assert record["fetched"] is None
    assert record["ended"] == "reported"
    assert record["report"] == REPORT
    assert printed.count(NO_FETCHED) == 1
    assert "::error::" not in printed


@pytest.mark.parametrize("name", ["read_fetched", "fetched_fits"])
def test_a_fault_reading_what_the_session_fetched_leaves_that_part_null(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    def raises(*_: Any) -> Any:
        raise RuntimeError("::error::a fault with a stranger's text")

    sha = make_work(home)
    write_log(tmp_path, [fix_init(), SUCCESS], "returned")
    write_fetched(tmp_path, FETCHED)
    monkeypatch.setattr(agent_sandbox, name, raises)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=sha)
    assert status == 0, printed
    assert record_of(tmp_path)["fetched"] is None
    assert record_of(tmp_path)["report"] == REPORT
    assert printed.count(NO_FETCHED) == 1
    assert "::error::" not in printed


def test_pack_records_nothing_fetched_for_an_agent_that_never_started(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    make_work(home)
    write_log(tmp_path, [])
    write_fetched(tmp_path, FETCHED)
    status, printed = run(monkeypatch, capsys, ["pack"], SHA=SHA)
    assert status == 0, printed
    assert record_of(tmp_path)["fetched"] is None
