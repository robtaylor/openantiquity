"""`docs/scripts/build-book.py` builds the docs as a site with mdBook.

Most of these run `main` over a small tree made in a temporary folder with
`--check`, which needs no mdBook. The ones that build a site skip where mdBook
isn't installed. CI's Docs job installs it and sets `DOCS_REQUIRE_MDBOOK=1`,
so there they run, and fail if it is missing. The publishing step will run
`main`'s copy of the script over a pull request's documents, so the tests of
`--source` treat that tree as a stranger's: nothing in it is followed, run or
trusted.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import REPO_ROOT, install_stand_in, load_script, run_main

SCRIPTS = REPO_ROOT / "docs" / "scripts"
SCRIPT = SCRIPTS / "build-book.py"
# The script imports doctool from beside itself, as `uv run` gives it.
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
book: Any = load_script(SCRIPT)
doctool: Any = load_script(SCRIPTS / "doctool.py")

REPO_URL = tomllib.loads((REPO_ROOT / "book.toml").read_text())["output"]["html"]["git-repository-url"]
REQUIRE_MDBOOK = "DOCS_REQUIRE_MDBOOK"


@pytest.fixture
def mdbook_installed() -> None:
    """Skips the test where mdBook isn't installed, and fails it where the run says it must be.

    Both are read as the test starts, not when this file is loaded. CI's Docs job installs mdBook and
    sets the variable to `1`, so a missing mdBook fails that job. No other value counts.
    """
    if shutil.which("mdbook") is not None:
        return
    if os.environ.get(REQUIRE_MDBOOK) == "1":
        pytest.fail(f"mdbook isn't on the PATH, and {REQUIRE_MDBOOK}=1 says this run must have it")
    pytest.skip("mdbook isn't installed here, so the checks only a full build makes go untested")


needs_mdbook = pytest.mark.usefixtures("mdbook_installed")


@pytest.mark.parametrize(
    ("found", "require", "outcome"),
    [
        (True, None, "runs"),
        (True, "1", "runs"),
        (False, None, "skipped: mdbook isn't installed here"),
        # Only the value `1` requires it.
        (False, "0", "skipped: mdbook isn't installed here"),
        (False, "true", "skipped: mdbook isn't installed here"),
        (False, " 1", "skipped: mdbook isn't installed here"),
        # CI's Docs job, should its install step stop putting mdBook on the path.
        (False, "1", "failed: mdbook isn't on the PATH, and DOCS_REQUIRE_MDBOOK=1 says"),
    ],
)
def test_a_test_that_needs_mdbook_runs_skips_or_fails_by_where_it_is(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    found: bool,
    require: str | None,
    outcome: str,
) -> None:
    """What the mark does to a test, with or without `mdbook` on the path and the variable.

    A skip and a failure are both caught here and named, so a mark that skipped where it should fail
    can't show as a skip of this test.
    """
    folder = tmp_path / "bin"
    folder.mkdir()
    if found:
        install_stand_in(folder, "mdbook", "#!/bin/sh\n")
    monkeypatch.setenv("PATH", str(folder))
    if require is None:
        monkeypatch.delenv(REQUIRE_MDBOOK, raising=False)
    else:
        monkeypatch.setenv(REQUIRE_MDBOOK, require)
    assert needs_mdbook.mark.name == "usefixtures"
    (named,) = needs_mdbook.mark.args

    try:
        request.getfixturevalue(named)
    except pytest.skip.Exception as skipped:
        did = f"skipped: {skipped.msg}"
    except pytest.fail.Exception as failed:
        did = f"failed: {failed.msg}"
    else:
        did = "runs"

    assert did.startswith(outcome), did


NAV = """\
front = "README.md"

[[part]]
title = "Start"
entries = ["docs/guide.md"]

[[part]]
title = "Why"
entries = ["docs/decisions/"]

[[part]]
title = "Work"
entries = ["CLAUDE.md"]
"""

TREE = {
    "README.md": "# Front\n\nThe [guide](docs/guide.md).\n",
    "CLAUDE.md": "# Rules\n",
    "docs/nav.toml": NAV,
    "docs/guide.md": "# Guide\n\nSee [the decisions](decisions/).\n",
    "docs/decisions/README.md": "# Decisions\n",
    "docs/decisions/0000-template.md": "# Decision NNNN — <Short title>\n\n<!-- a template -->\n",
    "docs/decisions/0001-one.md": "# Decision 0001 — The first, and the only one\n",
    "docs/decisions/archive/0002-two.md": "# Decision 0002 — Two\n",
    "docs/decisions/archive/.gitkeep": "",
    "docs/scripts/tool.py": "print('never run')\n",
}

SUMMARY = """\
# Summary

[Front](README.md)

# Start

- [Guide](docs/guide.md)

# Why

- [Decisions](docs/decisions/README.md)
  - [0001 The first](docs/decisions/0001-one.md)
  - [Archive]()
    - [0002 Two](docs/decisions/archive/0002-two.md)

# Work

- [Rules](CLAUDE.md)
"""


def make_tree(root: Path, files: dict[str, str] | None = None) -> Path:
    """A repository of documents at `root`: TREE, with `files` laid over it."""
    for name, text in (TREE | (files or {})).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def run(argv: list[str], environ: dict[str, str] | None = None) -> tuple[int, str, str]:
    """`main(argv)`'s exit status, standard output and standard error."""
    done = run_main(SCRIPT, argv, dict(os.environ) if environ is None else environ)
    return done.returncode, done.stdout, done.stderr


def check(source: Path, *extra: str) -> tuple[int, str]:
    status, out, err = run(["--check", "--source", str(source), *extra])
    return status, out + err


def build(source: Path, out: Path, *extra: str, environ: dict[str, str] | None = None) -> tuple[int, str]:
    status, stdout, err = run(["--source", str(source), "--out", str(out), "--ref", "main", *extra], environ)
    return status, stdout + err


def listing(root: Path) -> list[tuple[str, bool]]:
    """Every path under `root`, with whether it is a symbolic link."""
    return sorted((str(p.relative_to(root)), p.is_symlink()) for p in root.rglob("*"))


def titles_of(source: Path) -> dict[Path, str]:
    pages = [f for f in book.site_files(source).carried if f.suffix == ".md"]
    return {page: book.title_of((source / page).read_text(), page) for page in pages}


# The sidebar check


def test_check_passes_on_a_tree_whose_nav_places_every_page(tmp_path: Path) -> None:
    status, output = check(make_tree(tmp_path))
    assert status == 0, output
    assert "places all 6 pages" in output


def test_a_page_missing_from_the_sidebar_fails_the_check(tmp_path: Path) -> None:
    status, output = check(make_tree(tmp_path, {"docs/extra.md": "# Extra\n"}))
    assert status == 1
    assert "docs/extra.md isn't in docs/nav.toml" in output


def test_a_page_listed_twice_fails_the_check(tmp_path: Path) -> None:
    nav = NAV.replace(
        'entries = ["docs/guide.md"]', 'entries = ["docs/guide.md", "docs/decisions/0001-one.md"]'
    )
    status, output = check(make_tree(tmp_path, {"docs/nav.toml": nav}))
    assert status == 1
    assert "docs/decisions/0001-one.md is in docs/nav.toml 2 times" in output


def test_an_entry_that_is_neither_a_page_nor_a_directory_fails_the_check(tmp_path: Path) -> None:
    nav = NAV.replace('"docs/guide.md"]', '"docs/guide.md", "docs/gone.md"]')
    status, output = check(make_tree(tmp_path, {"docs/nav.toml": nav}))
    assert status == 1
    assert "names docs/gone.md, which is neither a page" in output


def test_a_title_for_a_path_with_no_line_fails_the_check(tmp_path: Path) -> None:
    nav = NAV + '\n[titles]\n"docs/gone.md" = "Gone"\n'
    status, output = check(make_tree(tmp_path, {"docs/nav.toml": nav}))
    assert status == 1
    assert "gives a title to docs/gone.md, which has no line in the sidebar" in output


def test_a_title_with_a_line_break_fails_the_check(tmp_path: Path) -> None:
    """A line break in a title would add a line of its own to SUMMARY.md, which could name any file."""
    nav = NAV + '\n[titles]\n"CLAUDE.md" = "Rules\\n- [secret](../../../etc/passwd.md)"\n'
    status, output = check(make_tree(tmp_path, {"docs/nav.toml": nav}))
    assert status == 1
    assert "gives CLAUDE.md a title that isn't a line of printable text" in output


def test_an_unreadable_nav_fails_the_check(tmp_path: Path) -> None:
    status, output = check(make_tree(tmp_path, {"docs/nav.toml": "front = \n"}))
    assert status == 1
    assert "docs/nav.toml can't be read" in output


def test_a_nav_whose_titles_are_a_list_fails_the_check_naming_the_key(tmp_path: Path) -> None:
    status, output = check(make_tree(tmp_path, {"docs/nav.toml": 'titles = ["x"]\n' + NAV}))
    assert status == 1
    assert "`titles` must be a table of path = title" in output
    assert "Traceback" not in output


def test_the_sidebar_brings_every_page_of_a_directory_and_leaves_templates_out(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    files = book.site_files(source).carried
    assert Path("docs/decisions/0000-template.md") not in files
    assert Path("docs/decisions/archive/.gitkeep") not in files
    assert Path("docs/scripts/tool.py") not in files
    assert Path("docs/nav.toml") not in files
    assert book.sidebar(book.read_nav(source), titles_of(source)) == SUMMARY


def test_a_title_is_escaped_in_the_sidebar(tmp_path: Path) -> None:
    """Every ASCII punctuation character is escaped, so a heading or a nav title can't end its link."""
    source = make_tree(tmp_path)
    titles = titles_of(source) | {Path("docs/guide.md"): "Use `code` [x](../../a.md) \\ *now*"}
    summary = book.sidebar(book.read_nav(source), titles)
    assert r"- [Use \`code\` \[x\]\(\.\.\/\.\.\/a\.md\) \\ \*now\*](docs/guide.md)" in summary
    nav = book.read_nav(source)
    nav.titles[Path("CLAUDE.md")] = "Rules](x.md)"
    assert r"- [Rules\]\(x\.md\)](CLAUDE.md)" in book.sidebar(nav, titles_of(source))


def test_a_long_title_is_cut_at_a_space_with_an_ellipsis(tmp_path: Path) -> None:
    long = "Decision 0003 — " + "word " * 30
    source = make_tree(tmp_path, {"docs/decisions/0003-long.md": f"# {long}\n"})
    summary = book.sidebar(book.read_nav(source), titles_of(source))
    [line] = [line for line in summary.splitlines() if "0003-long" in line]
    name = line.split("[", 1)[1].split("](", 1)[0]
    assert name.endswith("…")
    assert len(name) <= 72
    assert name == "0003 " + "word " * 12 + "word…"


def sidebar_seconds(folders: int) -> float:
    """The fastest of three runs of `sidebar` over `folders` folders of one page each."""
    titles = {Path(f"docs/many/f{n:05d}/page.md"): f"Page {n}" for n in range(folders)}
    titles[Path("README.md")] = "Front"
    nav = book.Nav(front=Path("README.md"), parts=[("All", [Path("docs/many")])], titles={})
    runs = []
    summary = ""
    for _ in range(3):
        started = time.perf_counter()
        summary = book.sidebar(nav, titles)
        runs.append(time.perf_counter() - started)
    assert summary.count("page.md") == folders
    return min(runs)


def test_the_sidebar_takes_time_in_proportion_to_its_folders() -> None:
    """It once looked through every folder for each folder: 8,000 took three minutes.

    Four times the folders must take well under the sixteen times a quadratic sidebar would.
    """
    assert sidebar_seconds(4000) < 8 * sidebar_seconds(1000)


def test_check_passes_on_the_repository_as_it_is() -> None:
    status, output = check(REPO_ROOT)
    assert status == 0, output


def test_every_page_the_site_stages_is_one_the_linter_checks() -> None:
    """The site adds only the root documents doctool.py's upstream list lacks, and names them."""
    staged = {f for f in book.site_files(REPO_ROOT).carried if f.suffix == ".md"}
    layout = doctool.Layout(root=REPO_ROOT, docs=REPO_ROOT / "docs")
    linted = {p.relative_to(REPO_ROOT) for p in layout.markdown_files()}
    extra = {Path(name) for name in book.SITE_ROOT_DOCS if name not in doctool.ROOT_DOCS}
    assert extra == {Path("SECURITY.md")}
    assert staged - linted == extra


# Names under the source


@pytest.mark.parametrize(
    ("make", "named"),
    [
        pytest.param(
            lambda docs: docs / "a)\n- [b](c" / "page.md",
            r"docs/a)\n- [b](c",
            id="a folder with a line break",
        ),
        pytest.param(
            lambda docs: docs / "`](.." / "src" / "docs" / "a.md", "docs/`](..", id="a folder with a backtick"
        ),
        pytest.param(lambda docs: docs / "two words.md", "docs/two words.md", id="a space"),
        pytest.param(lambda docs: docs / "-flag.md", "docs/-flag.md", id="a leading dash"),
    ],
)
def test_a_name_outside_the_safe_set_fails_the_check_and_is_named(
    tmp_path: Path, make: Callable[[Path], Path], named: str
) -> None:
    source = make_tree(tmp_path)
    page = make(source / "docs")
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("# `\n")
    status, output = check(source)
    assert status == 1
    assert named in output
    assert "letters, digits" in output


def test_a_name_that_isnt_utf8_fails_the_check(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    try:
        Path(os.fsdecode(os.fsencode(source / "docs") + b"/bad\xff")).mkdir()
    except OSError:
        pytest.skip("this file system refuses a name that isn't UTF-8")
    status, output = check(source)
    assert status == 1
    assert "docs/bad" in output


def test_a_name_in_another_script_passes(tmp_path: Path) -> None:
    source = make_tree(tmp_path, {"docs/decisions/0003-café_東京.md": "# Decision 0003 — Café\n"})
    status, output = check(source)
    assert status == 0, output


# What a page may link to, and raw HTML


@pytest.mark.parametrize(
    "target",
    [
        "/etc/passwd",
        "//host/x",
        "javascript:alert(1)",
        "JavaScript:alert(1)",
        "file:///etc/passwd",
        "data:text/html,x",
        "&#106;avascript:alert(1)",
        r"javascript\:alert(1)",
        r"\\host\x",
        "< javascript:alert(1)>",
    ],
)
def test_a_link_that_isnt_relative_a_fragment_or_a_web_address_fails_the_check(
    tmp_path: Path, target: str
) -> None:
    source = make_tree(tmp_path, {"docs/guide.md": f"# Guide\n\n[x]({target})\n"})
    status, output = check(source)
    assert status == 1
    assert "docs/guide.md:3" in output


def test_an_image_with_a_bad_address_fails_the_check(tmp_path: Path) -> None:
    source = make_tree(tmp_path, {"docs/guide.md": "# Guide\n\n![x][pic]\n\n[pic]: file:///etc/x.png\n"})
    status, output = check(source)
    assert status == 1
    assert "docs/guide.md:5" in output


def test_relative_fragment_and_web_links_pass(tmp_path: Path) -> None:
    text = (
        "# Guide\n\n[a](../CLAUDE.md) [b](#top) [c](https://example.org/x) [d](mailto:a@example.org) "
        "[e](HTTPS://example.org/y)\n"
    )
    status, output = check(make_tree(tmp_path, {"docs/guide.md": text}))
    assert status == 0, output


@pytest.mark.parametrize(
    "html",
    [
        "<script>alert(1)</script>",
        "<img src=x onerror=alert(1)>",
        "text </div> text",
        "<!-->x<script>y</script>",
        "<!--->x",
        "<!-- never closed",
        "<?php x ?>",
        "<javascript:alert(1)>",
        "<placeholder>",
    ],
)
def test_raw_html_fails_the_check_naming_page_and_line(tmp_path: Path, html: str) -> None:
    source = make_tree(tmp_path, {"docs/guide.md": f"# Guide\n\nSome {html} here.\n"})
    status, output = check(source)
    assert status == 1
    assert "docs/guide.md:3" in output
    assert "raw HTML" in output


@pytest.mark.parametrize(
    "text",
    [
        "Code `<b>` in a span.",
        "```\n<div>\n```",
        "An autolink <https://example.org/a?b=c&d> and <mailto:a@example.org>.",
        "<!--\nA comment, as the decisions keep.\n-->",
        "Less than: a < b, and <5 too.",
        r"An escaped \<b> tag.",
    ],
)
def test_what_isnt_raw_html_passes(tmp_path: Path, text: str) -> None:
    status, output = check(make_tree(tmp_path, {"docs/guide.md": f"# Guide\n\n{text}\n"}))
    assert status == 0, output


# Link rewriting


def rewrite(source: Path, page: str, text: str, ref: str = "main") -> str:
    staged = set(book.site_files(source).carried)
    return book.rewrite_links(text, Path(page), staged, source, REPO_URL, ref)


def test_a_link_to_a_directory_with_a_readme_points_at_the_readme(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    assert rewrite(source, "docs/guide.md", "[d](decisions/#top)") == "[d](decisions/README.md#top)"


def test_a_link_to_a_directory_without_a_readme_points_at_github(tmp_path: Path) -> None:
    source = make_tree(tmp_path, {"docs/data/rows.json": "[]\n"})
    assert rewrite(source, "docs/guide.md", "[d](data/)") == f"[d]({REPO_URL}/tree/main/docs/data)"


def test_a_link_to_code_points_at_github_at_the_ref(tmp_path: Path) -> None:
    source = make_tree(tmp_path, {"backend/app.py": "x = 1\n"})
    text = rewrite(source, "docs/guide.md", "[c](../backend/app.py#L1)")
    assert text == f"[c]({REPO_URL}/blob/main/backend/app.py#L1)"


def test_a_link_to_a_root_document_is_kept(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    assert rewrite(source, "docs/guide.md", "[r](../CLAUDE.md)") == "[r](../CLAUDE.md)"


def test_a_link_to_a_file_the_site_carries_is_kept(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    (source / "docs" / "map.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    assert rewrite(source, "docs/guide.md", "![m](map.png)") == "![m](map.png)"


def test_a_json_file_is_not_carried_and_a_link_to_it_points_at_github(tmp_path: Path) -> None:
    source = make_tree(tmp_path, {"docs/vectors.json": "[]\n"})
    assert Path("docs/vectors.json") not in book.site_files(source).carried
    assert (
        rewrite(source, "docs/guide.md", "[v](vectors.json)")
        == f"[v]({REPO_URL}/blob/main/docs/vectors.json)"
    )


def test_a_link_out_of_the_tree_or_to_nothing_is_left_for_the_build_to_fail_on(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    (tmp_path / "outside.md").write_text("# Outside\n")
    text = "[o](../../outside.md) [g](gone.md)"
    assert rewrite(source, "docs/guide.md", text) == text


def test_the_ref_and_the_path_are_quoted_in_a_link_to_github(tmp_path: Path) -> None:
    source = make_tree(tmp_path, {"backend/a).py": "x = 1\n"})
    text = rewrite(source, "docs/guide.md", "[c](../backend/a%29.py)", ref="feature/x-1.2")
    assert text == f"[c]({REPO_URL}/blob/feature/x-1.2/backend/a%29.py)"


@pytest.mark.parametrize("ref", ["../x", "a//b", "a/./b", "a/", "a b", "a;b", "", ".", "x\ny"])
def test_a_ref_that_isnt_a_plain_branch_name_is_refused(tmp_path: Path, ref: str) -> None:
    status, output = check(make_tree(tmp_path), "--ref", ref)
    assert status == 1
    assert "--ref" in output


@pytest.mark.parametrize("ref", ["main", "HEAD", "feature/x-1.2", "0a1b2c3"])
def test_a_plain_ref_is_taken(tmp_path: Path, ref: str) -> None:
    status, output = check(make_tree(tmp_path), "--ref", ref)
    assert status == 0, output


# --title, which names a pull request's preview

PREVIEW_TITLE = "OpenAntiquity (pull request 123)"


@pytest.mark.parametrize(
    "title",
    [
        "",
        " ",
        "x" * (book.MAX_TITLE + 1),
        "Line\nbreak",
        "Tab\there",
        "Escape \x1b[31mred",
        "Nul\x00",
        "Delete\x7f",
        "Next line\x85",
        "Line separator\u2028",
    ],
    ids=[
        "empty",
        "blank",
        "73 characters",
        "a line break",
        "a tab",
        "an escape",
        "a nul",
        "a delete",
        "a C1 control",
        "a line separator",
    ],
)
def test_a_title_that_isnt_one_line_of_72_printable_characters_is_refused(tmp_path: Path, title: str) -> None:
    status, output = check(make_tree(tmp_path), "--title", title)
    assert status == 1
    assert "--title" in output
    assert "problem(s) with the arguments" in output


@pytest.mark.parametrize("title", [PREVIEW_TITLE, "x" * book.MAX_TITLE, 'Ünïcödé — and [1] "quoted" <b>'])
def test_a_title_of_one_printable_line_is_taken(tmp_path: Path, title: str) -> None:
    status, output = check(make_tree(tmp_path), "--title", title)
    assert status == 0, output


def mdbook_env_seen(tmp_path: Path, monkeypatch: Any, *extra: str) -> dict[str, str]:
    """The environment a build gives mdBook, with these arguments, against a stand-in that fails."""
    source = make_tree(tmp_path / "repo")
    environ, _ = fake_mdbook(tmp_path)
    environ["MDBOOK_BOOK__TITLE"] = '"PLANTED"'
    seen: list[dict[str, str]] = []

    def stand_in(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(args, 3)

    monkeypatch.setattr(subprocess, "run", stand_in)
    status, output = build(source, tmp_path / "out", *extra, environ=environ)
    assert status == 1, output
    [env] = seen
    return env


def test_without_a_title_mdbook_is_given_none_and_an_inherited_one_is_dropped(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """book.toml's title stands, and a title in the caller's environment doesn't reach mdBook."""
    assert "MDBOOK_BOOK__TITLE" not in mdbook_env_seen(tmp_path, monkeypatch)


def test_a_title_reaches_mdbook_as_a_json_string(tmp_path: Path, monkeypatch: Any) -> None:
    """mdBook reads a setting's value as JSON when it can, so the title is always given as a JSON string:
    a title that reads as a number or a list would otherwise fail the build."""
    env = mdbook_env_seen(tmp_path, monkeypatch, "--title", "[1]")
    assert env["MDBOOK_BOOK__TITLE"] == '"[1]"'
    assert set(env) == {"PATH", "HOME", "MDBOOK_BOOK__SRC", "MDBOOK_BUILD__BUILD_DIR", "MDBOOK_BOOK__TITLE"}


# Shortened titles, copied from this repository's decisions, spikes, plans and handoff


@pytest.mark.parametrize(
    ("title", "short"),
    [
        ("Decision 0001 — Plain synchronous endpoints", "0001 Plain synchronous endpoints"),
        (
            (
                "Decision 0013 — Moderators hide what others posted, "
                "and every moderation route needs the welcome step"
            ),
            "0013 Moderators hide what others posted",
        ),
        (
            (
                "Decision 0045 — A maintainer's pull request gets a preview at one of ten fixed addresses, "
                "with a database forked from a nightly copy of the live one"
            ),
            "0045 A maintainer's pull request gets a preview at one of ten fixed addresses",
        ),
        (
            "Decision 0014 — A second look's detail is asked before it is sent",
            "0014 A second look's detail is asked before it is sent",
        ),
        (
            "Spike — Is there an open, storable index of known archaeological sites for each UK nation?",
            "Is there an open, storable index of known archaeological sites for each UK nation?",
        ),
        ("Spike — Hosting on Fly.io", "Hosting on Fly.io"),
        ("Plan — v1 England: from LIDAR to corroborated findings", "v1 England"),
        (
            (
                "Plan — Lines and shapes, phase 2: suggestions, handing a marking on, "
                "and removing orphaned markings"
            ),
            "Lines and shapes, phase 2",
        ),
        ("Plan — Junior accounts tied to a parent's", "Junior accounts tied to a parent's"),
        ("Plan — Two sensitivity levels: take `restricted` out", "Two sensitivity levels"),
        (
            (
                "Handoff — Hosting on Fly.io (answering on openantiquity.org, "
                "with OpenStreetMap and Google sign-in)"
            ),
            "Hosting on Fly.io",
        ),
        ("Source catalogue", "Source catalogue"),
    ],
)
def test_a_title_is_shortened_under_its_directory(title: str, short: str) -> None:
    assert book.short_title(title) == short


def test_a_page_with_no_heading_or_an_empty_one_is_named_by_its_file() -> None:
    assert book.title_of("Text only.\n", Path("docs/notes.md")) == "notes"
    assert book.title_of("# \n", Path("docs/notes.md")) == "notes"


# What --source may hold


def link_a_page(source: Path, outside: Path) -> str:
    (source / "docs" / "again.md").symlink_to("guide.md")
    return "docs/again.md"


def link_a_folder_outside(source: Path, outside: Path) -> str:
    (outside / "secret.md").write_text("# Secret\n")
    (source / "docs" / "linked").symlink_to(outside, target_is_directory=True)
    return "docs/linked"


def link_a_root_document_outside(source: Path, outside: Path) -> str:
    (outside / "secret.md").write_text("# Secret\n")
    (source / "CHANGELOG.md").symlink_to(outside / "secret.md")
    return "CHANGELOG.md"


def link_the_nav(source: Path, outside: Path) -> str:
    (outside / "nav.toml").write_text(NAV)
    (source / "docs" / "nav.toml").unlink()
    (source / "docs" / "nav.toml").symlink_to(outside / "nav.toml")
    return "docs/nav.toml"


def link_the_docs_folder(source: Path, outside: Path) -> str:
    shutil.move(source / "docs", outside / "docs")
    (outside / "docs" / "secret.md").write_text("# Secret\n")
    (source / "docs").symlink_to(outside / "docs", target_is_directory=True)
    return "docs"


@pytest.mark.parametrize(
    "plant",
    [link_a_page, link_a_folder_outside, link_a_root_document_outside, link_the_nav, link_the_docs_folder],
)
def test_a_symbolic_link_fails_the_check_is_named_and_is_not_followed(
    tmp_path: Path, plant: Callable[[Path, Path], str]
) -> None:
    source = make_tree(tmp_path / "repo")
    outside = tmp_path / "outside"
    outside.mkdir()
    named = plant(source, outside)
    status, output = check(source)
    assert status == 1
    assert f"{named} is a symbolic link" in output
    assert "secret" not in output.lower()


def test_a_file_that_is_not_regular_fails_the_check(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    os.mkfifo(source / "docs" / "pipe.md")
    status, output = check(source)
    assert status == 1
    assert "docs/pipe.md isn't a regular file" in output


READ_ONE = """
import importlib.util, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
spec = importlib.util.spec_from_file_location("build_book", sys.argv[2])
book = importlib.util.module_from_spec(spec)
sys.modules["build_book"] = book
spec.loader.exec_module(book)
try:
    book.read_regular(Path(sys.argv[3]), Path("page.md"))
except book.SourceError as error:
    print(error)
"""


@pytest.mark.parametrize("kind", ["a FIFO", "a folder"])
def test_reading_what_isnt_a_regular_file_at_the_moment_of_opening_is_refused(
    tmp_path: Path, kind: str
) -> None:
    """The walk saw a file; by the time it is opened it is something else.

    It runs in a process of its own with a time limit, so a read that blocks on the FIFO
    fails this test instead of hanging the suite.
    """
    if kind == "a FIFO":
        os.mkfifo(tmp_path / "page.md")
    else:
        (tmp_path / "page.md").mkdir()
    done = subprocess.run(
        [sys.executable, "-c", READ_ONE, str(SCRIPTS), str(SCRIPT), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert "page.md isn't a regular file" in done.stdout, done.stdout + done.stderr


def test_a_hard_link_to_a_file_outside_the_tree_is_refused(tmp_path: Path) -> None:
    """Git can't store a hard link, but the build doesn't lean on that."""
    source = make_tree(tmp_path / "repo")
    outside = tmp_path / "outside.md"
    outside.write_text("# SECRET-OUTSIDE\n")
    os.link(outside, source / "docs" / "hard.md")
    status, output = check(source)
    assert status == 1
    assert "docs/hard.md has another hard link" in output
    assert "SECRET" not in output


def test_a_link_through_a_symbolic_link_is_not_followed(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo", {"backend/app.py": "x = 1\n"})
    (source / "code").symlink_to(source / "backend", target_is_directory=True)
    text = "[c](../code/app.py)"
    assert rewrite(source, "docs/guide.md", text) == text


def test_a_file_over_a_megabyte_fails_the_check_and_is_named(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    (source / "docs" / "big.png").write_bytes(b"\0" * (book.MAX_FILE_BYTES + 1))
    status, output = check(source)
    assert status == 1
    assert "docs/big.png" in output


def test_too_many_files_fails_the_check_naming_the_first_over(tmp_path: Path, monkeypatch: Any) -> None:
    source = make_tree(tmp_path)
    for n in range(10):
        (source / "docs" / f"data{n}.json").write_text("[]\n")
    monkeypatch.setattr(book, "MAX_FILES", 8)
    with pytest.raises(book.SourceError, match="more than 8 files and folders"):
        book.site_files(source)


def test_a_tree_too_deep_fails_the_check_naming_the_folder(tmp_path: Path) -> None:
    source = make_tree(tmp_path)
    deep = source / "docs" / "/".join(["d"] * (book.MAX_DEPTH + 1))
    deep.mkdir(parents=True)
    status, output = check(source)
    assert status == 1
    assert "more than 32 folders deep" in output


# --out


def test_out_inside_another_source_is_refused(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    before = listing(source)
    status, output = build(source, source / ".book")
    assert status == 1
    assert "inside the source" in output
    assert listing(source) == before


def test_out_that_holds_the_source_is_refused(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    before = listing(source)
    status, output = build(source, tmp_path)
    assert status == 1
    assert "holds the source" in output
    assert listing(source) == before


def test_out_that_holds_something_else_is_refused(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    out = tmp_path / "out"
    (out / "src").mkdir(parents=True)
    (out / "src" / "keep.txt").write_text("someone's\n")
    status, output = build(source, out)
    assert status == 1
    assert "isn't a folder this script made" in output
    assert (out / "src" / "keep.txt").is_file()


def test_out_that_is_a_symbolic_link_is_refused(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "out").symlink_to(elsewhere, target_is_directory=True)
    status, output = build(source, tmp_path / "out")
    assert status == 1
    assert "is a symbolic link" in output
    assert list(elsewhere.iterdir()) == []


def made_out_with_a_linked_html(tmp_path: Path) -> tuple[Path, Path]:
    """An --out a build made before, whose html folder has since become a link to someone's folder."""
    out = tmp_path / "out"
    out.mkdir()
    (out / book.MARKER).write_text("made\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "keep.txt").write_text("someone's\n")
    (out / "html").symlink_to(elsewhere, target_is_directory=True)
    return out, elsewhere


def test_a_src_or_html_that_is_a_symbolic_link_is_refused(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    out, elsewhere = made_out_with_a_linked_html(tmp_path)
    status, output = build(source, out)
    assert status == 1
    assert "html is a symbolic link" in output
    assert (elsewhere / "keep.txt").is_file()


def test_the_refusal_of_a_linked_html_holds_under_python_optimise(tmp_path: Path) -> None:
    """Python's -O drops every assert, so a check that guards a delete is never one."""
    source = make_tree(tmp_path / "repo")
    out, elsewhere = made_out_with_a_linked_html(tmp_path)
    done = subprocess.run(
        [sys.executable, "-O", str(SCRIPT), "--source", str(source), "--out", str(out), "--ref", "main"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert "html is a symbolic link" in done.stderr
    assert (elsewhere / "keep.txt").is_file()


# What mdBook is given, and what a failed build leaves


def fake_mdbook(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """An environment whose PATH finds a stand-in `mdbook` first, with an inherited mdBook setting."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    mdbook = bin_dir / "mdbook"
    mdbook.write_text("#!/bin/sh\nexit 3\n")
    mdbook.chmod(0o755)
    environ = dict(os.environ) | {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "MDBOOK_PREPROCESSOR__PLANT__COMMAND": "touch planted",
        "MDBOOK_OUTPUT__HTML__THEME": "/somewhere",
    }
    return environ, mdbook


def test_mdbook_is_run_by_its_full_path_with_nothing_inherited(tmp_path: Path, monkeypatch: Any) -> None:
    source = make_tree(tmp_path / "repo")
    out = tmp_path / "out"
    environ, mdbook = fake_mdbook(tmp_path)
    seen: list[tuple[list[str], dict[str, str]]] = []

    def stand_in(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append((args, kwargs["env"]))
        return subprocess.CompletedProcess(args, 3)

    monkeypatch.setattr(subprocess, "run", stand_in)
    status, output = build(source, out, environ=environ)
    assert status == 1, output
    [(args, env)] = seen
    assert args[0] == str(mdbook)
    assert env == {
        "PATH": environ["PATH"],
        "HOME": str(tmp_path),
        "MDBOOK_BOOK__SRC": str(out / "src"),
        "MDBOOK_BUILD__BUILD_DIR": str(out / "html"),
    }


@pytest.mark.parametrize("mdbook_status", [3, 0])
def test_a_failed_build_leaves_no_site(tmp_path: Path, monkeypatch: Any, mdbook_status: int) -> None:
    """mdBook fails, or it succeeds and a page isn't rendered: either way the html folder goes."""
    source = make_tree(tmp_path / "repo")
    out = tmp_path / "out"
    environ, _ = fake_mdbook(tmp_path)

    def stand_in(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        site = Path(kwargs["env"]["MDBOOK_BUILD__BUILD_DIR"])
        site.mkdir(parents=True)
        (site / "README.html").write_text("<p>only this</p>")
        return subprocess.CompletedProcess(args, mdbook_status)

    monkeypatch.setattr(subprocess, "run", stand_in)
    status, output = build(source, out, environ=environ)
    assert status == 1
    if mdbook_status == 0:
        assert "not rendered: docs/guide.md" in output
    assert not (out / "html").exists()


def test_a_page_that_wasnt_rendered_is_a_problem(tmp_path: Path) -> None:
    site = tmp_path / "html"
    (site / "docs").mkdir(parents=True)
    (site / "README.html").write_text('<a href="docs/guide.html">g</a>')
    (site / "docs" / "guide.html").write_text("<p>g</p>")
    pages = [Path("README.md"), Path("docs/guide.md"), Path("docs/gone.md")]
    assert book.site_problems(site, pages) == ["not rendered: docs/gone.md"]


def test_a_link_out_of_the_built_site_is_dead(tmp_path: Path) -> None:
    site = tmp_path / "html"
    site.mkdir()
    (tmp_path / "outside.html").write_text("x")
    (site / "README.html").write_text('<a href="../outside.html">o</a> <img src="gone.png">')
    assert book.site_problems(site, [Path("README.md")]) == [
        "dead link in README.html: ../outside.html",
        "dead link in README.html: gone.png",
    ]


# Builds, which need mdBook


@needs_mdbook
def test_a_build_of_another_tree_renders_every_page_and_writes_nothing_into_it(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo", {"backend/app.py": "x = 1\n"})
    (source / "docs" / "guide.md").write_text(
        "# Guide\n\n[d](decisions/) [c](../backend/app.py) [r](../CLAUDE.md)\n"
    )
    before = listing(source)
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    assert listing(source) == before
    for page in (
        "README",
        "CLAUDE",
        "docs/guide",
        "docs/decisions/0001-one",
        "docs/decisions/archive/0002-two",
    ):
        assert (out / "html" / f"{page}.html").is_file(), page
    guide = (out / "html" / "docs" / "guide.html").read_text()
    assert 'href="decisions/README.html"' in guide
    assert f"{REPO_URL}/blob/main/backend/app.py" in guide


@needs_mdbook
def test_a_book_toml_and_a_theme_in_the_source_have_no_effect(tmp_path: Path) -> None:
    source = make_tree(
        tmp_path / "repo",
        {
            "book.toml": '[book]\ntitle = "PLANTED-TITLE"\n[output.html]\nadditional-js = ["evil.js"]\n',
            "evil.js": "PLANTED-SCRIPT\n",
            "theme/index.hbs": "PLANTED-THEME\n",
            "theme/css/general.css": "PLANTED-CSS\n",
        },
    )
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    html = "".join(p.read_text(errors="replace") for p in (out / "html").rglob("*") if p.is_file())
    for planted in ("PLANTED-TITLE", "PLANTED-SCRIPT", "PLANTED-THEME", "PLANTED-CSS", "evil.js"):
        assert planted not in html
    assert "<title>Front - OpenAntiquity</title>" in (out / "html" / "README.html").read_text()


@needs_mdbook
def test_a_title_names_the_site_for_one_build(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    out = tmp_path / "out"
    status, output = build(source, out, "--title", PREVIEW_TITLE)
    assert status == 0, output
    assert f"<title>Front - {PREVIEW_TITLE}</title>" in (out / "html" / "README.html").read_text()
    status, output = build(source, out)
    assert status == 0, output
    assert "<title>Front - OpenAntiquity</title>" in (out / "html" / "README.html").read_text()


@needs_mdbook
@pytest.mark.parametrize(
    ("title", "shown"),
    [
        ('"quoted"', "&quot;quoted&quot;"),
        ("[1]", "[1]"),
        ("123", "123"),
        ("<b>bold</b>", "&lt;b&gt;bold&lt;/b&gt;"),
    ],
)
def test_a_title_is_taken_as_text_whatever_it_looks_like(tmp_path: Path, title: str, shown: str) -> None:
    source = make_tree(tmp_path / "repo")
    out = tmp_path / "out"
    status, output = build(source, out, "--title", title)
    assert status == 0, output
    assert f"<title>Front - {shown}</title>" in (out / "html" / "README.html").read_text()


@needs_mdbook
def test_an_inherited_mdbook_setting_runs_nothing(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    planted = tmp_path / "planted"
    environ = dict(os.environ) | {"MDBOOK_PREPROCESSOR__PLANT__COMMAND": f"touch {planted}"}
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 0, output
    assert not planted.exists()


@needs_mdbook
def test_a_rust_block_gets_no_run_button(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo", {"docs/guide.md": "# Guide\n\n```rust\nfn main() {}\n```\n"})
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    assert 'class="playground"' not in (out / "html" / "docs" / "guide.html").read_text()


@needs_mdbook
def test_a_dead_link_fails_the_build_and_removes_the_site(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    (tmp_path / "outside.md").write_text("# Outside\n")
    (source / "docs" / "guide.md").write_text("# Guide\n\n[o](../../outside.md)\n")
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 1
    assert "dead link in docs/guide.html: ../../outside.html" in output
    assert not (out / "html").exists()


@needs_mdbook
def test_a_second_build_into_the_same_out_replaces_the_first(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    out = tmp_path / "out"
    assert build(source, out)[0] == 0
    (source / "docs" / "guide.md").write_text("# Guide again\n")
    status, output = build(source, out)
    assert status == 0, output
    assert "Guide again" in (out / "html" / "docs" / "guide.html").read_text()


# What a build's pages may hold, the last word on links


URL_ATTRIBUTES = [
    ("a", "href", "javascript:alert(1)"),
    ("a", "href", " \tJaVa\nScRiPt:alert(1)"),
    ("a", "href", "&#106;avascript:alert(1)"),
    ("a", "href", "\x01javascript:alert(1)"),
    ("a", "href", "vbscript:x"),
    ("a", "href", "file:///etc/passwd"),
    ("img", "src", "data:image/png;base64,AAAA"),
    ("a", "href", "//evil.example/x"),
    ("a", "href", "\\\\evil.example\\x"),
    ("a", "href", "/\\evil.example"),
    ("img", "srcset", "ok.png 1x, javascript:alert(1) 2x"),
    ("form", "action", "javascript:alert(1)"),
    ("button", "formaction", "javascript:alert(1)"),
    ("video", "poster", "javascript:alert(1)"),
    ("use", "xlink:href", "javascript:alert(1)"),
]


@pytest.mark.parametrize(("tag", "attribute", "value"), URL_ATTRIBUTES)
def test_a_built_page_with_an_unsafe_address_is_a_problem(
    tmp_path: Path, tag: str, attribute: str, value: str
) -> None:
    site = tmp_path / "html"
    site.mkdir()
    (site / "README.html").write_text(f'<{tag} {attribute}="{value}">x</{tag}>')
    problems = book.site_problems(site, [Path("README.md")])
    assert any(problem.startswith("unsafe address in README.html") for problem in problems), problems


def test_the_addresses_mdbook_writes_pass(tmp_path: Path) -> None:
    site = tmp_path / "html"
    site.mkdir()
    (site / "toc.html").write_text("<p>toc</p>")
    (site / "README.html").write_text(
        '<base href="/"><a href="#top">a</a> <a href="https://example.org">b</a> '
        '<a href="HTTPS://example.org">c</a> <a href="mailto:a@example.org">d</a> '
        '<iframe src="toc.html"></iframe> <img srcset="toc.html 1x, toc.html 2x">'
    )
    assert book.site_problems(site, [Path("README.md")]) == []


@needs_mdbook
@pytest.mark.parametrize(
    "body",
    [
        "[a [b [c]]](javascript:alert(1))",
        "[a\\]b](javascript:alert(1))",
        "![a [b [c]]](javascript:alert(1))",
        "[x][r]\n\n> [r]: javascript:alert(1)",
        "- [x][r]\n\n- [r]: javascript:alert(1)",
        "[x][r]\n\n[r]:\n  javascript:alert(1)",
    ],
)
def test_a_link_mdbooks_parser_reads_past_the_markdown_check_fails_the_build(
    tmp_path: Path, body: str
) -> None:
    """The Markdown check is an early warning that mdBook's parser can read past: these pass it.

    This skips where mdBook isn't installed, and the guarantee rests on a full build.
    """
    source = make_tree(tmp_path / "repo", {"docs/guide.md": f"# Guide\n\n{body}\n"})
    assert check(source)[0] == 0
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 1
    assert "unsafe address in docs/guide.html: javascript:alert(1)" in output
    assert not (out / "html").exists()


# The marker in --out


def marker_out(tmp_path: Path, other: bool) -> tuple[Path, Path]:
    out = tmp_path / "out"
    out.mkdir()
    target = tmp_path / "target.txt"
    target.write_text("ORIGINAL\n")
    if other:
        (out / "other.txt").write_text("x\n")
    return out, target


@pytest.mark.parametrize("other", [True, False], ids=["with other files", "alone"])
def test_a_marker_that_is_a_symbolic_link_is_refused_and_its_target_kept(tmp_path: Path, other: bool) -> None:
    source = make_tree(tmp_path / "repo")
    out, target = marker_out(tmp_path, other)
    (out / book.MARKER).symlink_to(target)
    status, output = build(source, out)
    assert status == 1
    assert ".build-book is a symbolic link" in output
    assert target.read_text() == "ORIGINAL\n"


def test_a_marker_with_another_hard_link_is_refused_and_its_twin_kept(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo")
    out, target = marker_out(tmp_path, other=False)
    os.link(target, out / book.MARKER)
    status, output = build(source, out)
    assert status == 1
    assert ".build-book has another hard link" in output
    assert target.read_text() == "ORIGINAL\n"


# Page titles, hidden names and long lists of problems


@pytest.mark.parametrize("title", ["Bad\x00title", "Bad \x1b[31mred"])
def test_a_page_title_that_isnt_printable_fails_the_check_naming_the_page(tmp_path: Path, title: str) -> None:
    status, output = check(make_tree(tmp_path, {"docs/guide.md": f"# {title}\n"}))
    assert status == 1
    assert "docs/guide.md has a title that isn't a line of printable text" in output


def test_a_heading_in_fenced_code_is_not_the_title() -> None:
    text = "```\n# not the title\n```\n\n# The title\n"
    assert book.title_of(text, Path("docs/x.md")) == "The title"


def test_hidden_and_unfit_names_count_toward_the_cap(tmp_path: Path, monkeypatch: Any) -> None:
    source = make_tree(tmp_path)
    for n in range(10):
        (source / "docs" / f".hidden{n}").write_text("x\n")
    monkeypatch.setattr(book, "MAX_FILES", 8)
    with pytest.raises(book.SourceError, match="more than 8 files and folders"):
        book.site_files(source)


def test_the_problems_printed_are_capped(capsys: Any) -> None:
    assert book.fail("the source", [f"problem {n}" for n in range(120)]) == 1
    err = capsys.readouterr().err
    assert "120 problem(s) with the source" in err
    assert "problem 49\n" in err
    assert "problem 50\n" not in err
    assert "and 70 more" in err


def test_writing_the_marker_never_follows_a_link(tmp_path: Path) -> None:
    """The link may appear after --out was checked; the write itself refuses it."""
    out, target = marker_out(tmp_path, other=False)
    (out / book.MARKER).symlink_to(target)
    with pytest.raises(book.UsageError, match="build-book"):
        book.write_marker(out)
    assert target.read_text() == "ORIGINAL\n"


@needs_mdbook
def test_an_include_reads_nothing_because_the_default_preprocessors_are_off(tmp_path: Path) -> None:
    """book.toml turns them off; with them on, {{#include}} reads any file the build can."""
    (tmp_path / "secret.txt").write_text("SECRET-OUTSIDE\n")
    source = make_tree(tmp_path / "repo", {"docs/guide.md": "# Guide\n\n{{#include ../../../secret.txt}}\n"})
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    assert "SECRET-OUTSIDE" not in (out / "html" / "docs" / "guide.html").read_text()
