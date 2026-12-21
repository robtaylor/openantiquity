"""No test outside `tests/docs/` reads a document.

A change to documents alone skips CI's Backend job and runs the Docs job,
which runs `tests/docs/` (`.github/workflows/ci.yml`). So a test that reads a
document has to live there, or a change to that document could break it
unseen. A document is what `infra/ci_changes.py` calls one: a `.md` file under
`docs/` or at the top of the repository. This module loads that script's
`is_document`, so the guard and the gate keep one rule.

`install` adds an audit hook (`sys.addaudithook`) that notes every file opened
in this process which names a document of this repository, in `SEEN`, and in
`REFUSED` when whatever is running may not read one. `tests/conftest.py` says
what is running: a test, by its file, or a collector, by its path, while
pytest collects. A read outside both, as at import time or in a hook of the
session, goes in `STRAY`. The conftest fails the test, the collector or the
run that made the read.

What it can't see: a file a subprocess opens; a link to a document whose own
name doesn't end `.md`, such as `x.txt` pointing at `docs/UI.md`, since only a
name ending `.md` is followed; a path given to `os.open` with `dir_fd`, which is
taken from the working directory as if it had none; and anything that lists or
stats documents without opening one, such as `glob`, `exists` or `stat`.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_TESTS = Path(__file__).resolve().parent / "docs"
_ROOT = str(REPO_ROOT)
_SUFFIX = ".md"


def _load_is_document() -> Any:
    script = REPO_ROOT / "infra" / "ci_changes.py"
    spec = importlib.util.spec_from_file_location("ci_changes_for_the_guard", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.is_document


is_document = _load_is_document()

# Every document opened since the hook went in, by its name from the top of the repository.
SEEN: list[str] = []
# Each read by a test or collector that may not read documents: the file running, and the document.
REFUSED: list[tuple[Path, str]] = []
# Each read made while nothing was running: at import time, or in a hook of the session.
STRAY: list[str] = []
# What is running: a test's file, or the path of what pytest is collecting. Set by `tests/conftest.py`.
reader: Path | None = None
_installed = False


def document_named(opened: object, cwd: str | None = None) -> str | None:
    """The name, from the top of the repository, of the document that the path `opened` names, or None.

    `opened` is what `open` was given: a path as text, bytes or a path object, or a file descriptor,
    which names nothing. A relative path is taken from `cwd`, or from the working directory. A name
    that ends `.md` is followed through any link to the file it reaches. A link with any other name
    isn't followed, so every other `open` costs no more than a look at its name's end.
    """
    if isinstance(opened, int):
        return None
    try:
        path = os.fsdecode(os.fspath(opened))  # type: ignore[arg-type]
    except TypeError:
        return None
    if not path.endswith(_SUFFIX):
        return None
    try:
        full = os.path.realpath(Path(cwd if cwd is not None else Path.cwd()) / path)
    except (OSError, ValueError):
        return None
    if not full.startswith(_ROOT + os.sep):
        return None
    name = full[len(_ROOT) + 1 :].replace(os.sep, "/")
    return name if is_document(name) else None


def may_read_documents(running: Path | None) -> bool:
    """Whether a test file, or a path pytest collects, may read documents: only under `tests/docs/`."""
    return running is not None and running.is_relative_to(DOCS_TESTS)


def _audit(event: str, args: tuple[Any, ...]) -> None:
    # It runs for every audited event in the process, so anything but `open` returns at once.
    if event != "open":
        return
    name = document_named(args[0])
    if name is None:
        return
    SEEN.append(name)
    running = reader
    if running is None:
        STRAY.append(name)
    elif not may_read_documents(running):
        REFUSED.append((running, name))


# Under pytest-xdist each process keeps its own `STRAY`, and the one that starts the others is the
# one whose exit status and summary anyone sees. So a worker hands its reads on as it ends.
HANDED_ON = "stray_documents"


def hand_on(workeroutput: dict[str, object]) -> None:
    """A worker's part: leave its stray reads where pytest-xdist sends them to the controller."""
    workeroutput[HANDED_ON] = list(STRAY)


def take(workeroutput: dict[str, object]) -> None:
    """The controller's part: count a finished worker's stray reads as its own."""
    handed = workeroutput.get(HANDED_ON, [])
    assert isinstance(handed, list), handed
    STRAY.extend(str(name) for name in handed)


def install() -> None:
    """Add the hook, once. An audit hook can't be removed, so it stays for the life of the process."""
    global _installed
    if not _installed:
        sys.addaudithook(_audit)
        _installed = True


def installed() -> bool:
    return _installed


def take_refused() -> list[str]:
    """The documents refused since the last call, which are the running test's or collector's."""
    taken = [name for _, name in REFUSED]
    REFUSED.clear()
    return taken


def refusal(names: Iterable[str]) -> str:
    """Why a test, a collector or the run fails: the documents it opened, and where it should be."""
    listed = ", ".join(dict.fromkeys(names))
    return (
        f"It opened {listed}, which a test may read only from under backend/tests/docs/. A change to "
        "documents alone skips the Backend job in CI and runs tests/docs/ in the Docs job, so move the "
        "test that reads it under tests/docs/ (docs/architecture/testing.md)."
    )
