#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Say whether a CI run's change touches documents alone, for `.github/workflows/ci.yml`.

    BASE=SHA HEAD=SHA GITHUB_REPOSITORY=owner/name python3 infra/ci_changes.py

Asks GitHub once, with `gh api repos/{repo}/compare/{BASE}...{HEAD}`, which
files the change touches, and appends one line to the file `GITHUB_OUTPUT`
names: `only_documents=yes` when it is certain every file is a document, and
`only_documents=no` otherwise. A renamed file counts under its old name and
its new one, so a file moved out of `docs/` is code.

On any doubt it answers no, and CI runs everything: a variable missing or of
the wrong shape, `gh` failing, an answer that isn't the JSON expected, an
empty list, or 300 files or more, since GitHub lists 300 at most and the list
may be cut short. It exits 0 every time. It never fails a run, it only declines to skip.

A document is a `.md` file under `docs/` or at the top of the repository: see
`is_document`. `tests/conftest.py` holds the backend's tests to the same rule,
so that a test which reads a document runs with the docs on every change.
`infra/preview_pr.py` has an `is_document` of its own that answers another
question, what changes the image a preview serves, and so counts more as
documents: all of `.github/` and of `docs/`, and Markdown outside the folders
the Dockerfile copies. The two are kept apart on purpose.

File names come from the pull request, so they are data. None is ever printed,
since a line starting `::` is a command to GitHub's runner, and none is passed
to a shell. What this prints is counts and fixed sentences.

The workflow runs `main`'s copy of this script, never the pull request's,
and only for a pull request or review into `main`, under `timeout 90`, with
`GH_TOKEN` set to the run's own token. A push never runs it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

OUTPUT = "only_documents"
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
COMMIT = re.compile(r"[0-9a-f]{40}")
# What GitHub gives as `before` when a push makes a branch: no commit.
NO_COMMIT = "0" * 40
# The comparison lists 300 files at most, so a list that long may be cut short.
FILES_LISTED = 300
GH_SECONDS = 60
DOCUMENT_FOLDER = "docs/"
DOCUMENT_SUFFIX = ".md"


def is_document(name: str) -> bool:
    """Whether a file, named from the top of the repository with `/` between its parts, is a document:
    a `.md` file under `docs/` or directly at the top.

    Any other file is code, Markdown elsewhere included. A name with a control character, or with a
    part that is empty, `.` or `..`, is code too, so nothing odd is ever counted as a document.
    """
    if not name.endswith(DOCUMENT_SUFFIX):
        return False
    if any(ord(character) < 32 or ord(character) == 127 for character in name):
        return False
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return len(parts) == 1 or name.startswith(DOCUMENT_FOLDER)


def changed_names(answer: Any) -> tuple[int, list[str]] | None:
    """How many files a comparison lists, and every name in them, old names of renames included, or
    None when the answer isn't what GitHub gives."""
    listed = answer.get("files") if isinstance(answer, dict) else None
    if not isinstance(listed, list):
        return None
    names: list[str] = []
    for entry in listed:
        if not isinstance(entry, dict) or not isinstance(entry.get("filename"), str):
            return None
        names.append(entry["filename"])
        if "previous_filename" in entry:
            if not isinstance(entry["previous_filename"], str):
                return None
            names.append(entry["previous_filename"])
    return len(listed), names


def decide(environ: Mapping[str, str]) -> bool:
    """Whether it is certain the change touches documents alone. Says why on standard output."""
    repo = environ.get("GITHUB_REPOSITORY", "")
    if not REPOSITORY.fullmatch(repo) or ".." in repo:
        print("GITHUB_REPOSITORY isn't owner/name, so everything runs.")
        return False
    base, head = environ.get("BASE", ""), environ.get("HEAD", "")
    if not COMMIT.fullmatch(base) or not COMMIT.fullmatch(head) or NO_COMMIT in (base, head):
        print("BASE and HEAD aren't two commits, so everything runs.")
        return False
    try:
        done = subprocess.run(
            ["gh", "api", f"repos/{repo}/compare/{base}...{head}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=GH_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        print("gh couldn't be run, so everything runs.")
        return False
    if done.returncode != 0:
        # gh's message may quote what it was sent, so only its status is printed.
        print(f"gh failed with status {done.returncode}, so everything runs.")
        return False
    try:
        found = changed_names(json.loads(done.stdout))
    except ValueError:
        found = None
    if found is None:
        print("GitHub's comparison isn't the JSON expected, so everything runs.")
        return False
    listed, names = found
    if not listed:
        print("GitHub lists no changed file, so everything runs.")
        return False
    if listed >= FILES_LISTED:
        print(f"GitHub lists {listed} files, and lists {FILES_LISTED} at most, so everything runs.")
        return False
    documents = sum(1 for name in names if is_document(name))
    print(f"{listed} files changed. Of the {len(names)} names they have, {documents} are documents.")
    return documents == len(names)


def main(argv: list[str] | None = None) -> int:
    """Append the answer to `$GITHUB_OUTPUT`. Exits 0 whatever happens."""
    try:
        only_documents = decide(os.environ)
    except Exception as failed:
        # Any failure is a doubt, and a doubt runs everything.
        print(f"Deciding failed with {type(failed).__name__}, so everything runs.")
        only_documents = False
    answer = "yes" if only_documents else "no"
    print(f"{OUTPUT}={answer}")
    output = os.environ.get("GITHUB_OUTPUT", "")
    if not output:
        print("GITHUB_OUTPUT isn't set, so the answer goes nowhere and everything runs.")
        return 0
    try:
        with Path(output).open("a", encoding="utf-8") as out:
            out.write(f"{OUTPUT}={answer}\n")
    except OSError:
        print("GITHUB_OUTPUT couldn't be written, so everything runs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
