"""`docs/scripts/doctool.py renumber` gives a decision record a new number.

It exists for one clash: two branches each ran `new decision`, took the same next number and
added a row at the end of the index. Once one lands and the other is rebased, keeping both rows,
two records share a number. These run the tool's `main` over a small docs tree made in a
temporary folder, which is a git repository unless a test says otherwise, since the tool moves
the record with `git mv`. No test reads this repository's documents.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests.infra.support import REPO_ROOT, run_main

SCRIPT = REPO_ROOT / "docs" / "scripts" / "doctool.py"
DECISIONS = "docs/architecture/decisions"
BRANCH = f"{DECISIONS}/0003-branch-third.md"

# git in the temporary repositories reads none of this machine's own settings.
GIT_ENV = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

HEADER = "| # | Title | Status |\n|---|---|---|\n"
ROW_OLD = "| [0001](archive/0001-old.md) | Old | Superseded by Decision 0002 (2026-01-01) |\n"
ROW_SECOND = "| [0002](0002-second.md) | Second | Accepted (2026-01-01) |\n"
ROW_MAINS = "| [0003](0003-mains-third.md) | Main's third | Proposed |\n"
ROW_FOURTH = "| [0004](0004-mains-fourth.md) | Main's fourth | Proposed |\n"
ROW_BRANCH = "| [0003](0003-branch-third.md) | Branch's third | Proposed |\n"


def index(*rows: str) -> str:
    return (
        "# Decisions\n\nWhat they are.\n\n## Index\n\n"
        + HEADER
        + "".join(rows)
        + "\n## Adding a new decision\n\nRun `new decision`.\n"
    )


def record(num: str, title: str, status: str, body: str = "") -> str:
    return (
        f"# Decision {num} — {title}\n\n**Status:** {status}\n\n"
        f"**Current architecture:** [Area](../area.md).\n\n## Context\n\n{body}\n"
    )


# The branch's row came first in the union of the two sides' rows, so it must move.
TREE = {
    f"{DECISIONS}/README.md": index(ROW_OLD, ROW_SECOND, ROW_BRANCH, ROW_MAINS, ROW_FOURTH),
    f"{DECISIONS}/0000-template.md": "# Decision NNNN — <Short title>\n\n**Status:** Proposed.\n",
    f"{DECISIONS}/archive/0001-old.md": "# Decision 0001 — Old\n\n**Status:** Superseded by Decision 0002.\n",
    f"{DECISIONS}/0002-second.md": record(
        "0002", "Second", "Accepted (2026-01-01).", "See [the branch's](0003-branch-third.md)."
    ),
    f"{DECISIONS}/0003-mains-third.md": record(
        "0003", "Main's third", "Proposed.", "Decision 0003 is main's."
    ),
    f"{DECISIONS}/0004-mains-fourth.md": record("0004", "Main's fourth", "Proposed."),
    BRANCH: record(
        "0003",
        "Branch's third",
        "Proposed.",
        "Decision 0003 builds on [main's](0003-mains-third.md) and [the plan](../../plans/work.md).",
    ),
    f"{DECISIONS}/spikes/try.md": "# Spike: try\n\n**Status:** Open.\n",
    "docs/architecture/area.md": (
        "# Area\n\n## Implementation status\n\nDecision 0003 is built.\n\n## Decisions behind this\n\n"
        "- [Decision 0002](decisions/0002-second.md)\n"
        "- [Decision 0003](decisions/0003-mains-third.md)\n"
        "- [Decision 0003](decisions/0003-branch-third.md)\n"
    ),
    "docs/plans/work.md": (
        "# Plan: work\n\n**Status:** Active.\n\n"
        "The [record](../architecture/decisions/0003-branch-third.md), Decision 0003, is at "
        "`docs/architecture/decisions/0003-branch-third.md`.\n"
    ),
}


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, env=GIT_ENV, check=True, capture_output=True, text=True)
    return done.stdout


def make_tree(
    root: Path, files: dict[str, str] | None = None, *, repo: bool = True, untracked: tuple[str, ...] = ()
) -> Path:
    """TREE with `files` laid over it, at `root`, staged in a new repository but for `untracked`."""
    for name, text in (TREE | (files or {})).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if repo:
        git(root, "init", "-q")
        git(root, "add", "--", *sorted(name for name in TREE | (files or {}) if name not in untracked))
    return root


def renumber(root: Path, name: str, *args: str, relative: bool = False) -> tuple[int, str, str]:
    """`renumber` of the file `name` under `root`, named by its whole path unless `relative`."""
    path = name if relative else str(root / name)
    done = run_main(SCRIPT, ["--root", str(root), "renumber", path, *args], dict(GIT_ENV))
    return done.returncode, done.stdout, done.stderr


def lint(root: Path) -> tuple[int, str]:
    done = run_main(SCRIPT, ["--root", str(root), "lint"], dict(GIT_ENV))
    return done.returncode, done.stdout + done.stderr


def read(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under `root` but git's own, with the git index's entries, which `git mv` changes."""
    files = {
        str(p.relative_to(root)): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }
    if (root / ".git").is_dir():
        files["<git index>"] = git(root, "ls-files", "--stage").encode()
    return files


def test_the_tree_is_clean_but_for_the_clash(tmp_path: Path) -> None:
    """The starting point: lint's only errors are the shared number."""
    status, output = lint(make_tree(tmp_path))
    assert status == 1
    errors = [line for line in output.splitlines() if " error " in line]
    assert errors, output
    assert all(" D001 decision number 0003 " in line for line in errors), output


def test_a_clashing_record_takes_the_next_free_number(tmp_path: Path) -> None:
    root = make_tree(tmp_path)
    before = snapshot(root)
    status, out, err = renumber(root, BRANCH)
    assert status == 0, out + err
    new = f"{DECISIONS}/0005-branch-third.md"
    assert f"move: {BRANCH} -> {new}" in out

    # Moved with git, under the new number, and its heading says so. Its body's words stay.
    assert not (root / BRANCH).exists()
    assert f"{DECISIONS}/0005-branch-third.md" in git(root, "ls-files").splitlines()
    assert BRANCH not in git(root, "ls-files").splitlines()
    assert read(root, new) == TREE[BRANCH].replace("# Decision 0003 —", "# Decision 0005 —", 1)

    # Its row moved to where a new row goes, renumbered; main's row and every other is as it was.
    assert read(root, f"{DECISIONS}/README.md") == index(
        ROW_OLD,
        ROW_SECOND,
        ROW_MAINS,
        ROW_FOURTH,
        "| [0005](0005-branch-third.md) | Branch's third | Proposed |\n",
    )

    # Links to it are repointed from an area doc, a plan and another decision; bare words stay.
    after = snapshot(root)
    assert read(root, "docs/architecture/area.md") == TREE["docs/architecture/area.md"].replace(
        "decisions/0003-branch-third.md", "decisions/0005-branch-third.md"
    )
    assert read(root, "docs/plans/work.md") == TREE["docs/plans/work.md"].replace(
        "0003-branch-third.md", "0005-branch-third.md"
    )
    assert "Decision 0003, is at `docs/architecture/decisions/0005-branch-third.md`" in read(
        root, "docs/plans/work.md"
    )
    assert read(root, f"{DECISIONS}/0002-second.md") == TREE[f"{DECISIONS}/0002-second.md"].replace(
        "0003-branch-third.md", "0005-branch-third.md"
    )

    # The other record, and everything that names nothing moved, are byte for byte as they were.
    changed = {
        f"{DECISIONS}/README.md",
        "docs/architecture/area.md",
        "docs/plans/work.md",
        f"{DECISIONS}/0002-second.md",
        "<git index>",
    }
    assert {k: v for k, v in after.items() if k not in changed | {new}} == {
        k: v for k, v in before.items() if k not in changed | {BRANCH}
    }

    status, output = lint(root)
    assert status == 0, output


def test_to_gives_the_number_asked_for_and_the_row_goes_in_number_order(tmp_path: Path) -> None:
    sixth = f"{DECISIONS}/0006-mains-sixth.md"
    row_sixth = "| [0006](0006-mains-sixth.md) | Main's sixth | Proposed |\n"
    root = make_tree(
        tmp_path,
        {
            sixth: record("0006", "Main's sixth", "Proposed."),
            f"{DECISIONS}/README.md": index(
                ROW_OLD, ROW_SECOND, ROW_MAINS, ROW_FOURTH, row_sixth, ROW_BRANCH
            ),
        },
    )
    status, out, err = renumber(root, BRANCH, "--to", "5")
    assert status == 0, out + err
    assert read(root, f"{DECISIONS}/0005-branch-third.md").startswith("# Decision 0005 — Branch's third\n")
    assert read(root, f"{DECISIONS}/README.md") == index(
        ROW_OLD,
        ROW_SECOND,
        ROW_MAINS,
        ROW_FOURTH,
        "| [0005](0005-branch-third.md) | Branch's third | Proposed |\n",
        row_sixth,
    )
    status, output = lint(root)
    assert status == 0, output


def test_to_may_take_a_number_above_every_other(tmp_path: Path) -> None:
    root = make_tree(tmp_path)
    status, out, err = renumber(root, BRANCH, "--to", "0012")
    assert status == 0, out + err
    assert (root / f"{DECISIONS}/0012-branch-third.md").is_file()
    assert read(root, f"{DECISIONS}/README.md").endswith(
        ROW_FOURTH
        + "| [0012](0012-branch-third.md) | Branch's third | Proposed |\n\n## Adding a new decision\n"
        "\nRun `new decision`.\n"
    )
    assert lint(root)[0] == 0


def test_a_table_that_ends_the_index_with_no_newline_keeps_its_rows_apart(tmp_path: Path) -> None:
    """The row goes after the last one, which has no newline of its own to end it."""
    ending = "| [0004](0004-mains-fourth.md) | Main's fourth | Proposed |"
    text = "# Decisions\n\n## Index\n\n" + HEADER + ROW_OLD + ROW_SECOND + ROW_BRANCH + ROW_MAINS + ending
    root = make_tree(tmp_path, {f"{DECISIONS}/README.md": text})
    status, out, err = renumber(root, BRANCH)
    assert status == 0, out + err
    assert read(root, f"{DECISIONS}/README.md").endswith(
        ROW_MAINS + ending + "\n| [0005](0005-branch-third.md) | Branch's third | Proposed |\n"
    )
    assert lint(root)[0] == 0


def test_the_next_free_number_counts_archived_records(tmp_path: Path) -> None:
    gone = f"{DECISIONS}/archive/0009-gone.md"
    root = make_tree(
        tmp_path,
        {
            gone: "# Decision 0009 — Gone\n\n**Status:** Withdrawn (2026-01-02).\n",
            f"{DECISIONS}/README.md": index(
                ROW_OLD,
                ROW_SECOND,
                ROW_MAINS,
                ROW_FOURTH,
                ROW_BRANCH,
                "| [0009](archive/0009-gone.md) | Gone | Withdrawn (2026-01-02) |\n",
            ),
        },
    )
    status, out, err = renumber(root, BRANCH)
    assert status == 0, out + err
    assert (root / f"{DECISIONS}/0010-branch-third.md").is_file()
    assert read(root, f"{DECISIONS}/README.md").count("[0010](0010-branch-third.md)") == 1
    assert lint(root)[0] == 0


@pytest.mark.parametrize(
    ("repo", "untracked"),
    [
        pytest.param(True, (BRANCH,), id="a record git doesn't track"),
        pytest.param(False, (), id="a tree that isn't a repository"),
    ],
)
def test_an_untracked_record_is_renamed_as_archive_renames_one(
    tmp_path: Path, repo: bool, untracked: tuple[str, ...]
) -> None:
    root = make_tree(tmp_path, repo=repo, untracked=untracked)
    status, out, err = renumber(root, BRANCH)
    assert status == 0, out + err
    new = f"{DECISIONS}/0005-branch-third.md"
    assert not (root / BRANCH).exists()
    assert read(root, new).startswith("# Decision 0005 — ")
    if repo:
        tracked = git(root, "ls-files").splitlines()
        assert new not in tracked
        assert BRANCH not in tracked
    assert "0005-branch-third.md" in read(root, "docs/architecture/area.md")
    assert lint(root)[0] == 0


@pytest.mark.parametrize(
    ("args", "message"),
    [
        pytest.param(
            [f"{DECISIONS}/archive/0001-old.md"], "is not a decision record in", id="an archived record"
        ),
        pytest.param([f"{DECISIONS}/spikes/try.md"], "is not a decision record in", id="a spike"),
        pytest.param(["docs/plans/work.md"], "is not a decision record in", id="a plan"),
        pytest.param([f"{DECISIONS}/0000-template.md"], "is not a decision record in", id="the template"),
        pytest.param([f"{DECISIONS}/README.md"], "is not a decision record in", id="the index"),
        pytest.param([f"{DECISIONS}/0007-missing.md"], "no such file", id="a missing file"),
        pytest.param([BRANCH, "--to", "4"], "0004 is already used by", id="a number in use"),
        pytest.param(
            [BRANCH, "--to", "1"], "0001 is already used by", id="a number an archived record holds"
        ),
        pytest.param([BRANCH, "--to", "3"], "0003 is already used by", id="its own number"),
        pytest.param([BRANCH, "--to", "0"], "a positive whole number", id="zero"),
        pytest.param([BRANCH, "--to", "-2"], "a positive whole number", id="a negative number"),
        pytest.param([BRANCH, "--to", "five"], "a positive whole number", id="not a number"),
        pytest.param([BRANCH, "--to", "2.5"], "a positive whole number", id="a fraction"),
        pytest.param([BRANCH, "--to", "\u0663"], "a positive whole number", id="a digit of another script"),
        pytest.param([BRANCH, "--to", "\uff17"], "a positive whole number", id="a full-width digit"),
        pytest.param([BRANCH, "--to", "10000"], "four digits", id="more than four digits"),
        pytest.param(
            [f"{DECISIONS}/0004-mains-fourth.md"],
            "nothing to do: no other record",
            id="a number nobody shares",
        ),
    ],
)
def test_a_refusal_says_why_and_changes_nothing(tmp_path: Path, args: list[str], message: str) -> None:
    root = make_tree(tmp_path)
    before = snapshot(root)
    path, *rest = args
    status, out, err = renumber(root, path, *rest)
    assert status != 0
    assert message in err, out + err
    assert "Traceback" not in out + err
    assert snapshot(root) == before


def test_a_relative_path_is_read_from_the_working_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As `archive` reads its paths: a job runs it from the repository's root."""
    root = make_tree(tmp_path)
    monkeypatch.chdir(root)
    status, out, err = renumber(root, BRANCH, relative=True)
    assert status == 0, out + err
    assert (root / f"{DECISIONS}/0005-branch-third.md").is_file()


def test_a_record_with_two_index_rows_is_refused(tmp_path: Path) -> None:
    """Which row to keep isn't the tool's to guess."""
    root = make_tree(
        tmp_path,
        {f"{DECISIONS}/README.md": index(ROW_OLD, ROW_SECOND, ROW_BRANCH, ROW_MAINS, ROW_FOURTH, ROW_BRANCH)},
    )
    before = snapshot(root)
    status, out, err = renumber(root, BRANCH)
    assert status != 0
    assert "2 rows of" in err, out + err
    assert snapshot(root) == before
