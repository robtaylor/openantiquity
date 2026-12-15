"""`infra/ci_changes.py` says whether a CI run's change touches documents alone.

The script's `main` is run in this process against a stand-in `gh` on `PATH`,
which answers the one comparison it asks for from a file and records every
call. Nothing here reaches GitHub.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    assert_no_runner_commands,
    install_stand_in,
    load_script,
    logged_calls,
    run_main,
    script_env,
)

SCRIPT = REPO_ROOT / "infra" / "ci_changes.py"
ci_changes = load_script(SCRIPT)
REPO = "example/site"
BASE = "b" * 40
HEAD = "c" * 40
COMPARE = f"repos/{REPO}/compare/{BASE}...{HEAD}"

# Answers `gh api PATH` with the file's `answer` for that path: printed as it is when it is a string, or
# as JSON. `fail` makes the call fail with that message.
FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as out:
    out.write(json.dumps({"args": args}) + "\n")
with open(os.environ["FAKE_GH_STATE"]) as f:
    state = json.load(f)
if "fail" in state:
    sys.exit(state["fail"])
if args != ["api", state["path"]]:
    sys.exit("gh: Not Found (HTTP 404)")
answer = state["answer"]
print(answer if isinstance(answer, str) else json.dumps(answer))
"""


class Gh:
    """The stand-in's answer, and what it was asked."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        install_stand_in(self.bin, "gh", FAKE_GH)
        self.state = root / "gh-state.json"
        self.log = root / "gh.jsonl"
        self.output = root / "github-output"
        self.answer({"files": []})

    def answer(self, answer: Any, path: str = COMPARE) -> None:
        self.state.write_text(json.dumps({"path": path, "answer": answer}))

    def fail(self, message: str) -> None:
        self.state.write_text(json.dumps({"fail": message}))

    def calls(self) -> list[list[str]]:
        return [call["args"] for call in logged_calls(self.log)]


@pytest.fixture
def gh(tmp_path: Path) -> Gh:
    return Gh(tmp_path)


def run(gh: Gh, **given: str | None) -> tuple[str, Any]:
    """Run the script as the gate's step does, with `given` in place of any of its environment, None
    leaving that name out. Gives what it wrote to `$GITHUB_OUTPUT` and the finished process."""
    environ = {
        "FAKE_GH_STATE": str(gh.state),
        "FAKE_GH_LOG": str(gh.log),
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_OUTPUT": str(gh.output),
        "BASE": BASE,
        "HEAD": HEAD,
    }
    for name, value in given.items():
        if value is None:
            environ.pop(name, None)
        else:
            environ[name] = value
    before = gh.output.read_text() if gh.output.exists() else ""
    done = run_main(SCRIPT, [], script_env(gh.bin, drop=("GH_", "GITHUB_", "BASE", "HEAD"), **environ))
    after = gh.output.read_text() if gh.output.exists() else ""
    assert after.startswith(before), "the script only appends"
    return after[len(before) :], done


def files(*names: str | tuple[str, str]) -> dict[str, Any]:
    """A comparison listing `names`. A pair is a rename: the new name, then the old."""
    listed: list[dict[str, Any]] = []
    for name in names:
        if isinstance(name, tuple):
            listed.append({"filename": name[0], "previous_filename": name[1], "status": "renamed"})
        else:
            listed.append({"filename": name, "status": "modified"})
    return {"status": "ahead", "files": listed}


YES = "only_documents=yes\n"
NO = "only_documents=no\n"


# --- what a document is ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "document"),
    [
        pytest.param("docs/UI.md", True, id="docs/UI.md"),
        pytest.param("docs/architecture/decisions/0001-x.md", True, id="deep under docs"),
        pytest.param("README.md", True, id="README.md at the top"),
        pytest.param("CHANGELOG.md", True, id="CHANGELOG.md at the top"),
        pytest.param("::warning::x.md", True, id="a top-level name starting ::"),
        pytest.param("docs/nav.toml", False, id="docs/nav.toml"),
        pytest.param("docs/sources/worklists/sources.json", False, id="a worklist"),
        pytest.param("docs/architecture/curve-vectors.json", False, id="curve vectors"),
        pytest.param("docs/scripts/doctool.py", False, id="a docs script"),
        pytest.param("docs/images/x.png", False, id="an image under docs"),
        pytest.param("book.toml", False, id="book.toml"),
        pytest.param("frontend/README.md", False, id="frontend/README.md"),
        pytest.param("infra/README.md", False, id="infra/README.md"),
        pytest.param("backend/tests/README.md", False, id="backend's Markdown"),
        pytest.param(".github/x.md", False, id=".github/x.md"),
        pytest.param("Docs/x.md", False, id="Docs/x.md"),
        pytest.param("docs/x.MD", False, id="docs/x.MD"),
        pytest.param("x.md/y.py", False, id="x.md/y.py"),
        pytest.param("docs", False, id="docs alone"),
        pytest.param("docs.md/x.py", False, id="a folder named like a document"),
        pytest.param("docs/a\nb.md", False, id="a name with a newline"),
        pytest.param("a\nb.md", False, id="a top-level name with a newline"),
        pytest.param("docs/../backend/x.md", False, id="a name that climbs out of docs"),
        pytest.param("docs//x.md", False, id="an empty part"),
        pytest.param("./x.md", False, id="a dot part"),
        pytest.param("", False, id="nothing"),
        pytest.param(".md", True, id="a top-level .md"),
    ],
)
def test_a_document_is_markdown_under_docs_or_at_the_top(name: str, document: bool) -> None:
    assert ci_changes.is_document(name) is document


# --- what it answers ------------------------------------------------------------------------------


def test_a_change_to_documents_alone_answers_yes(gh: Gh) -> None:
    gh.answer(files("docs/UI.md", "README.md", "docs/architecture/testing.md"))
    written, done = run(gh)
    assert (written, done.returncode) == (YES, 0)
    assert gh.calls() == [["api", COMPARE]]


@pytest.mark.parametrize(
    "code",
    ["docs/nav.toml", "backend/src/fieldclub/vocab.py", "frontend/README.md", ".github/workflows/ci.yml"],
)
def test_any_code_answers_no(gh: Gh, code: str) -> None:
    gh.answer(files("docs/UI.md", code))
    written, done = run(gh)
    assert (written, done.returncode) == (NO, 0)


def test_a_file_moved_out_of_docs_counts_under_its_old_name_too(gh: Gh) -> None:
    gh.answer(files(("docs/notes.md", "docs/curve.json")))
    assert run(gh)[0] == NO
    gh.answer(files(("backend/notes.md", "docs/notes.md")))
    assert run(gh)[0] == NO
    gh.answer(files(("docs/new.md", "docs/old.md")))
    assert run(gh)[0] == YES


@pytest.mark.parametrize(
    "given",
    [
        pytest.param({"GITHUB_REPOSITORY": None}, id="no repository"),
        pytest.param({"GITHUB_REPOSITORY": "example"}, id="a repository without an owner"),
        pytest.param({"GITHUB_REPOSITORY": "example/../site"}, id="a repository that climbs"),
        pytest.param({"GITHUB_REPOSITORY": "example/site?x=1"}, id="a repository with a query"),
        pytest.param({"BASE": None}, id="no base"),
        pytest.param({"BASE": ""}, id="an empty base"),
        pytest.param({"BASE": "0" * 40}, id="the zeros GitHub gives a new branch's before"),
        pytest.param({"BASE": "b" * 39}, id="a short base"),
        pytest.param({"BASE": "B" * 40}, id="a base in capitals"),
        pytest.param({"BASE": "main"}, id="a branch for a base"),
        pytest.param({"HEAD": None}, id="no head"),
        pytest.param({"HEAD": "0" * 40}, id="a head of zeros"),
        pytest.param({"HEAD": "c" * 40 + "\n"}, id="a head with a newline"),
        pytest.param({"HEAD": "c" * 41}, id="a long head"),
    ],
)
def test_an_environment_it_cant_trust_answers_no_without_asking(gh: Gh, given: dict[str, str | None]) -> None:
    written, done = run(gh, **given)
    assert (written, done.returncode) == (NO, 0)
    assert gh.calls() == []


def test_gh_failing_answers_no(gh: Gh) -> None:
    gh.fail("gh: HTTP 502")
    written, done = run(gh)
    assert (written, done.returncode) == (NO, 0)
    assert len(gh.calls()) == 1


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param("not json", id="not JSON"),
        pytest.param("", id="nothing"),
        pytest.param([], id="a list"),
        pytest.param({}, id="no files"),
        pytest.param({"files": None}, id="files null"),
        pytest.param({"files": "docs/UI.md"}, id="files a string"),
        pytest.param({"files": {"filename": "docs/UI.md"}}, id="files an object"),
        pytest.param({"files": []}, id="an empty list"),
        pytest.param({"files": ["docs/UI.md"]}, id="an entry that is a string"),
        pytest.param({"files": [None]}, id="an entry that is null"),
        pytest.param({"files": [{"name": "docs/UI.md"}]}, id="an entry without filename"),
        pytest.param({"files": [{"filename": 7}]}, id="a filename that isn't a string"),
        pytest.param(
            {"files": [{"filename": "docs/UI.md", "previous_filename": 7}]},
            id="a previous filename that isn't a string",
        ),
        pytest.param(
            {"files": [{"filename": "docs/UI.md", "previous_filename": None}]},
            id="a previous filename that is null",
        ),
    ],
)
def test_an_answer_it_cant_read_answers_no(gh: Gh, answer: Any) -> None:
    gh.answer(answer)
    written, done = run(gh)
    assert (written, done.returncode) == (NO, 0)


def test_300_files_may_be_a_list_cut_short_and_answer_no(gh: Gh) -> None:
    gh.answer(files(*[f"docs/page-{n}.md" for n in range(300)]))
    assert run(gh)[0] == NO
    gh.answer(files(*[f"docs/page-{n}.md" for n in range(299)]))
    assert run(gh)[0] == YES
    # Files are counted, not names: 299 renames hold 598 names.
    gh.answer(files(*[(f"docs/new-{n}.md", f"docs/old-{n}.md") for n in range(299)]))
    assert run(gh)[0] == YES


def test_no_output_file_still_exits_0(gh: Gh) -> None:
    gh.answer(files("docs/UI.md"))
    written, done = run(gh, GITHUB_OUTPUT=None)
    assert (written, done.returncode) == ("", 0)


def test_it_appends_to_the_output_file(gh: Gh) -> None:
    gh.output.write_text("earlier=1\n")
    gh.answer(files("docs/UI.md"))
    assert run(gh)[0] == YES
    assert gh.output.read_text() == "earlier=1\n" + YES


HOSTILE = [
    "::error::hostile.md",
    "::add-mask::x.md",
    "docs/x\n::error::y.md",
    "docs/x\r::warning::y.md",
    "##[error]hostile.md",
    "docs/##[group]x.md",
    "docs/x\u2028::error::y.md",
    "$(touch pwned).md",
]


@pytest.mark.parametrize("answer", [files(*HOSTILE), files("backend/x.py", *HOSTILE), files(*HOSTILE[:1])])
def test_no_file_name_is_ever_printed(gh: Gh, answer: dict[str, Any]) -> None:
    gh.answer(answer)
    written, done = run(gh)
    assert done.returncode == 0
    assert written in (YES, NO)
    for said in (done.stdout, done.stderr):
        assert_no_runner_commands(said)
        for name in HOSTILE:
            assert name not in said
        assert "hostile" not in said
        assert "pwned" not in said


def test_it_prints_counts_and_fixed_sentences(gh: Gh) -> None:
    gh.answer(files("docs/UI.md", "backend/x.py"))
    written, done = run(gh)
    assert written == NO
    assert "2" in done.stdout + done.stderr


def test_the_answer_name_is_the_workflows() -> None:
    assert ci_changes.OUTPUT == "only_documents"
