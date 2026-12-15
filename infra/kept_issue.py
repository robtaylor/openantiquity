"""Keep one GitHub issue open, under a label, while something is wrong.

`refresh_issue.py` and `credential_issue.py` import it from beside themselves.
Each hands `Keeper.keep` an `Issue`: what is wrong, as a dict from a key to what
the issue is told of it, and the title, body and comment to write. An empty dict
means nothing is wrong. Then:

- Something is wrong and no such issue is open: it makes the label and opens
  an issue under it.
- One is open and what is wrong has changed: it rewrites the issue's body and
  title and adds a comment that says what changed.
- One is open and nothing has changed: it does nothing, so a fault that lasts
  a week is one issue and not seven.
- One is open and nothing is wrong: it closes it with a comment.

What the issue was last told is kept in its own body, in a comment line a
reader doesn't see, written last. Only someone who may edit the issue can
change that, where anyone may comment on a public repository. The last such
line is the one read, so a copy in the text above it changes nothing. An issue
under the label without that line is someone else's, and is left alone.

It runs `gh`, which reads `GH_TOKEN` and `GH_REPO`.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from typing import Protocol


class IssueError(Exception):
    """`gh` failed, so the issue may not say what it should."""


class Issue(Protocol):
    """What is wrong, and what to write about it. The title and body are built only when written."""

    def told(self) -> dict[str, str]: ...

    def title(self) -> str: ...

    def body(self) -> str:
        """The issue's text, without the hidden line."""
        ...

    def change(self, before: dict[str, str]) -> str:
        """What to say in a comment when what is wrong has changed from `before`."""
        ...


def gh(*args: str, send: str | None = None) -> str:
    """Run `gh` and give what it printed. Raises when it fails, or can't be started."""
    try:
        done = subprocess.run(["gh", *args], input=send, capture_output=True, text=True, check=False)
    except OSError as failed:
        raise IssueError(f"gh couldn't be started: {failed}") from failed
    if done.returncode != 0:
        raise IssueError(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return done.stdout


@dataclass(frozen=True)
class Keeper:
    """The label an issue is kept under, and the name of the hidden line that says what it was told."""

    label: str
    description: str
    colour: str
    # The hidden line is `<!-- <marker>: {...} -->`.
    marker: str
    # What `keep` says when it writes nothing: nothing is wrong and no issue is open, it closed issue
    # `{number}`, or issue `{number}` already says what is wrong.
    nothing: str
    closed: str
    unchanged: str

    def __post_init__(self) -> None:
        assert re.fullmatch(r"[a-z][a-z0-9-]*", self.marker), self.marker
        assert "{number}" in self.closed and "{number}" in self.unchanged, "say which issue"

    def hidden_line(self, told: dict[str, str]) -> str:
        # No `>` is written as itself, so nothing in the line can end the comment early.
        text = json.dumps(told, sort_keys=True).replace(">", "\\u003e")
        return f"<!-- {self.marker}: {text} -->"

    def last_told(self, body: str) -> dict[str, str] | None:
        """What an issue's body says it was last told, or None when this keeper didn't write it."""
        # The line is written last, so the last one is ours.
        found = re.findall(rf"<!-- {re.escape(self.marker)}: (.*?) -->", body)
        if not found:
            return None
        try:
            told = json.loads(found[-1])
        except ValueError:
            told = None
        # A line someone has spoiled reads as nothing told, so the body is written afresh.
        return told if isinstance(told, dict) else {}

    def kept(self) -> tuple[str, dict[str, str]] | None:
        """The newest open issue under the label that this keeper wrote: its number, and what it was told."""
        listed = gh(
            "issue",
            "list",
            "--label",
            self.label,
            "--state",
            "open",
            "--limit",
            "20",
            "--json",
            "number,body",
        )
        for issue in json.loads(listed):
            told = self.last_told(issue.get("body") or "")
            if told is not None:
                return str(issue["number"]), told
        return None

    def keep(self, issue: Issue, closing: str, assignee: str | None) -> str:
        """Bring the issue into line with `issue`, and say what was done.

        `closing` is the comment the issue is closed with, and `assignee` who a new one is given to.
        """
        told = issue.told()
        kept = self.kept()
        if not told:
            if kept is None:
                return self.nothing
            gh("issue", "close", kept[0], "--comment", closing)
            return self.closed.format(number=kept[0])
        if kept is not None and kept[1] == told:
            return self.unchanged.format(number=kept[0])
        title = issue.title()
        whole = f"{issue.body().rstrip()}\n\n{self.hidden_line(told)}\n"
        if kept is None:
            gh(
                "label",
                "create",
                self.label,
                "--description",
                self.description,
                "--color",
                self.colour,
                "--force",
            )
            to = ["--assignee", assignee] if assignee else []
            made = gh(
                "issue",
                "create",
                "--title",
                title,
                "--label",
                self.label,
                *to,
                "--body-file",
                "-",
                send=whole,
            )
            return f"Opened {made.strip()}: {title}."
        number, before = kept
        gh("issue", "edit", number, "--title", title, "--body-file", "-", send=whole)
        gh("issue", "comment", number, "--body-file", "-", send=issue.change(before))
        return f"Brought issue {number} up to date: {title}."
