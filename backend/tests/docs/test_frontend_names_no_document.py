"""No file of the interface names a document outside `frontend/`.

A change to documents alone skips CI's Frontend job and its build. So no source, test, script or
setting under `frontend/` may name a path to a document outside it: such a file could break on a change
the Frontend job never sees. A document is what `infra/ci_changes.py` calls one, through
`tests/document_guard.py`. This lives under `tests/docs/`, so it runs on every change.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from tests.document_guard import REPO_ROOT, is_document

FRONTEND = REPO_ROOT / "frontend"
# The interface's source, tests, scripts and settings. Not its packages or anything a build writes.
SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".json", ".css", ".html"}
SKIPPED_FOLDERS = {"node_modules", "dist", "build", "coverage", "test-results", "playwright-report"}
# A quoted string with no space and no quote in it, which is how a path is written: an import, `new
# URL(...)`, `resolve(...)`. A mention in a comment, unquoted, isn't a path the code takes.
QUOTED = re.compile(r"""(["'`])([^"'`\s]+)\1""")


def frontend_files(root: Path = FRONTEND) -> list[Path]:
    found = []
    for folder, folders, names in os.walk(root):
        folders[:] = [name for name in folders if name not in SKIPPED_FOLDERS and not name.startswith(".")]
        found.extend(Path(folder) / name for name in names if Path(name).suffix in SOURCE_SUFFIXES)
    return sorted(found)


def documents_named(text: str, file: Path, root: Path = REPO_ROOT) -> list[str]:
    """Each document outside `frontend/` that a quoted path in `text` names, taken from the file's
    folder or from `frontend/`, the two places a path in the interface is read from."""
    named = []
    for _, quoted in QUOTED.findall(text):
        path = re.split(r"[?#]", quoted, maxsplit=1)[0]
        if not path or "${" in path:
            continue
        for start in (file.parent, root / "frontend"):
            full = Path(os.path.normpath(start / path))
            if not full.is_relative_to(root) or full.is_relative_to(root / "frontend"):
                continue
            name = full.relative_to(root).as_posix()
            if is_document(name):
                named.append(name)
    return named


def test_the_interface_names_no_document_outside_it() -> None:
    files = frontend_files()
    assert FRONTEND / "src" / "features" / "mark" / "curve.test.ts" in files
    assert not any("node_modules" in file.parts for file in files)
    offences = {
        file.relative_to(REPO_ROOT).as_posix(): named
        for file in files
        if (named := documents_named(file.read_text(encoding="utf-8"), file))
    }
    assert offences == {}


@pytest.mark.parametrize(
    ("text", "named"),
    [
        pytest.param(
            'import vectorsText from "../../../../docs/architecture/curve-vectors.json?raw";',
            [],
            id="the curve vectors, which are code",
        ),
        pytest.param('import ui from "../../../../docs/UI.md?raw";', ["docs/UI.md"], id="a document, raw"),
        pytest.param("const page = '../../../../README.md';", ["README.md"], id="the README"),
        pytest.param('resolve(here, "../docs/x.md")', ["docs/x.md"], id="from frontend/"),
        pytest.param("import('../../../../docs/plans/x.md')", ["docs/plans/x.md"], id="a dynamic import"),
        pytest.param('fetch("../../../../CHANGELOG.md#top")', ["CHANGELOG.md"], id="with a fragment"),
        pytest.param('/* docs/UI.md, "Behaviour" */', [], id="a mention in a comment"),
        pytest.param("// the rules in docs/UI.md", [], id="a mention in a line comment"),
        pytest.param('import x from "../../../README.md";', [], id="frontend's own README"),
        pytest.param('import x from "./notes.md";', [], id="Markdown in frontend"),
        pytest.param('const u = "https://example.org/README.md";', [], id="an address"),
        pytest.param("const p = `../../../../docs/${name}.md`;", [], id="a template it can't follow"),
    ],
)
def test_a_quoted_path_to_a_document_is_found(text: str, named: list[str]) -> None:
    file = REPO_ROOT / "frontend" / "src" / "features" / "mark" / "curve.test.ts"
    assert documents_named(text, file) == named
