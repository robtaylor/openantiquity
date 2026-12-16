#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Decide what a previews run does for a pull request, and write the run's comment.

    python3 infra/preview_pr.py plan --action=A --sender=L --actor=L --author=L --head=SHA --pr=N
    python3 infra/preview_pr.py comment --pr=N --head=SHA --action=A --plan=P --slots-result=R
                                        --deploy-result=R [--full=true] [--url=URL] [--kept=SHA]
    python3 infra/preview_pr.py same-build --pr N --serves SHA --head SHA --action A --attempt N

    plan      print one line for `$GITHUB_OUTPUT`: plan=deploy, release, review
              or none, with the reasons on standard error. The action is the
              pull request event's, or `review` for CI's run for a review.
              Releasing a pull request GitHub says is closed or off `main` is
              always safe. The pull request is read once. In this order:
              closed            release, whoever closed it
              not open, or a base that isn't `main`
                                release, read from the pull request as
                                GitHub has it now
              a head in another repository, or a head that has moved on
                                none: a later run speaks for it
              only documents    release, whoever is behind the event
              opened, reopened, synchronize
                                deploy when the sender, whoever ran the run
                                and the author are all maintainers, on any
                                branch. Otherwise review: nothing is built
                                until a maintainer's go-ahead names the head
              review            CI's run for a review, in the same order:
                                after the release above, the commit must be
                                the head of this pull request alone, by
                                `heads`, or none. In place of who is behind
                                the event: deploy on any maintainer's
                                go-ahead naming the head (`go_ahead`),
                                review when there is none and the newest
                                review is one naming another commit, and
                                none otherwise
    comment   write the one comment that says where the preview stands, or
              edit it when it is there. It names the commit in full, as a link.
              It writes nothing for `none`, or when the pull request has moved
              on since the run began, since a later run speaks for it. A
              release says why from the pull request as it is then. With
              --kept, a deploy whose preview was kept says that the preview
              still serves that commit's build, because only documents
              have changed since
    same-build
              print one line for `$GITHUB_OUTPUT`: build=no when a push
              left the build the slot serves as it was, and build=yes
              otherwise, with the reasons on standard error. Building is
              always safe, so a run in doubt builds, and exits 0 whatever
              went wrong. build=no only for `synchronize`, two different
              whole commit ids, and GitHub's comparison of the served commit
              with the head saying `ahead` and listing from 1 to 299 files,
              each a document under its name and any earlier name, and the
              pull request's own list of changed files, read whole, holding
              no Dockerfile and no `.dockerignore`, since the preview is
              built with the pull request's own. `review` too, and on its
              first attempt (`--attempt`) it keeps a slot that serves the
              head already. A later attempt, the owner's re-run, builds

A maintainer has the admin role: see `MAINTAINER`.

A go-ahead is a review a maintainer sent that names the pull request's head
commit and is either an approval, or a review of kind "Comment" whose body's
first line is `/preview` (`GO_AHEAD`) and that GraphQL says was never edited.
It is a review and not a plain comment because GitHub records a review against
a commit. GitHub records it against the head as it is when the review is sent,
whatever the page showed, so a maintainer reloads the page before sending one.
Any maintainer's go-ahead naming the head counts, whatever was sent after it:
GitHub replaces a waiting run with a newer one, so a run reads GitHub's state
and not the event that started it.

A maintainer's own push deploys by itself, on any branch, the agent's included.
A push by anyone else waits for a go-ahead naming the new head, whoever opened
the pull request. So a maintainer who pushes on top of commits they haven't
read deploys those too, and so does a maintainer who opens or reopens a pull
request, whatever its head is then.

`.github/workflows/ci.yml` holds a copy of the go-ahead for CI, with the same
`/preview`, which a test ties to `GO_AHEAD`. A workflow expression can't ask
GitHub for a role and can only test `startsWith`, so it compares with the
repository's owner where this asks for the admin role, and takes any body that
starts `/preview` in any case, where this wants the whole first line as it is.

Documents are what's under `docs/` and `.github/`, and `.md` files outside the
folders the Dockerfile copies whole: `frontend/src/`, `frontend/public/`,
`backend/src/` and `infra/jobs/`.

`.github/workflows/preview.yml` runs `main`'s copy of this script, never a pull
request's. It asks GitHub through `gh api` with the workflow's own token from
`GH_TOKEN`, and reads the repository and the run from `GITHUB_REPOSITORY`,
`GITHUB_SERVER_URL` and `GITHUB_RUN_ID`. It reads no file of the pull
request's, runs nothing from it, and holds no Fly token. `same-build` runs in
the `slots` job, beside the Fly tokens, and is given only the workflow's token.

`infra/docs_preview.py` imports this script from beside itself for the rules the
two share: which pull request a commit heads, who is a maintainer, the
go-ahead, a pull request's changed files, how a comment is written and how a
commit is linked in it, the shapes of a commit, a pull request's number and a
run's id, and how a command's errors are said. A change to one of those
changes the docs' previews too.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import subprocess
import sys
import traceback
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, NoReturn

REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
SERVER = re.compile(r"https://[A-Za-z0-9.-]+")
# A run's id: a positive whole number. The run's own, and the CI run `infra/docs_preview.py` is given.
RUN_ID = re.compile(r"[1-9][0-9]{0,19}")
# GitHub's own rule for a user's login: letters, digits and single hyphens, 39 at most.
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
COMMIT = re.compile(r"[0-9a-f]{40}")
PREVIEW_URL = re.compile(r"https://openantiquity-preview-[0-9]{2}\.fly\.dev")
# A maintainer has the admin role, and write access isn't enough: a collaborator has it. The legacy
# `permission` field gives `maintain` as `write` and `triage` as `read`.
MAINTAINER = "admin"
AUTOMATIC = frozenset({"opened", "reopened", "synchronize"})
# The action the workflow gives for CI's run for a review. No pull request event has it.
REVIEW = "review"
# The first line of a review of kind "Comment" that is a go-ahead. `ci.yml` holds a copy.
GO_AHEAD = "/preview"
BASE = "main"
DOCUMENT_FOLDERS = ("docs/", ".github/")
# The Dockerfile copies these whole, so a `.md` file in them is part of the build.
BUILT_FOLDERS = ("frontend/src/", "frontend/public/", "backend/src/", "infra/jobs/")
PER_PAGE = 100
# GitHub lists at most 3000 of a pull request's files, 30 pages of 100.
FILES_PAGES = 30
# GitHub's comparison of two commits lists 300 of their changed files at most, on one page.
COMPARE_FILES = 300
COMMENT_PAGES = 100
# Pages read of a pull request's reviews. A list that fills them may have a later review behind it, so
# it gives no go-ahead.
REVIEW_PAGES = 10
# Anyone may review a public pull request, and each reviewer costs GitHub a question. Once this many
# who aren't maintainers have sent go-ahead-shaped reviews of the head newer than a maintainer's,
# there is no go-ahead.
REVIEWERS_ASKED = 20
# Whether a review was ever edited, from GraphQL. The review's id goes only as the variable `id`.
EDITED_QUERY = (
    "query($id: ID!) { node(id: $id) { __typename ... on PullRequestReview { databaseId lastEditedAt } } }"
)
# A review's GraphQL id, as the REST list gives it in `node_id`.
NODE_ID = re.compile(r"PRR_[A-Za-z0-9_-]{1,64}")
# When GitHub says a review was sent. All of one width, so the later sorts after the earlier.
SENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
PLANS = ("deploy", "release", "review", "none")
MARKER = "<!-- openantiquity-preview -->"
COMMENTER = "github-actions[bot]"
# GitHub's runner reads `::name::` at the start of a line, once leading whitespace is trimmed, and
# `##[name]` anywhere in a line, as commands to it (actions/runner, ActionCommand.cs and
# ActionCommandManager.cs). So every line this script prints to its log goes through `say`, which
# splits text where the runner would, puts a prefix that isn't blank before each line, and breaks
# every `##[` into `## [`. Standard output carries only the `plan=` line the script writes itself.
MESSAGE_PREFIX = "preview_pr: "
LINE_END = re.compile(r"\r\n|\r|\n")
NIGHTLY = (
    "It has the data of the live site's last nightly copy before the preview was first made. "
    "What is made on it is thrown away when this pull request closes."
)


class GhError(SystemExit):
    """gh failed; what it said is in the message."""


def gh(*args: str) -> str:
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise GhError(f"gh api {' '.join(args[:3])} failed: {done.stderr.strip() or 'gh said nothing'}")
    return done.stdout


def say(text: str, prefix: str = MESSAGE_PREFIX) -> None:
    """Print text to standard error so that no line of it is a command to the runner. It may hold
    what someone else wrote, such as gh's own error. `infra/docs_preview.py` gives its own prefix,
    which mustn't be blank."""
    assert prefix.strip(), "a blank prefix would let a line start with `::`"
    for line in LINE_END.split(text):
        print(prefix + line.replace("##[", "## ["), file=sys.stderr, flush=True)


def repository() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not REPOSITORY.fullmatch(repo) or ".." in repo:
        raise SystemExit(f"GITHUB_REPOSITORY is {repo!r}, not owner/name.")
    return repo


def server_url() -> str:
    """GitHub's address, from `GITHUB_SERVER_URL`, checked."""
    server = os.environ.get("GITHUB_SERVER_URL", "")
    if not SERVER.fullmatch(server):
        raise SystemExit(f"GITHUB_SERVER_URL {server!r} isn't a server's address.")
    return server


def run_url(repo: str) -> str:
    server = server_url()
    run = os.environ.get("GITHUB_RUN_ID", "")
    if not RUN_ID.fullmatch(run):
        raise SystemExit(f"GITHUB_RUN_ID {run!r} isn't a run's id.")
    return f"{server}/{repo}/actions/runs/{run}"


def commit_link(server: str, repo: str, sha: str) -> str:
    """A commit, named in full, as a link in a comment."""
    assert COMMIT.fullmatch(sha), "a commit is checked before it is linked"
    return f"[{sha}]({server}/{repo}/commit/{sha})"


def pull_request(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise argparse.ArgumentTypeError(f"{value!r} isn't a pull request's number")
    return value


def run_id(value: str) -> str:
    if not RUN_ID.fullmatch(value):
        raise argparse.ArgumentTypeError(f"{value!r} isn't a run's id")
    return value


def commit(value: str) -> str:
    if not COMMIT.fullmatch(value):
        raise argparse.ArgumentTypeError(f"{value!r} isn't a whole commit id")
    return value


def commit_or_nothing(value: str) -> str:
    return value if value == "" else commit(value)


def pages(path: str, limit: int) -> tuple[list[Any], bool]:
    """Every entry of a list GitHub gives a page at a time, reading no more than `limit` pages,
    and whether it stopped at the limit with more perhaps to come."""
    found: list[Any] = []
    for page in range(1, limit + 1):
        entries = json.loads(gh(f"{path}?per_page={PER_PAGE}&page={page}"))
        if not isinstance(entries, list):
            raise SystemExit(f"GitHub gave {type(entries).__name__} for {path}, not a list.")
        found.extend(entries)
        if len(entries) < PER_PAGE:
            return found, False
    return found, True


@functools.cache
def is_maintainer(repo: str, login: str) -> bool:
    """Whether GitHub says `login` is a maintainer: a person with the admin role. Any doubt is a no.

    GitHub is asked about each login once in a run, and the log says why once.
    """
    if not LOGIN.fullmatch(login):
        # A bot's login ends in `[bot]`, which no person's can.
        say(f"{login!r} isn't a person's login, so it isn't a maintainer's.")
        return False
    try:
        answer = json.loads(gh(f"repos/{repo}/collaborators/{login}/permission"))
    except (GhError, json.JSONDecodeError) as failed:
        say(f"GitHub didn't say what {login} may do, so it is a no: {failed}")
        return False
    if not isinstance(answer, dict):
        answer = {}
    user = answer.get("user")
    level = answer.get("permission")
    if (
        not isinstance(user, dict)
        or str(user.get("login", "")).lower() != login.lower()
        or user.get("type") != "User"
    ):
        say(f"GitHub's answer for {login} isn't about that person, so it is a no.")
        return False
    if level != MAINTAINER:
        say(f"{login} has {level!r} access, not admin, so isn't a maintainer.")
        return False
    return True


def all_maintainers(repo: str, logins: Sequence[str]) -> bool:
    # Each is asked about, even after a no, so the log says why for each.
    assert logins, "a deploy is always someone's"
    answers = [is_maintainer(repo, login) for login in logins]
    return all(answers)


def is_document(name: str) -> bool:
    if name.startswith(DOCUMENT_FOLDERS):
        return True
    return name.endswith(".md") and not name.startswith(BUILT_FOLDERS)


def changed_files(repo: str, pr: str) -> tuple[list[str], bool]:
    """The names of the pull request's changed files, a rename under both its names, and whether
    GitHub's list may be cut off. A list that can't be read fails."""
    entries, cut_off = pages(f"repos/{repo}/pulls/{pr}/files", FILES_PAGES)
    names: list[str] = []
    for entry in entries:
        filename, previous = nested(entry, "filename"), nested(entry, "previous_filename")
        if not isinstance(filename, str) or not isinstance(previous, (str, type(None))):
            raise SystemExit("GitHub listed something among the changed files that isn't a file.")
        # A rename counts under its old name as well: a file moved into docs/ left the code.
        names += [filename] if previous is None else [filename, previous]
    if cut_off:
        say(f"GitHub lists {FILES_PAGES * PER_PAGE} files at most, so the list may be cut off.")
    return names, cut_off


def more_than_documents(repo: str, pr: str) -> bool:
    names, cut_off = changed_files(repo, pr)
    return cut_off or any(not is_document(name) for name in names)


def shapes_the_image(name: str) -> bool:
    """Whether a file decides what the image takes in: a Dockerfile or an ignore file. A preview is
    built with the pull request's own, which could take in `docs/`. Any case, as a file system that
    ignores case would read it."""
    last = name.rsplit("/", 1)[-1].lower()
    return last.startswith("dockerfile") or last.endswith(".dockerignore")


def same_build(args: argparse.Namespace) -> bool:
    """Whether a push or a go-ahead leaves the build the slot serves as it is: only documents changed
    since the commit the slot serves, or, for a go-ahead, the slot serves the head itself. A go-ahead's
    run keeps a build on its first attempt alone. Building is always safe, so any doubt is a no.

    The comparison is with what the slot serves, never with the push's `before`: a run for an earlier
    push may have done nothing, or failed. GitHub's three-dot comparison lists what changed since the
    two commits' merge base. Only when the head is `ahead` is that base the served commit, so the files
    are exactly what changed. After a force-push they would leave out what the served commit had and
    the head dropped.
    """
    if args.action not in ("synchronize", REVIEW):
        say(f"A run for {args.action!r} builds: only a push or a go-ahead can leave the build as it was.")
        return False
    if args.action == REVIEW and args.attempt != "1":
        # Any maintainer's go-ahead naming the head deploys, so every later review of it starts a run
        # that would build. A first attempt may keep the build. A later attempt, which only the owner
        # can take past `decide`, never does: it is how the owner builds a commit again.
        say("This isn't the first attempt of a go-ahead's run, or may not be, so the preview is built.")
        return False
    if not COMMIT.fullmatch(args.serves) or not COMMIT.fullmatch(args.head):
        say("The served commit or the head isn't a whole commit id, so the preview is built.")
        return False
    if not re.fullmatch(r"[1-9][0-9]{0,8}", args.pr):
        say("The pull request's number isn't one, so the preview is built.")
        return False
    if args.serves == args.head:
        if args.action == REVIEW:
            say("The slot already serves the head, so a go-ahead for it keeps it.")
            return True
        say("The slot already serves the head, and a push's run again for it builds it again.")
        return False
    try:
        repo = repository()
        answer = json.loads(gh(f"repos/{repo}/compare/{args.serves}...{args.head}"))
    except (SystemExit, ValueError) as failed:
        say(f"GitHub didn't compare the served commit with the head, so the preview is built: {failed}")
        return False
    status, entries = nested(answer, "status"), nested(answer, "files")
    if status != "ahead":
        say(f"GitHub says the head is {status!r} of the served commit, not ahead, so the preview is built.")
        return False
    if not isinstance(entries, list) or not entries or len(entries) >= COMPARE_FILES:
        say(
            f"GitHub's comparison lists no files, or {COMPARE_FILES} or more, which may be cut off, "
            "so the preview is built."
        )
        return False
    names: list[str] = []
    for entry in entries:
        filename, previous = nested(entry, "filename"), nested(entry, "previous_filename")
        if not isinstance(filename, str) or not isinstance(previous, (str, type(None))):
            say("GitHub listed something among the changed files that isn't a file, so the preview is built.")
            return False
        # A rename counts under its old name as well: a file moved into docs/ left the code.
        names += [filename] if previous is None else [filename, previous]
    code = sum(1 for name in names if not is_document(name))
    if code:
        # A file's name is the pusher's to choose, so it isn't printed.
        say(f"{code} of the files changed since the served commit aren't documents, so the preview is built.")
        return False
    # The pull request's own Dockerfile and ignore file build the preview, and decide whether it
    # takes in documents. One the pull request changes may, so a push of documents alone builds.
    try:
        names, cut_off = changed_files(repo, args.pr)
    except (SystemExit, ValueError) as failed:
        say(f"GitHub didn't list the pull request's files, so the preview is built: {failed}")
        return False
    if cut_off or any(shapes_the_image(name) for name in names):
        say("The pull request changes a Dockerfile or an ignore file, or may, so the preview is built.")
        return False
    say(f"Only documents changed since {args.serves}, so the preview keeps that commit's build.")
    return True


def current(repo: str, pr: str) -> dict[str, Any]:
    found = json.loads(gh(f"repos/{repo}/pulls/{pr}"))
    if not isinstance(found, dict):
        raise SystemExit(f"GitHub gave {type(found).__name__} for pull request {pr}, not one.")
    return found


def nested(entry: Any, *keys: str) -> Any:
    """The value under `keys` in turn, or None when any of them is missing."""
    for key in keys:
        if not isinstance(entry, dict):
            return None
        entry = entry.get(key)
    return entry


def gone_from_main(now: dict[str, Any]) -> str | None:
    """Why the pull request as GitHub has it now should have no preview at all, or None."""
    if now.get("state") != "open":
        return "it isn't open"
    if nested(now, "base", "ref") != BASE:
        return f"its base isn't {BASE}"
    return None


def stale(repo: str, now: dict[str, Any], head: str) -> str | None:
    """Why a later run speaks for the pull request rather than this one, or None."""
    if nested(now, "head", "repo", "full_name") != repo:
        return "its head isn't in this repository"
    if nested(now, "head", "sha") != head:
        return "its head has moved on"
    return None


def heads(repo: str, head: str) -> str | None:
    """The number of the one open pull request into `main` whose head is `head` in this repository, or
    None when there isn't exactly one, or GitHub doesn't say. Any doubt is a None.

    CI's run for a review names its head commit, and nothing else in that event is trusted: the pull
    requests it lists may be none, or one it doesn't belong to, and a fork's author chooses its branch's
    name. So the commit is only a key, and every entry is checked as GitHub gives it now.
    """
    try:
        entries, cut_off = pages(f"repos/{repo}/commits/{head}/pulls", 1)
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't list the pull requests the commit belongs to, so nothing is done: {failed}")
        return None
    if cut_off:
        say(f"GitHub lists {PER_PAGE} pull requests or more for the commit, so nothing is done.")
        return None
    found: list[str] = []
    for entry in entries:
        number = nested(entry, "number")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            continue
        if gone_from_main(entry) is None and stale(repo, entry, head) is None:
            found.append(str(number))
    if len(found) != 1:
        say(
            f"The commit is the head of {len(found)} open pull requests into {BASE} here, so nothing is done."
        )
        return None
    return found[0]


class Review(NamedTuple):
    """A review that was sent, as the list gives it."""

    sent: str
    # None for an account since deleted.
    login: str | None
    # An approval, or a comment whose first line is the command.
    approval: bool
    command: bool
    names_head: bool
    entry: dict[str, Any]

    @property
    def shaped(self) -> bool:
        return self.approval or self.command


# What the reviews say of the head.
GO = "go"
ANOTHER = "another"
NO = "no"


def is_command(body: str | None) -> bool:
    """Whether a comment's first line is the command, with nothing before it on the line, in its case."""
    return body is not None and LINE_END.split(body, maxsplit=1)[0].rstrip() == GO_AHEAD


def never_edited(review: Review) -> bool:
    """Whether GraphQL says the review was never edited. Any doubt is a no.

    The list gives a review's body as it is now, and someone with write access may be able to edit
    another person's review. So a command counts only when its review's `lastEditedAt` is there and
    null. An approval needs no such check: its state can't be edited into being.
    """
    number, node = nested(review.entry, "id"), nested(review.entry, "node_id")
    if not isinstance(number, int) or isinstance(number, bool) or not isinstance(node, str):
        say(f"{review.login}'s command has no ids that can be read, so it isn't a go-ahead.")
        return False
    if not NODE_ID.fullmatch(node):
        say(f"{review.login}'s command has a GraphQL id of the wrong shape, so it isn't a go-ahead.")
        return False
    try:
        answer = json.loads(gh("graphql", "-f", f"query={EDITED_QUERY}", "-f", f"id={node}"))
    except (GhError, json.JSONDecodeError) as failed:
        say(
            f"GitHub didn't say whether {review.login}'s command was edited, so it isn't a go-ahead: {failed}"
        )
        return False
    found = nested(answer, "data", "node")
    if (
        not isinstance(found, dict)
        or found.get("__typename") != "PullRequestReview"
        or found.get("databaseId") != number
        or isinstance(found.get("databaseId"), bool)
    ):
        say(
            f"GitHub's answer about {review.login}'s command isn't about that review, so it isn't a go-ahead."
        )
        return False
    if "lastEditedAt" not in found or found["lastEditedAt"] is not None:
        say(f"{review.login}'s command was edited, or may have been, so it isn't a go-ahead.")
        return False
    return True


def sent_reviews(repo: str, pr: str, head: str) -> list[Review] | None:
    """The reviews sent on the pull request, a draft passed over, or None when the list fails, can't be
    read, or fills every page read."""
    try:
        entries, cut_off = pages(f"repos/{repo}/pulls/{pr}/reviews", REVIEW_PAGES)
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't list the pull request's reviews, so there is no go-ahead: {failed}")
        return None
    if cut_off:
        say(
            f"The pull request has {REVIEW_PAGES * PER_PAGE} reviews or more, and no more are read, so "
            "there is no go-ahead."
        )
        return None
    sent: list[Review] = []
    for entry in entries:
        state, at, user = nested(entry, "state"), nested(entry, "submitted_at"), nested(entry, "user")
        if state == "PENDING":
            # A draft nobody has sent, so it has no time. GitHub lists one only for whoever writes it.
            continue
        login, body = nested(user, "login"), nested(entry, "body")
        unread = not isinstance(state, str) or not isinstance(at, str) or not SENT.fullmatch(at)
        unread = unread or (user is not None and not isinstance(login, str))
        if unread or (state == "COMMENTED" and not isinstance(body, (str, type(None)))):
            say("GitHub listed a review that can't be read, so there is no go-ahead.")
            return None
        command = state == "COMMENTED" and is_command(body)
        names_head = nested(entry, "commit_id") == head
        sent.append(Review(at, login, state == "APPROVED", command, names_head, entry))
    return sent


def go_ahead(repo: str, pr: str, head: str) -> str:
    """`GO` when some review on the pull request is a maintainer's go-ahead naming `head`, `ANOTHER` when
    none is and the newest review sent is a maintainer's go-ahead naming another commit, and `NO`
    otherwise. Any doubt is a `NO`. A body is never printed.

    GitHub replaces a waiting run with a newer one, so the run for a go-ahead may never read the list,
    and a later review's run reads it instead. So the state decides and not which event came: a review
    sent after a go-ahead, a maintainer's own included, doesn't cancel it. The go-ahead-shaped reviews
    of the head are tried newest first, and GitHub is asked about at most `REVIEWERS_ASKED` who aren't
    maintainers. A command counts only if it was never edited (`never_edited`).

    `ANOTHER` lets the comment tell a maintainer whose page was stale to reload: GitHub records a
    review against the head as it is when it is sent, and the review keeps that commit.
    """
    sent = sent_reviews(repo, pr, head)
    if sent is None:
        return NO
    others: set[str] = set()
    for review in sorted(sent, key=lambda review: review.sent, reverse=True):
        if not (review.shaped and review.names_head) or review.login is None:
            continue
        if review.login in others:
            continue
        if len(others) == REVIEWERS_ASKED:
            say(
                f"{REVIEWERS_ASKED} people who aren't maintainers have sent go-ahead-shaped reviews of the "
                "head, and no more are asked about, so there is no go-ahead."
            )
            return NO
        if not is_maintainer(repo, review.login):
            others.add(review.login)
            continue
        if review.command and not never_edited(review):
            continue
        say(f"{review.login}'s go-ahead names the head.")
        return GO
    return another(repo, sent)


def another(repo: str, sent: list[Review]) -> str:
    """`ANOTHER` when the newest review sent, alone in its second, is a maintainer's go-ahead naming
    another commit, and was never edited if it is a command. Otherwise `NO`."""
    if not sent:
        say("No review names the head as a go-ahead, so there is none.")
        return NO
    newest = max(review.sent for review in sent)
    (last, *others) = [review for review in sent if review.sent == newest]
    if others or not last.shaped or last.names_head or last.login is None:
        say("No maintainer's go-ahead names the head.")
        return NO
    if not is_maintainer(repo, last.login):
        say(f"The newest review is {last.login}'s, not a maintainer's, so it asks for nothing.")
        return NO
    if last.command and not never_edited(last):
        return NO
    say(f"The newest review is {last.login}'s go-ahead, and it names another commit than the head.")
    return ANOTHER


def plan(repo: str, args: argparse.Namespace) -> str:
    """What the run does. A run for a review does what a push's does, with the go-ahead in place of
    who is behind the event. Releasing a pull request GitHub says is closed or off `main` is always
    safe, so a run in doubt about one releases. The pull request is read once."""
    if args.action == "closed":
        say("The pull request is closed, so its preview is released.")
        return "release"
    if args.action not in AUTOMATIC and args.action != REVIEW:
        say(f"A run for {args.action!r} does nothing.")
        return "none"
    now = current(repo, args.pr)
    gone = gone_from_main(now)
    if gone is not None:
        say(f"The pull request has no preview now: {gone}, so its preview is released.")
        return "release"
    if args.action == REVIEW:
        found = heads(repo, args.head)
        if found != args.pr:
            say(f"The commit isn't the head of pull request {args.pr} alone, so this run does nothing.")
            return "none"
    why = stale(repo, now, args.head)
    if why is not None:
        say(f"This run is stale: {why}, so it does nothing and a later run speaks for the pull request.")
        return "none"
    if not more_than_documents(repo, args.pr):
        say("Only documents changed, so there is no preview.")
        return "release"
    if args.action == REVIEW:
        verdict = go_ahead(repo, args.pr, args.head)
        return {GO: "deploy", ANOTHER: "review"}.get(verdict, "none")
    if all_maintainers(repo, [args.sender, args.actor, args.author]):
        return "deploy"
    say("Someone who isn't a maintainer is behind the event, so a preview waits for a go-ahead.")
    return "review"


def comment_text(
    args: argparse.Namespace, now: dict[str, Any], run: str, link: str, kept_link: str = ""
) -> tuple[str, bool]:
    """What the comment says, and whether to make one when the pull request has none yet.

    `now` is the pull request as GitHub has it when the comment is written. A `release` says why from it.
    `kept_link` links the commit whose build a kept preview still serves.
    """
    if args.plan == "release":
        if args.slots_result != "success":
            text = (
                f"Removing the preview failed, so its slot is still held. The run for {link} says why: {run}"
            )
            return text, True
        if now.get("state") != "open":
            return f"This pull request is closed, and has no preview now. Its last commit was {link}.", False
        if nested(now, "base", "ref") != BASE:
            return (
                f"This pull request's base isn't `{BASE}`, so it has no preview. Its head is {link}.",
                False,
            )
        return f"At {link} this pull request changes only documents, so it has no preview.", False
    if args.plan == "review" and args.action == REVIEW:
        text = (
            f"The newest review is a go-ahead for another commit, not {link}, the head now. A maintainer "
            f"reloads the page, reads that commit, and sends the review again: one whose first line is "
            f"`{GO_AHEAD}`, or an approval. GitHub records a review against the newest commit when it is "
            "sent."
        )
        return text, True
    if args.plan == "review":
        text = (
            f"A preview of {link} waits for a maintainer. Once they have read that commit, they send a "
            f"review whose first line is `{GO_AHEAD}`. On someone else's pull request an approval does too, "
            "since GitHub lets nobody approve their own. GitHub records a review against the newest commit "
            "when it is sent, so they reload the page first."
        )
        return text, True
    if args.plan == "deploy":
        if args.slots_result == "success" and args.full == "true":
            text = (
                f"All ten previews are taken, so {link} has none. Once another pull request closes, a "
                "maintainer's go-ahead naming its head, or a maintainer's push to their own pull request, "
                "gives it one."
            )
            return text, True
        # `slots` kept the preview, so `deploy` was skipped, as it is when it fails to start. A go-ahead
        # for the head the slot already serves keeps the head's own build.
        if args.slots_result == "success" and args.kept == args.head and args.url:
            return f"Preview of {link}: {args.url}\n\n{NIGHTLY}", True
        if args.slots_result == "success" and kept_link and args.url:
            text = (
                f"At {link} the preview at {args.url} still serves the build of {kept_link}, because "
                f"only documents have changed since, so nothing was built.\n\n{NIGHTLY}"
            )
            return text, True
        if args.slots_result == "success" and args.deploy_result == "success" and args.url:
            return f"Preview of {link}: {args.url}\n\n{NIGHTLY}", True
        return f"The preview of {link} failed. The run says why: {run}", True
    return f"The run for {link} couldn't decide what to do. The run says why: {run}", True


def comment(repo: str, args: argparse.Namespace) -> None:
    run = run_url(repo)
    if args.url and not PREVIEW_URL.fullmatch(args.url):
        raise SystemExit(f"{args.url!r} isn't a preview's address.")
    if args.plan == "none":
        say("A later run speaks for this pull request, so this one writes no comment.")
        return
    now = current(repo, args.pr)
    moved_on = nested(now, "head", "sha") != args.head
    # Every plan but a release is about an open pull request.
    for_an_open_one = args.plan in PLANS and args.plan != "release"
    if moved_on or (for_an_open_one and now.get("state") != "open"):
        say("The pull request has moved on since this run began, so a later run writes its comment.")
        return
    server = server_url()

    def link(sha: str) -> str:
        return commit_link(server, repo, sha)

    text, create = comment_text(args, now, run, link(args.head), link(args.kept) if args.kept else "")
    write_comment(repo, args.pr, MARKER, text, create)


def write_comment(repo: str, pr: str, marker: str, text: str, create: bool) -> None:
    """Edit the first comment on the pull request that `COMMENTER` wrote and whose body starts with
    `marker` to say `text` under it, or make one when there is none and `create` says to.
    `infra/docs_preview.py` keeps its own comment with its own marker."""
    body = f"{marker}\n{text}"
    entries, _ = pages(f"repos/{repo}/issues/{pr}/comments", COMMENT_PAGES)
    existing = [
        entry["id"]
        for entry in entries
        if isinstance(entry, dict)
        and nested(entry, "user", "login") == COMMENTER
        and str(entry.get("body", "")).startswith(marker)
        and isinstance(entry.get("id"), int)
    ]
    if existing:
        gh("--method", "PATCH", f"repos/{repo}/issues/comments/{existing[0]}", "-f", f"body={body}")
    elif create:
        gh("--method", "POST", f"repos/{repo}/issues/{pr}/comments", "-f", f"body={body}")


class Parser(argparse.ArgumentParser):
    """argparse, with its errors said through `say`: an error quotes back the value it refused. A
    subclass gives its own `prefix`, and its subcommands' parsers are of its class too."""

    prefix = MESSAGE_PREFIX

    def error(self, message: str) -> NoReturn:
        say(self.format_usage().strip(), self.prefix)
        say(f"{self.prog}: error: {message}", self.prefix)
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(
        prog="preview_pr.py", description="Decide what a previews run does, and write its comment."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    plan_parser = commands.add_parser("plan", help="what the run does: deploy, release, review or none")
    plan_parser.add_argument(
        "--action",
        required=True,
        help=f"the pull request event's action, or {REVIEW} for CI's run for a review",
    )
    plan_parser.add_argument("--sender", required=True, help="who sent the event; not read for a review")
    plan_parser.add_argument(
        "--actor", required=True, help="who started this run, or re-ran it; not read for a review"
    )
    plan_parser.add_argument(
        "--author", required=True, help="who opened the pull request; not read for a review"
    )
    plan_parser.add_argument("--head", type=commit, required=True, help="the event's head commit, in full")
    plan_parser.add_argument(
        "--pr", type=pull_request, required=True, help="for a review, the number the run's group names"
    )
    comment_parser = commands.add_parser("comment", help="write or edit the preview's comment")
    comment_parser.add_argument("--pr", type=pull_request, required=True)
    comment_parser.add_argument("--head", type=commit, required=True, help="the event's head commit, in full")
    comment_parser.add_argument("--action", required=True, help="the pull request event's action")
    comment_parser.add_argument("--plan", default="", help="what `plan` printed, if it ran")
    for name in ("slots-result", "deploy-result"):
        comment_parser.add_argument(f"--{name}", default="", help="that job's result, as GitHub gives it")
    comment_parser.add_argument("--full", default="", help="true when all ten slots were taken")
    comment_parser.add_argument("--url", default="", help="the preview's address")
    comment_parser.add_argument(
        "--kept", type=commit_or_nothing, default="", help="the commit whose build a kept preview serves"
    )
    # Not checked here: a value of the wrong shape is a build, never a usage error.
    same_parser = commands.add_parser("same-build", help="whether a push leaves the served build as it was")
    same_parser.add_argument("--pr", required=True, help="the pull request's number")
    same_parser.add_argument("--serves", required=True, help="the commit the slot's app serves, in full")
    same_parser.add_argument("--head", required=True, help="the event's head commit, in full")
    same_parser.add_argument("--action", required=True, help="the pull request event's action, or review")
    same_parser.add_argument("--attempt", required=True, help="the run's attempt, from 1")
    return parser


def run_command(
    run: Callable[[Sequence[str] | None], int], argv: Sequence[str] | None, speak: Callable[[str], None]
) -> int:
    """Run one command with `run`. A failure's message goes out through `speak`, and exits 1. A usage
    error exits 2. `infra/docs_preview.py` runs its commands through this too."""
    try:
        return run(argv)
    except SystemExit as stop:
        if stop.code is None or isinstance(stop.code, int):
            raise
        speak(str(stop.code))
        return 1
    except Exception:
        speak(traceback.format_exc())
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    return run_command(dispatch, argv, say)


def dispatch(argv: Sequence[str] | None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "same-build":
        try:
            same = same_build(args)
        except Exception:
            # Building is always safe, so whatever went wrong builds.
            say(traceback.format_exc())
            same = False
        print("build=no" if same else "build=yes")
        return 0
    repo = repository()
    if args.command == "plan":
        chosen = plan(repo, args)
        assert chosen in PLANS, chosen
        print(f"plan={chosen}")
    else:
        assert args.command == "comment", args.command
        comment(repo, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
