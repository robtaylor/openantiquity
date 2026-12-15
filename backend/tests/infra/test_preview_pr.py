"""`infra/preview_pr.py` decides what a previews run does, and writes the run's comment.

The script's `main` is run in this process against a stand-in `gh` on `PATH`,
which answers `gh api` from a file and records every call. One test runs the
script as a program. Nothing here reaches GitHub. A run started by a review is
tested in `test_preview_pr_go_ahead.py`.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.infra.preview_pr_support import (
    COMMIT_LINK,
    DOCS,
    HEAD,
    MARKER,
    OTHER,
    REPO,
    REVIEWS,
    RUN_URL,
    SCRIPT,
    SERVER,
    URL,
    Gh,
    changed,
    files,
    gh_env,
    outputs,
    paged,
    permission,
    plan,
    pull,
    ready,
    review,
    reviews,
    run,
)
from tests.infra.support import REPO_ROOT, assert_no_runner_commands, load_script, use_env


@pytest.fixture
def gh(tmp_path: Path) -> Gh:
    return Gh(tmp_path)


# plan: closing


def test_closing_releases_whoever_closes_and_asks_github_nothing(gh: Gh) -> None:
    result = plan(gh, action="closed", sender="dependabot[bot]", author="an-agent")

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "release"}
    assert gh.calls() == []


# plan: a push


@pytest.mark.parametrize("action", ["opened", "reopened", "synchronize"])
def test_a_maintainer_s_own_pull_request_deploys_on_its_own(gh: Gh, action: str) -> None:
    ready(gh, "alice")

    result = plan(gh, action=action)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7") == 1
    # A push reads no review: only a review run does.
    assert gh.asked(REVIEWS) == 0


def test_a_maintainer_s_change_to_documents_alone_releases(gh: Gh) -> None:
    ready(gh, "alice", changes=DOCS)

    assert outputs(plan(gh)) == {"plan": "release"}


@pytest.mark.parametrize("who", ["alice", "bob"])
def test_a_change_to_documents_alone_releases_whoever_is_behind_it(gh: Gh, who: str) -> None:
    """Releasing is always safe, and a slot held for a documents-only pull request is wasted."""
    ready(gh, "alice", changes=DOCS)
    permission(gh, "bob", "read")

    result = plan(gh, sender=who, actor=who, author=who)

    assert outputs(result) == {"plan": "release"}
    assert gh.asked(f"repos/{REPO}/collaborators/bob/permission") == 0


@pytest.mark.parametrize("who", ["sender", "actor", "author"])
def test_a_deploy_on_a_push_needs_a_maintainer_in_everyone_behind_it(gh: Gh, who: str) -> None:
    """A maintainer who reopens, updates or pushes to someone else's pull request deploys nothing unread,
    and nor does someone else's push to a maintainer's pull request.

    Bob is a collaborator, as a machine account is: write access isn't a maintainer's.
    """
    ready(gh, "alice")
    permission(gh, "bob", "write")

    result = plan(gh, **{who: "bob"})

    assert outputs(result) == {"plan": "review"}
    assert "bob" in result.stderr
    assert gh.asked(REVIEWS) == 0


@pytest.mark.parametrize("action", ["opened", "reopened", "synchronize"])
def test_an_agent_s_pull_request_waits_for_a_go_ahead_and_reads_no_review(gh: Gh, action: str) -> None:
    """The machine account opened it and pushes to it. Even a go-ahead naming the head that is already
    there deploys nothing on a push: only a review's own run reads the reviews."""
    ready(gh, "carol")
    permission(gh, "robot", "write")
    reviews(gh, review("carol"))

    result = plan(gh, action=action, sender="robot", actor="robot", author="robot")

    assert outputs(result) == {"plan": "review"}
    assert gh.asked(REVIEWS) == 0


def test_a_bot_s_pull_request_waits_for_a_go_ahead(gh: Gh) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, author="an-agent[bot]")) == {"plan": "review"}


# plan: the pull request as GitHub has it now


@pytest.mark.parametrize(
    "now",
    [{"state": "closed"}, {"base": "develop"}, {"state": "closed", "head": OTHER}],
    ids=["closed", "retargeted", "closed-and-moved-on"],
)
@pytest.mark.parametrize("action", ["opened", "synchronize"])
def test_a_pull_request_closed_or_moved_off_main_since_the_event_is_released(
    gh: Gh, now: dict[str, Any], action: str
) -> None:
    """A run for a pull request closed since, or one whose base was changed, gives its slot up."""
    ready(gh, "alice")
    pull(gh, **now)

    result = plan(gh, action=action)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "release"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 0


@pytest.mark.parametrize(
    "now",
    [{"head": OTHER}, {"head_repo": "someone/fork"}, {"head_repo": None}],
    ids=["moved-on", "fork", "no-head-repo"],
)
@pytest.mark.parametrize("action", ["opened", "synchronize"])
def test_a_run_a_later_one_speaks_for_does_nothing(gh: Gh, now: dict[str, Any], action: str) -> None:
    """A re-run of an old event, or one whose head has moved on, leaves the pull request to the newest run."""
    ready(gh, "alice")
    pull(gh, **now)

    result = plan(gh, action=action)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}
    assert "stale" in result.stderr
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 0


def test_another_action_does_nothing(gh: Gh) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, action="edited")) == {"plan": "none"}


def test_a_pull_request_github_wont_describe_fails_and_says_nothing(gh: Gh) -> None:
    gh.answer("GET", f"repos/{REPO}/pulls/7", fail="gh: Server Error (HTTP 502)")

    result = plan(gh)

    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize("head", ["abc123", HEAD[:7], HEAD[:39], HEAD + "0", HEAD.upper(), ""])
def test_a_head_that_isnt_a_whole_commit_is_refused(gh: Gh, head: str) -> None:
    result = plan(gh, head=head)

    assert result.returncode != 0
    assert result.stdout == ""
    assert gh.calls() == []


@pytest.mark.parametrize("pr", ["0", "7; true", "-1", "07", ""])
def test_a_pull_request_that_isnt_a_number_is_refused(gh: Gh, pr: str) -> None:
    result = plan(gh, pr=pr)

    assert result.returncode != 0
    assert gh.calls() == []


@pytest.mark.parametrize("repo", ["example/site/../other", "example", ""])
def test_a_repository_that_isnt_one_is_refused(gh: Gh, repo: str) -> None:
    result = run(
        gh,
        "plan",
        "--action=closed",
        "--sender=a",
        "--actor=a",
        "--author=a",
        f"--head={HEAD}",
        "--pr=7",
        repo=repo,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert gh.calls() == []


# plan: who is a maintainer


def test_a_maintainer_may_deploy(gh: Gh) -> None:
    ready(gh)
    permission(gh, "alice", "admin")

    assert outputs(plan(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/collaborators/alice/permission") == 1


@pytest.mark.parametrize("level", ["write", "read", "triage", "none", "maintain", ""])
def test_anyone_else_may_not(gh: Gh, level: str) -> None:
    """GitHub gives the `maintain` role as `write` in this field, so a `maintain` here is new: no."""
    ready(gh)
    permission(gh, "alice", level)

    assert outputs(plan(gh)) == {"plan": "review"}


def test_both_gates_mean_the_same_by_a_maintainer() -> None:
    """Each script runs alone, so each holds the role's name itself."""
    look = load_script(REPO_ROOT / "infra" / "agent_issue.py").MAINTAINER
    assert load_script(SCRIPT).MAINTAINER == look == "admin"


def test_a_login_github_doesnt_know_may_not(gh: Gh) -> None:
    ready(gh)

    assert outputs(plan(gh)) == {"plan": "review"}


@pytest.mark.parametrize(
    "answer",
    [
        {"text": "not json"},
        {"json": []},
        {"json": {"permission": "admin"}},
        {"json": {"permission": ["admin"], "user": {"login": "alice", "type": "User"}}},
    ],
)
def test_an_answer_that_cant_be_read_means_no(gh: Gh, answer: dict[str, Any]) -> None:
    ready(gh)
    gh.answer("GET", f"repos/{REPO}/collaborators/alice/permission", **answer)

    assert outputs(plan(gh)) == {"plan": "review"}


def test_a_failing_call_means_no(gh: Gh) -> None:
    ready(gh)
    gh.answer("GET", f"repos/{REPO}/collaborators/alice/permission", fail="gh: Server Error (HTTP 502)")

    assert outputs(plan(gh)) == {"plan": "review"}


@pytest.mark.parametrize("login", ["github-actions[bot]", "dependabot[bot]", "an-agent[bot]"])
def test_a_bot_may_not_and_github_isnt_asked_about_it(gh: Gh, login: str) -> None:
    ready(gh)

    assert outputs(plan(gh, sender=login, actor=login)) == {"plan": "review"}
    assert gh.asked(f"repos/{REPO}/collaborators/{login}/permission") == 0


def test_an_account_github_calls_a_bot_may_not(gh: Gh) -> None:
    ready(gh)
    permission(gh, "alice", "admin", kind="Bot")

    assert outputs(plan(gh)) == {"plan": "review"}


def test_an_answer_about_someone_else_means_no(gh: Gh) -> None:
    ready(gh)
    permission(gh, "alice", "admin", named="mallory")

    assert outputs(plan(gh)) == {"plan": "review"}


def test_the_login_is_matched_without_regard_to_case(gh: Gh) -> None:
    ready(gh)
    permission(gh, "Alice", "admin", named="alice")

    assert outputs(plan(gh, sender="Alice", actor="Alice", author="Alice")) == {"plan": "deploy"}


@pytest.mark.parametrize("login", ["", "a/../b", "-alice", "alice bob", "a" * 40, "alice\n"])
def test_a_login_that_isnt_one_may_not_and_github_isnt_asked_about_it(gh: Gh, login: str) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, actor=login)) == {"plan": "review"}
    asked = {call[1] for call in gh.calls() if "/collaborators/" in call[1]}
    assert asked == {f"repos/{REPO}/collaborators/alice/permission"}


def test_one_person_named_three_times_is_asked_about_once(gh: Gh) -> None:
    ready(gh, "alice")

    plan(gh)

    assert gh.asked(f"repos/{REPO}/collaborators/alice/permission") == 1


# plan: whether more than documents changed


@pytest.mark.parametrize(
    "names",
    [
        ["backend/src/fieldclub/main.py"],
        ["docs/DESIGN.md", "frontend/src/app.ts"],
        ["infra/fly/preview.toml"],
        ["infra/Dockerfile"],
        ["README.markdown"],
        # The Dockerfile copies these folders whole, so a `.md` in them is part of the build.
        ["frontend/src/content/guide.md"],
        ["frontend/public/notes.md"],
        ["backend/src/fieldclub/templates/mail.md"],
    ],
)
def test_a_change_outside_the_documents_is_more_than_documents(gh: Gh, names: list[str]) -> None:
    ready(gh, "alice", changes=files(*names))

    assert outputs(plan(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize(
    "names",
    [
        ["docs/DESIGN.md"],
        ["README.md", "backend/NOTES.md", "frontend/README.md"],
        [".github/workflows/ci.yml"],
        # A branch's copy of the previews' workflow never runs, so it is a document like the others.
        [".github/workflows/preview.yml"],
        [],
    ],
)
def test_a_change_to_documents_alone_is_documents(gh: Gh, names: list[str]) -> None:
    ready(gh, "alice", changes=files(*names))

    assert outputs(plan(gh)) == {"plan": "release"}


@pytest.mark.parametrize(
    "rename",
    [("backend/src/fieldclub/old.py", "docs/old.py"), ("docs/new.py", "backend/src/fieldclub/new.py")],
)
def test_a_renamed_file_counts_under_both_its_names(gh: Gh, rename: tuple[str, str]) -> None:
    ready(gh, "alice", changes=files(rename))

    assert outputs(plan(gh)) == {"plan": "deploy"}


def test_every_page_of_the_list_is_read(gh: Gh) -> None:
    ready(gh, "alice")
    changed(gh, files(*(f"docs/page-{n}.md" for n in range(100))), files("docs/last.md", "infra/Dockerfile"))

    assert outputs(plan(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 2


def test_a_full_last_page_asks_for_the_next(gh: Gh) -> None:
    ready(gh, "alice")
    changed(gh, files(*(f"docs/page-{n}.md" for n in range(100))))

    assert outputs(plan(gh)) == {"plan": "release"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 2


def test_a_list_cut_off_at_github_s_limit_is_more_than_documents(gh: Gh) -> None:
    """GitHub lists 3000 files at most, 30 pages of 100. What it leaves out could be anything."""
    ready(gh, "alice")
    changed(gh, *[files(*(f"docs/{page}-{n}.md" for n in range(100))) for page in range(30)])

    assert outputs(plan(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 30


def test_a_failing_list_fails_and_says_nothing(gh: Gh) -> None:
    ready(gh, "alice")
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", fail="gh: Server Error (HTTP 502)")

    result = plan(gh)

    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize(
    "page",
    [
        {"not": "a list"},
        [{"filename": 3}],
        ["docs/a.md"],
        [{"filename": "docs/a.md", "previous_filename": 7}],
    ],
)
def test_a_list_that_cant_be_read_fails(gh: Gh, page: Any) -> None:
    ready(gh, "alice")
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", pages=[page])

    result = plan(gh)

    assert result.returncode != 0
    assert result.stdout == ""


def test_the_script_runs_as_a_program_as_the_workflow_runs_it(gh: Gh) -> None:
    """The one test that starts the script as its own process."""
    ready(gh, "alice")
    command = [sys.executable, str(SCRIPT), "plan", "--action=synchronize", "--sender=alice", "--actor=alice"]
    command += ["--author=alice", f"--head={HEAD}", "--pr=7"]

    result = subprocess.run(command, env=gh_env(gh), capture_output=True, text=True, timeout=60, check=False)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "plan=deploy\n"


# same-build

# The commit the slot's app serves, as `claim` read it from Fly.
SERVED = "5e" * 20
COMPARE = f"repos/{REPO}/compare/{SERVED}...{HEAD}"


def compared(gh: Gh, *names: str | tuple[str, str], status: str = "ahead") -> None:
    """What GitHub's comparison of the served commit with the head says."""
    gh.answer("GET", COMPARE, json={"status": status, "ahead_by": 1, "files": files(*names)})


PR_FILES = f"repos/{REPO}/pulls/7/files"


def same_build(
    gh: Gh,
    action: str = "synchronize",
    serves: str = SERVED,
    head: str = HEAD,
    pr: str = "7",
    attempt: str = "1",
    **extra: str,
) -> subprocess.CompletedProcess[str]:
    """Run `same-build` for pull request 7, which changes code and documents and leaves the Dockerfile
    alone, unless the test said otherwise."""
    if f"GET {PR_FILES}" not in gh.answers:
        changed(gh, files("backend/src/fieldclub/main.py", "docs/DESIGN.md"))
    given = [
        f"--pr={pr}",
        f"--serves={serves}",
        f"--head={head}",
        f"--action={action}",
        f"--attempt={attempt}",
    ]
    return run(gh, "same-build", *given, **extra)


def builds(result: subprocess.CompletedProcess[str]) -> str:
    """What `same-build` printed for `$GITHUB_OUTPUT`, having passed and printed that one line."""
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1, result.stdout
    assert_no_runner_commands(result.stdout + result.stderr)
    return outputs(result)["build"]


@pytest.mark.parametrize(
    "names",
    [
        ["docs/DESIGN.md"],
        ["README.md", "backend/NOTES.md", ".github/workflows/ci.yml"],
        [("docs/old.md", "docs/new.md")],
    ],
)
def test_a_push_of_documents_alone_since_the_served_commit_builds_nothing(gh: Gh, names: list[Any]) -> None:
    compared(gh, *names)

    assert builds(same_build(gh)) == "no"
    assert gh.asked(COMPARE) == 1


@pytest.mark.parametrize("action", ["opened", "reopened", "closed", "edited", ""])
def test_any_action_but_a_push_builds_and_asks_github_nothing(gh: Gh, action: str) -> None:
    """A maintainer who sends a go-ahead is asking for a build, and opening or reopening is a first one."""
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, action)) == "yes"
    assert gh.calls() == []


@pytest.mark.parametrize(
    "names",
    [
        ["docs/DESIGN.md", "backend/src/fieldclub/main.py"],
        ["frontend/src/content/guide.md"],
        ["infra/Dockerfile", "README.md"],
        # A file moved from the code into docs/ left the code, and one moved out of docs/ joined it.
        [("backend/src/fieldclub/old.py", "docs/old.py")],
        [("docs/new.py", "backend/src/fieldclub/new.py")],
    ],
)
def test_a_push_with_more_than_documents_since_the_served_commit_builds(gh: Gh, names: list[Any]) -> None:
    compared(gh, *names)

    assert builds(same_build(gh)) == "yes"


@pytest.mark.parametrize("status", ["diverged", "behind", "identical", "", "AHEAD"])
def test_a_served_commit_the_head_isnt_simply_ahead_of_builds(gh: Gh, status: str) -> None:
    """After a force-push the comparison leaves out what the served commit had and the head dropped."""
    compared(gh, "docs/DESIGN.md", status=status)

    assert builds(same_build(gh)) == "yes"


def test_as_many_files_as_github_lists_builds(gh: Gh) -> None:
    """GitHub's comparison lists 300 files at most. What it leaves out could be anything."""
    compared(gh, *(f"docs/page-{n}.md" for n in range(300)))

    assert builds(same_build(gh)) == "yes"


def test_one_short_of_github_s_limit_is_read_whole(gh: Gh) -> None:
    compared(gh, *(f"docs/page-{n}.md" for n in range(299)))

    assert builds(same_build(gh)) == "no"


def test_a_comparison_with_no_files_builds(gh: Gh) -> None:
    compared(gh)

    assert builds(same_build(gh)) == "yes"


@pytest.mark.parametrize(
    "answer",
    [
        {"text": "not json"},
        {"json": []},
        {"json": {"status": "ahead"}},
        {"json": {"status": "ahead", "files": "docs/a.md"}},
        {"json": {"status": "ahead", "files": ["docs/a.md"]}},
        {"json": {"status": "ahead", "files": [{"filename": 3}]}},
        {"json": {"status": "ahead", "files": [{"status": "modified"}]}},
        {"json": {"status": "ahead", "files": [{"filename": "docs/a.md", "previous_filename": 7}]}},
        {"json": {"files": [{"filename": "docs/a.md"}]}},
        {"fail": "gh: Server Error (HTTP 502)"},
        {"fail": "gh: boom\n::set-output name=build::no\nnow ##[set-output name=build]no"},
    ],
)
def test_an_answer_that_cant_be_read_or_a_failed_call_builds(gh: Gh, answer: dict[str, Any]) -> None:
    gh.answer("GET", COMPARE, **answer)

    assert builds(same_build(gh)) == "yes"


@pytest.mark.parametrize(
    "name",
    [
        "infra/Dockerfile",
        "Dockerfile",
        "frontend/Dockerfile.dev",
        "infra/dockerfile",
        ".dockerignore",
        "infra/Dockerfile.dockerignore",
        ("infra/Dockerfile", "infra/old/build-file"),
        ("docs/notes.txt", "infra/.dockerignore"),
    ],
)
def test_a_pull_request_that_changes_what_the_image_takes_in_builds(gh: Gh, name: Any) -> None:
    """The build uses the pull request's own Dockerfile and ignore file, which could take in `docs/`.
    The comparison says documents alone, and the pull request's own list says otherwise."""
    compared(gh, "docs/DESIGN.md")
    changed(gh, files("backend/src/fieldclub/main.py", name))

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 1


def test_the_pull_request_s_files_are_read_after_the_comparison_and_every_page(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")
    changed(gh, files(*(f"docs/page-{n}.md" for n in range(100))), files("infra/Dockerfile"))

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 2


def test_the_pull_request_s_files_arent_read_when_the_comparison_already_builds(gh: Gh) -> None:
    compared(gh, "backend/src/fieldclub/main.py")

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 0


@pytest.mark.parametrize(
    "answer",
    [
        {"fail": "gh: Server Error (HTTP 502)\n::set-output name=build::no"},
        {"pages": [{"not": "a list"}]},
        {"pages": [[{"filename": 3}]]},
        {"pages": [["infra/Dockerfile"]]},
        {"pages": [[{"filename": "docs/a.md", "previous_filename": 7}]]},
        {"text": "not json"},
    ],
)
def test_a_list_of_the_pull_request_s_files_that_cant_be_read_builds(gh: Gh, answer: dict[str, Any]) -> None:
    compared(gh, "docs/DESIGN.md")
    gh.answer("GET", PR_FILES, **answer)

    assert builds(same_build(gh)) == "yes"


def test_a_list_of_the_pull_request_s_files_cut_off_at_github_s_limit_builds(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")
    changed(gh, *[files(*(f"docs/{page}-{n}.md" for n in range(100))) for page in range(30)])

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 30


@pytest.mark.parametrize("pr", ["", "0", "07", "7; true", "x", "7\n::error::x"])
def test_a_pull_request_that_isnt_a_number_builds_and_asks_github_nothing(gh: Gh, pr: str) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, pr=pr)) == "yes"
    assert gh.calls() == []


def test_a_comparison_github_doesnt_have_builds(gh: Gh) -> None:
    assert builds(same_build(gh)) == "yes"
    assert gh.asked(COMPARE) == 1


@pytest.mark.parametrize(
    ("serves", "head"),
    [
        ("abc123", HEAD),
        (SERVED.upper(), HEAD),
        (SERVED[:39], HEAD),
        ("", HEAD),
        (f"{SERVED}\n::set-output name=build::no", HEAD),
        (SERVED, HEAD.upper()),
        (SERVED, "../../x"),
        (SERVED, f"{HEAD}...{SERVED}"),
    ],
)
def test_ids_that_arent_whole_commits_build_and_ask_github_nothing(gh: Gh, serves: str, head: str) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, serves=serves, head=head)) == "yes"
    assert gh.calls() == []


def test_the_head_the_slot_already_serves_builds_and_asks_github_nothing(gh: Gh) -> None:
    """A push's run again for the commit served. The slot's preview may be whatever its claim left."""
    assert builds(same_build(gh, serves=HEAD, head=HEAD)) == "yes"
    assert gh.calls() == []


def test_a_review_of_the_head_the_slot_serves_keeps_it_on_a_first_attempt(gh: Gh) -> None:
    """Any maintainer's go-ahead naming the head deploys, so every later review would build it again."""
    assert builds(same_build(gh, "review", serves=HEAD, head=HEAD)) == "no"
    assert gh.calls() == []


@pytest.mark.parametrize("attempt", ["2", "17", "", "0", "01", "1 ", "x", "-1", "1\n::error::x"])
def test_a_review_of_the_served_head_builds_on_a_later_attempt_or_any_doubt(gh: Gh, attempt: str) -> None:
    """Only the owner's re-run gets past `decide` to a later attempt: it is how the owner builds the same
    commit again."""
    assert builds(same_build(gh, "review", serves=HEAD, head=HEAD, attempt=attempt)) == "yes"
    assert gh.calls() == []


def test_a_review_compares_as_a_push_does(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, "review", attempt="1")) == "no"


@pytest.mark.parametrize("attempt", ["2", "17"])
def test_a_later_attempt_of_a_review_s_run_builds_whatever_changed(gh: Gh, attempt: str) -> None:
    """The owner's re-run is the one way to build again, so it builds even where a first attempt would
    keep the build of an earlier commit, and asks GitHub nothing."""
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, "review", attempt=attempt)) == "yes"
    assert gh.calls() == []


def test_a_review_of_code_since_the_served_commit_builds(gh: Gh) -> None:
    compared(gh, "backend/src/fieldclub/main.py")

    assert builds(same_build(gh, "review")) == "yes"


@pytest.mark.parametrize(
    "name",
    [
        "backend/src/x\n::set-output name=build::no",
        "::error::backend/x.py",
        "backend/##[set-output name=build]no.py",
        "backend/x\r::warning::y.py",
    ],
)
def test_a_file_s_name_never_reaches_the_output_or_the_log_raw(gh: Gh, name: str) -> None:
    compared(gh, "docs/DESIGN.md", name)

    assert builds(same_build(gh)) == "yes"


def test_a_document_s_hostile_name_is_still_only_a_document(gh: Gh) -> None:
    compared(gh, "docs/a\n::set-output name=build::yes.md", "docs/##[error]b.md")

    assert builds(same_build(gh)) == "no"


def test_a_repository_that_isnt_one_builds_and_asks_github_nothing(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, GITHUB_REPOSITORY="example/site/../other")) == "yes"
    assert gh.calls() == []


def test_a_push_after_one_whose_run_did_nothing_is_compared_with_what_the_slot_serves(gh: Gh) -> None:
    """Push A changed code, and its run did nothing because the head had moved on to push B, which
    changed documents alone. The slot still serves the commit from before A. Compared with B's own
    `before`, which is A, B looks like documents alone. Compared with what is served, it isn't."""
    push_a = "a" * 40
    compared(gh, "backend/src/fieldclub/main.py", "docs/DESIGN.md")
    gh.answer(
        "GET",
        f"repos/{REPO}/compare/{push_a}...{HEAD}",
        json={"status": "ahead", "files": files("docs/DESIGN.md")},
    )

    assert builds(same_build(gh, serves=SERVED)) == "yes"
    assert gh.asked(COMPARE) == 1
    assert gh.asked(f"repos/{REPO}/compare/{push_a}...{HEAD}") == 0
    # Had the slot served A, the same push would have built nothing.
    assert builds(same_build(gh, serves=push_a)) == "no"


def test_same_build_runs_as_a_program_as_the_workflow_runs_it(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")
    changed(gh, files("backend/src/fieldclub/main.py", "docs/DESIGN.md"))
    command = [sys.executable, str(SCRIPT), "same-build", "--pr", "7", "--serves", SERVED, "--head", HEAD]
    command += ["--action", "synchronize", "--attempt", "1"]

    result = subprocess.run(command, env=gh_env(gh), capture_output=True, text=True, timeout=60, check=False)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "build=no\n"


# comment


CLOSED = {"action": "closed", "plan": "release", "slots_result": "success", "deploy_result": "skipped"}


def comment(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """Run `comment` as the workflow does: for a run that deployed and woke its preview, unless told not."""
    values = {
        "pr": "7",
        "head": HEAD,
        "action": "synchronize",
        "plan": "deploy",
        "slots-result": "success",
        "deploy-result": "success",
        "full": "",
        "url": URL,
    } | {name.replace("_", "-"): value for name, value in given.items()}
    return run(gh, "comment", *(f"--{name}={value}" for name, value in values.items()))


def comments(
    gh: Gh,
    *existing: dict[str, Any],
    state: str = "open",
    head: str = HEAD,
    base: str = "main",
    before: int = 0,
) -> None:
    """The pull request as it is now, and its comments: `before` of other people's, then `existing`."""
    pull(gh, state=state, head=head, base=base)
    others = [{"id": 1000 + n, "user": {"login": "someone"}, "body": "hello"} for n in range(before)]
    gh.answer("GET", f"repos/{REPO}/issues/7/comments", pages=paged([*others, *existing]))
    gh.answer("POST", f"repos/{REPO}/issues/7/comments", json={})
    for found in existing:
        gh.answer("PATCH", f"repos/{REPO}/issues/comments/{found['id']}", json={})


def ours(comment_id: int, body: str = f"{MARKER}\nold") -> dict[str, Any]:
    return {"id": comment_id, "user": {"login": "github-actions[bot]"}, "body": body}


def body_of(call: list[str]) -> str:
    (body,) = [call[i + 1].removeprefix("body=") for i, arg in enumerate(call) if arg == "-f"]
    return body


def written(gh: Gh) -> str:
    """The one comment the run wrote, made or edited."""
    (write,) = gh.writes()
    body = body_of(write)
    assert body.startswith(MARKER + "\n")
    return body


def test_a_preview_that_answers_is_given_with_its_whole_commit_and_address(gh: Gh) -> None:
    comments(gh)

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    (post,) = gh.writes()
    assert post[:4] == ["api", "--method", "POST", f"repos/{REPO}/issues/7/comments"]
    body = written(gh)
    assert f"Preview of {COMMIT_LINK}: {URL}" in body
    assert "live site's last nightly copy" in body


SERVED_LINK = f"[{SERVED}]({SERVER}/{REPO}/commit/{SERVED})"
# A run whose `slots` job kept the preview: its `deploy` job was skipped.
KEPT = {"deploy_result": "skipped", "kept": SERVED}


def test_a_kept_preview_says_which_commit_it_still_serves_and_why(gh: Gh) -> None:
    comments(gh, ours(9))

    result = comment(gh, **KEPT)

    assert result.returncode == 0, result.stderr
    (patch,) = gh.writes()
    assert patch[2] == "PATCH"
    body = written(gh)
    assert (
        f"At {COMMIT_LINK} the preview at {URL} still serves the build of {SERVED_LINK}, because only "
        "documents have changed since, so nothing was built."
    ) in body
    assert "live site's last nightly copy" in body
    for wrong in ("failed", "no preview", "Removing", "label"):
        assert wrong not in body


def test_a_preview_kept_at_the_head_itself_says_so_as_a_deploy_would(gh: Gh) -> None:
    """A review of the head the slot already serves keeps it: the build is the head's own."""
    comments(gh, ours(9))

    comment(gh, action="review", deploy_result="skipped", kept=HEAD)

    body = written(gh)
    assert f"Preview of {COMMIT_LINK}: {URL}" in body
    assert "only documents" not in body
    assert "still serves" not in body


def test_a_kept_preview_gets_a_comment_where_there_was_none(gh: Gh) -> None:
    comments(gh)

    comment(gh, **KEPT)

    (post,) = gh.writes()
    assert post[2] == "POST"
    assert SERVED_LINK in written(gh)


@pytest.mark.parametrize("now", [{"head": OTHER}, {"state": "closed"}], ids=["moved-on", "closed"])
def test_a_kept_preview_of_a_pull_request_that_has_moved_on_writes_nothing(
    gh: Gh, now: dict[str, Any]
) -> None:
    comments(gh, ours(9), **now)

    result = comment(gh, **KEPT)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_preview_kept_but_with_no_address_says_it_failed(gh: Gh) -> None:
    comments(gh)

    comment(gh, url="", **KEPT)

    assert f"The preview of {COMMIT_LINK} failed." in written(gh)


@pytest.mark.parametrize("kept", ["abc123", SERVED.upper(), f"{SERVED}\n::error::x"])
def test_a_kept_commit_that_isnt_a_whole_one_is_refused(gh: Gh, kept: str) -> None:
    comments(gh)

    result = comment(gh, **(KEPT | {"kept": kept}))

    assert result.returncode != 0
    assert gh.calls() == []
    assert_no_runner_commands(result.stdout + result.stderr)


def test_the_comment_already_made_is_edited(gh: Gh) -> None:
    someone = {"id": 5, "user": {"login": "mallory"}, "body": f"{MARKER}\nfake"}
    comments(gh, someone, ours(9), ours(11))

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    (patch,) = gh.writes()
    assert patch[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]


def test_another_comment_of_the_bot_s_isnt_taken_for_it(gh: Gh) -> None:
    comments(gh, ours(9, body="Something else"))

    comment(gh)

    (post,) = gh.writes()
    assert post[2] == "POST"


# A push that may not deploy, and a go-ahead that names another commit.
WAITS = {
    "action": "synchronize",
    "plan": "review",
    "slots_result": "skipped",
    "deploy_result": "skipped",
    "url": "",
}
NAMES_ANOTHER = WAITS | {"action": "review"}


@pytest.mark.parametrize("action", ["opened", "reopened", "synchronize"])
def test_a_push_that_waits_says_how_a_maintainer_starts_the_preview(gh: Gh, action: str) -> None:
    comments(gh)

    result = comment(gh, **(WAITS | {"action": action}))

    assert result.returncode == 0, result.stderr
    (post,) = gh.writes()
    assert post[2] == "POST"
    body = written(gh)
    assert COMMIT_LINK in body
    assert "waits for a maintainer" in body
    assert "first line is `/preview`" in body
    assert "On someone else's pull request an approval does too" in body
    # A review is recorded against the newest commit, whatever the page showed.
    assert "reload" in body
    # Write access isn't what it takes: a collaborator has it, and their review starts nothing.
    assert "write access" not in body
    assert "label" not in body
    assert "@" not in body.replace(MARKER, "")


def test_a_go_ahead_that_names_another_commit_says_to_send_it_again_on_the_head(gh: Gh) -> None:
    comments(gh, ours(9, body=f"{MARKER}\nPreview of an earlier commit: {URL}"))

    result = comment(gh, **NAMES_ANOTHER)

    assert result.returncode == 0, result.stderr
    (patch,) = gh.writes()
    assert patch[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]
    body = written(gh)
    assert COMMIT_LINK in body
    assert "The newest review is a go-ahead for another commit" in body
    assert "reload" in body
    assert "again" in body
    assert "fly.dev" not in body
    assert "label" not in body


@pytest.mark.parametrize("given", [WAITS, NAMES_ANOTHER], ids=["push", "review"])
def test_a_wait_for_a_pull_request_closed_since_writes_nothing(gh: Gh, given: dict[str, str]) -> None:
    comments(gh, ours(9), state="closed")

    result = comment(gh, **given)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_plan_the_script_doesnt_know_says_the_run_couldnt_decide(gh: Gh) -> None:
    comments(gh)

    comment(gh, plan="unheard-of", slots_result="skipped", deploy_result="skipped", url="")

    assert "couldn't decide" in written(gh)


@pytest.mark.parametrize("action", ["synchronize", "review"])
def test_a_change_to_documents_alone_makes_no_new_comment(gh: Gh, action: str) -> None:
    comments(gh)

    comment(gh, action=action, plan="release", slots_result="success", deploy_result="skipped", url="")

    assert gh.writes() == []


def test_a_change_to_documents_alone_says_so_in_the_comment_there_is_and_never_asks_for_a_go_ahead(
    gh: Gh,
) -> None:
    comments(gh, ours(9))

    comment(gh, plan="release", slots_result="success", deploy_result="skipped", url="")

    body = written(gh)
    assert "changes only documents, so it has no preview" in body
    assert COMMIT_LINK in body
    assert "label" not in body


@pytest.mark.parametrize("action", ["synchronize", "review", "closed"])
def test_a_run_a_later_one_speaks_for_writes_no_comment(gh: Gh, action: str) -> None:
    """`none` means one thing: a later run speaks for the pull request."""
    comments(gh, ours(9))

    result = comment(gh, action=action, plan="none", slots_result="skipped", deploy_result="skipped", url="")

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_release_for_a_go_ahead_on_a_closed_pull_request_says_it_is_closed(gh: Gh) -> None:
    comments(gh, ours(9), state="closed")

    comment(gh, url="", **(CLOSED | {"action": "review"}))

    assert "This pull request is closed, and has no preview now." in written(gh)


def test_a_release_for_a_pull_request_whose_base_isnt_main_says_so(gh: Gh) -> None:
    comments(gh, ours(9), base="develop")

    comment(gh, url="", **(CLOSED | {"action": "synchronize"}))

    body = written(gh)
    assert "This pull request's base isn't `main`, so it has no preview." in body
    assert "documents" not in body


def test_the_comment_is_found_on_a_later_page(gh: Gh) -> None:
    comments(gh, ours(9), before=150)

    comment(gh)

    (patch,) = gh.writes()
    assert patch[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]


def test_a_closed_pull_request_without_a_comment_gets_none(gh: Gh) -> None:
    comments(gh, state="closed")

    result = comment(gh, url="", **CLOSED)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_closed_pull_request_s_comment_says_so(gh: Gh) -> None:
    comments(gh, ours(9), state="closed")

    comment(gh, url="", **CLOSED)

    body = written(gh)
    assert "This pull request is closed, and has no preview now." in body
    assert COMMIT_LINK in body


@pytest.mark.parametrize("action", ["closed", "synchronize"])
def test_a_release_that_failed_says_so(gh: Gh, action: str) -> None:
    comments(gh, state="closed" if action == "closed" else "open")

    comment(gh, url="", **(CLOSED | {"action": action, "slots_result": "failure"}))

    body = written(gh)
    assert "Removing the preview failed, so its slot is still held." in body
    assert RUN_URL in body
    assert COMMIT_LINK in body


def test_all_ten_taken_says_so(gh: Gh) -> None:
    comments(gh)

    comment(gh, full="true", url="", deploy_result="skipped")

    body = written(gh)
    assert "All ten previews are taken" in body
    assert COMMIT_LINK in body
    assert "a maintainer's go-ahead naming its head" in body
    assert "a maintainer's push to their own pull request" in body
    assert "label" not in body


@pytest.mark.parametrize(
    ("slots", "deploy"),
    [("failure", "skipped"), ("success", "failure"), ("success", "skipped"), ("success", "cancelled")],
)
def test_a_preview_that_failed_says_so_with_the_run(gh: Gh, slots: str, deploy: str) -> None:
    comments(gh)

    comment(gh, slots_result=slots, deploy_result=deploy)

    assert f"The preview of {COMMIT_LINK} failed. The run says why: {RUN_URL}" in written(gh)


@pytest.mark.parametrize("plan_given", ["", "something"])
def test_a_run_that_couldnt_decide_says_so_with_the_run(gh: Gh, plan_given: str) -> None:
    comments(gh)

    comment(gh, plan=plan_given, slots_result="skipped", deploy_result="skipped", url="")

    body = written(gh)
    assert COMMIT_LINK in body
    assert RUN_URL in body
    assert "label" not in body


def test_a_run_that_couldnt_decide_says_so_even_of_a_closed_pull_request(gh: Gh) -> None:
    """A run that failed before it could release may have left the slot held."""
    comments(gh, ours(9), state="closed")

    comment(gh, plan="", slots_result="skipped", deploy_result="skipped", url="")

    (patch,) = gh.writes()
    assert patch[2] == "PATCH"
    assert "couldn't decide" in written(gh)


@pytest.mark.parametrize("now", [{"head": OTHER}, {"state": "closed"}], ids=["moved-on", "closed"])
def test_a_run_for_a_pull_request_as_it_no_longer_is_writes_nothing(gh: Gh, now: dict[str, Any]) -> None:
    """A later run speaks for the pull request now, so this one doesn't write over it."""
    comments(gh, ours(9), **now)

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("head", "abc123"),
        ("head", HEAD.upper()),
        ("url", "https://example.com"),
        ("url", "https://openantiquity-preview-04.fly.dev/x"),
        ("pr", "x"),
    ],
)
def test_a_value_that_isnt_what_it_should_be_is_refused(gh: Gh, name: str, value: str) -> None:
    comments(gh)

    result = comment(gh, **{name: value})

    assert result.returncode != 0
    assert gh.calls() == []


@pytest.mark.parametrize(
    "environ",
    [{"GITHUB_SERVER_URL": "javascript:alert(1)"}, {"GITHUB_RUN_ID": "1 2"}, {"GITHUB_RUN_ID": ""}],
)
def test_a_run_address_that_isnt_one_is_refused(gh: Gh, environ: dict[str, str]) -> None:
    comments(gh)

    result = run(gh, "comment", "--pr=7", f"--head={HEAD}", "--action=closed", "--plan=release", **environ)

    assert result.returncode != 0
    assert gh.calls() == []


# What reaches the runner's log


GH_SAYS = "gh: boom\n::set-output name=plan::deploy\nnow ##[set-output name=plan]deploy"


def test_what_gh_says_when_it_fails_is_never_a_command(gh: Gh) -> None:
    """A line on standard error that the runner took for set-output would set `plan`."""
    gh.answer("GET", f"repos/{REPO}/pulls/7", fail=GH_SAYS)

    result = plan(gh)

    assert result.returncode == 1
    assert result.stdout == ""
    assert_no_runner_commands(result.stdout + result.stderr)
    assert "boom" in result.stderr


def test_what_gh_says_when_a_permission_call_fails_is_never_a_command(gh: Gh) -> None:
    ready(gh)
    gh.answer("GET", f"repos/{REPO}/collaborators/alice/permission", fail=GH_SAYS)

    result = plan(gh)

    assert outputs(result) == {"plan": "review"}
    assert_no_runner_commands(result.stdout + result.stderr)


def test_what_gh_says_when_a_comment_fails_is_never_a_command(gh: Gh) -> None:
    comments(gh)
    gh.answer("POST", f"repos/{REPO}/issues/7/comments", fail=GH_SAYS)

    result = comment(gh)

    assert result.returncode == 1
    assert_no_runner_commands(result.stdout + result.stderr)


@pytest.mark.parametrize("value", ["##[error]x", "7\n::error::x"])
def test_a_value_quoted_back_in_a_usage_error_is_never_a_command(gh: Gh, value: str) -> None:
    result = plan(gh, pr=value)

    assert result.returncode == 2
    assert gh.calls() == []
    assert_no_runner_commands(result.stdout + result.stderr)


def test_an_error_nobody_foresaw_is_printed_safely_and_fails(
    gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script(SCRIPT)

    def broken(*_: Any) -> None:
        raise ValueError("::error::boom ##[warning]x")

    monkeypatch.setattr(script, "plan", broken)
    use_env(monkeypatch, gh_env(gh))

    assert (
        script.main(
            ["plan", "--action=closed", "--sender=a", "--actor=a", "--author=a", f"--head={HEAD}", "--pr=7"]
        )
        == 1
    )

    out, err = capsys.readouterr()
    assert "ValueError" in err
    assert_no_runner_commands(out + err)


# Strings spelled in two places


def copied_whole() -> set[str]:
    """Every folder of the repository the Dockerfile copies whole, from its `COPY` lines."""
    found: set[str] = set()
    for line in (REPO_ROOT / "infra" / "Dockerfile").read_text().splitlines():
        words = line.split()
        if not words or words[0] != "COPY":
            continue
        sources = [word for word in words[1:] if not word.startswith("--")][:-1]
        found |= {source.rstrip("/") + "/" for source in sources if (REPO_ROOT / source).is_dir()}
    return found


def test_every_folder_the_dockerfile_copies_whole_is_built_not_documents() -> None:
    folders = copied_whole()
    assert "backend/src/" in folders
    assert folders <= set(load_script(SCRIPT).BUILT_FOLDERS)


def test_a_markdown_file_the_jobs_image_carries_is_more_than_documents(gh: Gh) -> None:
    ready(gh, "alice", changes=files("infra/jobs/README.md"))

    assert outputs(plan(gh)) == {"plan": "deploy"}
