"""The guard's hook is live in a real run: a document opened here, under `tests/docs/`, is noted and
allowed. `tests/test_document_guard.py` tests its decision."""

from __future__ import annotations

from tests import document_guard


def test_a_document_opened_here_is_noted_and_allowed() -> None:
    before = len(document_guard.SEEN)
    refused = len(document_guard.REFUSED)
    with (document_guard.REPO_ROOT / "docs" / "UI.md").open(encoding="utf-8") as page:
        assert page.read(1)
    assert document_guard.SEEN[before:] == ["docs/UI.md"]
    assert len(document_guard.REFUSED) == refused
