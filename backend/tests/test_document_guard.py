"""The guard in `tests/document_guard.py` names a document only a test under `tests/docs/` may open.

These call its decision as plain functions and open nothing. `tests/docs/test_document_guard_is_live.py`
shows the hook noting a real open.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests import document_guard

ROOT = document_guard.REPO_ROOT
BACKEND = ROOT / "backend"


@pytest.mark.parametrize(
    ("opened", "cwd", "named"),
    [
        pytest.param("docs/UI.md", ROOT, "docs/UI.md", id="docs/UI.md from the top"),
        pytest.param("../docs/UI.md", BACKEND, "docs/UI.md", id="docs/UI.md from backend"),
        pytest.param(ROOT / "docs" / "UI.md", BACKEND, "docs/UI.md", id="a whole path"),
        pytest.param(os.fsencode(ROOT / "docs" / "UI.md"), BACKEND, "docs/UI.md", id="bytes"),
        pytest.param("../README.md", BACKEND, "README.md", id="README.md"),
        pytest.param("../docs/./architecture/../UI.md", BACKEND, "docs/UI.md", id="a path that wanders"),
        pytest.param("../DOCS/ui.MD", BACKEND, None, id="another case, which on Linux is another file"),
        pytest.param("tests/README.md", BACKEND, None, id="backend's own Markdown"),
        pytest.param("../frontend/README.md", BACKEND, None, id="frontend's Markdown"),
        pytest.param("../docs/nav.toml", BACKEND, None, id="docs/nav.toml"),
        pytest.param("../docs/architecture/curve-vectors.json", BACKEND, None, id="curve vectors"),
        pytest.param("../docs/scripts/doctool.py", BACKEND, None, id="a docs script"),
        pytest.param("/elsewhere/docs/UI.md", BACKEND, None, id="a document of another tree"),
        pytest.param(7, BACKEND, None, id="a file descriptor"),
    ],
)
def test_a_document_of_this_repository_is_named(opened: object, cwd: Path, named: str | None) -> None:
    assert document_guard.document_named(opened, str(cwd)) == named


def test_a_link_to_a_document_names_the_document(tmp_path: Path) -> None:
    link = tmp_path / "notes.md"
    link.symlink_to(ROOT / "docs" / "UI.md")
    assert document_guard.document_named(str(link), str(BACKEND)) == "docs/UI.md"
    assert document_guard.document_named(str(tmp_path / "other.md"), str(BACKEND)) is None
    # A link whose own name isn't Markdown isn't followed: a gap `testing.md` names.
    plain = tmp_path / "notes.txt"
    plain.symlink_to(ROOT / "docs" / "UI.md")
    assert document_guard.document_named(str(plain), str(BACKEND)) is None


@pytest.mark.parametrize(
    ("reader", "may"),
    [
        pytest.param(document_guard.DOCS_TESTS / "test_ui_colours.py", True, id="a test under tests/docs"),
        pytest.param(document_guard.DOCS_TESTS / "deeper" / "test_x.py", True, id="deeper under tests/docs"),
        pytest.param(document_guard.DOCS_TESTS, True, id="tests/docs itself, as it is collected"),
        pytest.param(BACKEND / "tests" / "test_vocab.py", False, id="a test elsewhere"),
        pytest.param(BACKEND / "tests" / "docsx" / "test_x.py", False, id="a folder merely like it"),
        pytest.param(BACKEND / "tests" / "conftest.py", False, id="the conftest"),
        pytest.param(None, False, id="nothing running, as at import"),
    ],
)
def test_only_a_test_under_tests_docs_may_read_a_document(reader: Path | None, may: bool) -> None:
    assert document_guard.may_read_documents(reader) is may


def test_the_message_names_the_file_and_says_where_the_test_goes() -> None:
    message = document_guard.refusal(["docs/UI.md", "README.md"])
    assert "docs/UI.md" in message
    assert "README.md" in message
    assert "tests/docs/" in message


def test_a_workers_stray_reads_reach_the_process_that_started_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Under pytest-xdist a worker's exit status and summary reach nobody."""
    monkeypatch.setattr(document_guard, "STRAY", ["docs/DESIGN.md"])
    sent: dict[str, object] = {}
    document_guard.hand_on(sent)
    monkeypatch.setattr(document_guard, "STRAY", [])
    document_guard.take(sent)
    # A worker that died sent nothing.
    document_guard.take({})
    assert document_guard.STRAY == ["docs/DESIGN.md"]


def test_the_hook_is_installed_once() -> None:
    assert document_guard.installed()
    document_guard.install()
    document_guard.install()
    assert document_guard.installed()
