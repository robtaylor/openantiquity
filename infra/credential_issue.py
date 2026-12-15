#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Keep one GitHub issue open while a credential is near its expiry or past it.

    uv run infra/credential_issue.py [--file PATH] [--today YYYY-MM-DD] [--assignee LOGIN]

It reads `infra/credentials.toml`, the one record of when each credential the
workflows use expires. A credential is due when it expires within 21 days of
today, in UTC, or has expired. One with no date gives a reason in its place,
and is never due. Then it keeps the issue labelled `credential-expiring`,
through `kept_issue.py` beside it:

- One is due and no such issue is open: it opens one, with the label.
- One is open and which are due, or whether each has expired, has changed: it
  rewrites the issue and adds a comment that says what changed. A credential a
  day nearer its end is no change.
- One is open and none is due: it closes it with a comment. Renewing a token
  and changing its date in the file closes the issue the next morning.

The repository is public, so the issue holds only secret names, environment
names, dates and the heading of the runbook section that says how to renew
each, which the file may write only in letters, digits, spaces and plain
punctuation. The file's description of each credential stays in the file. The
script never reads a secret's value.

It refuses a file it doesn't understand, naming what is wrong, and exits
non-zero, as it does when `gh` fails: a check that can't read the dates must
not pass for one that found nothing due. It runs `gh`, which reads `GH_TOKEN`
and `GH_REPO`, and is run every morning by
`.github/workflows/credential-check.yml` with the workflow's own token.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

# The copy beside this file is the one imported, whatever the working folder holds.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from kept_issue import IssueError, Keeper

CREDENTIALS = Path(__file__).resolve().parent / "credentials.toml"
WINDOW_DAYS = 21
KEEPER = Keeper(
    label="credential-expiring",
    description=f"A credential the workflows use expires within {WINDOW_DAYS} days, or has expired",
    colour="FBCA04",
    marker="credential-check",
    nothing="No credential is near its expiry, and no issue is open.",
    closed="Closed issue {number}: no credential is near its expiry.",
    unchanged="Issue {number} already says which credentials are near their expiry.",
)
REQUIRED = frozenset({"environment", "secrets", "what", "renew"})
# Each entry has one of these two, never both.
DATED, UNDATED = "expires", "reason"
ID = re.compile(r"[a-z][a-z0-9-]{0,59}")
SECRET = re.compile(r"[A-Z][A-Z0-9_]{0,59}")
ENVIRONMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}")
# A runbook section's heading goes into a public issue, so it may hold nothing a renderer reads as more
# than text: no markup, no `@`, no `|`, no `<`, no `&`, no line break.
HEADING = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,'()-]{0,119}")
# What GitHub would turn into a link in an issue: an address starting `www.`, a security advisory's
# `GH-` number or `GHSA-` id, and a run of seven or more hex characters, which it reads as a commit.
AUTOLINK = re.compile(r"^www\.|\bGH-\d|\bGHSA-|[0-9a-f]{7,}", re.I)
RUNBOOK = "infra/README.md"
TABLE_HEAD = ("| Environment | Secrets | Expiry | How to renew |", "|---|---|---|---|")
EXPLANATION = (
    (
        "Renew each as the runbook section beside it says, then change its date in "
        "`infra/credentials.toml`. That file is the one record of when each credential expires."
    ),
    (
        f'The "Credential check" workflow keeps this issue up to date each morning, and closes it once no '
        f"credential is within {WINDOW_DAYS} days of its expiry."
    ),
)


class FileError(Exception):
    """The credentials file isn't one this script understands, so nothing is known about the dates."""


@dataclass(frozen=True)
class Credential:
    """One credential, or a family of them made and renewed together."""

    key: str
    environment: str
    secrets: tuple[str, ...]
    # None for an undated one.
    expires: date | None
    # The heading of the runbook's section on renewing it.
    renew: str

    def names(self) -> str:
        return ", ".join(f"`{name}`" for name in self.secrets)

    def where(self) -> str:
        return f"{self.names()} in `{self.environment}`"

    def section(self) -> str:
        return f'{RUNBOOK}, "{self.renew}"'


@dataclass(frozen=True)
class Due:
    """A dated credential within the window, as of a day."""

    credential: Credential
    expires: date
    days_left: int

    @property
    def expired(self) -> bool:
        return self.days_left < 0

    @property
    def told(self) -> str:
        """What the issue is told of it. A day nearer its end is nothing new; expiring is."""
        return f"{'expired' if self.expired else 'expiring'}:{self.expires.isoformat()}"

    def when(self) -> str:
        if self.expired:
            return f"expired on {self.expires}"
        if self.days_left == 0:
            return f"expires today, {self.expires}"
        return f"expires on {self.expires}, in {self.days_left} day{'' if self.days_left == 1 else 's'}"

    def row(self) -> str:
        cells = [
            f"`{self.credential.environment}`",
            self.credential.names(),
            self.when(),
            self.credential.section(),
        ]
        return "| " + " | ".join(cells) + " |"


@dataclass(frozen=True)
class Report:
    """Every credential in the file, and those that are due. It is the `Issue` that `KEEPER` keeps."""

    credentials: dict[str, Credential]
    due: list[Due]

    def told(self) -> dict[str, str]:
        return {item.credential.key: item.told for item in self.due}

    def title(self) -> str:
        count = len(self.due)
        expired = any(item.expired for item in self.due)
        if count == 1:
            return (
                "1 credential has expired" if expired else f"1 credential expires within {WINDOW_DAYS} days"
            )
        tail = "are expiring or have expired" if expired else f"expire within {WINDOW_DAYS} days"
        return f"{count} credentials {tail}"

    def body(self) -> str:
        table = "\n".join([*TABLE_HEAD, *(item.row() for item in self.due)])
        lead = f"These credentials expire within {WINDOW_DAYS} days, or have expired."
        return "\n\n".join([lead, table, *EXPLANATION])

    def change(self, before: dict[str, str]) -> str:
        """What to say in a comment when what is due has changed from `before`."""
        now = self.told()
        lines = [
            f"- {item.credential.where()} {item.when()}."
            for item in self.due
            if before.get(item.credential.key) != item.told
        ]
        for key in before:
            if key not in now:
                known = self.credentials.get(key)
                # A key read back from the hidden line, which anyone who may edit the issue can write,
                # is written only when it has a credential's shape.
                if known:
                    named = known.where()
                elif ID.fullmatch(key):
                    named = f"`{key}`, no longer in the file,"
                else:
                    named = "An entry no longer in the file"
                lines.append(f"- {named} is no longer within {WINDOW_DAYS} days of its expiry.")
        return "Which credentials are near their expiry changed:\n\n" + "\n".join(lines)


def credential(path: Path, key: str, entry: Any) -> Credential:
    """One entry of the file, checked. Raises on anything this script doesn't expect."""

    def refuse(why: str) -> FileError:
        return FileError(f"{path}, credential `{key}`: {why}")

    if not ID.fullmatch(key):
        raise refuse("its name must be lower-case letters, digits and hyphens")
    if not isinstance(entry, dict):
        raise refuse("isn't a table")
    unknown = set(entry) - REQUIRED - {DATED, UNDATED}
    if unknown:
        raise refuse(f"has keys this script doesn't know: {', '.join(sorted(unknown))}")
    missing = REQUIRED - set(entry)
    if missing:
        raise refuse(f"lacks {', '.join(sorted(missing))}")
    environment, secrets, what, renew = entry["environment"], entry["secrets"], entry["what"], entry["renew"]
    if not isinstance(environment, str) or not ENVIRONMENT.fullmatch(environment):
        raise refuse(f"its environment isn't a name: {environment!r}")
    if not isinstance(secrets, list) or not secrets:
        raise refuse("its secrets must be a list of at least one name")
    for name in secrets:
        if not isinstance(name, str) or not SECRET.fullmatch(name):
            raise refuse(f"a secret's name isn't upper-case letters, digits and _: {name!r}")
    if len(set(secrets)) != len(secrets):
        raise refuse(f"lists a secret twice: {', '.join(secrets)}")
    if not isinstance(what, str) or not what.strip():
        raise refuse("what must be text")
    if not isinstance(renew, str) or not HEADING.fullmatch(renew) or AUTOLINK.search(renew):
        raise refuse(
            f"renew must be the heading of a section of {RUNBOOK}, in letters, digits, spaces and "
            f".,'()- alone, and nothing GitHub would link: {renew!r}"
        )
    if (DATED in entry) == (UNDATED in entry):
        raise refuse(f"give either {DATED}, a date, or a {UNDATED} there is no date, and not both")
    if UNDATED in entry:
        reason = entry[UNDATED]
        if not isinstance(reason, str) or not reason.strip():
            raise refuse(f"{UNDATED} must be text")
        return Credential(key, environment, tuple(secrets), None, renew)
    expires = entry[DATED]
    # A TOML date-time is a `datetime`, which is also a `date`.
    if isinstance(expires, datetime) or not isinstance(expires, date):
        raise refuse(f"{DATED} must be a date, written unquoted as YYYY-MM-DD: {expires!r}")
    return Credential(key, environment, tuple(secrets), expires, renew)


def read(path: Path) -> dict[str, Credential]:
    """Every credential in the file, by its name. Raises on a file this script doesn't understand."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise FileError(f"{path} couldn't be read as UTF-8: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise FileError(f"{path} isn't TOML: {exc}") from exc
    unknown = set(data) - {"credential"}
    if unknown:
        raise FileError(f"{path} has tables or keys this script doesn't know: {', '.join(sorted(unknown))}")
    entries = data.get("credential")
    if not isinstance(entries, dict) or not entries:
        raise FileError(f"{path} lists no credential")
    found = {key: credential(path, key, entry) for key, entry in entries.items()}
    seen: dict[str, str] = {}
    for item in found.values():
        for name in item.secrets:
            if name in seen:
                raise FileError(f"{path}: `{item.key}` lists `{name}`, which `{seen[name]}` lists too")
            seen[name] = item.key
    return found


def report(credentials: dict[str, Credential], today: date) -> Report:
    due = [
        Due(item, item.expires, (item.expires - today).days)
        for item in credentials.values()
        if item.expires is not None and (item.expires - today).days <= WINDOW_DAYS
    ]
    due.sort(key=lambda item: (item.days_left, item.credential.key))
    return Report(credentials, due)


def check(path: Path, today: date, assignee: str | None) -> str:
    """Bring the issue into line with the file as of `today`, and say what was done."""
    return KEEPER.keep(
        report(read(path), today),
        f"No credential is within {WINDOW_DAYS} days of its expiry any more, so this is closed.",
        assignee,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Keep one GitHub issue open while a credential is near its expiry or past it."
    )
    parser.add_argument("--file", type=Path, default=CREDENTIALS, help="the credentials file")
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        help="the day to judge from, YYYY-MM-DD; today in UTC if not given",
    )
    parser.add_argument("--assignee", help="who a new issue is given to")
    args = parser.parse_args(argv)
    today = args.today or datetime.now(UTC).date()
    try:
        print(check(args.file, today, args.assignee))
    except (FileError, IssueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
