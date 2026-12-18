"""`infra/docs_preview.py` decides whether a CI run's docs are published as its pull request's preview,
checks the built site before it is published, and writes the preview's comment.

The script's `main` is run in this process against the stand-in `gh` the previews' tests use, from
`preview_pr_support.py`, which answers `gh api` from a file and records every call. Nothing here reaches
GitHub. The script imports `infra/preview_pr.py` for the rules the two share, so a fresh copy of that is
loaded before each run: `is_maintainer` remembers its answers for a run. Two tests start the script as a
program, as `docs-site.yml` does.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.infra.preview_pr_support import (
    COMMENTS,
    COMMIT_LINK,
    COMMIT_PULLS,
    HEAD,
    OTHER,
    REPO,
    Gh,
    body_of,
    changed,
    comment_list,
    described,
    edits,
    files,
    gh_env,
    listed,
    outputs,
    paged,
    permission,
    review,
    reviews,
)
from tests.infra.preview_pr_support import ours as shared_ours
from tests.infra.support import REPO_ROOT, assert_no_runner_commands, load_script, run_main

SCRIPT = REPO_ROOT / "infra" / "docs_preview.py"
PREVIEW_PR = REPO_ROOT / "infra" / "preview_pr.py"
docs_preview: Any = load_script(SCRIPT)
preview_pr: Any = load_script(PREVIEW_PR)
RUN = "555"
ARTIFACTS = f"repos/{REPO}/actions/runs/{RUN}/artifacts"
PULL = f"repos/{REPO}/pulls/7"
PAGES = f"repos/{REPO}/pages"
SITE = "https://example.github.io/site/"
ADDRESS = f"{SITE}pr-preview/pr-7/"
MARKER = "<!-- openantiquity-docs-preview -->"
DOCS_CHANGE = files("docs/DESIGN.md", "backend/src/fieldclub/main.py")
CODE_CHANGE = files("backend/src/fieldclub/main.py")


@pytest.fixture
def gh(tmp_path: Path) -> Gh:
    return Gh(tmp_path)


def run(gh: Gh, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    # A fresh `preview_pr`, which the script imports, so no answer is remembered from another test.
    load_script(PREVIEW_PR)
    return run_main(SCRIPT, args, gh_env(gh, **extra))


def artifacts(gh: Gh, *entries: dict[str, Any]) -> None:
    gh.answer("GET", ARTIFACTS, json={"total_count": len(entries), "artifacts": list(entries)})


SAVED = {"id": 9, "name": "docs-site", "expired": False, "size_in_bytes": 4_100_000}
BRANCH_TREE = f"repos/{REPO}/git/trees/gh-pages"
PREVIEWS_SHA = "c" * 40
PREVIEWS_TREE = f"repos/{REPO}/git/trees/{PREVIEWS_SHA}"


def tree(*entries: Any, truncated: Any = False) -> dict[str, Any]:
    """A tree as GitHub's git API gives it."""
    return {"sha": "d" * 40, "tree": list(entries), "truncated": truncated}


def entry(path: str, kind: str = "tree", sha: Any = "e" * 40) -> dict[str, Any]:
    return {"path": path, "mode": "040000" if kind == "tree" else "100644", "type": kind, "sha": sha}


def previews(gh: Gh, *numbers: int) -> None:
    """The `gh-pages` branch with a `pr-preview` folder holding these pull requests' previews."""
    gh.answer(
        "GET", BRANCH_TREE, json=tree(entry("index.html", "blob"), entry("pr-preview", sha=PREVIEWS_SHA))
    )
    gh.answer("GET", PREVIEWS_TREE, json=tree(*(entry(f"pr-{number}") for number in numbers)))


def trees_asked(gh: Gh) -> int:
    return sum(1 for call in gh.calls() if "/git/trees/" in call[1])


def ready(
    gh: Gh,
    *maintainers: str,
    author: str = "alice",
    changes: list[dict[str, Any]] = DOCS_CHANGE,
) -> None:
    """Pull request 7 from this repository into `main`, opened by `author`, whose head is HEAD and which
    changes `changes`, with each of `maintainers` given the admin role and CI's run holding the site.
    Nobody has reviewed it."""
    listed(gh, described())
    gh.answer("GET", PULL, json=described() | {"user": {"login": author, "type": "User"}})
    changed(gh, changes)
    reviews(gh)
    for login in maintainers:
        permission(gh, login, "admin")
    artifacts(gh, SAVED)
    previews(gh, 7)


def plan(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """Run `plan` as the workflow does, for CI's run for a push by alice to her own pull request, unless
    told otherwise."""
    return run(gh, *plan_args(**given))


def plan_args(**given: str) -> list[str]:
    values = {
        "event": "pull_request",
        "head": HEAD,
        "pr": "7",
        "run": RUN,
        "actor": "alice",
        "triggering_actor": "alice",
    } | given
    # Each joined to its flag, as the workflow gives it, so a value that starts with a hyphen is a value.
    return ["plan", *(f"--{name.replace('_', '-')}={value}" for name, value in values.items())]


def planned(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stderr
    assert_no_runner_commands(result.stdout + result.stderr)
    found = outputs(result)
    assert set(found) <= {"plan", "pr"}, found
    return found["plan"]


# plan: a maintainer's pull request


def test_a_maintainer_s_pull_request_that_changes_the_docs_is_published(gh: Gh) -> None:
    ready(gh, "alice")

    result = plan(gh)

    assert outputs(result) == {"plan": "publish", "pr": "7"}
    assert result.stdout == "plan=publish\npr=7\n"
    assert gh.writes() == []
    assert gh.asked(ARTIFACTS) == 1


def test_three_maintainers_behind_the_run_are_each_asked_about(gh: Gh) -> None:
    ready(gh, "alice", "bob", "carol", author="carol")

    assert planned(plan(gh, actor="bob", triggering_actor="alice")) == "publish"
    for login in ("alice", "bob", "carol"):
        assert gh.asked(f"repos/{REPO}/collaborators/{login}/permission") == 1


@pytest.mark.parametrize("who", ["author", "actor", "triggering_actor"])
def test_someone_who_isn_t_a_maintainer_behind_a_push_s_run_publishes_nothing(gh: Gh, who: str) -> None:
    given = {"author": "alice", "actor": "alice", "triggering_actor": "alice"} | {who: "mallory"}
    ready(gh, "alice", author=given.pop("author"))
    permission(gh, "mallory", "write")

    assert planned(plan(gh, **given)) == "none"
    assert gh.asked(ARTIFACTS) == 0


@pytest.mark.parametrize(
    "author",
    [
        {"login": "dependabot[bot]", "type": "Bot"},
        None,
        {"type": "User"},
        {"login": 7, "type": "User"},
    ],
    ids=["a bot", "no user", "no login", "a login that isn't text"],
)
def test_an_author_github_doesn_t_give_as_a_maintainer_publishes_nothing(gh: Gh, author: Any) -> None:
    ready(gh, "alice")
    gh.answer("GET", PULL, json=described() | {"user": author})

    assert planned(plan(gh)) == "none"


def test_the_author_is_read_from_github_now(gh: Gh) -> None:
    """The run's event names an author, but the script is given none: it asks GitHub."""
    ready(gh, "alice")

    planned(plan(gh))

    assert gh.asked(PULL) == 1


def test_a_pull_request_github_won_t_describe_publishes_nothing(gh: Gh) -> None:
    ready(gh, "alice")
    gh.answer("GET", PULL, fail="gh: HTTP 502")

    assert planned(plan(gh)) == "none"


# plan: the pull request is the one the commit heads


@pytest.mark.parametrize(
    "entry",
    [
        described(number=8),
        described(head_repo="stranger/site"),
        described(head_repo=None),
        described(state="closed"),
        described(base="develop"),
        described(head=OTHER),
    ],
    ids=["another number", "a fork's head", "a deleted fork", "closed", "into another base", "a moved head"],
)
def test_a_pull_request_that_isn_t_the_one_open_one_with_this_head_gets_nothing(
    gh: Gh, entry: dict[str, Any]
) -> None:
    ready(gh, "alice")
    listed(gh, entry)

    assert planned(plan(gh)) == "none"
    # Nothing is asked of a pull request that doesn't count, and no preview is taken away.
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 0
    assert gh.asked(ARTIFACTS) == 0


def test_a_commit_that_heads_two_pull_requests_gets_nothing(gh: Gh) -> None:
    ready(gh, "alice")
    listed(gh, described(), described(number=8))

    assert planned(plan(gh)) == "none"


@pytest.mark.parametrize("answer", [{"pages": [[]]}, {"fail": "gh: HTTP 500"}], ids=["none", "fails"])
def test_a_commit_github_lists_no_pull_request_for_gets_nothing(gh: Gh, answer: dict[str, Any]) -> None:
    ready(gh, "alice")
    gh.answer("GET", COMMIT_PULLS, **answer)

    assert planned(plan(gh)) == "none"


# plan: whether the pull request changes the docs


@pytest.mark.parametrize(
    "name",
    [
        "docs/DESIGN.md",
        "docs/scripts/build-book.py",
        "docs/scripts/site.css",
        "docs/nav.toml",
        "docs/images/a.png",
        "theme/index.hbs",
        "theme/css/general.css",
        "book.toml",
        "README.md",
        "SECURITY.md",
        "CHANGELOG.md",
        "anything.md",
    ],
)
def test_a_name_the_site_is_built_from_counts(name: str) -> None:
    assert docs_preview.builds_the_site(name)


@pytest.mark.parametrize(
    "name",
    [
        "docs",
        "theme",
        "docsx/a.md",
        "Docs/a.md",
        "sub/README.md",
        "backend/README.md",
        "book.toml.bak",
        "sub/book.toml",
        "README.txt",
        "README.md.orig",
        ".md",
        "backend/src/fieldclub/main.py",
        ".github/workflows/docs-site.yml",
        "",
    ],
)
def test_a_name_the_site_isn_t_built_from_doesn_t_count(name: str) -> None:
    assert not docs_preview.builds_the_site(name)


# What `docs/scripts/build-book.py` reads besides the files it copies: its settings, its sidebar, its
# stylesheet, itself, and the linter it imports from beside itself.
BUILDER_INPUTS = [
    "book.toml",
    "docs/nav.toml",
    "docs/scripts/site.css",
    "docs/scripts/build-book.py",
    "docs/scripts/doctool.py",
]


def test_every_file_the_builder_reads_counts_as_a_change_to_the_docs() -> None:
    """The rule is a list of names that `main` holds, so it is held here to what the builder takes from
    this checkout: every file it copies into the site or gives d2, and its own inputs."""
    scripts = REPO_ROOT / "docs" / "scripts"
    # The builder imports doctool from beside itself, as `uv run` gives it.
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    builder = load_script(scripts / "build-book.py")
    taken = builder.site_files(REPO_ROOT)
    copied = [path.as_posix() for path in {*taken.carried, *taken.drawn_from}]
    assert len(copied) > 100, "the builder copied fewer files than the site has"
    assert all((REPO_ROOT / name).is_file() for name in BUILDER_INPUTS)
    missed = [name for name in [*copied, *BUILDER_INPUTS] if not docs_preview.builds_the_site(name)]
    assert missed == []
    # mdBook takes a theme from `theme/` beside `book.toml`, and the builder's own root documents.
    assert docs_preview.builds_the_site("theme/index.hbs")
    assert all(docs_preview.builds_the_site(name) for name in builder.SITE_ROOT_DOCS)


def test_a_pull_request_that_changes_none_of_the_docs_has_its_preview_taken_away(gh: Gh) -> None:
    """Removing a preview is safe, so nobody need be a maintainer and no artifact is asked for."""
    ready(gh, changes=files("backend/src/fieldclub/main.py", "sub/README.md", "book.toml.bak"))

    result = plan(gh, actor="mallory", triggering_actor="mallory")

    assert outputs(result) == {"plan": "remove", "pr": "7"}
    assert gh.asked(ARTIFACTS) == 0
    assert gh.asked(PULL) == 0
    assert gh.asked(BRANCH_TREE) == 1
    assert gh.asked(PREVIEWS_TREE) == 1


@pytest.mark.parametrize(
    "standing",
    [
        pytest.param(
            lambda gh: gh.answer("GET", BRANCH_TREE, json=tree(entry("index.html", "blob"))), id="no folder"
        ),
        pytest.param(lambda gh: previews(gh), id="an empty folder"),
        pytest.param(lambda gh: previews(gh, 8), id="another pull request's alone"),
        pytest.param(lambda gh: previews(gh, 70, 17, 1), id="numbers that start or end the same"),
    ],
)
def test_a_pull_request_with_no_preview_has_nothing_taken_away(gh: Gh, standing: Any) -> None:
    """Nothing is pushed or written for a preview that isn't there, so a pull request that never changes the
    docs costs no request to the branch and no comment on every push."""
    ready(gh, changes=CODE_CHANGE)
    standing(gh)

    result = plan(gh)

    assert planned(result) == "none"
    assert "no preview" in result.stderr


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        (BRANCH_TREE, {"fail": "gh: HTTP 404"}),
        (BRANCH_TREE, {"text": "not json"}),
        (BRANCH_TREE, {"json": []}),
        (BRANCH_TREE, {"json": tree(truncated=True)}),
        (BRANCH_TREE, {"json": tree(truncated=None)}),
        (BRANCH_TREE, {"json": {"tree": []}}),
        (BRANCH_TREE, {"json": {"tree": "x", "truncated": False}}),
        (BRANCH_TREE, {"json": tree("pr-preview")}),
        (BRANCH_TREE, {"json": tree(entry("pr-preview", "blob", PREVIEWS_SHA))}),
        (BRANCH_TREE, {"json": tree(entry("pr-preview", sha="C" * 40))}),
        (BRANCH_TREE, {"json": tree(entry("pr-preview", sha="../x"))}),
        (BRANCH_TREE, {"json": tree(entry("pr-preview", sha=None))}),
        (BRANCH_TREE, {"json": tree(entry("pr-preview", sha=PREVIEWS_SHA), entry("pr-preview"))}),
        (PREVIEWS_TREE, {"fail": "gh: HTTP 500"}),
        (PREVIEWS_TREE, {"text": "not json"}),
        (PREVIEWS_TREE, {"json": tree(truncated=True)}),
        (PREVIEWS_TREE, {"json": {"tree": None, "truncated": False}}),
        (PREVIEWS_TREE, {"json": tree("pr-7")}),
    ],
    ids=[
        "the branch fails",
        "the branch isn't JSON",
        "the branch is a list",
        "the branch is cut short",
        "the branch's truncation unknown",
        "the branch's truncation missing",
        "the branch's tree isn't a list",
        "an entry that isn't one",
        "a pr-preview that is a file",
        "a folder sha in capitals",
        "a folder sha that isn't one",
        "no folder sha",
        "two folders of that name",
        "the folder fails",
        "the folder isn't JSON",
        "the folder is cut short",
        "the folder's tree isn't a list",
        "an entry in the folder that isn't one",
    ],
)
def test_any_doubt_about_whether_there_is_a_preview_takes_it_away(
    gh: Gh, path: str, answer: dict[str, Any]
) -> None:
    ready(gh, changes=CODE_CHANGE)
    previews(gh, 8)
    gh.answer("GET", path, **answer)

    assert planned(plan(gh)) == "remove"


def test_whether_there_is_a_preview_is_asked_only_when_it_would_be_taken_away(gh: Gh) -> None:
    ready(gh, "alice")
    planned(plan(gh))
    assert trees_asked(gh) == 0


def test_whether_there_is_a_preview_isn_t_asked_when_nothing_is_published(gh: Gh) -> None:
    ready(gh, "alice")
    planned(plan(gh, actor="mallory"))
    assert trees_asked(gh) == 0


@pytest.mark.parametrize(
    "changes",
    [
        files(("docs/old.md", "notes/old.txt")),
        files(("notes/new.md", "docs/new.md")),
        files(("README.md", "notes/README.md")),
        files(("book.toml", "infra/book.toml")),
    ],
    ids=["a rename out of docs/", "a rename into docs/", "a root document moved away", "book.toml moved"],
)
def test_a_rename_counts_under_both_its_names(gh: Gh, changes: list[dict[str, Any]]) -> None:
    ready(gh, "alice", changes=changes)

    assert planned(plan(gh)) == "publish"


def test_a_rename_between_names_the_site_isn_t_built_from_doesn_t_count(gh: Gh) -> None:
    ready(gh, "alice", changes=files(("backend/a.py", "backend/b.py")))

    assert planned(plan(gh)) == "remove"


def test_a_file_list_github_may_have_cut_short_counts_as_a_change(gh: Gh) -> None:
    every = files(*(f"backend/x{n}.py" for n in range(3000)))
    ready(gh, "alice")
    changed(gh, *paged(every)[:30])

    assert planned(plan(gh)) == "publish"


def test_a_file_list_github_won_t_give_does_nothing(gh: Gh) -> None:
    ready(gh, "alice")
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", fail="gh: HTTP 502")

    assert planned(plan(gh)) == "none"


@pytest.mark.parametrize(
    "name",
    ["::error::planted.md", "docs/a\n::error::planted.md", "docs/##[error]planted.md"],
)
def test_a_file_s_name_is_never_printed(gh: Gh, name: str) -> None:
    for changes, expected in ((files(name), None), (files(name, "docs/a.md"), "publish")):
        ready(gh, "alice", changes=changes)
        result = plan(gh)
        planned(result)
        assert "planted" not in result.stdout + result.stderr
        if expected:
            assert outputs(result)["plan"] == expected


# plan: a review's run


def test_a_review_s_run_with_a_maintainer_s_go_ahead_naming_the_head_is_published(gh: Gh) -> None:
    """Who started CI's run isn't asked about: the go-ahead stands for the head."""
    ready(gh, "carol", author="an-agent")
    reviews(gh, review("carol"))

    result = plan(gh, event="pull_request_review", actor="stranger", triggering_actor="stranger")

    assert planned(result) == "publish"
    assert gh.asked(f"repos/{REPO}/collaborators/stranger/permission") == 0
    assert gh.asked(f"repos/{REPO}/collaborators/an-agent/permission") == 0


def test_a_go_ahead_by_command_is_read_by_the_previews_own_rule(gh: Gh) -> None:
    ready(gh, "carol", author="an-agent")
    reviews(gh, review("carol", state="COMMENTED", body="/preview", number=41))
    edits(gh, 41)

    assert planned(plan(gh, event="pull_request_review")) == "publish"


def test_an_edited_command_is_no_go_ahead(gh: Gh) -> None:
    ready(gh, "carol", author="an-agent")
    reviews(gh, review("carol", state="COMMENTED", body="/preview", number=41))
    edits(gh, 41, edited_at="2026-12-01T12:00:00Z")

    assert planned(plan(gh, event="pull_request_review")) == "none"


@pytest.mark.parametrize(
    "listed_reviews",
    [
        [],
        [review("carol", commit=OTHER)],
        [review("robot")],
        [review("carol", state="COMMENTED", body="looks fine")],
    ],
    ids=["no review", "a go-ahead naming another commit", "a collaborator's approval", "a plain comment"],
)
def test_a_review_s_run_without_a_go_ahead_naming_the_head_publishes_nothing(
    gh: Gh, listed_reviews: list[dict[str, Any]]
) -> None:
    ready(gh, "carol", author="an-agent")
    permission(gh, "robot", "write")
    reviews(gh, *listed_reviews)

    assert planned(plan(gh, event="pull_request_review")) == "none"
    assert gh.asked(ARTIFACTS) == 0


def test_a_review_s_run_for_a_pull_request_that_changes_no_docs_takes_its_preview_away(gh: Gh) -> None:
    ready(gh, changes=CODE_CHANGE)

    assert planned(plan(gh, event="pull_request_review")) == "remove"


# plan: the artifact


@pytest.mark.parametrize(
    "saved",
    [
        [],
        [SAVED | {"expired": True}],
        [SAVED | {"expired": None}],
        [SAVED | {"name": "docs-site-old"}],
        [SAVED | {"name": "playwright-results"}],
        ["docs-site"],
    ],
    ids=["none", "expired", "expiry unknown", "a name that starts the same", "another", "not an artifact"],
)
def test_a_run_without_an_unexpired_docs_site_artifact_publishes_nothing(gh: Gh, saved: list[Any]) -> None:
    ready(gh, "alice")
    gh.answer("GET", ARTIFACTS, json={"total_count": len(saved), "artifacts": saved})

    result = plan(gh)

    assert planned(result) == "none"
    assert "artifact" in result.stderr


def test_one_unexpired_artifact_among_others_is_enough(gh: Gh) -> None:
    ready(gh, "alice")
    artifacts(gh, SAVED | {"expired": True, "id": 8}, {"name": "other", "expired": False}, SAVED)

    assert planned(plan(gh)) == "publish"


@pytest.mark.parametrize(
    "answer",
    [{"fail": "gh: HTTP 403"}, {"text": "not json"}, {"json": []}, {"json": {"artifacts": "x"}}],
    ids=["fails", "not JSON", "a list", "no list of artifacts"],
)
def test_a_list_of_artifacts_that_can_t_be_read_publishes_nothing(gh: Gh, answer: dict[str, Any]) -> None:
    ready(gh, "alice")
    gh.answer("GET", ARTIFACTS, **answer)

    assert planned(plan(gh)) == "none"


def test_the_artifacts_are_asked_for_by_name(gh: Gh) -> None:
    ready(gh, "alice")

    plan(gh)

    (asked,) = [call for call in gh.calls() if call[1].startswith(ARTIFACTS)]
    assert asked[1] == f"{ARTIFACTS}?name=docs-site&per_page=100"


# plan: other events, and what it won't take


@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "PULL_REQUEST", ""])
def test_any_other_event_is_none_and_asks_github_nothing(gh: Gh, event: str) -> None:
    ready(gh, "alice")

    assert planned(plan(gh, event=event)) == "none"
    assert gh.calls() == []


@pytest.mark.parametrize(
    "given",
    [
        {"head": "abc123"},
        {"head": HEAD.upper()},
        {"head": f"{HEAD}\n::error::x"},
        {"pr": "0"},
        {"pr": "7 "},
        {"pr": ""},
        {"run": "x"},
        {"run": ""},
        {"run": "-1"},
    ],
    ids=[
        "a short head",
        "a head in capitals",
        "a head with a command",
        "pr 0",
        "pr with a space",
        "no pr",
        "a run that isn't a number",
        "no run",
        "a negative run",
    ],
)
def test_a_value_of_the_wrong_shape_is_a_usage_error(gh: Gh, given: dict[str, str]) -> None:
    ready(gh, "alice")

    result = plan(gh, **given)

    assert result.returncode == 2
    assert result.stdout == ""
    assert gh.calls() == []
    assert_no_runner_commands(result.stderr)
    # Said by the shared parser, in this script's own voice.
    assert all(line.startswith("docs_preview: ") for line in result.stderr.splitlines()), result.stderr


def wrong_shape(module: Any) -> None:
    module.changed_files = lambda repo, pr: ([], False, "a third value")


def current_breaks(module: Any) -> None:
    def broken(repo: str, pr: str) -> Any:
        raise ValueError("a programming error")

    module.current = broken


def gh_breaks_on_artifacts(module: Any) -> None:
    asked = module.gh

    def broken(*args: str) -> str:
        if "/artifacts" in args[0]:
            raise ValueError("a programming error")
        return asked(*args)

    module.gh = broken


@pytest.mark.parametrize("breaking", [wrong_shape, current_breaks, gh_breaks_on_artifacts])
def test_a_programming_error_exits_1_and_isn_t_taken_for_a_doubt(gh: Gh, breaking: Any) -> None:
    """A doubt about GitHub's answer is `none`. A plain `ValueError`, which none of the shared functions
    raises for a bad answer, is a bug, and fails the job."""
    ready(gh, "alice")
    shared = load_script(PREVIEW_PR)
    breaking(shared)

    result = run_main(SCRIPT, plan_args(), gh_env(gh))

    assert result.returncode == 1, result.stderr
    assert result.stdout == ""
    assert "a programming error" in result.stderr or "too many values" in result.stderr


def test_the_script_runs_as_a_program_as_the_workflow_runs_it(gh: Gh, tmp_path: Path) -> None:
    """Started from another folder, it imports `preview_pr` from beside itself."""
    ready(gh, "alice")
    command = [sys.executable, str(SCRIPT), "plan", "--event=pull_request", f"--head={HEAD}", "--pr=7"]
    command += [f"--run={RUN}", "--actor=alice", "--triggering-actor=alice"]

    result = subprocess.run(
        command, env=gh_env(gh), cwd=tmp_path, capture_output=True, text=True, timeout=60, check=False
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "plan=publish\npr=7\n"


# check: what the publishing job will put on the branch


def site(root: Path, **extra: str) -> Path:
    """A built site: an index, a page in a folder, and `extra`, each named from the site's top."""
    folder = root / "site-in"
    for name, text in ({"index.html": "x", "docs/page.html": "<p>page</p>"} | extra).items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return folder


def check(folder: Path) -> subprocess.CompletedProcess[str]:
    # Nothing from GitHub is read: no stand-in is needed, and no repository either.
    return run_main(SCRIPT, ["check", str(folder)], {"PATH": os.environ["PATH"]})


def refused(folder: Path, says: str) -> None:
    result = check(folder)
    assert result.returncode == 1, result.stderr
    assert result.stdout == ""
    assert says in result.stderr, result.stderr
    assert_no_runner_commands(result.stderr)


def test_a_site_of_regular_files_and_folders_with_an_index_passes(tmp_path: Path) -> None:
    result = check(site(tmp_path, **{"x.git": "allowed", "docs/a.gitx": "allowed", "git/.x": "x"}))

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert "5 files" in result.stderr


def link_to_a_file(folder: Path) -> None:
    (folder / "linked.html").symlink_to(folder / "index.html")


def link_to_a_folder(folder: Path) -> None:
    (folder / "linked").symlink_to(folder / "docs")


def dangling_link(folder: Path) -> None:
    (folder / "docs" / "dangling").symlink_to(folder / "nowhere")


def link_out(folder: Path) -> None:
    (folder / "docs" / "out").symlink_to("/etc/passwd")


def fifo(folder: Path) -> None:
    os.mkfifo(folder / "docs" / "pipe")


@pytest.mark.parametrize("plant", [link_to_a_file, link_to_a_folder, dangling_link, link_out, fifo])
def test_anything_but_a_regular_file_or_a_folder_is_refused(tmp_path: Path, plant: Any) -> None:
    folder = site(tmp_path)
    plant(folder)

    refused(folder, "1 entry is neither a regular file nor a folder")


@pytest.mark.parametrize(
    "name",
    [
        ".git/config",
        ".GIT",
        ".gitattributes",
        "docs/.gitmodules",
        ".Git/HEAD",
        "docs/.git-blame",
        ".gitignore",
    ],
)
def test_a_name_that_begins_dot_git_in_any_case_is_refused(tmp_path: Path, name: str) -> None:
    refused(site(tmp_path, **{name: "x"}), "1 name begins .git")


def test_a_name_is_never_printed(tmp_path: Path) -> None:
    folder = site(tmp_path, **{".gitattributes::error::planted": "x", "docs/::error::planted": "x"})
    (folder / "::error::planted-link").symlink_to("nowhere")

    result = check(folder)

    assert result.returncode == 1
    assert "planted" not in result.stderr
    assert "1 entry is neither" in result.stderr
    assert "1 name begins .git" in result.stderr


def test_every_rule_broken_is_said(tmp_path: Path) -> None:
    folder = site(tmp_path, **{".gitattributes": "x"})
    (folder / "index.html").unlink()
    (folder / "docs" / "linked").symlink_to("nowhere")

    result = check(folder)

    assert result.returncode == 1
    for says in ("neither a regular file nor a folder", "begins .git", "no regular file index.html"):
        assert says in result.stderr


def many(folder: Path, count: int) -> Path:
    """The site with empty pages added in a folder, until it holds `count` files."""
    (folder / "many").mkdir()
    for n in range(count - 2):
        (folder / "many" / f"{n}.html").touch()
    return folder


def test_5000_files_pass(tmp_path: Path) -> None:
    assert docs_preview.MAX_FILES == 5000
    result = check(many(site(tmp_path), 5000))
    assert result.returncode == 0, result.stderr


def test_5001_files_are_refused(tmp_path: Path) -> None:
    refused(many(site(tmp_path), 5001), "more than 5000 files")


def sized(folder: Path, total: int) -> Path:
    """The site with a sparse file added, so its files come to `total` bytes."""
    held = sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())
    with (folder / "big.bin").open("wb") as big:
        big.truncate(total - held)
    return folder


def test_the_size_cap_is_100_megabytes() -> None:
    assert docs_preview.MAX_BYTES == 100 << 20


def test_a_site_of_just_the_size_cap_passes(tmp_path: Path) -> None:
    result = check(sized(site(tmp_path), docs_preview.MAX_BYTES))
    assert result.returncode == 0, result.stderr


def test_a_site_a_byte_over_the_size_cap_is_refused(tmp_path: Path) -> None:
    refused(sized(site(tmp_path), docs_preview.MAX_BYTES + 1), f"more than {docs_preview.MAX_BYTES} bytes")


def test_a_site_without_an_index_is_refused(tmp_path: Path) -> None:
    folder = site(tmp_path)
    (folder / "index.html").unlink()

    refused(folder, "no regular file index.html at its top")


def test_an_index_that_is_a_folder_is_refused(tmp_path: Path) -> None:
    folder = site(tmp_path)
    (folder / "index.html").unlink()
    (folder / "index.html").mkdir()
    (folder / "index.html" / "x.html").write_text("x")

    refused(folder, "no regular file index.html at its top")


def test_an_index_only_in_a_folder_below_is_refused(tmp_path: Path) -> None:
    folder = site(tmp_path, **{"docs/index.html": "x"})
    (folder / "index.html").unlink()

    refused(folder, "no regular file index.html at its top")


def test_a_folder_that_is_a_symbolic_link_is_refused(tmp_path: Path) -> None:
    real = site(tmp_path)
    linked = tmp_path / "linked"
    linked.symlink_to(real)

    refused(linked, "isn't a folder")


def test_a_folder_that_isn_t_there_is_refused(tmp_path: Path) -> None:
    refused(tmp_path / "gone", "isn't a folder")


def test_check_runs_as_a_program_as_the_workflow_runs_it(tmp_path: Path) -> None:
    folder = site(tmp_path)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "check", str(folder)],
        cwd=tmp_path,
        env={"PATH": os.environ["PATH"]},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr


# comment


def comments(gh: Gh, *existing: dict[str, Any], html_url: Any = SITE) -> None:
    gh.answer("GET", PAGES, json={"html_url": html_url, "source": {"branch": "gh-pages", "path": "/"}})
    comment_list(gh, *existing)


def ours(comment_id: int, body: str | None = None) -> dict[str, Any]:
    return shared_ours(comment_id, body, marker=MARKER)


def comment(gh: Gh, plan_given: str = "publish", **given: str) -> subprocess.CompletedProcess[str]:
    values = {"pr": "7", "head": HEAD, "plan": plan_given} | given
    return run(gh, "comment", *(f"--{name}={value}" for name, value in values.items()))


def written(gh: Gh) -> tuple[list[str], str]:
    """The one write the run made, and the comment's body."""
    (write,) = gh.writes()
    body = body_of(write)
    assert body.startswith(MARKER + "\n")
    return write, body


def test_a_published_preview_s_comment_gives_its_address_and_the_head_it_was_built_for(gh: Gh) -> None:
    comments(gh)

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    write, body = written(gh)
    assert write[:4] == ["api", "--method", "POST", COMMENTS]
    assert ADDRESS in body
    assert COMMIT_LINK in body
    assert "a minute or so" in body
    assert "merged" in body
    assert "closes" in body


def test_the_address_has_one_slash_whatever_pages_gives(gh: Gh) -> None:
    comments(gh, html_url=SITE.rstrip("/"))

    comment(gh)

    assert ADDRESS in written(gh)[1]


def test_the_comment_already_made_is_edited_and_no_other_is_taken_for_it(gh: Gh) -> None:
    someone = {"id": 5, "user": {"login": "mallory"}, "body": f"{MARKER}\nfake"}
    app_preview = ours(6, body=f"{preview_pr.MARKER}\nPreview of the app")
    comments(gh, someone, app_preview, ours(9), ours(11))

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    write, _ = written(gh)
    assert write[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]


def test_the_app_preview_s_comment_is_never_taken_for_this_one_nor_this_one_for_it() -> None:
    assert not MARKER.startswith(preview_pr.MARKER)
    assert not preview_pr.MARKER.startswith(MARKER)
    assert docs_preview.MARKER == MARKER


def test_a_removed_preview_s_comment_says_why(gh: Gh) -> None:
    comments(gh, ours(9))

    result = comment(gh, "remove")

    assert result.returncode == 0, result.stderr
    write, body = written(gh)
    assert write[2] == "PATCH"
    assert "taken away" in body
    assert "no longer changes the docs" in body
    assert ADDRESS not in body
    assert gh.asked(PAGES) == 0


def test_a_removal_makes_no_comment_where_there_was_none(gh: Gh) -> None:
    comments(gh, ours(9, body="Something else"))

    result = comment(gh, "remove")

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


@pytest.mark.parametrize(
    "html_url",
    [
        "javascript:alert(1)",
        "http://example.github.io/site/",
        "https://example.github.io/site/\n::error::x",
        "https://example.github.io/a b/",
        "https://example.github.io/site/?x=1",
        None,
        7,
    ],
)
def test_a_site_address_of_the_wrong_shape_writes_nothing(gh: Gh, html_url: Any) -> None:
    comments(gh, html_url=html_url)

    result = comment(gh)

    assert result.returncode == 1
    assert gh.writes() == []
    assert_no_runner_commands(result.stdout + result.stderr)


def test_a_site_address_github_won_t_give_writes_nothing(gh: Gh) -> None:
    comments(gh)
    gh.answer("GET", PAGES, fail="gh: HTTP 404")

    result = comment(gh)

    assert result.returncode == 1
    assert gh.writes() == []


@pytest.mark.parametrize(
    "given", [{"plan": "none"}, {"plan": "deploy"}, {"pr": "x"}, {"head": "abc"}], ids=str
)
def test_a_comment_with_a_value_of_the_wrong_shape_is_a_usage_error(gh: Gh, given: dict[str, str]) -> None:
    comments(gh)

    result = comment(gh, **given)

    assert result.returncode == 2
    assert gh.calls() == []
