"""Diagrams in the docs site: `docs/scripts/build-book.py` renders each D2 diagram under `docs/` itself and
carries the SVG d2 wrote only once it has passed a check for script (Decision 0058).

These sit beside `test_build_book.py`, whose trees and helpers they use, because that file is already
near the size a source file may be. The tests that run d2 skip where it isn't installed. CI's Docs job
installs it and sets `DOCS_REQUIRE_D2=1`, so there they run, and fail if it is missing. Every refusal of
the check is also tested on an SVG written here, which needs no d2.
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import Any

import pytest

from tests.docs.test_build_book import (
    book,
    build,
    check,
    doctool,
    fake_mdbook,
    make_tree,
    mdbook_installed,  # noqa: F401 -- the fixture `needs_mdbook` names
    needs_mdbook,
)
from tests.infra.support import REPO_ROOT, install_stand_in

DIAGRAM = "a: Alpha\nb: Beta\na -> b: goes to\n"
SHOWS = "# Guide\n\n![Alpha goes to Beta](diagrams/flow.svg)\n"


# The linter knows a rendered diagram (WS5, step 1)


def broken_links(root: Path) -> list[str]:
    """The links `doctool.py lint` reports as broken in the tree at `root`."""
    layout = doctool.Layout(root=root, docs=root / "docs")
    report = doctool.Report(layout)
    doctool.lint_markdown(layout, report)
    return [finding.message for finding in report.findings if finding.code == "L001"]


def test_the_linter_lets_a_link_to_a_diagram_s_svg_stand(tmp_path: Path) -> None:
    root = make_tree(tmp_path, {"docs/guide.md": SHOWS, "docs/diagrams/flow.d2": DIAGRAM})
    assert broken_links(root) == []


@pytest.mark.parametrize(
    ("files", "page"),
    [
        pytest.param({}, SHOWS, id="no source beside it"),
        pytest.param(
            {"docs/diagrams/_flow.d2": DIAGRAM},
            "# Guide\n\n![x](diagrams/_flow.svg)\n",
            id="a shared piece, which isn't rendered",
        ),
        pytest.param(
            {"docs/diagrams/flow.d2": DIAGRAM}, "# Guide\n\n![x](diagrams/flow.png)\n", id="not an svg"
        ),
    ],
)
def test_the_linter_still_reports_a_link_to_an_svg_nothing_renders(
    tmp_path: Path, files: dict[str, str], page: str
) -> None:
    root = make_tree(tmp_path, {"docs/guide.md": page, **files})
    assert len(broken_links(root)) == 1


def test_the_linter_and_the_check_pass_a_page_that_shows_a_diagram_without_d2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither needs d2: a machine with nothing on its path passes both."""
    root = make_tree(tmp_path / "repo", {"docs/guide.md": SHOWS, "docs/diagrams/flow.d2": DIAGRAM})
    empty = tmp_path / "bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert broken_links(root) == []
    status, output = check(root)
    assert status == 0, output


# The builder lists the diagrams (WS5, step 2)

# What a stand-in for d2 writes: an SVG that passes the check.
PLAIN_SVG = '<svg xmlns="http://www.w3.org/2000/svg"><text x="1" y="1">rendered</text></svg>\n'
STRAY = '<svg xmlns="http://www.w3.org/2000/svg"><text x="1" y="1">STRAY</text></svg>\n'


def test_the_diagrams_are_the_d2_files_under_docs_but_shared_pieces_and_d2_reads_each_image(
    tmp_path: Path,
) -> None:
    source = make_tree(
        tmp_path,
        {
            "docs/diagrams/flow.d2": DIAGRAM,
            "docs/diagrams/_style.d2": "# shared\n",
            "docs/diagrams/icon.png": "png",
            "docs/diagrams/mark.svg": STRAY,
            "docs/diagrams/photo.jpeg": "jpeg",
            "docs/other/deep/steps.d2": DIAGRAM,
            "docs/other/notes.txt": "not an image\n",
            "docs/.hidden.d2": DIAGRAM,
            "docs/scripts/tool.d2": DIAGRAM,
            "backend/elsewhere.d2": DIAGRAM,
            "outside.d2": DIAGRAM,
        },
    )
    found = book.site_files(source)
    assert found.diagrams == [Path("docs/diagrams/flow.d2"), Path("docs/other/deep/steps.d2")]
    assert found.drawn_from == [
        Path("docs/diagrams/_style.d2"),
        Path("docs/diagrams/flow.d2"),
        Path("docs/diagrams/icon.png"),
        Path("docs/diagrams/mark.svg"),
        Path("docs/diagrams/photo.jpeg"),
        Path("docs/other/deep/steps.d2"),
    ]


def test_a_tree_of_shared_pieces_and_images_lists_no_diagram_and_each_file_d2_could_read(
    tmp_path: Path,
) -> None:
    source = make_tree(tmp_path, {"docs/map.png": "png", "docs/diagrams/_style.d2": "# shared\n"})
    found = book.site_files(source)
    assert found.diagrams == []
    assert found.drawn_from == [Path("docs/diagrams/_style.d2"), Path("docs/map.png")]


def test_the_site_carries_no_d2_source_and_no_svg_from_the_source(tmp_path: Path) -> None:
    source = make_tree(
        tmp_path, {"docs/diagrams/flow.d2": DIAGRAM, "docs/diagrams/flow.svg": STRAY, "docs/map.svg": STRAY}
    )
    carried = book.site_files(source).carried
    assert not [rel for rel in carried if rel.suffix in (".d2", ".svg")]


def stand_ins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, d2: bool = True, render: Any = None
) -> tuple[dict[str, str], list[tuple[list[str], dict[str, Any]]]]:
    """An environment whose PATH finds stand-ins for mdBook and, when `d2`, for d2, and no d2 at all
    otherwise, and a stand-in for `subprocess.run` that records each call. A call of d2 runs
    `render(args, kwargs)`, by default writing PLAIN_SVG where d2 was told to write. mdBook fails, so a
    build ends once its source is assembled."""
    environ, _ = fake_mdbook(tmp_path)
    if d2:
        install_stand_in(tmp_path / "bin", "d2", "#!/bin/sh\nexit 9\n")
    else:
        # Only the stand-ins' folder, so a d2 installed here isn't found.
        environ["PATH"] = str(tmp_path / "bin")
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def write_plain(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        svg = Path(kwargs.get("cwd") or ".") / args[-1]
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(PLAIN_SVG)
        return subprocess.CompletedProcess(args, 0, "", "")

    def stand_in(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((list(args), kwargs))
        if Path(args[0]).name == "d2":
            return (render or write_plain)(args, kwargs)
        return subprocess.CompletedProcess(args, 3)

    monkeypatch.setattr(subprocess, "run", stand_in)
    return environ, calls


def test_a_link_to_a_diagram_stays_relative_whatever_lies_beside_its_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stray SVG beside the source would otherwise send the page's image to GitHub."""
    source = make_tree(
        tmp_path / "repo",
        {"docs/guide.md": SHOWS, "docs/diagrams/flow.d2": DIAGRAM, "docs/diagrams/flow.svg": STRAY},
    )
    out = tmp_path / "out"
    environ, _ = stand_ins(tmp_path, monkeypatch)
    status, output = build(source, out, environ=environ)
    assert status == 1, output
    assert "mdbook build failed" in output
    assert (out / "src" / "docs" / "guide.md").read_text() == SHOWS


# The builder renders (WS5, step 3)

REQUIRE_D2 = "DOCS_REQUIRE_D2"


@pytest.fixture
def d2_installed() -> None:
    """Skips the test where d2 isn't installed, and fails it where the run says it must be.

    Both are read as the test starts. CI's Docs job installs d2 and sets the variable to `1`, so a
    missing d2 fails that job. No other value counts.
    """
    if shutil.which("d2") is not None:
        return
    if os.environ.get(REQUIRE_D2) == "1":
        pytest.fail(f"d2 isn't on the PATH, and {REQUIRE_D2}=1 says this run must have it")
    pytest.skip("d2 isn't installed here, so the tests that render a diagram go untested")


needs_d2 = pytest.mark.usefixtures("d2_installed")


@pytest.mark.parametrize(
    ("found", "require", "outcome"),
    [
        (True, None, "runs"),
        (True, "1", "runs"),
        (False, None, "skipped: d2 isn't installed here"),
        # Only the value `1` requires it.
        (False, "0", "skipped: d2 isn't installed here"),
        (False, "true", "skipped: d2 isn't installed here"),
        (False, " 1", "skipped: d2 isn't installed here"),
        # CI's Docs job, should its install step stop putting d2 on the path.
        (False, "1", "failed: d2 isn't on the PATH, and DOCS_REQUIRE_D2=1 says"),
    ],
)
def test_a_test_that_needs_d2_runs_skips_or_fails_by_where_it_is(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    found: bool,
    require: str | None,
    outcome: str,
) -> None:
    """A skip and a failure are both caught here and named, so a mark that skipped where it should fail
    can't show as a skip of this test."""
    folder = tmp_path / "bin"
    folder.mkdir()
    if found:
        install_stand_in(folder, "d2", "#!/bin/sh\n")
    monkeypatch.setenv("PATH", str(folder))
    if require is None:
        monkeypatch.delenv(REQUIRE_D2, raising=False)
    else:
        monkeypatch.setenv(REQUIRE_D2, require)
    assert needs_d2.mark.name == "usefixtures"
    (named,) = needs_d2.mark.args

    try:
        request.getfixturevalue(named)
    except pytest.skip.Exception as skipped:
        did = f"skipped: {skipped.msg}"
    except pytest.fail.Exception as failed:
        did = f"failed: {failed.msg}"
    else:
        did = "runs"

    assert did.startswith(outcome), did


ELK = [
    "--layout=elk",
    "--elk-nodeNodeBetweenLayers=40",
    "--elk-edgeNodeBetweenLayers=20",
    "--elk-padding=[top=44,left=20,bottom=20,right=20]",
    "--bundle=false",
]
FLOW = Path("docs/diagrams/flow.d2")
DIAGRAMS = {
    "docs/guide.md": SHOWS,
    "docs/diagrams/flow.d2": "...@_style\n" + DIAGRAM,
    "docs/diagrams/_style.d2": "classes: {ours: {style.fill: '#e3f0ff'}}\n",
    "docs/diagrams/mark.svg": STRAY,
    "docs/map.png": "png",
    "docs/more/steps.d2": DIAGRAM,
}


class Seen:
    """What the stand-in for d2 saw on each call: the folder of copies it was given, where in it it was
    told to read and where to write, and every file in that folder."""

    def __init__(self) -> None:
        self.calls: list[tuple[Path, Path, Path, list[str]]] = []

    def render(self, args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        where = Path(kwargs.get("cwd") or ".")
        given, svg = where / args[-2], where / args[-1]
        rel = next(Path(*given.parts[at:]) for at in range(len(given.parts)) if given.parts[at] == "docs")
        root = Path(*given.parts[: len(given.parts) - len(rel.parts)])
        held = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
        self.calls.append((root, given, svg, held))
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(PLAIN_SVG)
        return subprocess.CompletedProcess(args, 0, "", "")


def test_d2_is_run_by_its_full_path_once_for_each_diagram_with_the_flags_and_nothing_inherited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    seen = Seen()
    environ, calls = stand_ins(tmp_path, monkeypatch, render=seen.render)
    environ["D2_LAYOUT"] = "dagre"
    status, output = build(source, out, environ=environ)
    assert status == 1, output
    assert "mdbook build failed" in output
    renders = [(args, kwargs) for args, kwargs in calls if Path(args[0]).name == "d2"]
    assert len(renders) == 2
    for args, kwargs in renders:
        assert args[0] == str(tmp_path / "bin" / "d2")
        assert args[1:-2] == ELK
        assert kwargs["env"] == {"PATH": environ["PATH"], "HOME": str(tmp_path)}
        assert kwargs["timeout"] == 60
    assert sorted(str(given.relative_to(root)) for root, given, _, _ in seen.calls) == [
        "docs/diagrams/flow.d2",
        "docs/more/steps.d2",
    ]


def test_d2_reads_copies_of_the_d2_files_and_images_apart_from_the_source_and_writes_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    seen = Seen()
    environ, _ = stand_ins(tmp_path, monkeypatch, render=seen.render)
    assert build(source, out, environ=environ)[0] == 1
    assert len(seen.calls) == 2
    for root, given, svg, held in seen.calls:
        assert held == [
            "docs/diagrams/_style.d2",
            "docs/diagrams/flow.d2",
            "docs/diagrams/mark.svg",
            "docs/map.png",
            "docs/more/steps.d2",
        ]
        for path in (root, svg):
            assert not path.is_relative_to(source)
            assert not path.is_relative_to(out)
        assert not svg.is_relative_to(root), "d2 writes apart from its copies"
        # The temporary folders are gone once the build is done with them.
        assert not given.exists()
        assert not svg.exists()


def test_each_svg_goes_where_the_pages_expect_it_and_nothing_d2_was_given_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    environ, _ = stand_ins(tmp_path, monkeypatch)
    assert build(source, out, environ=environ)[0] == 1
    src = out / "src"
    assert (src / "docs" / "diagrams" / "flow.svg").read_text() == PLAIN_SVG
    assert (src / "docs" / "more" / "steps.svg").read_text() == PLAIN_SVG
    assert sorted(str(p.relative_to(src)) for p in src.rglob("*.svg")) == [
        "docs/diagrams/flow.svg",
        "docs/more/steps.svg",
    ]
    assert not list(src.rglob("*.d2"))


def test_a_tree_with_no_diagram_needs_no_d2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = make_tree(tmp_path / "repo", {"docs/diagrams/_style.d2": "# shared\n", "docs/map.png": "png"})
    environ, calls = stand_ins(tmp_path, monkeypatch, d2=False)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1, output
    assert "mdbook build failed" in output
    assert [Path(args[0]).name for args, _ in calls] == ["mdbook"]


def test_a_tree_with_no_diagram_never_looks_for_d2_and_copies_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A d2 on the path changes nothing: the build neither looks for it nor makes a folder of copies."""
    source = make_tree(tmp_path / "repo", {"docs/diagrams/_style.d2": "# shared\n", "docs/map.png": "png"})
    environ, calls = stand_ins(tmp_path, monkeypatch)
    looked: list[str] = []
    which = shutil.which

    def noting(name: str, *args: Any, **kwargs: Any) -> str | None:
        looked.append(name)
        return which(name, *args, **kwargs)

    def no_folder(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a tree with no diagram made a temporary folder")

    monkeypatch.setattr(shutil, "which", noting)
    monkeypatch.setattr(tempfile, "TemporaryDirectory", no_folder)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1, output
    assert "mdbook build failed" in output
    assert looked == ["mdbook"]
    assert [Path(args[0]).name for args, _ in calls] == ["mdbook"]


def test_a_missing_d2_fails_the_build_naming_each_diagram(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    environ, calls = stand_ins(tmp_path, monkeypatch, d2=False)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1
    assert "docs/diagrams/flow.d2" in output
    assert "docs/more/steps.d2" in output
    assert "d2 isn't installed" in output
    assert calls == []


def failing_d2(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    """d2 as it fails on a missing icon: part of an SVG written, a message naming its own paths, exit 1."""
    where = Path(kwargs.get("cwd") or ".")
    given, svg = where / args[-2], where / args[-1]
    svg.parent.mkdir(parents=True, exist_ok=True)
    svg.write_text("<svg><text>PARTIAL</text>")
    said = f"err: failed to fully compile (partial render written) {given}: failed to bundle local images\n"
    return subprocess.CompletedProcess(args, 1, "", said)


def test_a_diagram_d2_fails_on_fails_the_build_naming_it_and_keeps_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    environ, calls = stand_ins(tmp_path, monkeypatch, render=failing_d2)
    status, output = build(source, out, environ=environ)
    assert status == 1
    assert "2 problem(s) with the diagrams" in output, "one for each diagram, whatever d2 said"
    assert "docs/diagrams/flow.d2" in output
    assert "partial render written) docs/diagrams/flow.d2: failed to bundle" in output, (
        "d2's message names the diagram by its path in the source, not the temporary folder's"
    )
    assert not list(out.rglob("*.svg"))
    assert "PARTIAL" not in "".join(p.read_text() for p in out.rglob("*") if p.is_file())
    assert [Path(args[0]).name for args, _ in calls] == ["d2", "d2"], "mdBook never runs"


def test_a_diagram_that_fails_is_one_problem_with_d2_s_lines_beneath_and_a_count_of_any_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def talkative(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        said = "".join(f"err: line {n}\n" for n in range(1, book.D2_LINES + 4))
        return subprocess.CompletedProcess(args, 1, "", said)

    source = make_tree(tmp_path / "repo", {"docs/guide.md": SHOWS, "docs/diagrams/flow.d2": DIAGRAM})
    environ, _ = stand_ins(tmp_path, monkeypatch, render=talkative)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1
    shown = [f"    d2: err: line {n}" for n in range(1, book.D2_LINES + 1)]
    assert output.splitlines() == [
        "build-book: 1 problem(s) with the diagrams:",
        "  docs/diagrams/flow.d2 didn't render: d2 exited 1",
        *shown,
        "    … and 3 more lines from d2",
    ]


def test_a_diagram_d2_takes_too_long_over_fails_the_build_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def too_long(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    source = make_tree(tmp_path / "repo", DIAGRAMS)
    environ, _ = stand_ins(tmp_path, monkeypatch, render=too_long)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1
    assert "docs/diagrams/flow.d2 took more than 60 seconds" in output


def test_a_diagram_d2_wrote_nothing_for_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def nothing(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, "", "")

    source = make_tree(tmp_path / "repo", DIAGRAMS)
    environ, _ = stand_ins(tmp_path, monkeypatch, render=nothing)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1
    assert "docs/diagrams/flow.d2" in output


def linked_folder(tmp_path: Path) -> Path:
    """A folder reached through a symbolic link whose path is a part of the folder's real path, as
    macOS's /var/folders/… is a part of /private/var/folders/…."""
    link = tmp_path / "l"
    real = tmp_path / "r" / str(link).lstrip("/")
    real.mkdir(parents=True)
    link.symlink_to(real, target_is_directory=True)
    assert str(link) in str(link.resolve()) != str(link)
    return link


def test_d2_s_messages_name_a_diagram_by_its_path_in_the_source_when_its_folder_is_a_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """d2 names a file by its real path. Taking the folder's unresolved name out of that first left
    `/private` before `docs/`. Which of the two names went first followed a set's order, so this tries
    two dozen folders, each with a set of its own, and fails the old code whatever the hash seed."""

    def resolved(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        given = (Path(kwargs["cwd"]) / args[-2]).resolve()
        return subprocess.CompletedProcess(args, 1, "", f"err: {given}:1:1: connection missing destination\n")

    monkeypatch.setattr(subprocess, "run", resolved)
    link = linked_folder(tmp_path)
    for n in range(24):
        work = link / f"build-book-diagrams-{n:02d}"
        (work / "copies" / FLOW).parent.mkdir(parents=True)
        (work / "copies" / FLOW).write_text(DIAGRAM)
        problem = book.run_d2("/stand-in/d2", work / "copies", FLOW, work / "rendered" / "flow.svg")
        assert problem == (
            "docs/diagrams/flow.d2 didn't render: d2 exited 1\n"
            "    d2: err: docs/diagrams/flow.d2:1:1: connection missing destination"
        ), (n, problem)


BOARDS = "a -> b\nlayers: {\n  two: {\n    c -> d\n  }\n}\n"
ONE_BOARD = "a diagram is one board, without layers, scenarios or steps"


def test_a_diagram_d2_writes_a_folder_of_boards_for_fails_the_build_saying_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """d2 0.9.0 writes `<name>/index.svg` and an SVG for each board in place of `<name>.svg`."""

    def boards(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        folder = (Path(kwargs.get("cwd") or ".") / args[-1]).with_suffix("")
        folder.mkdir(parents=True)
        for name in ("index.svg", "two.svg"):
            (folder / name).write_text(PLAIN_SVG)
        return subprocess.CompletedProcess(args, 0, "", "")

    source = make_tree(tmp_path / "repo", {"docs/guide.md": SHOWS, "docs/diagrams/flow.d2": BOARDS})
    out = tmp_path / "out"
    environ, _ = stand_ins(tmp_path, monkeypatch, render=boards)
    status, output = build(source, out, environ=environ)
    assert status == 1
    assert f"docs/diagrams/flow.d2: d2 wrote a folder of boards, not one SVG: {ONE_BOARD}" in output
    assert not list(out.rglob("*.svg"))


@needs_d2
def test_d2_writes_a_folder_for_a_diagram_with_layers_and_the_builder_says_why_it_fails(
    tmp_path: Path,
) -> None:
    copies = tmp_path / "copies"
    (copies / FLOW).parent.mkdir(parents=True)
    (copies / FLOW).write_text(BOARDS)
    found = shutil.which("d2")
    assert found is not None
    problem = book.run_d2(found, copies, FLOW, tmp_path / "rendered" / "flow.svg")
    assert problem is not None
    assert ONE_BOARD in problem
    assert (tmp_path / "rendered" / "flow" / "index.svg").is_file(), "as d2 0.9.0 was seen to write it"


def test_a_file_d2_may_read_over_a_megabyte_fails_the_build_though_no_diagram_uses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    (source / "docs" / "diagrams" / "big.svg").write_bytes(b"<svg>" + b" " * book.MAX_FILE_BYTES)
    environ, calls = stand_ins(tmp_path, monkeypatch)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1
    assert f"docs/diagrams/big.svg is over {book.MAX_FILE_BYTES} bytes" in output
    assert calls == []


def test_a_file_d2_may_read_with_another_hard_link_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    outside = tmp_path / "outside.svg"
    outside.write_text(STRAY)
    os.link(outside, source / "docs" / "diagrams" / "linked.svg")
    environ, calls = stand_ins(tmp_path, monkeypatch)
    status, output = build(source, tmp_path / "out", environ=environ)
    assert status == 1
    assert "docs/diagrams/linked.svg has another hard link" in output
    assert calls == []


def png() -> bytes:
    """A PNG of one grey pixel."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\0\x80"))
        + chunk(b"IEND", b"")
    )


def site_svgs(site: Path) -> list[str]:
    """The SVGs in a built site but mdBook's own favicon."""
    return sorted(str(p.relative_to(site)) for p in site.rglob("*.svg") if not p.name.startswith("favicon"))


@needs_mdbook
@needs_d2
def test_a_diagram_shows_in_the_site_and_no_source_does(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    site = out / "html"
    assert site_svgs(site) == ["docs/diagrams/flow.svg", "docs/more/steps.svg"]
    assert "Alpha" in (site / "docs" / "diagrams" / "flow.svg").read_text()
    assert (
        '<img src="diagrams/flow.svg" alt="Alpha goes to Beta"' in (site / "docs" / "guide.html").read_text()
    )
    assert not list(site.rglob("*.d2"))


@needs_mdbook
@needs_d2
def test_a_stray_svg_beside_the_source_is_left_out_and_the_rendered_one_shown(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS | {"docs/diagrams/flow.svg": STRAY})
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    shown = (out / "html" / "docs" / "diagrams" / "flow.svg").read_text()
    assert "STRAY" not in shown
    assert "Alpha" in shown
    assert 'src="diagrams/flow.svg"' in (out / "html" / "docs" / "guide.html").read_text()


@needs_mdbook
@needs_d2
def test_a_diagram_that_doesn_t_compile_fails_the_build_naming_it(tmp_path: Path) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS | {"docs/more/steps.d2": "a -> \n{{{\n"})
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 1
    assert "docs/more/steps.d2" in output
    assert not (out / "html").exists()
    assert not list(out.rglob("*.svg"))


@needs_mdbook
@needs_d2
@pytest.mark.parametrize(
    "icon",
    [
        pytest.param("gone.png", id="a file that isn't there"),
        pytest.param("../../frontend/mark.png", id="a file outside docs/"),
    ],
)
def test_an_icon_whose_file_isn_t_among_the_copies_fails_the_build_naming_the_diagram(
    tmp_path: Path, icon: str
) -> None:
    source = make_tree(tmp_path / "repo", DIAGRAMS | {"docs/diagrams/flow.d2": f"a: {{icon: {icon}}}\n"})
    (source / "frontend").mkdir()
    (source / "frontend" / "mark.png").write_bytes(png())
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 1
    assert "docs/diagrams/flow.d2" in output
    assert not list(out.rglob("*.svg"))


@needs_mdbook
@needs_d2
def test_a_diagram_with_an_icon_and_an_image_from_files_under_docs_and_a_link_shows_in_the_site(
    tmp_path: Path,
) -> None:
    text = (
        "...@_style\n"
        'a: Alpha {class: ours; icon: ../map.png; link: "https://example.invalid/a"}\n'
        "pic: {shape: image; icon: mark.png}\n"
        "a -> pic\n"
    )
    source = make_tree(tmp_path / "repo", DIAGRAMS | {"docs/diagrams/flow.d2": text})
    (source / "docs" / "map.png").write_bytes(png())
    (source / "docs" / "diagrams" / "mark.png").write_bytes(png())
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 0, output
    shown = (out / "html" / "docs" / "diagrams" / "flow.svg").read_text()
    assert shown.count('<image href="data:image/png;base64,') == 2
    assert 'href="https://example.invalid/a"' in shown


# The builder checks what d2 wrote (WS5, step 4)


def svg(body: str, attributes: str = "") -> bytes:
    return (
        f'<?xml version="1.0" encoding="utf-8"?><svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink"{attributes}>{body}</svg>\n'
    ).encode()


@pytest.mark.parametrize(
    ("data", "why"),
    [
        pytest.param(svg("<script>alert(1)</script>"), "a script element", id="a script"),
        pytest.param(svg('<SCRIPT href="x.js"/>'), "a script element", id="a script in capitals"),
        pytest.param(svg("<svg:script>alert(1)</svg:script>"), "a script element", id="a prefixed script"),
        pytest.param(svg("", ' onload="alert(1)"'), "an attribute that handles an event", id="onload"),
        pytest.param(svg('<g ONCLICK="alert(1)"/>'), "an attribute that handles an event", id="ONCLICK"),
        pytest.param(
            svg("<rect onmouseover=alert(1) />"), "an attribute that handles an event", id="unquoted"
        ),
        pytest.param(svg('<a href="javascript:alert(1)"/>'), "a javascript: address", id="javascript"),
        pytest.param(
            svg('<a xlink:href="JaVaScRiPt:alert(1)"/>'), "a javascript: address", id="xlink, mixed"
        ),
        pytest.param(svg('<a href=" \tjava\nscript:x"/>'), "a javascript: address", id="white space"),
        pytest.param(svg('<a href="&#106;avascript:x"/>'), "a javascript: address", id="an entity"),
        pytest.param(svg('<a href="java&#x09;script:x"/>'), "a javascript: address", id="an entity tab"),
        pytest.param(svg('<a href="javascript&colon;x"/>'), "a javascript: address", id="a named colon"),
        pytest.param(svg('<a href="\x01java\x7fscript:x"/>'), "a javascript: address", id="controls"),
        pytest.param(
            svg('<image href="https://example.invalid/icon.png"/>'), "an image named by", id="a web address"
        ),
        pytest.param(
            svg('<image xlink:href="http://example.invalid/i.png"/>'), "an image named by", id="xlink"
        ),
        pytest.param(svg('<image href="//example.invalid/i.png"/>'), "an image named by", id="no scheme"),
        pytest.param(svg('<image href="icon.png"/>'), "an image named by", id="a relative path"),
        pytest.param(
            svg("<IMAGE HREF='https://example.invalid/i.png'/>"), "an image named by", id="capitals"
        ),
        pytest.param(
            svg("x" * (book.MAX_FILE_BYTES + 1 - len(svg("")))),
            f"over {book.MAX_FILE_BYTES} bytes",
            id="one byte too big",
        ),
        pytest.param(b"<svg>\xff</svg>", "isn't UTF-8", id="not UTF-8"),
    ],
)
def test_the_check_refuses_an_svg_that_holds_script_or_names_an_image_by_address(
    data: bytes, why: str
) -> None:
    problems = book.svg_problems(FLOW, data)
    assert len(problems) == 1, problems
    assert problems[0].startswith("docs/diagrams/flow.d2: ")
    assert why in problems[0]


def test_an_image_named_by_a_web_address_is_refused_with_how_to_keep_it_as_a_file() -> None:
    [problem] = book.svg_problems(FLOW, svg('<image href="https://example.invalid/icon.png"/>'))
    assert "https://example.invalid/icon.png" in problem
    assert "keep it as a file under docs/" in problem


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(
            svg(
                '<a href="https://example.invalid/a" xlink:href="https://example.invalid/a">'
                "<text>on = true, onload and javascript: in a label</text></a>"
            ),
            id="a link and a label",
        ),
        pytest.param(svg('<image href="data:image/png;base64,AAAA" x="1"/>'), id="an embedded image"),
        pytest.param(svg('<image xlink:href=" DATA:image/svg+xml;base64,AAAA"/>'), id="an embedded svg"),
        pytest.param(svg('<a href="../guide.html#top"/><a href="#x"/><use href="#shape"/>'), id="relative"),
        pytest.param(svg("<style>.on { fill: red } a:hover { }</style>", ' font-family="x"'), id="a style"),
        pytest.param(svg('<g data-onwards="x" button="y" class="onion"/>'), id="names that only hold on"),
        pytest.param(svg("x" * (book.MAX_FILE_BYTES - len(svg("")))), id="exactly the largest"),
    ],
)
def test_the_check_passes_an_svg_with_links_labels_and_embedded_images(data: bytes) -> None:
    assert book.svg_problems(FLOW, data) == []


def test_an_svg_that_fails_the_check_fails_the_build_and_nothing_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def scripted(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        written = Path(kwargs.get("cwd") or ".") / args[-1]
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_bytes(svg("<script>SCRIPTED</script>") if "flow" in args[-2] else PLAIN_SVG.encode())
        return subprocess.CompletedProcess(args, 0, "", "")

    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    environ, calls = stand_ins(tmp_path, monkeypatch, render=scripted)
    status, output = build(source, out, environ=environ)
    assert status == 1
    assert "docs/diagrams/flow.d2: the SVG d2 wrote holds a script element" in output
    assert not list(out.rglob("*.svg")), "not even the diagram that passed"
    assert [Path(args[0]).name for args, _ in calls] == ["d2", "d2"], "mdBook never runs"


def test_an_svg_over_the_size_a_carried_file_may_be_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def huge(args: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        written = Path(kwargs.get("cwd") or ".") / args[-1]
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_bytes(svg("x" * (2 * book.MAX_FILE_BYTES)))
        return subprocess.CompletedProcess(args, 0, "", "")

    source = make_tree(tmp_path / "repo", DIAGRAMS)
    out = tmp_path / "out"
    environ, _ = stand_ins(tmp_path, monkeypatch, render=huge)
    status, output = build(source, out, environ=environ)
    assert status == 1
    assert f"docs/diagrams/flow.d2: the SVG d2 wrote is over {book.MAX_FILE_BYTES} bytes" in output
    assert not list(out.rglob("*.svg"))


@needs_mdbook
@needs_d2
@pytest.mark.parametrize(
    ("diagram", "why"),
    [
        pytest.param(
            'a: Alpha {link: "JaVaScRiPt:alert(1)"}\n', "a javascript: address", id="a javascript link"
        ),
        pytest.param(
            "a: Alpha {icon: https://example.invalid/icon.png}\n",
            "keep it as a file under docs/",
            id="an icon named by a web address",
        ),
    ],
)
def test_a_diagram_that_reaches_a_refusal_through_d2_fails_the_build(
    tmp_path: Path, diagram: str, why: str
) -> None:
    """The two refusals a source can reach: d2 writes a `javascript:` link as given, and leaves an icon's
    web address as it is, since it is told to fetch nothing."""
    source = make_tree(tmp_path / "repo", DIAGRAMS | {"docs/diagrams/flow.d2": diagram})
    out = tmp_path / "out"
    status, output = build(source, out)
    assert status == 1
    assert "docs/diagrams/flow.d2: the SVG d2 wrote" in output
    assert why in output
    assert not (out / "html").exists()
    assert not list(out.rglob("*.svg"))


@needs_d2
def test_an_ordinary_diagram_d2_renders_passes_the_check(tmp_path: Path) -> None:
    """Containers, a Markdown label, a table, a sequence and a class from a shared piece, with an icon
    from a file and a link, as d2 0.9.0 writes them."""
    diagrams = tmp_path / "docs" / "diagrams"
    diagrams.mkdir(parents=True)
    (diagrams / "_style.d2").write_text("classes: {ours: {style: {fill: '#e3f0ff'; stroke: '#2f6fbd'}}}\n")
    (diagrams / "mark.png").write_bytes(png())
    (diagrams / "flow.d2").write_text(
        "...@_style\n"
        "site: Site {\n  page: Page {class: ours}\n  note: |md\n    A **Markdown** label\n  |\n}\n"
        "rows: {\n  shape: sql_table\n  id: int {constraint: primary_key}\n  name: text\n}\n"
        "talk: {\n  shape: sequence_diagram\n  a: Alice\n  b: Bob\n  a -> b: hello\n}\n"
        'mark: Mark {icon: mark.png; link: "https://example.invalid/x"}\n'
        "site.page -> rows: reads\n"
    )
    found = shutil.which("d2")
    assert found is not None
    written = tmp_path / "flow.svg"
    done = subprocess.run(
        [found, *ELK, str(diagrams / "flow.d2"), str(written)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert book.svg_problems(FLOW, written.read_bytes()) == []


# The repository's own diagrams (WS5, step 6)


@needs_d2
def test_every_diagram_in_the_docs_renders_and_passes_the_check(tmp_path: Path) -> None:
    found = book.site_files(REPO_ROOT)
    assert found.diagrams, "the docs hold at least one diagram, so the path is used"
    d2 = shutil.which("d2")
    assert d2 is not None
    book.render_diagrams(REPO_ROOT, found.diagrams, found.drawn_from, str(Path(d2).absolute()), tmp_path)
    for rel in found.diagrams:
        assert (tmp_path / rel.with_suffix(".svg")).is_file(), rel


def test_docs_previews_shows_how_a_preview_is_built_as_a_diagram() -> None:
    text = (REPO_ROOT / "docs" / "architecture" / "layout-and-conventions.md").read_text(encoding="utf-8")
    section = text.split("\n### Docs previews\n", 1)[1].split("\n## ", 1)[0]
    assert "](diagrams/docs-preview.svg)" in section
    assert (REPO_ROOT / "docs" / "architecture" / "diagrams" / "docs-preview.d2").is_file()
