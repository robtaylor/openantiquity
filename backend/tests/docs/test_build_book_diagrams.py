"""Diagrams in the docs site: `docs/scripts/build-book.py` renders each D2 diagram under `docs/` itself and
carries the SVG d2 wrote only once it has passed a check for script (Decision 0058).

These sit beside `test_build_book.py`, whose trees and helpers they use, because that file is already
near the size a source file may be. The tests that run d2 skip where it isn't installed. CI's Docs job
installs it and sets `DOCS_REQUIRE_D2=1`, so there they run, and fail if it is missing. Every refusal of
the check is also tested on an SVG written here, which needs no d2.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.docs.test_build_book import book, build, check, doctool, fake_mdbook, make_tree
from tests.infra.support import install_stand_in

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
    drawn, inputs = book.diagram_sources(source)
    assert drawn == [Path("docs/diagrams/flow.d2"), Path("docs/other/deep/steps.d2")]
    assert inputs == [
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
    drawn, inputs = book.diagram_sources(source)
    assert drawn == []
    assert inputs == [Path("docs/diagrams/_style.d2"), Path("docs/map.png")]


def test_the_site_carries_no_d2_source_and_no_svg_from_the_source(tmp_path: Path) -> None:
    source = make_tree(
        tmp_path, {"docs/diagrams/flow.d2": DIAGRAM, "docs/diagrams/flow.svg": STRAY, "docs/map.svg": STRAY}
    )
    carried = book.site_files(source)
    assert not [rel for rel in carried if rel.suffix in (".d2", ".svg")]


def stand_ins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, d2: bool = True, render: Any = None
) -> tuple[dict[str, str], list[tuple[list[str], dict[str, Any]]]]:
    """An environment whose PATH finds stand-ins for mdBook and, when `d2`, for d2, and a stand-in for
    `subprocess.run` that records each call. A call of d2 runs `render(args, kwargs)`, by default writing
    PLAIN_SVG where d2 was told to write; mdBook fails, so a build ends once its source is assembled."""
    environ, _ = fake_mdbook(tmp_path)
    if d2:
        install_stand_in(tmp_path / "bin", "d2", "#!/bin/sh\nexit 9\n")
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
