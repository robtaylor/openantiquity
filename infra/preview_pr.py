#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Decide what a previews run does for a pull request, and write the run's comment.

    python3 infra/preview_pr.py plan --action=A --sender=L --actor=L --author=L --head-ref=B --head=SHA --pr=N
    python3 infra/preview_pr.py comment --pr=N --head=SHA --action=A --plan=P --slots-result=R
                                        --deploy-result=R [--full=true] [--url=URL] [--kept=SHA]
    python3 infra/preview_pr.py same-build --pr=N --serves SHA --head SHA --action A
    python3 infra/preview_pr.py unlabel --pr=N

    plan      print one line for `$GITHUB_OUTPUT`: plan=deploy, release, ask,
              review, wait or none, with the reasons on standard error.
              Releasing is always safe, so a run in doubt releases. In this
              order:
              closed            release, whoever closed it
              not open, or a base that isn't `main`
                                release, read from the pull request as
                                GitHub has it now
              a head in another repository, or a head that has moved on
                                none: a later run speaks for it
              only documents    release, whoever is behind the event
              opened, reopened, synchronize
                                deploy when the sender, whoever ran the run
                                and the author are all maintainers and the
                                head branch isn't under `claude/` in any case.
                                Otherwise ask, or review for a branch under
                                `claude/` whose pull request someone other
                                than a maintainer opened
              labeled           when the sender and whoever ran the run are
                                maintainers: wait when the head branch is
                                under `claude/` and a fix run that may write
                                it hasn't finished; review when it is under
                                `claude/`, someone other than a maintainer
                                opened the pull request, and the last review
                                a maintainer sent isn't an approval of the
                                head; otherwise deploy. When they aren't:
                                review for such a pull request, and ask for
                                any other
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
              built with the pull request's own
    unlabel  take the `preview` label off the pull request. A label that is
              already gone is not an error

A maintainer has the admin role: see `MAINTAINER`.

Only the owner can create or update a branch outside `claude/`, by the
repository's rulesets. A branch under `claude/` may hold commits no
maintainer has read, so it never deploys on its own. The branch's name is
text the pusher chose: it is compared with `claude/` and with the name of an
issue's branch, and never printed.

`.github/workflows/ci.yml` holds a copy of this rule for CI, with the same
`claude/` prefix, which a test ties to `AGENT_BRANCHES`. A workflow expression
can't ask GitHub for a role, so it compares with the repository's owner where
this asks for the admin role, and it reads the one review that started its run
where this reads the last review a maintainer sent.

A collaborator can push to a branch under `claude/` at any moment, so the
label alone says too little about which commit the maintainer read. When
someone other than a maintainer opened the pull request, the label deploys
the head only if the last review a maintainer sent is an approval that names
it: see `approved`. GitHub lets nobody approve their own pull request, so one
a maintainer opened deploys on the label alone, as before.

A fix run pushes to `claude/issue-N` near its end, so a label added while one
runs could deploy a commit the maintainer hasn't read yet. `plan` asks GitHub
for the newest runs of `agent-fix.yml`, and for its runs under each status a
run has before it finishes. Only a run for an `issues` event counts: GitHub
runs `main`'s copy of the workflow for that event. A run for any other is a
fork's or a branch's own copy: a fork's token can't write here, and a branch
with a changed workflow is pushed by someone with write access, never by the
agent. `main`'s copy titles a run `Agent fix for issue N`. A run titled for
another issue leaves
the branch alone. A run with any other title holds every branch under
`claude/`, and so does any fix run at all for a branch under `claude/` that
isn't an issue's. A list that can't be read is a wait. The lists are public,
as the repository is, so the job's token needs no permission for them.

Documents are what's under `docs/` and `.github/`, and `.md` files outside the
folders the Dockerfile copies whole: `frontend/src/`, `frontend/public/`,
`backend/src/` and `infra/jobs/`.

`.github/workflows/preview.yml` runs `main`'s copy of this script, never a pull
request's. It asks GitHub through `gh api` with the workflow's own token from
`GH_TOKEN`, and reads the repository and the run from `GITHUB_REPOSITORY`,
`GITHUB_SERVER_URL` and `GITHUB_RUN_ID`. It reads no file of the pull
request's, runs nothing from it, and holds no Fly token. `same-build` runs in
the `slots` job, beside the Fly tokens, and is given only the workflow's token.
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
from collections.abc import Sequence
from typing import Any, NamedTuple, NoReturn

REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
SERVER = re.compile(r"https://[A-Za-z0-9.-]+")
RUN_ID = re.compile(r"[0-9]+")
# GitHub's own rule for a user's login: letters, digits and single hyphens, 39 at most.
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
COMMIT = re.compile(r"[0-9a-f]{40}")
PREVIEW_URL = re.compile(r"https://openantiquity-preview-[0-9]{2}\.fly\.dev")
# A maintainer has the admin role, and write access isn't enough: a collaborator has it. The legacy
# `permission` field gives `maintain` as `write` and `triage` as `read`.
MAINTAINER = "admin"
AUTOMATIC = frozenset({"opened", "reopened", "synchronize"})
# Branches an agent may push to. Everything else only the owner can create or update.
AGENT_BRANCHES = "claude/"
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
# Pages read of the runs under one unfinished status. A list longer than that is a wait.
RUNS_PAGES = 3
# Pages read of a pull request's reviews. A list that fills them may have more behind it, so it
# approves nothing.
REVIEW_PAGES = 10
# Anyone may review a public pull request, and each reviewer costs GitHub a question. Once this many
# who aren't maintainers have reviewed since a maintainer last did, nothing is approved.
REVIEWERS_ASKED = 20
# When GitHub says a review was sent. All of one width, so the later sorts after the earlier.
SENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
PLANS = ("deploy", "release", "ask", "review", "wait", "none")
# The fix run's workflow, the branch it writes for issue N, and the title `main`'s copy gives its run
# for that issue. Tests hold `agent-fix.yml` and `agent_fix.py` to these.
FIX_WORKFLOW = "agent-fix.yml"
# The one event that starts a fix run. GitHub runs `main`'s copy of the workflow for it. A run of
# the file for any other event is a fork's or a branch's own copy, under a title of its choosing.
# A fork's token can't write here, and a branch with a changed workflow is pushed by someone with
# write access, never by the agent. So such a run isn't a fix run and holds nothing.
FIX_EVENT = "issues"
EVENT = re.compile(r"[a-z_]+")
ISSUE_BRANCH = re.compile(r"claude/issue-([1-9][0-9]*)")
FIX_RUN_TITLE = re.compile(r"Agent fix for issue ([1-9][0-9]*)")
# Every status GitHub gives a run that hasn't finished. Its list takes one at a time. Among the
# newest runs, any status but `completed` counts as unfinished, including one not listed here.
UNFINISHED = ("requested", "waiting", "pending", "queued", "in_progress")
LABEL = "preview"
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


def say(text: str) -> None:
    """Print text to standard error so that no line of it is a command to the runner. It may hold
    what someone else wrote, such as gh's own error."""
    for line in LINE_END.split(text):
        print(MESSAGE_PREFIX + line.replace("##[", "## ["), file=sys.stderr, flush=True)


def repository() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not REPOSITORY.fullmatch(repo) or ".." in repo:
        raise SystemExit(f"GITHUB_REPOSITORY is {repo!r}, not owner/name.")
    return repo


def run_url(repo: str) -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    if not SERVER.fullmatch(server) or not RUN_ID.fullmatch(run_id):
        raise SystemExit(
            f"GITHUB_SERVER_URL {server!r} and GITHUB_RUN_ID {run_id!r} don't make a run's address."
        )
    return f"{server}/{repo}/actions/runs/{run_id}"


def pull_request(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise argparse.ArgumentTypeError(f"{value!r} isn't a pull request's number")
    return value


def commit(value: str) -> str:
    if not COMMIT.fullmatch(value):
        raise argparse.ArgumentTypeError(f"{value!r} isn't a whole commit id")
    return value


def commit_or_nothing(value: str) -> str:
    return value if value == "" else commit(value)


def pages(path: str, limit: int, under: str | None = None) -> tuple[list[Any], bool]:
    """Every entry of a list GitHub gives a page at a time, reading no more than `limit` pages,
    and whether it stopped at the limit with more perhaps to come.

    Some lists come as an object with the entries under one name: `under` is that name.
    """
    found: list[Any] = []
    for page in range(1, limit + 1):
        entries = json.loads(gh(f"{path}{'&' if '?' in path else '?'}per_page={PER_PAGE}&page={page}"))
        if under is not None:
            entries = nested(entries, under)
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
    """Whether a push left the build the slot serves as it was: only documents changed since the
    commit the slot serves. Building is always safe, so any doubt is a no.

    The comparison is with what the slot serves, never with the push's `before`: a run for an earlier
    push may have done nothing, or failed. GitHub's three-dot comparison lists what changed since the
    two commits' merge base. Only when the head is `ahead` is that base the served commit, so the files
    are exactly what changed. After a force-push they would leave out what the served commit had and
    the head dropped.
    """
    if args.action != "synchronize":
        say(f"A run for {args.action!r} builds: only a push can leave the build as it was.")
        return False
    if not COMMIT.fullmatch(args.serves) or not COMMIT.fullmatch(args.head):
        say("The served commit or the head isn't a whole commit id, so the preview is built.")
        return False
    if not re.fullmatch(r"[1-9][0-9]{0,8}", args.pr):
        say("The pull request's number isn't one, so the preview is built.")
        return False
    if args.serves == args.head:
        say("The slot already serves the head, and a run again for it builds it again.")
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


def unfinished_fix_runs(repo: str) -> list[Any]:
    """The fix workflow's runs that haven't finished, read two ways, so a run may be here twice.

    GitHub's list by status lags a run's change of status: in a trial a run in its first seconds was
    under none, while the list with no filter gave its status correctly. So the newest runs are read
    whatever their status, and the lists by status reach the unfinished runs older than those.
    """
    path = f"repos/{repo}/actions/workflows/{FIX_WORKFLOW}/runs"
    newest, _ = pages(path, 1, "workflow_runs")
    found = [run for run in newest if nested(run, "status") != "completed"]
    for status in UNFINISHED:
        runs, cut_off = pages(f"{path}?status={status}", RUNS_PAGES, "workflow_runs")
        if cut_off:
            raise SystemExit(f"GitHub lists more fix runs that are {status} than this reads.")
        found.extend(runs)
    return found


def held_by_a_fix_run(repo: str, head_ref: str) -> bool:
    """Whether a fix run that may write the head branch hasn't finished. Any doubt is a yes."""
    if not head_ref.lower().startswith(AGENT_BRANCHES):
        return False
    try:
        runs = unfinished_fix_runs(repo)
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't list the fix runs that haven't finished, so the preview waits: {failed}")
        return True
    named = ISSUE_BRANCH.fullmatch(head_ref)
    for run in runs:
        event = nested(run, "event")
        if isinstance(event, str) and EVENT.fullmatch(event) and event != FIX_EVENT:
            say(f"A run of {FIX_WORKFLOW} for a {event} event isn't a fix run, so it holds nothing.")
            continue
        # A title is never printed: without `main`'s it is an issue's, which anyone writes.
        title = nested(run, "display_title")
        titled = FIX_RUN_TITLE.fullmatch(title) if isinstance(title, str) else None
        if titled is None:
            say("A fix run that hasn't finished doesn't say which issue it is for, so the preview waits.")
            return True
        if named is None:
            say("The head branch isn't an issue's and a fix run hasn't finished, so the preview waits.")
            return True
        if titled[1] == named[1]:
            say(f"The fix run for issue {named[1]} hasn't finished, so the preview waits for it.")
            return True
    return False


class Verdict(NamedTuple):
    """A review that says yes or no: when it was sent, who sent it, and what it has against the head."""

    sent: str
    login: str
    # Nothing, for an approval that names the head.
    against: str


def approved(repo: str, pr: str, head: str) -> bool:
    """Whether the last review a maintainer sent is an approval that names `head`. Any doubt is a no.

    GitHub records a review against the pull request's head as it is when the review is sent,
    whatever the page showed, and the review keeps that commit. So a push after an approval leaves
    it naming another commit. A plain comment gives no verdict and is passed over. A review by
    anyone but a maintainer decides nothing, though `REVIEWERS_ASKED` such reviewers since a
    maintainer's last review end the search with a no. Any other review a maintainer sent later, a
    dismissed approval among them, withdraws the approval.
    """
    try:
        entries, cut_off = pages(f"repos/{repo}/pulls/{pr}/reviews", REVIEW_PAGES)
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't list the pull request's reviews, so nothing is approved: {failed}")
        return False
    if cut_off:
        say(
            f"The pull request has {REVIEW_PAGES * PER_PAGE} reviews or more, and no more are read, so "
            "nothing is approved."
        )
        return False
    verdicts: list[Verdict] = []
    for entry in entries:
        state, sent, user = nested(entry, "state"), nested(entry, "submitted_at"), nested(entry, "user")
        if state == "PENDING":
            # A draft nobody has sent, so it has no time and gives no verdict. GitHub lists one only
            # for whoever is writing it.
            continue
        login = nested(user, "login")
        unread = not isinstance(state, str) or not isinstance(sent, str) or not SENT.fullmatch(sent)
        if unread or (user is not None and not isinstance(login, str)):
            say("GitHub listed a review that can't be read, so nothing is approved.")
            return False
        # A plain comment gives no verdict. No user is an account since deleted, which is nobody's
        # maintainer.
        if state == "COMMENTED" or user is None:
            continue
        if state != "APPROVED":
            against = "it isn't an approval"
        elif nested(entry, "commit_id") != head:
            against = "it approves another commit"
        else:
            against = ""
        verdicts.append(Verdict(sent, login, against))
    # The newest first. Of two sent in the same second, the one with something against the head
    # counts as the later.
    newest_first = sorted(verdicts, key=lambda verdict: (verdict.sent, verdict.against != ""), reverse=True)
    others: set[str] = set()
    for verdict in newest_first:
        if len(others) == REVIEWERS_ASKED:
            say(
                f"{REVIEWERS_ASKED} people who aren't maintainers have reviewed since a maintainer last "
                "did, and no more are asked about, so nothing is approved."
            )
            return False
        if not is_maintainer(repo, verdict.login):
            others.add(verdict.login)
            continue
        if verdict.against:
            say(
                f"The last review a maintainer sent is {verdict.login}'s, and {verdict.against}, so "
                "nothing is approved."
            )
            return False
        say(f"{verdict.login} approved the head, in the last review a maintainer sent.")
        return True
    say("No maintainer has reviewed the pull request, so nothing is approved.")
    return False


def needs_approval(repo: str, agent: bool, author: str) -> bool:
    """Whether the label alone says too little: the head branch is an agent's, and someone other than
    a maintainer opened the pull request. A maintainer's own keeps the label alone, since GitHub lets
    nobody approve their own pull request."""
    if not agent or is_maintainer(repo, author):
        return False
    say(
        f"Someone other than a maintainer opened the pull request from a branch under {AGENT_BRANCHES}, "
        "so a preview needs a maintainer's approval of the head."
    )
    return True


def plan(repo: str, args: argparse.Namespace) -> str:
    """What the run does. Releasing is always safe, so a run in doubt releases."""
    if args.action == "closed":
        say("The pull request is closed, so its preview is released.")
        return "release"
    if args.action not in AUTOMATIC and args.action != "labeled":
        say(f"A run for {args.action!r} does nothing.")
        return "none"
    now = current(repo, args.pr)
    gone = gone_from_main(now)
    if gone is not None:
        say(f"The pull request has no preview now: {gone}, so its preview is released.")
        return "release"
    why = stale(repo, now, args.head)
    if why is not None:
        say(f"This run is stale: {why}, so it does nothing and a later run speaks for the pull request.")
        return "none"
    if not more_than_documents(repo, args.pr):
        say("Only documents changed, so there is no preview.")
        return "release"
    # Lower case, so it holds whether or not the ruleset's pattern minds the case of a name.
    agent = args.head_ref.lower().startswith(AGENT_BRANCHES)
    if args.action == "labeled":
        if not all_maintainers(repo, [args.sender, args.actor]):
            return "review" if needs_approval(repo, agent, args.author) else "ask"
        if held_by_a_fix_run(repo, args.head_ref):
            return "wait"
        # The one place the reviews are read. A push, or a label that isn't a maintainer's, deploys
        # nothing whatever they say.
        if needs_approval(repo, agent, args.author) and not approved(repo, args.pr, args.head):
            return "review"
        return "deploy"
    may = all_maintainers(repo, [args.sender, args.actor, args.author])
    if not agent:
        return "deploy" if may else "ask"
    say(f"The head branch is under {AGENT_BRANCHES}, so a preview waits for the {LABEL} label.")
    return "review" if needs_approval(repo, agent, args.author) else "ask"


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
    if args.plan == "ask":
        text = (
            f"A preview of {link} waits for a maintainer, who adds the `{LABEL}` label once they have "
            "read that commit and, for an agent's branch, once the agent's run has finished."
        )
        return text, True
    if args.plan == "review":
        text = (
            f"A preview of {link} waits for a maintainer, who approves that commit in a review and then "
            f"adds the `{LABEL}` label. GitHub records a review against the newest commit when it is "
            "sent, so they reload the page before they send it."
        )
        return text, True
    if args.plan == "wait":
        text = (
            f"A fix run may still be writing this pull request's branch, so {link} has no preview. Once "
            f"that run has finished, a maintainer reads the branch's last commit and adds the `{LABEL}` "
            "label again. When someone other than a maintainer opened the pull request, a maintainer "
            "approves that commit in a review first."
        )
        return text, True
    if args.plan == "deploy":
        if args.slots_result == "success" and args.full == "true":
            text = (
                f"All ten previews are taken, so {link} has none. Once another pull request closes, a "
                f"push by a maintainer or the `{LABEL}` label gives it one."
            )
            return text, True
        # `slots` kept the preview, so `deploy` was skipped, as it is when it fails to start.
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
    server = run.split(f"/{repo}/", 1)[0]

    def link(sha: str) -> str:
        return f"[{sha}]({server}/{repo}/commit/{sha})"

    text, create = comment_text(args, now, run, link(args.head), link(args.kept) if args.kept else "")
    body = f"{MARKER}\n{text}"
    entries, _ = pages(f"repos/{repo}/issues/{args.pr}/comments", COMMENT_PAGES)
    existing = [
        entry["id"]
        for entry in entries
        if isinstance(entry, dict)
        and nested(entry, "user", "login") == COMMENTER
        and str(entry.get("body", "")).startswith(MARKER)
        and isinstance(entry.get("id"), int)
    ]
    if existing:
        gh("--method", "PATCH", f"repos/{repo}/issues/comments/{existing[0]}", "-f", f"body={body}")
    elif create:
        gh("--method", "POST", f"repos/{repo}/issues/{args.pr}/comments", "-f", f"body={body}")


def unlabel(repo: str, pr: str) -> None:
    try:
        gh("--method", "DELETE", f"repos/{repo}/issues/{pr}/labels/{LABEL}")
    except GhError as failed:
        if "HTTP 404" not in str(failed.code):
            raise
        say(f"The {LABEL} label was already off pull request {pr}.")


class Parser(argparse.ArgumentParser):
    """argparse, with its errors said through `say`: an error quotes back the value it refused."""

    def error(self, message: str) -> NoReturn:
        say(self.format_usage().strip())
        say(f"{self.prog}: error: {message}")
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(
        prog="preview_pr.py", description="Decide what a previews run does, and write its comment."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    plan_parser = commands.add_parser(
        "plan", help="what the run does: deploy, release, ask, review, wait or none"
    )
    plan_parser.add_argument("--action", required=True, help="the pull request event's action")
    plan_parser.add_argument("--sender", required=True, help="who sent the event")
    plan_parser.add_argument("--actor", required=True, help="who started this run, or re-ran it")
    plan_parser.add_argument("--author", required=True, help="who opened the pull request")
    plan_parser.add_argument("--head-ref", required=True, help="the head branch's name, never printed")
    plan_parser.add_argument("--head", type=commit, required=True, help="the event's head commit, in full")
    plan_parser.add_argument("--pr", type=pull_request, required=True)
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
    same_parser.add_argument("--action", required=True, help="the pull request event's action")
    commands.add_parser("unlabel", help=f"take the {LABEL} label off").add_argument(
        "--pr", type=pull_request, required=True
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command. A failure's message goes out through `say`, and exits 1. A usage error exits 2."""
    try:
        return dispatch(argv)
    except SystemExit as stop:
        if stop.code is None or isinstance(stop.code, int):
            raise
        say(str(stop.code))
        return 1
    except Exception:
        say(traceback.format_exc())
        return 1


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
    elif args.command == "comment":
        comment(repo, args)
    else:
        unlabel(repo, args.pr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
