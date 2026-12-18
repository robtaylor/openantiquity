"""Diagrams in the docs site: `docs/scripts/build-book.py` renders each D2 diagram under `docs/` itself and
carries the SVG d2 wrote only once it has passed a check for script (Decision 0058).

These sit beside `test_build_book.py`, whose trees and helpers they use, because that file is already
near the size a source file may be. The tests that run d2 skip where it isn't installed. CI's Docs job
installs it and sets `DOCS_REQUIRE_D2=1`, so there they run, and fail if it is missing. Every refusal of
the check is also tested on an SVG written here, which needs no d2.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.docs.test_build_book import check, doctool, make_tree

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
