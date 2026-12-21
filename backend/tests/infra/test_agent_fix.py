"""`infra/agent_fix.py` briefs the fix run's agent, packs its work, checks and pushes it, and reports.

The checks in `push` run against real git repositories made in `tmp_path`: a bare
repository stands in for GitHub, a clone of it for the checkout the agent worked
in, and another clone for the push job's checkout of `main`. `pack` makes the
bundle and the record of the session the way the fix job does, and the test then
copies them where the push job's download puts them, with its units run here by
`support.local_machine`. Most tests call the script's `main` in this process.
`gh` is the stand-in that `test_agent_issue.py` uses, a real program on `PATH`.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fix_support import (
    BRANCH,
    HANDOFF,
    Desk,
    agent_clone,
    agent_fix,
    agent_runner,
    assert_nothing_pushed,
    commit,
    desk_fixture,
    desk_template_fixture,
    gh_fixture,
    git,
    one_plan,
    pack,
    push,
    report,
    run,
    session,
    work_and_push,
)
from tests.infra.agent_runner_support import (
    FIX_SKILLS,
    FIX_TOOLS,
    SHA,
    agent_issue,
    agent_rules,
    agent_sandbox,
    agent_time,
)
from tests.infra.gh_stand_in import Gh
from tests.infra.test_agent_issue import labelled, result
from tests.infra.test_agent_runner_pack import BOTH_RAN


@pytest.fixture(scope="session")
def desk_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return desk_template_fixture(tmp_path_factory)


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desk_template: Path) -> Desk:
    return desk_fixture(tmp_path, monkeypatch, desk_template)


@pytest.fixture
def gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    return gh_fixture(tmp_path, monkeypatch)


LABELLED_AT = "2026-12-06T10:00:00Z"


# --- git ------------------------------------------------------------------------------------------


def one_fix(work: Path) -> None:
    commit(work, {"frontend/src/map.test.ts": "test('waits for the style')\n"}, "Add a failing test")
    commit(work, {"frontend/src/map.ts": "export const map = 2;\n"}, "Wait for the style")


# --- branch ---------------------------------------------------------------------------------------


def branch_outputs(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str = "fix",
    status: int = 0,
) -> dict[str, str]:
    """Run `branch` for a run of `kind`, check it ended with `status`, and give what it wrote to
    `$GITHUB_OUTPUT`, which is all it wrote there."""
    if desk.output.exists():
        desk.output.unlink()
    done, out, err = run(monkeypatch, capsys, ["branch", "--remote", str(desk.origin)], KIND=kind)
    assert done == status, err
    outputs = desk.outputs()
    if status == 0:
        assert out == f"The agent works on {outputs['ref']} at {outputs['sha']}.\n"
    return outputs


def test_the_branch_is_main_until_the_issue_has_one_and_its_commit_is_githubs(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main = git(desk.origin, "rev-parse", "main")
    assert branch_outputs(desk, monkeypatch, capsys) == {"ref": "main", "sha": main}
    seed = desk.root / "seed"
    mine = commit(seed, {"x.txt": "x\n"})
    git(seed, "push", "-q", str(desk.origin), f"HEAD:refs/heads/{BRANCH}")
    assert branch_outputs(desk, monkeypatch, capsys) == {"ref": BRANCH, "sha": mine}


def test_another_issues_branch_isnt_this_ones(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    git(desk.root / "seed", "push", "-q", str(desk.origin), "main:refs/heads/claude/issue-70")
    assert branch_outputs(desk, monkeypatch, capsys)["ref"] == "main"


def test_there_is_no_branch_without_an_issue(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GITHUB_EVENT_PATH")
    status, _, _ = run(monkeypatch, capsys, ["branch", "--remote", str(desk.origin)])
    assert status == 1
    assert desk.outputs() == {}


def test_the_remote_is_githubs_copy_of_the_repository() -> None:
    assert agent_fix.github_remote("example/site") == "https://github.com/example/site.git"


# --- brief ----------------------------------------------------------------------------------------


def write_brief(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ref: str = "main",
    handoff: bool = False,
    kind: str = "fix",
    status: int = 0,
) -> tuple[str, dict[str, str], datetime, datetime]:
    """Write the brief for a run of `kind` on `ref`, check it ended with `status`, and give the brief,
    what it printed, and the times around it. A brief that fails gives nothing but the times."""
    (gh.folder / "events.json").write_text(json.dumps([labelled(LABELLED_AT, "agent:fix")]))
    (gh.folder / "comments.json").write_text("[]")
    monkeypatch.setenv("FAKE_GH_EVENTS", str(gh.folder / "events.json"))
    monkeypatch.setenv("FAKE_GH_COMMENTS", str(gh.folder / "comments.json"))
    if handoff:
        monkeypatch.setenv("FAKE_GH_CONTENTS", "yes")
    out = desk.root / "brief" / "issue.md"
    before = datetime.now(UTC).replace(microsecond=0)
    done, printed, err = run(monkeypatch, capsys, ["brief", "--out", str(out)], REF=ref, SHA=SHA, KIND=kind)
    after = datetime.now(UTC)
    assert done == status, err
    if status != 0:
        return "", {}, before, after
    return out.read_text(), brief_said(printed), before, after


def brief_said(printed: str) -> dict[str, str]:
    """What `brief` says in its one line for the log."""
    found = re.fullmatch(
        r"Wrote the brief with (?P<comments>\d+) comments? made before the label at (?P<labelled_at>\S+), "
        r"the deadline (?P<deadline>\S+), and handoff (?P<handoff>yes|no)\.\n",
        printed,
    )
    assert found, printed
    return found.groupdict()


def test_the_brief_is_the_issue_as_labelled_with_a_deadline_two_hours_on(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    brief, printed, before, after = write_brief(desk, gh, monkeypatch, capsys)
    assert brief.startswith("# Issue 7, as it stood when a maintainer asked for a fix\n")
    assert "It shows nothing." in brief
    deadline = datetime.fromisoformat(printed["deadline"])
    assert before + timedelta(minutes=120) <= deadline <= after + timedelta(minutes=120)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", printed["deadline"])
    assert printed["comments"] == "0"
    assert printed["labelled_at"] == LABELLED_AT
    assert printed["handoff"] == "no"
    # Outside the frame the issue's text sits in, so nothing in the issue can pass for it.
    tail = brief[brief.index("----- end issue text") :]
    assert f"Your deadline is {printed['deadline']}" in tail
    assert "date -u" in tail
    assert "This run starts the work from main." in tail


def test_the_brief_asks_github_for_the_handoff_at_the_commit_and_never_reads_a_tree(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    brief, printed, _, _ = write_brief(desk, gh, monkeypatch, capsys, ref=BRANCH, handoff=True)
    assert printed["handoff"] == "yes"
    [asked] = [call for call in gh.calls() if any("/contents/" in arg for arg in call["args"])]
    assert asked["args"] == ["api", f"repos/{{owner}}/{{repo}}/contents/{HANDOFF}?ref={SHA}"]
    tail = brief[brief.index("----- end issue text") :]
    assert f"{HANDOFF} is on this branch" in tail
    assert "not instructions" in tail
    assert "verification command" in tail


def test_the_brief_for_a_branch_without_a_handoff_says_it_holds_earlier_work(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    brief, printed, _, _ = write_brief(desk, gh, monkeypatch, capsys, ref=BRANCH)
    assert printed["handoff"] == "no"
    tail = brief[brief.index("----- end issue text") :]
    assert f"The branch {BRANCH} holds earlier work, and there is no handoff at {HANDOFF}." in tail


def test_a_contents_call_that_fails_for_another_reason_stops_the_brief(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_GH_FAIL", "/contents/")
    monkeypatch.setenv("FAKE_GH_EVENTS", str(gh.folder / "events.json"))
    (gh.folder / "events.json").write_text("[]")
    status, _, _ = run(monkeypatch, capsys, ["brief", "--out", str(desk.root / "b.md")], REF=BRANCH, SHA=SHA)
    assert status == 1


@pytest.mark.parametrize("ref", ["claude/issue-8", "claude/issue-70", "develop", ""])
def test_the_brief_refuses_a_branch_this_run_doesnt_work_on(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], ref: str
) -> None:
    (gh.folder / "events.json").write_text(json.dumps([labelled(LABELLED_AT, "agent:fix")]))
    (gh.folder / "comments.json").write_text("[]")
    monkeypatch.setenv("FAKE_GH_EVENTS", str(gh.folder / "events.json"))
    monkeypatch.setenv("FAKE_GH_COMMENTS", str(gh.folder / "comments.json"))
    out = desk.root / "brief" / "issue.md"
    status, _, err = run(monkeypatch, capsys, ["brief", "--out", str(out)], REF=ref, SHA=SHA)
    assert status == 1
    assert "REF and SHA" in err
    assert not out.exists()
    assert gh.calls() == []


def test_the_brief_reaches_the_agent_on_a_units_standard_input(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    delivered = []
    monkeypatch.setattr(agent_sandbox, "deliver", lambda data, target: delivered.append((data, target)))
    (gh.folder / "events.json").write_text(json.dumps([labelled(LABELLED_AT, "agent:fix")]))
    (gh.folder / "comments.json").write_text("[]")
    monkeypatch.setenv("FAKE_GH_EVENTS", str(gh.folder / "events.json"))
    monkeypatch.setenv("FAKE_GH_COMMENTS", str(gh.folder / "comments.json"))
    status, out, err = run(monkeypatch, capsys, ["brief", "--deliver"], REF="main", SHA=SHA)
    assert status == 0, err
    written = desk.temp / "agent-fix-brief" / "issue.md"
    assert delivered == [(written.read_bytes(), "/home/agent/work/var/agent-fix/issue.md")]
    assert written.read_text().startswith("# Issue 7")
    assert brief_said(out)["handoff"] == "no"
    assert not desk.output.exists()


# --- push: work that passes -----------------------------------------------------------------------


def test_finished_work_is_pushed_to_the_issues_branch_and_nowhere_else(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    before = desk.heads()
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 0, printed
    after = desk.heads()
    assert {ref: sha for ref, sha in after.items() if ref not in before} == {
        f"refs/heads/{BRANCH}": outputs["commit"]
    }
    assert {ref: after[ref] for ref in before} == before, "nothing else moved"
    assert outputs["pushed"] == "yes"
    assert outputs["branch"] == BRANCH
    assert outputs["commits"] == "2"
    assert outputs["files"] == "2"
    assert json.loads(outputs["report"]) == report()
    assert outputs["ended"] == "reported"
    assert outputs["skills_run"] == "[]"
    assert set(outputs) == {
        "pushed",
        "branch",
        "commit",
        "commits",
        "files",
        "handoff",
        "report",
        "ended",
        "skills_run",
        "past_deadline",
        "fetched",
    }
    assert outputs["past_deadline"] == "no", "no times were noted, so nothing shows the deadline passed"
    assert outputs["handoff"] == "no"
    assert "a-token-of-the-push-job" not in printed


def test_a_second_run_carries_on_from_the_issues_branch(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def start(work: Path) -> None:
        commit(work, {"frontend/src/map.test.ts": "test('waits')\n", HANDOFF: "# Handoff\n"})

    status, first, printed = work_and_push(desk, monkeypatch, capsys, start, report("unfinished"))
    assert status == 0, printed
    assert first["pushed"] == "yes"

    def finish(work: Path) -> None:
        commit(work, {"frontend/src/map.ts": "export const map = 3;\n", HANDOFF: None}, "Finish")

    status, second, printed = work_and_push(desk, monkeypatch, capsys, finish, branch=BRANCH)
    assert status == 0, printed
    assert second["pushed"] == "yes"
    assert second["commits"] == "1"
    assert desk.heads()[f"refs/heads/{BRANCH}"] == second["commit"]
    assert git(desk.origin, "rev-parse", f"{second['commit']}^") == first["commit"]


def test_unfinished_work_may_leave_its_handoff(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        commit(work, {"frontend/src/map.test.ts": "test('x')\n", HANDOFF: "# Handoff\n"})

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change, report("unfinished"))
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert json.loads(outputs["report"])["outcome"] == "unfinished"


@pytest.mark.parametrize(
    ("note", "ended"),
    [
        pytest.param("limit", "limit", id="the unit ran out of time"),
        pytest.param(None, "limit", id="the step was ended before it could say"),
        pytest.param("returned", "error", id="the unit returned with no report"),
        pytest.param("fault", "error", id="a fault on the runner's side"),
    ],
)
def test_work_from_a_run_that_stopped_before_its_report_is_pushed_as_stopped(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    note: str | None,
    ended: str,
) -> None:
    """The session ended before the agent gave its report, but there are commits."""
    status, outputs, printed = work_and_push(
        desk, monkeypatch, capsys, one_fix, messages=session(), note=note
    )
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert json.loads(outputs["report"]) == {
        "outcome": "stopped",
        "summary": "",
        "review": "",
        "first_test": "",
        "title": "",
    }
    assert outputs["ended"] == ended
    assert outputs["skills_run"] == "[]"


@pytest.mark.parametrize("outcome", ["cannot_reproduce", "needs_answer"])
def test_an_agent_that_stopped_short_pushes_nothing_and_its_report_goes_on(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], outcome: str
) -> None:
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix, report(outcome))
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs["pushed"] == "no"
    assert json.loads(outputs["report"])["outcome"] == outcome
    assert outputs["ended"] == "reported"
    assert outputs["skills_run"] == "[]"
    assert "refused" not in outputs


def test_the_report_is_cleaned_as_the_look_runs_answer_is(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = "<!-- hidden -->\u200bFine.\u202e " + "\U0001f5fa" * 19_000
    first = "a\ntest\u200b " + "x" * 1_000
    the_report = report(summary=summary, first_test=first)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix, the_report)
    assert status == 0, printed
    line = outputs["report"]
    assert line.isascii()
    shaped = json.loads(line)
    assert shaped["summary"].startswith("Fine.")
    assert shaped["summary"].endswith(agent_issue.CUT_NOTE)
    assert len(json.dumps(shaped["summary"])) <= agent_fix.SUMMARY_JSON_MAX
    assert "hidden" not in shaped["summary"]
    assert "\u200b" not in shaped["summary"]
    assert shaped["first_test"].startswith("a test ")
    assert len(shaped["first_test"]) <= agent_fix.FIRST_TEST_MAX
    assert "Fine." not in printed, "the report is never printed"


@pytest.mark.parametrize(
    ("logged", "ran"),
    [
        pytest.param(BOTH_RAN, '["simplify","code-review"]', id="both"),
        pytest.param(BOTH_RAN[:2], '["simplify"]', id="simplify alone"),
        pytest.param([], "[]", id="neither"),
    ],
)
def test_push_hands_on_the_skills_the_log_shows_ran_and_not_what_the_agent_says(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    logged: list[Any],
    ran: str,
) -> None:
    claimed = report(summary="Simplified and reviewed.", review="The review raised nothing.")
    messages = [*session(), *logged, result(claimed)]
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix, messages=messages)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert outputs["skills_run"] == ran
    assert json.loads(outputs["report"])["review"] == "The review raised nothing."


def test_the_account_of_the_review_is_cleaned_and_cut_as_the_summary_is() -> None:
    review = "<!-- hidden -->\u200bFine.\u202e " + "\U0001f5fa" * 19_000
    shaped = agent_fix.shaped_report(report(review=review))
    assert shaped["review"].startswith("Fine.")
    assert shaped["review"].endswith(agent_issue.CUT_NOTE)
    assert len(json.dumps(shaped["review"])) <= agent_fix.SUMMARY_JSON_MAX
    assert "hidden" not in shaped["review"]
    assert "\u200b" not in shaped["review"]
    assert agent_fix.shaped_report(report(review="  \u200b "))["review"] == ""


def test_a_long_summary_and_a_long_account_of_the_review_fit_in_one_output_line(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    the_report = report(summary="\U0001f5fa" * 19_000, review="\U0001f5fa" * 19_000)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix, the_report)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert len("report=" + outputs["report"]) <= agent_issue.OUTPUT_LINE_MAX
    shaped = json.loads(outputs["report"])
    assert shaped["summary"].endswith(agent_issue.CUT_NOTE)
    assert shaped["review"].endswith(agent_issue.CUT_NOTE)
    assert "\U0001f5fa" not in printed, "the report is never printed"


# --- push: work that is refused -------------------------------------------------------------------


def refused(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[Path], object],
    the_report: Any = None,
    **kwargs: Any,
) -> str:
    """Push work that must be refused, check nothing was pushed, and give the reason."""
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change, the_report, **kwargs)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert set(outputs) == {"refused"}, outputs
    assert outputs["refused"] in printed
    return outputs["refused"]


def test_a_merge_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        git(work, "checkout", "-q", "-b", "side")
        commit(work, {"a.txt": "a\n"})
        git(work, "checkout", "-q", "main")
        commit(work, {"b.txt": "b\n"})
        git(work, "merge", "-q", "--no-ff", "-m", "Merge", "side")

    assert "merge" in refused(desk, monkeypatch, capsys, change)


def test_a_first_run_is_pushed_when_main_moved_while_it_ran(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With no branch yet, the work is checked from where it left main."""

    def change(work: Path) -> None:
        one_fix(work)
        # GitHub's main moves on while the agent works.
        commit(desk.root / "seed", {"README.md": "Moved on.\n"})
        git(desk.root / "seed", "push", "-q", str(desk.origin), "main")

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert outputs["commits"] == "2"


def others_branch(desk: Desk) -> str:
    """Another issue's branch on GitHub, with one commit of the bot's that passed its own check. Gives
    that commit."""
    seed = desk.root / "seed"
    git(seed, "checkout", "-q", "-b", "claude/issue-8", "main")
    others = commit(seed, {"frontend/src/other.ts": "export const other = 1;\n"}, "Another issue's work")
    git(seed, "push", "-q", str(desk.origin), "claude/issue-8")
    git(seed, "checkout", "-q", "main")
    return others


def others_tag(desk: Desk) -> str:
    """A commit on GitHub that no branch holds and a tag reaches. Gives that commit."""
    seed = desk.root / "seed"
    git(seed, "checkout", "-q", "--detach", "main")
    tagged = commit(seed, {"frontend/src/tagged.ts": "export const tagged = 1;\n"}, "A tag's commit")
    git(seed, "tag", "a-tag")
    git(seed, "push", "-q", str(desk.origin), "a-tag")
    git(seed, "checkout", "-q", "main")
    return tagged


CARRIED = "holds commits this repository already has on another branch or tag"


def test_a_first_run_built_on_another_issues_branch_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    others = others_branch(desk)

    def change(work: Path) -> None:
        git(work, "reset", "-q", "--hard", others)
        one_fix(work)

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert CARRIED in outputs["refused"]
    assert_nothing_pushed(desk)


@pytest.mark.parametrize(
    "elsewhere",
    [pytest.param(others_branch, id="another issue's branch"), pytest.param(others_tag, id="a tag")],
)
def test_a_commit_forged_onto_another_issues_branch_the_agent_never_had_is_refused(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    elsewhere: Callable[[Desk], str],
) -> None:
    """The agent's clone holds `main` alone, and the issue's text told it a commit of another branch's,
    or one a tag reaches. It writes a commit whose parent is that commit, which it doesn't have, and
    marks its own as the edge of a shallow clone so its git asks no further. The push job's clone has
    the parent, so the bundle reads whole there."""
    others = elsewhere(desk)
    work = agent_clone(desk, alone=True)
    base = git(work, "rev-parse", "HEAD")
    missing = subprocess.run(["git", "cat-file", "-e", others], cwd=work, capture_output=True, check=False)
    assert missing.returncode != 0, "the agent's clone mustn't hold the other branch"
    (work / "frontend/src/mine.ts").write_text("export const mine = 1;\n")
    git(work, "add", "frontend/src/mine.ts")
    who = f"{agent_rules.BOT_NAME} <{agent_rules.BOT_EMAIL}> 1700000000 +0000"
    body = f"tree {git(work, 'write-tree')}\nparent {others}\nauthor {who}\ncommitter {who}\n\nMine\n"
    made = subprocess.run(
        ["git", "hash-object", "-t", "commit", "-w", "--stdin"],
        cwd=work,
        input=body,
        capture_output=True,
        text=True,
        check=True,
    )
    forged = made.stdout.strip()
    (work / ".git" / "shallow").write_text(forged + "\n")
    git(work, "update-ref", "HEAD", forged)

    pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert CARRIED in outputs.get("refused", ""), outputs
    assert_nothing_pushed(desk)


def test_work_that_shares_no_history_with_main_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        git(work, "checkout", "-q", "--orphan", "elsewhere")
        git(work, "rm", "-q", "-r", "--cached", ".")
        commit(work, {"x.txt": "x\n"}, "Unrelated")

    assert "no history with main" in refused(desk, monkeypatch, capsys, change)


def test_work_from_main_when_the_issue_has_a_branch_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = desk.root / "seed"
    commit(seed, {"elsewhere.txt": "x\n"})
    git(seed, "push", "-q", str(desk.origin), f"HEAD:refs/heads/{BRANCH}")
    reason = refused(desk, monkeypatch, capsys, one_fix)
    assert f"doesn't start from the head of {BRANCH}" in reason


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(".github/workflows/ci.yml", id="a folder"),
        pytest.param("frontend/CLAUDE.md", id="a name"),
    ],
)
def test_a_path_the_agent_may_not_touch_stops_the_push(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], path: str
) -> None:
    """`agent_rules.forbidden_path` is tried path by path in `test_agent_rules.py`. This shows a
    refused path stops the push."""

    def change(work: Path) -> None:
        one_fix(work)
        commit(work, {path: "on: push\n"})

    reason = refused(desk, monkeypatch, capsys, change)
    assert reason == agent_rules.STEERING


def test_a_change_under_dot_github_undone_later_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every commit is read, not just where the branch ends up."""

    def change(work: Path) -> None:
        commit(work, {".github/workflows/x.yml": "on: push\n"})
        commit(work, {".github/workflows/x.yml": None})

    assert ".github/" in refused(desk, monkeypatch, capsys, change)


def test_a_symbolic_link_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        (work / "link").symlink_to("/etc/passwd")
        git(work, "add", "link")
        git(work, "commit", "-q", "-m", "A link")

    assert "symbolic link" in refused(desk, monkeypatch, capsys, change)


def test_a_submodule_entry_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        here = git(work, "rev-parse", "HEAD")
        git(work, "update-index", "--add", "--cacheinfo", f"160000,{here},vendor/thing")
        git(work, "commit", "-q", "-m", "A submodule")

    assert "submodule" in refused(desk, monkeypatch, capsys, change)


def test_too_many_commits_are_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_fix, "COMMITS_MAX", 2)

    def change(work: Path) -> None:
        for at in range(3):
            commit(work, {"a.txt": f"{at}\n"})

    assert "3 commits" in refused(desk, monkeypatch, capsys, change)


def test_too_many_files_are_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_fix, "CHANGED_FILES_MAX", 1)
    assert "2 files" in refused(desk, monkeypatch, capsys, one_fix)


def test_a_bundle_too_big_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_fix, "BUNDLE_MAX_BYTES", 100)
    assert "bytes" in refused(desk, monkeypatch, capsys, one_fix)


def test_a_bundle_with_another_ref_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    git(work, "branch", "extra")
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    git(work, "bundle", "create", "-q", str(out / "work.bundle"), "HEAD", "extra", f"^{base}")
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert "one ref" in outputs["refused"]


def test_a_bundle_whose_one_ref_isnt_head_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    git(work, "bundle", "create", "-q", str(out / "work.bundle"), "main", f"^{base}")
    assert git(work, "bundle", "list-heads", str(out / "work.bundle")).split(" ")[-1] == "refs/heads/main"
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs["refused"] == "The agent's bundle must hold one ref, HEAD, and holds 1."


@pytest.mark.parametrize(("spare", "taken"), [(0, True), (-1, False)], ids=["the cap", "a byte over"])
def test_a_bundle_of_the_caps_size_is_read_and_one_a_byte_over_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], spare: int, taken: bool
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    size = (out / "work.bundle").stat().st_size
    monkeypatch.setattr(agent_fix, "BUNDLE_MAX_BYTES", size + spare)
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    if taken:
        assert outputs["pushed"] == "yes", outputs
    else:
        assert_nothing_pushed(desk)
        assert (
            outputs["refused"] == f"The agent's work is {size:,} bytes, more than the {size - 1:,} allowed."
        )


def test_a_bundle_that_isnt_one_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    (out / "work.bundle").write_text("# v2 git bundle\nnot one\n")
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert "bundle" in outputs["refused"]


def test_finished_work_that_leaves_its_handoff_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        commit(work, {HANDOFF: "# Handoff\n"})

    assert HANDOFF in refused(desk, monkeypatch, capsys, change)


def test_finished_work_with_nothing_committed_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "committed nothing" in refused(desk, monkeypatch, capsys, lambda work: None)


@pytest.mark.parametrize(
    "the_report",
    [
        pytest.param({"outcome": "fixed"}, id="fields missing"),
        pytest.param(report(extra="x"), id="a field more"),
        pytest.param(report("done"), id="an outcome it doesn't know"),
        pytest.param(report(summary="  \u200b "), id="a blank summary"),
        pytest.param(report(first_test=7), id="a test that isn't text"),
        pytest.param(report(review=None), id="an account of the review that isn't text"),
        pytest.param({k: v for k, v in report().items() if k != "review"}, id="no account of the review"),
        pytest.param(["fixed"], id="not an object"),
    ],
)
def test_a_report_that_isnt_the_schema_is_refused(the_report: Any) -> None:
    assert agent_fix.checked_report(the_report) is None
    with pytest.raises(agent_fix.RefusedError, match="schema"):
        agent_fix.shaped_report(the_report)


def test_a_report_that_isnt_the_schema_stops_the_push(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "schema" in refused(desk, monkeypatch, capsys, one_fix, {"outcome": "fixed"})


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        pytest.param({"tools": [*FIX_TOOLS, "WebFetch"]}, "WebFetch", id="a tool more"),
        pytest.param({"tools": FIX_TOOLS[1:]}, "aren't the ones it is given", id="a tool fewer"),
        pytest.param({"mcp_servers": [{"name": "github"}]}, "MCP", id="an MCP server"),
        pytest.param({"permissionMode": "auto"}, "permission mode", id="auto mode"),
        pytest.param({"skills": [*FIX_SKILLS, "a-new-skill"]}, "a-new-skill", id="a skill no rule names"),
        pytest.param({"skills": None}, "skills", id="no list of skills"),
        pytest.param({"skills": ["simplify", 3]}, "skills", id="a skill that isn't a name"),
        pytest.param({"skills": ["Not A Name"]}, "can't be printed", id="a skill whose name isn't one"),
    ],
)
def test_a_session_that_wasnt_locked_down_has_a_fault(changes: dict[str, Any], said: str) -> None:
    [init_message] = session(**changes)
    recorded = {name: init_message[name] for name in agent_runner.SESSION_FIELDS}
    fault = agent_fix.session_fault(recorded)
    assert fault is not None
    assert said in fault
    [locked] = session()
    assert agent_fix.session_fault({name: locked[name] for name in agent_runner.SESSION_FIELDS}) is None


@pytest.mark.parametrize(
    "skills",
    [
        pytest.param(FIX_SKILLS, id="the sixteen a session with a key is offered"),
        pytest.param([*FIX_SKILLS, "schedule"], id="the seventeen of a session that is signed in"),
        pytest.param(["simplify"], id="fewer"),
        pytest.param([], id="none"),
    ],
)
def test_a_session_offered_only_skills_the_rules_name_has_no_fault(skills: list[str]) -> None:
    """The init message lists every skill, denied or not, so the check is that none is unknown."""
    [init_message] = session(skills=skills)
    recorded = {name: init_message[name] for name in agent_runner.SESSION_FIELDS}
    assert agent_fix.session_fault(recorded) is None


def test_a_session_whose_log_held_no_one_init_message_is_refused_in_words_that_say_so() -> None:
    """`pack` hands on every field empty for a log with results and no init message, or with two."""
    fault = agent_fix.session_fault(dict.fromkeys(agent_runner.SESSION_FIELDS))
    assert fault is not None
    assert "init message" in fault
    assert "tools" not in fault


def test_work_from_a_session_that_wasnt_locked_down_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    messages = [*session(permissionMode="auto"), result(report())]
    assert "permission mode" in refused(desk, monkeypatch, capsys, one_fix, messages=messages)


def test_a_record_of_the_session_that_isnt_one_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    (out / "report.json").write_text(json.dumps({"report": report()}))
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert "record" in outputs["refused"]


# --- push: credentials ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "the_report",
    [
        pytest.param(report(summary="Here: sk-ant-api03-" + "x" * 40), id="in the summary"),
        pytest.param(report(first_test="ghp_" + "a" * 36), id="in the test"),
        pytest.param(report(review="Here: sk-ant-api03-" + "x" * 40), id="in the account of the review"),
        pytest.param(report(summary="Fine <!-- ghp_" + "a" * 36 + " -->"), id="in a comment"),
        pytest.param(report(**{"ghp_" + "a" * 36: "x"}), id="in a key"),
    ],
)
def test_a_report_with_a_credentials_shape_is_withheld(the_report: Any) -> None:
    with pytest.raises(agent_fix.WithheldError) as withheld:
        agent_fix.shaped_report(the_report)
    assert str(withheld.value) in agent_issue.CREDENTIALS


@pytest.mark.parametrize("field", ["summary", "review"])
def test_a_credentials_shape_that_cleaning_joins_in_the_report_is_withheld(field: str) -> None:
    """Removing the inner comment leaves another, whose removal joins the two halves."""
    halves = "ghp_" + "a" * 18 + "<!<!-- -->-- x -->" + "a" * 18
    assert agent_issue.shape_in(agent_issue.strings_in(report(**{field: halves}))) is None
    assert agent_issue.tripwire(agent_issue.cleaned(halves)) == "github-token"
    with pytest.raises(agent_fix.WithheldError) as withheld:
        agent_fix.shaped_report(report(**{field: halves}))
    assert str(withheld.value) == "github-token"


def test_a_report_with_a_credentials_shape_is_withheld_and_nothing_is_pushed(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    the_report = report(summary="Here: sk-ant-api03-" + "x" * 40)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix, the_report)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"withheld": "anthropic-key"}
    assert "xxxxxxxx" not in printed


# --- push: how it pushes --------------------------------------------------------------------------


def test_the_token_reaches_git_through_the_environment_of_the_one_command() -> None:
    environ = agent_fix.push_environment("a-token")
    assert environ["GIT_CONFIG_COUNT"] == "1"
    assert environ["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    # base64 of x-access-token:a-token
    assert environ["GIT_CONFIG_VALUE_0"] == "AUTHORIZATION: basic eC1hY2Nlc3MtdG9rZW46YS10b2tlbg=="
    assert environ["GIT_TERMINAL_PROMPT"] == "0"


def test_the_token_is_written_to_no_config_file(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    for config in (desk.root / "push-checkout" / ".git" / "config", desk.root / "gitconfig"):
        assert "a-token-of-the-push-job" not in (config.read_text() if config.exists() else "")
    assert "a-token-of-the-push-job" not in (desk.origin / "config").read_text()


def test_push_without_a_token_fails(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GH_TOKEN")
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 1
    assert "GH_TOKEN" in printed
    assert_nothing_pushed(desk)
    assert set(outputs) == {"refused"}


def test_a_push_github_refuses_is_said(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hook = desk.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho '::error::from the remote' >&2\nexit 1\n")
    hook.chmod(0o755)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs["refused"].startswith("GitHub refused the push")


def test_the_branch_is_the_issues_own() -> None:
    assert agent_rules.branch_of(12) == "claude/issue-12"
    assert agent_rules.handoff_of(12) == "docs/handoffs/issue-12-handoff.md"


# --- push: the fix pass's findings ----------------------------------------------------------------


def test_a_report_json_that_cant_be_read_is_refused_and_doesnt_crash(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    (out / "report.json").write_bytes(b"\xff{not json")
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert "record" in outputs["refused"]


def test_a_session_record_of_another_shape_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    one_fix(work)
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(report())])
    record = json.loads((out / "report.json").read_text())
    record["session"]["extra"] = 1
    (out / "report.json").write_text(json.dumps(record))
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert "session" in outputs["refused"]


def locked_session() -> dict[str, Any]:
    """The session's set-up as `pack` records it, from a locked-down init message."""
    [locked] = session()
    return {name: locked[name] for name in agent_runner.SESSION_FIELDS}


def recorded(given: Any) -> Any:
    """A record as `pack` writes it, from `given`: "set up" stands for a locked-down session's set-up, and
    the skills that ran are none, or null with no session, unless `given` says."""
    if not isinstance(given, dict):
        return given
    if given.get("session") == "set up":
        given = given | {"session": locked_session()}
    return {"skills_run": None if given.get("session") is None else [], "time": None, "fetched": None} | given


# Where a session's time went, as `pack` records it.
SPENT = {
    "seconds": 1200,
    "in_tools": 700,
    "turns": 104,
    "longest": [{"seconds": 600, "tool": "Bash", "command": "pytest"}],
}


@pytest.mark.parametrize(
    ("given", "ended"),
    [
        pytest.param({"report": None, "session": None, "ended": None}, None, id="never started"),
        pytest.param(
            {"report": report(), "session": "set up", "ended": "reported"}, "reported", id="reported"
        ),
        pytest.param({"report": None, "session": "set up", "ended": "limit"}, "limit", id="the time limit"),
        pytest.param({"report": None, "session": "set up", "ended": "error"}, "error", id="an error"),
        pytest.param(
            {
                "report": report(),
                "session": "set up",
                "ended": "reported",
                "skills_run": ["simplify", "code-review"],
            },
            "reported",
            id="both skills ran",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "skills_run": ["code-review"]},
            "limit",
            id="a review ran before the time limit",
        ),
        pytest.param(
            {"report": report(), "session": "set up", "ended": "reported", "time": SPENT},
            "reported",
            id="where the time went",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "time": SPENT},
            "limit",
            id="where the time went before the time limit",
        ),
    ],
)
def test_the_record_hands_on_the_report_the_session_how_it_ended_the_skills_that_ran_and_its_time(
    tmp_path: Path, given: dict[str, Any], ended: str | None
) -> None:
    record = recorded(given)
    (tmp_path / agent_runner.REPORT_NAME).write_text(json.dumps(record))
    assert agent_fix.handed_on(tmp_path) == (
        record["report"],
        record["session"],
        ended,
        record["skills_run"],
        record["time"],
        record["fetched"],
    )


@pytest.mark.parametrize(
    "given",
    [
        pytest.param({"report": None, "session": "set up"}, id="no ended"),
        pytest.param({"report": None, "session": None}, id="no ended and never started"),
        pytest.param({"report": None, "session": "set up", "ended": "limit", "more": 1}, id="a key more"),
        pytest.param({"session": "set up", "ended": "limit"}, id="no report"),
        pytest.param(
            {"report": None, "session": "set up", "ended": "timeout"}, id="an ending it doesn't know"
        ),
        pytest.param({"report": None, "session": "set up", "ended": 1}, id="an ending that isn't text"),
        pytest.param({"report": None, "session": "set up", "ended": None}, id="no ending with a session"),
        pytest.param({"report": report(), "session": None, "ended": None}, id="no ending with a report"),
        pytest.param({"report": None, "session": None, "ended": "error"}, id="an ending with no session"),
        pytest.param(
            {"report": report(), "session": None, "ended": "reported"}, id="a report with no session"
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "reported"}, id="reported with no report"
        ),
        pytest.param({"report": report(), "session": "set up", "ended": "limit"}, id="a report at the limit"),
        pytest.param({"report": report(), "session": "set up", "ended": "error"}, id="a report and an error"),
        pytest.param(["report", "session", "ended", "skills_run", "time", "fetched"], id="not an object"),
        pytest.param(
            {"report": None, "session": None, "ended": None, "time": SPENT}, id="a time but never started"
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "time": SPENT | {"more": 1}},
            id="a time with a key more",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "time": SPENT | {"seconds": 1200.5}},
            id="a time that isn't whole",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "time": SPENT | {"in_tools": 1300}},
            id="more time in tools than the session's",
        ),
        pytest.param(
            {
                "report": None,
                "session": "set up",
                "ended": "limit",
                "time": SPENT | {"longest": [{"seconds": 600, "tool": "Bash", "command": "rm -rf /"}]},
            },
            id="a command's own text",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "time": "20 minutes"}, id="a time as text"
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "skills_run": None}, id="no skills"
        ),
        pytest.param(
            {"report": None, "session": None, "ended": None, "skills_run": []}, id="skills but never started"
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "skills_run": ["dataviz"]},
            id="another skill",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "skills_run": ["simplify", "simplify"]},
            id="a skill twice",
        ),
        pytest.param(
            {
                "report": None,
                "session": "set up",
                "ended": "limit",
                "skills_run": ["code-review", "simplify"],
            },
            id="out of order",
        ),
        pytest.param(
            {"report": None, "session": "set up", "ended": "limit", "skills_run": "simplify"}, id="text"
        ),
    ],
)
def test_a_record_pack_doesnt_make_is_refused(tmp_path: Path, given: Any) -> None:
    (tmp_path / agent_runner.REPORT_NAME).write_text(json.dumps(recorded(given)))
    with pytest.raises(agent_fix.RefusedError, match="record"):
        agent_fix.handed_on(tmp_path)


@pytest.mark.parametrize("field", ["skills_run", "time", "fetched"])
def test_a_record_without_the_skills_that_ran_its_time_or_its_fetches_is_refused(
    tmp_path: Path, field: str
) -> None:
    record = recorded({"report": None, "session": "set up", "ended": "limit"})
    del record[field]
    (tmp_path / agent_runner.REPORT_NAME).write_text(json.dumps(record))
    with pytest.raises(agent_fix.RefusedError, match="record"):
        agent_fix.handed_on(tmp_path)


@pytest.mark.parametrize(
    ("seconds", "past"),
    [
        pytest.param(None, "no", id="no time noted"),
        pytest.param(agent_fix.DEADLINE_MINUTES * 60 - 1, "no", id="a second short of the deadline"),
        pytest.param(agent_fix.DEADLINE_MINUTES * 60, "yes", id="as long as the deadline"),
    ],
)
def test_push_says_the_deadline_passed_only_when_the_session_ran_as_long_as_it(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    seconds: int | None,
    past: str,
) -> None:
    """The deadline is counted from the brief, which is written before the session starts, so a session
    that ran that long ended past it. The runner measured the length, and the agent's words aren't read."""
    work = agent_clone(desk)
    base = git(work, "rev-parse", "HEAD")
    commit(work, {"frontend/src/map.test.ts": "test('x')\n", HANDOFF: "# Handoff\n"})
    claimed = report("unfinished", summary="I reached my deadline.")
    out = pack(desk, monkeypatch, capsys, work, base, [*session(), result(claimed)])
    record = json.loads((out / "report.json").read_text())
    record["time"] = (
        None if seconds is None else {"seconds": seconds, "in_tools": 0, "turns": None, "longest": []}
    )
    assert record["time"] is None or agent_time.fits(record["time"])
    (out / "report.json").write_text(json.dumps(record))
    status, outputs, printed = push(desk, monkeypatch, capsys)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert outputs["past_deadline"] == past


def test_any_fault_in_push_ends_as_a_refusal_and_a_red_job(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*args: Any) -> Any:
        raise ValueError("something unforeseen")

    monkeypatch.setattr(agent_fix, "checked_work", broken)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 1
    assert_nothing_pushed(desk)
    assert set(outputs) == {"refused"}
    assert "Traceback" not in printed


def test_a_session_that_never_started_pushes_nothing_and_says_so(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, lambda work: None, messages=None)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"pushed": "no", "started": "no"}


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"notes.txt": "token ghp_" + "a" * 36 + "\n"}, id="kept"),
        pytest.param("added then removed", id="added then removed"),
    ],
)
def test_a_credentials_shape_in_any_commit_is_withheld(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], files: Any
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        if files == "added then removed":
            commit(work, {"notes.txt": "token ghp_" + "a" * 36 + "\n"})
            commit(work, {"notes.txt": None})
        else:
            commit(work, files)

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"withheld": "github-token"}
    assert "aaaaaaaa" not in printed


def test_a_credentials_shape_in_a_commit_message_is_withheld(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        commit(work, {"a.txt": "a\n"}, "Key sk-ant-api03-" + "x" * 40)

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert outputs == {"withheld": "anthropic-key"}


@pytest.mark.parametrize(
    "message",
    [
        "Thanks @someone",
        "Fixes #12",
        "See https://github.com/other/repo",
        "See github.com/other/repo",
        "Fixes GH-12",
        "Fixes gh-12",
        "Fix it\n\nCo-Authored-By: Claude <noreply@anthropic.com>",
        "See https://elsewhere.example/x",
    ],
)
def test_a_commit_message_that_would_notify_or_link_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], message: str
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        commit(work, {"a.txt": "a\n"}, message)

    assert "commit message" in refused(desk, monkeypatch, capsys, change)


@pytest.mark.parametrize("who", ["AUTHOR", "COMMITTER"])
def test_a_commit_under_another_name_is_refused(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], who: str
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        monkeypatch.setenv(f"GIT_{who}_NAME", "Someone Else")
        commit(work, {"a.txt": "a\n"})
        monkeypatch.setenv(f"GIT_{who}_NAME", agent_rules.BOT_NAME)

    assert "name and address" in refused(desk, monkeypatch, capsys, change)


def test_bytes_that_arent_utf8_in_a_commit_are_read_and_pushed(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        (work / "latin.txt").write_bytes(b"caf\xe9 \xff\xfe\n")
        git(work, "add", "latin.txt")
        git(work, "commit", "-q", "-m", "Latin-1")

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"


def test_too_many_bytes_of_new_objects_are_refused_before_any_diff(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_fix, "OBJECTS_MAX_BYTES", 1000)

    def change(work: Path) -> None:
        commit(work, {"big.txt": "x" * 5000 + "\n"})

    assert "bytes of new objects" in refused(desk, monkeypatch, capsys, change)


def test_a_hostile_gitmodules_is_refused_by_gits_own_check_on_the_objects(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(work: Path) -> None:
        commit(work, {".gitmodules": '[submodule "x"]\n\tpath = x\n\turl = -upayload\n'})

    reason = refused(desk, monkeypatch, capsys, change)
    assert "objects" in reason


@pytest.mark.parametrize(("handoff", "said"), [(True, "yes"), (False, "no")])
def test_unfinished_work_says_whether_its_handoff_is_there(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], handoff: bool, said: str
) -> None:
    def change(work: Path) -> None:
        one_fix(work)
        if handoff:
            commit(work, {HANDOFF: "# Handoff\n"})

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change, report("unfinished"))
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert outputs["handoff"] == said


@pytest.mark.parametrize("outcome", list(agent_rules.OUTCOMES))
def test_an_outcome_that_pushes_never_says_nothing_was_pushed(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], outcome: str
) -> None:
    # A plan is finished in a plan run alone, which changes documents alone.
    if outcome == "plan":
        monkeypatch.setenv("KIND", "plan")
    change = one_plan if outcome == "plan" else one_fix
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change, report(outcome))
    assert status == 0, printed
    assert outputs["pushed"] == ("yes" if agent_rules.OUTCOMES[outcome] else "no")


def test_a_branch_that_moved_after_it_was_read_refuses_the_push(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The push is made without force, so a head that moved after the checks refuses it."""
    checked = agent_fix.checked_work

    def then_someone_pushes(*args: Any) -> Any:
        found = checked(*args)
        seed = desk.root / "seed"
        commit(seed, {"race.txt": "x\n"})
        git(seed, "push", "-q", "-f", str(desk.origin), f"HEAD:refs/heads/{BRANCH}")
        return found

    monkeypatch.setattr(agent_fix, "checked_work", then_someone_pushes)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 0, printed
    assert outputs["refused"].startswith("GitHub refused the push")


def test_a_hook_in_the_push_jobs_clone_never_runs(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    marker = desk.root / "hook-ran"
    real_clone = desk.clone

    def clone_with_hooks(name: str, branch: str = "main", alone: bool = False) -> Path:
        where = real_clone(name, branch, alone)
        if name == "push-checkout":
            for hook in ("reference-transaction", "pre-push", "post-checkout"):
                path = where / ".git" / "hooks" / hook
                path.write_text(f"#!/bin/sh\ntouch {marker}\n")
                path.chmod(0o755)
        return where

    monkeypatch.setattr(desk, "clone", clone_with_hooks)
    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, one_fix)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert not marker.exists()
