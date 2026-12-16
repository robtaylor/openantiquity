"""What the tests of `infra/preview_pr.py` share: a stand-in `gh`, the answers it gives, and how the
tests run the script.

The script's `main` is run in this process against the stand-in on `PATH`, which answers `gh api` from a
file and records every call. Nothing here reaches GitHub.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.infra.support import REPO_ROOT, install_stand_in, logged_calls, run_main, script_env

SCRIPT = REPO_ROOT / "infra" / "preview_pr.py"
REPO = "example/site"
HEAD = "abcdef0" + "1" * 33
OTHER = "0" * 40
MARKER = "<!-- openantiquity-preview -->"
URL = "https://openantiquity-preview-04.fly.dev"
SERVER = "https://github.com"
RUN_URL = f"{SERVER}/{REPO}/actions/runs/123"
COMMIT_LINK = f"[{HEAD}]({SERVER}/{REPO}/commit/{HEAD})"

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
from urllib.parse import parse_qs, urlsplit
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as out:
    out.write(json.dumps({"args": args}) + "\n")
with open(os.environ["FAKE_GH_STATE"]) as f:
    state = json.load(f)
assert args[0] == "api", args
if args[1] == "graphql":
    fields = dict(args[i + 1].split("=", 1) for i, arg in enumerate(args) if arg == "-f")
    assert set(fields) == {"query", "id"}, args
    answer = state.get(f"GRAPHQL {fields['id']}")
    parts = None
else:
    method = args[args.index("--method") + 1] if "--method" in args else "GET"
    (path,) = [arg for arg in args[1:] if arg.startswith("repos/")]
    parts = urlsplit(path)
    answer = state.get(f"{method} {parts.path}")
if answer is None:
    sys.exit("gh: Not Found (HTTP 404)")
if "fail" in answer:
    sys.exit(answer["fail"])
if "pages" in answer:
    query = parse_qs(parts.query)
    assert query.get("per_page") == ["100"], path
    page = int(query["page"][0])
    pages = answer["pages"]
    print(json.dumps(pages[page - 1] if page <= len(pages) else []))
elif "text" in answer:
    print(answer["text"])
else:
    print(json.dumps(answer.get("json", {})))
"""


class Gh:
    """The stand-in's answers, and what it was asked."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        install_stand_in(self.bin, "gh", FAKE_GH)
        self.state_path = root / "gh-state.json"
        self.log = root / "gh.jsonl"
        self.answers: dict[str, Any] = {}
        self.save()

    def save(self) -> None:
        self.state_path.write_text(json.dumps(self.answers))

    def answer(self, method: str, path: str, **answer: Any) -> None:
        self.answers[f"{method} {path}"] = answer
        self.save()

    def calls(self) -> list[list[str]]:
        return [call["args"] for call in logged_calls(self.log)]

    def writes(self) -> list[list[str]]:
        return [call for call in self.calls() if "--method" in call]

    def asked(self, path: str) -> int:
        return sum(1 for call in self.calls() if call[1].split("?")[0] == path)


def gh_env(gh: Gh, repo: str = REPO, **extra: str) -> dict[str, str]:
    """The environment GitHub gives a step, with `extra` in place of any of it."""
    given = {
        "FAKE_GH_STATE": str(gh.state_path),
        "FAKE_GH_LOG": str(gh.log),
        "GITHUB_REPOSITORY": repo,
        "GITHUB_SERVER_URL": SERVER,
        "GITHUB_RUN_ID": "123",
    }
    return script_env(gh.bin, drop=("GH_", "GITHUB_", "FLY_"), **(given | extra))


def run(gh: Gh, *args: str, repo: str = REPO, **extra: str) -> subprocess.CompletedProcess[str]:
    return run_main(SCRIPT, args, gh_env(gh, repo, **extra))


def outputs(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    """What the script printed for `$GITHUB_OUTPUT`."""
    return dict(line.split("=", 1) for line in result.stdout.splitlines())


def permission(gh: Gh, login: str, level: str, kind: str = "User", named: str | None = None) -> None:
    gh.answer(
        "GET",
        f"repos/{REPO}/collaborators/{login}/permission",
        json={"permission": level, "role_name": level, "user": {"login": named or login, "type": kind}},
    )


def files(*names: str | tuple[str, str]) -> list[dict[str, Any]]:
    """Entries of `GET /pulls/N/files`. A pair is a rename, from its first name to its second."""
    found: list[dict[str, Any]] = []
    for name in names:
        if isinstance(name, tuple):
            found.append({"filename": name[1], "previous_filename": name[0], "status": "renamed"})
        else:
            found.append({"filename": name, "status": "modified"})
    return found


def changed(gh: Gh, *pages: list[dict[str, Any]]) -> None:
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", pages=list(pages))


def described(
    number: int = 7,
    *,
    state: str = "open",
    head: str = HEAD,
    base: str = "main",
    head_repo: str | None = REPO,
) -> dict[str, Any]:
    """A pull request as GitHub describes it, on its own page and in a list."""
    return {
        "number": number,
        "state": state,
        "head": {"sha": head, "repo": {"full_name": head_repo} if head_repo else None},
        "base": {"ref": base},
    }


def pull(
    gh: Gh, *, state: str = "open", head: str = HEAD, base: str = "main", head_repo: str | None = REPO
) -> None:
    """What `GET /pulls/7` says of the pull request now."""
    gh.answer(
        "GET",
        f"repos/{REPO}/pulls/7",
        json=described(state=state, head=head, base=base, head_repo=head_repo),
    )


CODE = files("backend/src/fieldclub/main.py")
DOCS = files("docs/DESIGN.md")
REVIEWS = f"repos/{REPO}/pulls/7/reviews"
EARLIER = "2026-12-01T10:00:00Z"
LATER = "2026-12-01T11:00:00Z"


def review(
    login: str | None,
    state: str = "APPROVED",
    commit: str | None = HEAD,
    at: Any = EARLIER,
    body: Any = "",
    number: int = 1,
) -> dict[str, Any]:
    """A review as GitHub lists it. No login is an account that has since been deleted."""
    user = {"login": login, "type": "User"} if login is not None else None
    return {
        "id": number,
        "node_id": node_id(number),
        "user": user,
        "state": state,
        "commit_id": commit,
        "submitted_at": at,
        "body": body,
    }


def node_id(number: int) -> str:
    """A review's GraphQL id, in the shape GitHub gives one."""
    return f"PRR_kwDOVsNcEM8AAAAB{number:08d}"


def edits(gh: Gh, number: int, edited_at: str | None = None, **node: Any) -> None:
    """What GraphQL says of review `number`: never edited unless `edited_at` is given. Shaped as
    answers read from this repository on 2026-12-15."""
    answer = {"__typename": "PullRequestReview", "databaseId": number, "lastEditedAt": edited_at} | node
    gh.answer("GRAPHQL", node_id(number), json={"data": {"node": answer}})


def paged(every: list[Any]) -> list[list[Any]]:
    """A list as GitHub pages it, a hundred to a page. One that fills its last page ends with an empty
    page, as GitHub's does."""
    return [every[i : i + 100] for i in range(0, len(every) + 1, 100)]


COMMIT_PULLS = f"repos/{REPO}/commits/{HEAD}/pulls"
COMMENTS = f"repos/{REPO}/issues/7/comments"


def listed(gh: Gh, *entries: Any) -> None:
    """The pull requests GitHub lists for the head commit."""
    gh.answer("GET", COMMIT_PULLS, pages=paged(list(entries)))


def comment_list(gh: Gh, *existing: dict[str, Any], before: int = 0) -> None:
    """Pull request 7's comments, `before` of other people's then `existing`, and answers to a new one
    and to an edit of each of `existing`."""
    others = [{"id": 1000 + n, "user": {"login": "someone"}, "body": "hello"} for n in range(before)]
    gh.answer("GET", COMMENTS, pages=paged([*others, *existing]))
    gh.answer("POST", COMMENTS, json={})
    for found in existing:
        gh.answer("PATCH", f"repos/{REPO}/issues/comments/{found['id']}", json={})


def ours(comment_id: int, body: str | None = None, marker: str = MARKER) -> dict[str, Any]:
    """A comment by the workflow's bot, under `marker` unless `body` is given whole."""
    return {"id": comment_id, "user": {"login": "github-actions[bot]"}, "body": body or f"{marker}\nold"}


def body_of(call: list[str]) -> str:
    """The body a call to `gh` sent."""
    (body,) = [call[i + 1].removeprefix("body=") for i, arg in enumerate(call) if arg == "-f"]
    return body


def reviews(gh: Gh, *listed: Any) -> None:
    """The pull request's reviews as GitHub lists them."""
    gh.answer("GET", REVIEWS, pages=paged(list(listed)))


def ready(gh: Gh, *maintainers: str, changes: list[dict[str, Any]] = CODE) -> None:
    """An open pull request at HEAD, changing `changes`, with each of `maintainers` given the admin role.

    Nobody has reviewed it.
    """
    pull(gh)
    changed(gh, changes)
    reviews(gh)
    for login in maintainers:
        permission(gh, login, "admin")


def plan(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """Run `plan` as the workflow does, for a push by and for alice unless told otherwise."""
    values = {
        "action": "synchronize",
        "sender": "alice",
        "actor": "alice",
        "author": "alice",
        "head": HEAD,
        "pr": "7",
    } | {name.replace("_", "-"): value for name, value in given.items()}
    # Each joined to its flag, as the workflow gives it, so a value that starts with a hyphen is a value.
    return run(gh, "plan", *(f"--{name}={value}" for name, value in values.items()))
