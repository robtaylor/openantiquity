"""The stand-in `gh` the issue agent's tests share, and what it was asked.

It is a real program, put on `PATH` or at the full path a script names. It records each call's arguments
and what it was sent on standard input as a line of JSON in `FAKE_GH_LOG`, and answers from the
environment and from files the test writes:

- `FAKE_GH_FAIL` fails a call whose method is that value, or whose path holds it, with `HTTP 403`, and
  `user` fails `api user` with `HTTP 401`.
- `FAKE_GH_MARKDOWN`, `FAKE_GH_CONTENTS`, `FAKE_GH_PERMISSION`, `FAKE_GH_COMMENTS` and `FAKE_GH_EVENTS`
  answer the look run's calls.
- `FAKE_GH_REF` answers a branch's ref, and a 404 when it isn't set, and `FAKE_GH_COMPARE` a comparison
  of two commits.
- `FAKE_GH_ISSUE` answers a read of one issue, and a 404 when it isn't set.
- `FAKE_GH_USER` answers `api user`, `FAKE_GH_CREATED` the creation of a pull request, and the file named
  by `FAKE_GH_PULLS` the list of open pull requests, a page at a time. Once a pull request has been asked
  for, the file named by `FAKE_GH_PULLS_AFTER` answers the list in its place, when it is there.
"""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

FAKE_GH = r"""#!/usr/bin/env python3
import html, json, os, re, sys
args = sys.argv[1:]
sent = sys.stdin.read() if "--input" in args else None
with open(os.environ["FAKE_GH_LOG"], "a") as out:
    out.write(json.dumps({"args": args, "sent": sent}) + "\n")
method = args[args.index("--method") + 1] if "--method" in args else "GET"
path = next((arg for arg in args if arg.startswith("repos/") or arg == "markdown"), "")
fail = os.environ.get("FAKE_GH_FAIL", "")
if fail and (fail == method or fail in path):
    print("gh: HTTP 403", file=sys.stderr)
    sys.exit(1)
if args[:2] == ["api", "user"]:
    if fail == "user":
        print("gh: HTTP 401", file=sys.stderr)
        sys.exit(1)
    print(os.environ.get("FAKE_GH_USER", "{}"))
    sys.exit(0)
if method == "POST" and re.fullmatch(r"repos/[^/]+/[^/]+/pulls", path):
    print(os.environ.get("FAKE_GH_CREATED", "{}"))
    sys.exit(0)
if method == "GET" and re.search(r"/pulls\?", path):
    # Once a pull request has been asked for, the list is FAKE_GH_PULLS_AFTER's when that file is there.
    with open(os.environ["FAKE_GH_LOG"]) as logged:
        asked = any("POST" in json.loads(line)["args"] for line in logged)
    after = os.environ.get("FAKE_GH_PULLS_AFTER", "")
    named = after if asked and after and os.path.exists(after) else os.environ["FAKE_GH_PULLS"]
    entries = json.load(open(named))
    page = int(re.search(r"[?&]page=(\d+)", path).group(1))
    size = int(re.search(r"[?&]per_page=(\d+)", path).group(1))
    print(json.dumps(entries[(page - 1) * size : page * size]))
    sys.exit(0)
if method != "GET":
    sys.exit(0)
if path == "markdown":
    named = os.environ.get("FAKE_GH_MARKDOWN")
    if named:
        print(open(named).read(), end="")
    else:
        print("<p>" + html.escape(json.loads(sent)["text"]) + "</p>")
    sys.exit(0)
if re.fullmatch(r"repos/[^/]+/[^/]+/issues/\d+", path):
    if not os.environ.get("FAKE_GH_ISSUE"):
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        sys.exit(1)
    print(os.environ["FAKE_GH_ISSUE"])
    sys.exit(0)
if "/git/ref/" in path:
    if not os.environ.get("FAKE_GH_REF"):
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
        sys.exit(1)
    print(os.environ["FAKE_GH_REF"])
    sys.exit(0)
if "/compare/" in path:
    print(os.environ["FAKE_GH_COMPARE"])
    sys.exit(0)
if "/contents/" in path:
    if os.environ.get("FAKE_GH_CONTENTS") == "yes":
        print('{"type": "file"}')
        sys.exit(0)
    print("gh: Not Found (HTTP 404)", file=sys.stderr)
    sys.exit(1)
if "/permission" in path:
    print(os.environ.get("FAKE_GH_PERMISSION", "{}"))
    sys.exit(0)
for kind in ("comments", "events"):
    if re.search(r"/issues/\d+/" + kind + r"\?", path):
        entries = json.load(open(os.environ["FAKE_GH_" + kind.upper()]))
        page = int(re.search(r"[?&]page=(\d+)", path).group(1))
        size = int(re.search(r"[?&]per_page=(\d+)", path).group(1))
        print(json.dumps(entries[(page - 1) * size : page * size]))
        sys.exit(0)
print("the stand-in gh doesn't know " + " ".join(args), file=sys.stderr)
sys.exit(2)
"""


class Gh:
    """The stand-in `gh`, and what it was asked."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.bin = folder / "bin"
        self.bin.mkdir(parents=True)
        program = self.bin / "gh"
        program.write_text(FAKE_GH)
        program.chmod(program.stat().st_mode | stat.S_IXUSR)
        self.log = folder / "gh.jsonl"

    def calls(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def methods(self) -> list[str]:
        return [method_of(call) for call in self.calls()]


def method_of(call: dict[str, Any]) -> str:
    args = call["args"]
    return args[args.index("--method") + 1] if "--method" in args else "GET"
