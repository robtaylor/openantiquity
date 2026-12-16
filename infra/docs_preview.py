#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Decide whether a CI run's docs become its pull request's preview, check the built site, and write
the preview's comment, for the `preview` job of `.github/workflows/docs-site.yml` (Decision 0057).

    python3 infra/docs_preview.py plan --event=E --head=SHA --pr=N --run=ID --actor=L
                                       --triggering-actor=L
    python3 infra/docs_preview.py check FOLDER
    python3 infra/docs_preview.py comment --pr=N --head=SHA --plan=publish|remove

    plan      print the lines for `$GITHUB_OUTPUT`: plan=publish, remove or
              none, and for publish or remove the pull request's number as
              pr=N, with the reasons on standard error. Given CI's run's
              event, head commit, the pull request its record names, its id,
              who started it and who started that attempt. In this order:
              another event than pull_request or pull_request_review
                                none, and GitHub is asked nothing
              a pull request that isn't, by `heads`, the one open pull
              request into `main` from this repository with that head
                                none
              no changed file is one the site is built from (`builds_the_site`),
              under any of its names, and GitHub's list is whole
                                remove, whoever is behind the run, unless
                                GitHub's tree of `gh-pages` shows for certain
                                that the pull request has no preview
                                (`has_preview`), and then none. Any doubt
                                about that removes
              pull_request_review
                                publish only on a maintainer's go-ahead naming
                                the head (`go_ahead`), and otherwise none
              pull_request      publish only when the pull request's author,
                                as GitHub gives it now, whoever started the
                                run and whoever started that attempt are all
                                maintainers, and otherwise none
              a publish whose run holds no unexpired artifact named
              `docs-site`       none
              Any doubt is none. A failure this script doesn't expect exits 1.
    check     exit 0 only when FOLDER, read without following a link, holds
              regular files and folders alone, no name that begins `.git` in
              any case, at most MAX_FILES files and MAX_BYTES bytes in all,
              and a regular file `index.html` at its top. Says which rules it
              broke, with counts. `docs/scripts/publish-site.sh` stages the
              folder with git, which would read a `.gitattributes` there and
              take a folder holding a `.git` for a repository
    comment   write the one comment, or edit it when it is there. For publish
              it gives the preview's address, from GitHub's record of the
              Pages site, and the head commit it was built for. For remove it
              edits the comment there is to say the preview was taken away,
              and writes nothing when there is none

Who is a maintainer, the go-ahead, which pull request a commit heads, a pull
request's changed files, how a comment is written, the shapes of the
arguments and how errors are said are `infra/preview_pr.py`'s, imported from
beside this file, so each rule has one copy.

The workflow runs `main`'s copy of this script, never a pull request's, with
the workflow's own token in `GH_TOKEN`, and reads the repository from
`GITHUB_REPOSITORY`. Nothing from the built site is run or read as settings:
`check` only reads what kind of thing each entry is, and its size. A file's
name is the pull request's to choose, so none is printed: what this prints is
counts and fixed sentences, and every line goes through `say`.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import stat
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

# The copy beside this file is the one imported, whatever the working folder holds.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import preview_pr
from preview_pr import (
    COMMIT,
    GO,
    all_maintainers,
    changed_files,
    commit,
    commit_link,
    current,
    gh,
    go_ahead,
    heads,
    nested,
    pull_request,
    repository,
    run_command,
    run_id,
    server_url,
    write_comment,
)

PULL_REQUEST = "pull_request"
REVIEW = "pull_request_review"
PUBLISH = "publish"
REMOVE = "remove"
NONE = "none"
# The name CI's Docs job saves the built site under.
ARTIFACT = "docs-site"
# The branch Pages serves, and the folder on it that holds a preview for each pull request, as
# `pr-N`. `docs/scripts/publish-site.sh` writes them.
BRANCH = "gh-pages"
PREVIEWS = "pr-preview"
# What the site is built from: everything under these folders, `book.toml`, and Markdown at the top.
SITE_FOLDERS = ("docs/", "theme/")
# The caps on a built site, well above its 153 files and 18.6 MB of 2026-12-16. A megabyte is
# 1 << 20 bytes, as `docs/scripts/build-book.py` counts one.
MAX_FILES = 5000
MAX_BYTES = 100 << 20
INDEX = "index.html"
MARKER = "<!-- openantiquity-docs-preview -->"
MESSAGE_PREFIX = "docs_preview: "
# A Pages site's address as GitHub gives it: https, a host, and plain path segments.
SITE_URL = re.compile(r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~-]+)*/?")


say = functools.partial(preview_pr.say, prefix=MESSAGE_PREFIX)


class UnfitSite(SystemExit):
    """The built site breaks one of `check`'s rules; the message says which, with counts."""


class NoSiteAddress(SystemExit):
    """GitHub gave no Pages address of the shape expected, so the comment can't say where the preview is."""


def builds_the_site(name: str) -> bool:
    """Whether a file, named from the top of the repository with `/` between its parts, is one the docs
    site is built from: anything under `docs/` or `theme/`, `book.toml`, or a Markdown file at the top.

    The list takes in more than `docs/scripts/build-book.py` copies, such as code under `docs/`. Too
    much costs a preview nobody needed, and too little a preview that doesn't show a change.
    """
    if name.startswith(SITE_FOLDERS) or name == "book.toml":
        return True
    return "/" not in name and name.endswith(".md") and name != ".md"


def changes_the_site(repo: str, pr: str) -> bool | None:
    """Whether the pull request changes something the site is built from, or None when GitHub doesn't
    say. A list GitHub may have cut short counts as a change."""
    try:
        listed = changed_files(repo, pr)
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't list the pull request's files, so nothing is done: {failed}")
        return None
    names, cut_off = listed
    if cut_off:
        say("GitHub's list of the changed files may be cut short, so it counts as a change to the docs.")
        return True
    counted = sum(1 for name in names if builds_the_site(name))
    say(f"Of the {len(names)} names of the files the pull request changes, {counted} build the site.")
    return counted > 0


def behind_the_push(repo: str, pr: str, actor: str, triggering_actor: str) -> bool:
    """Whether the pull request's author, as GitHub gives it now, and both who started CI's run and who
    started that attempt are maintainers. Any doubt is a no."""
    try:
        now = current(repo, pr)
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't describe the pull request, so nothing is published: {failed}")
        return False
    author = nested(now, "user", "login")
    if not isinstance(author, str):
        say("GitHub gives the pull request no author's login, so nothing is published.")
        return False
    if not all_maintainers(repo, [author, actor, triggering_actor]):
        say("Someone behind the run isn't a maintainer, so nothing is published.")
        return False
    return True


def has_artifact(repo: str, run: str) -> bool:
    """Whether CI's run holds an unexpired artifact named `ARTIFACT`. Any doubt is a no."""
    try:
        answer = json.loads(gh(f"repos/{repo}/actions/runs/{run}/artifacts?name={ARTIFACT}&per_page=100"))
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't list the CI run's artifacts, so nothing is published: {failed}")
        return False
    listed = nested(answer, "artifacts")
    if not isinstance(listed, list):
        say("GitHub's list of the CI run's artifacts can't be read, so nothing is published.")
        return False
    if not any(
        isinstance(entry, dict) and entry.get("name") == ARTIFACT and entry.get("expired") is False
        for entry in listed
    ):
        say(f"The CI run holds no unexpired artifact named {ARTIFACT}, so nothing is published.")
        return False
    return True


def whole_tree(path: str) -> list[Any] | None:
    """The entries of a tree GitHub gives whole, or None when it doesn't answer, the answer isn't the
    shape expected, or it may be cut short."""
    try:
        answer = json.loads(gh(path))
    except (SystemExit, json.JSONDecodeError) as failed:
        say(f"GitHub didn't give a tree of the {BRANCH} branch: {failed}")
        return None
    entries = nested(answer, "tree")
    if nested(answer, "truncated") is not False or not isinstance(entries, list):
        say(f"GitHub's tree of the {BRANCH} branch may not be whole.")
        return None
    if not all(isinstance(entry, dict) for entry in entries):
        say(f"GitHub's tree of the {BRANCH} branch holds something that isn't an entry.")
        return None
    return entries


def has_preview(repo: str, pr: str) -> bool:
    """Whether the pull request may have a preview on the branch. No only when GitHub's whole tree of the
    branch has no `PREVIEWS` folder, or that folder's whole tree has no `pr-N`. Any doubt is a yes, since
    taking a preview away that isn't there costs a run and nothing more."""
    top = whole_tree(f"repos/{repo}/git/trees/{BRANCH}")
    if top is None:
        return True
    folders = [entry for entry in top if entry.get("path") == PREVIEWS]
    if not folders:
        say(f"The {BRANCH} branch has no {PREVIEWS} folder, so the pull request has no preview.")
        return False
    sha = folders[0].get("sha")
    if (
        len(folders) != 1
        or folders[0].get("type") != "tree"
        or not isinstance(sha, str)
        or not COMMIT.fullmatch(sha)
    ):
        say(f"The {BRANCH} branch's {PREVIEWS} isn't a folder that can be read.")
        return True
    previews = whole_tree(f"repos/{repo}/git/trees/{sha}")
    if previews is None:
        return True
    if any(entry.get("path") == f"pr-{pr}" for entry in previews):
        return True
    say(f"The {BRANCH} branch's {PREVIEWS} folder holds no preview of pull request {pr}.")
    return False


def plan(repo: str, args: argparse.Namespace) -> str:
    """What the run does, in the order the module's docstring gives."""
    if args.event not in (PULL_REQUEST, REVIEW):
        say("A CI run for another event than a pull request or a review is never published.")
        return NONE
    found = heads(repo, args.head)
    if found != args.pr:
        say(f"The commit isn't the head of pull request {args.pr} alone, so nothing is done.")
        return NONE
    changes = changes_the_site(repo, args.pr)
    if changes is None:
        return NONE
    if not changes:
        if not has_preview(repo, args.pr):
            say("The pull request changes nothing the site is built from, and has no preview to take away.")
            return NONE
        say("The pull request changes nothing the site is built from, so its preview is taken away.")
        return REMOVE
    if args.event == REVIEW:
        if go_ahead(repo, args.pr, args.head) != GO:
            say("No maintainer's go-ahead names the head, so nothing is published.")
            return NONE
    elif not behind_the_push(repo, args.pr, args.actor, args.triggering_actor):
        return NONE
    if not has_artifact(repo, args.run):
        return NONE
    say(f"The site CI built for pull request {args.pr} may be published.")
    return PUBLISH


def site_faults(folder: Path) -> list[str]:
    """Each of `check`'s rules the folder breaks, with counts and never a name. Nothing is followed."""
    try:
        top = folder.lstat()
    except OSError:
        return ["What was given isn't a folder: there is nothing there."]
    if not stat.S_ISDIR(top.st_mode):
        return ["What was given isn't a folder, read without following a link."]
    others = git_names = files = unread = 0
    size = 0
    waiting = [folder]
    while waiting and files <= MAX_FILES:
        try:
            with os.scandir(waiting.pop()) as entries:
                for entry in entries:
                    # Names git would read in a folder it stages, in any case.
                    if entry.name.lower().startswith(".git"):
                        git_names += 1
                    status = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(status.st_mode):
                        waiting.append(Path(entry.path))
                    elif stat.S_ISREG(status.st_mode):
                        files += 1
                        size += status.st_size
                    else:
                        others += 1
        except OSError:
            unread += 1
    faults = []
    if others:
        faults.append(
            f"{others} {'entry is' if others == 1 else 'entries are'} neither a regular file nor a folder."
        )
    if git_names:
        faults.append(f"{git_names} {'name begins' if git_names == 1 else 'names begin'} .git, in some case.")
    if unread:
        faults.append(f"{unread} {'folder' if unread == 1 else 'folders'} in it couldn't be read.")
    if files > MAX_FILES:
        faults.append(f"It holds more than {MAX_FILES} files.")
    if size > MAX_BYTES:
        faults.append(f"Its files come to {size} bytes, more than {MAX_BYTES} bytes.")
    try:
        index = (folder / INDEX).lstat()
    except OSError:
        index = None
    if index is None or not stat.S_ISREG(index.st_mode):
        faults.append(f"It has no regular file {INDEX} at its top.")
    if not faults:
        say(f"The site holds {files} files of {size} bytes in all, and nothing but files and folders.")
    return faults


def check(folder: Path) -> None:
    faults = site_faults(folder)
    if faults:
        raise UnfitSite("The built site isn't published: " + " ".join(faults))


def site_address(repo: str) -> str:
    """The Pages site's address, ending in `/`, as GitHub gives it."""
    try:
        answer = json.loads(gh(f"repos/{repo}/pages"))
    except ValueError as failed:
        raise NoSiteAddress(f"GitHub's answer about the Pages site isn't JSON: {failed}") from failed
    address = nested(answer, "html_url")
    if not isinstance(address, str) or not SITE_URL.fullmatch(address):
        raise NoSiteAddress("GitHub gave no Pages address of the shape expected, so no comment is written.")
    return address if address.endswith("/") else f"{address}/"


def comment(repo: str, args: argparse.Namespace) -> None:
    link = commit_link(server_url(), repo, args.head)
    if args.plan == PUBLISH:
        address = f"{site_address(repo)}{PREVIEWS}/pr-{args.pr}/"
        text = (
            f"A preview of this pull request's docs is at {address}, built for {link}. The page shows "
            "a minute or so after the preview is published. The preview goes when this pull request is "
            "merged, or at the next publish of the docs site after it closes."
        )
    else:
        assert args.plan == REMOVE, args.plan
        text = (
            f"The preview of this pull request's docs was taken away at {link}, because the pull request "
            "no longer changes the docs."
        )
    # Only a published preview makes a comment. A removal edits the one there is.
    write_comment(repo, args.pr, MARKER, text, create=args.plan == PUBLISH)


class Parser(preview_pr.Parser):
    prefix = MESSAGE_PREFIX


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(
        prog="docs_preview.py",
        description="Decide whether a CI run's docs are published as a preview, check them, and comment.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    plan_parser = commands.add_parser("plan", help="what the run does: publish, remove or none")
    plan_parser.add_argument("--event", required=True, help="the event that started CI's run")
    plan_parser.add_argument("--head", type=commit, required=True, help="CI's run's head commit, in full")
    plan_parser.add_argument(
        "--pr", type=pull_request, required=True, help="the pull request CI's run's record names"
    )
    plan_parser.add_argument("--run", type=run_id, required=True, help="CI's run's id")
    plan_parser.add_argument("--actor", required=True, help="who started CI's run")
    plan_parser.add_argument("--triggering-actor", required=True, help="who started that attempt")
    check_parser = commands.add_parser("check", help="whether a built site may be published")
    check_parser.add_argument("folder", type=Path, help="the folder the artifact was unpacked into")
    comment_parser = commands.add_parser("comment", help="write or edit the preview's comment")
    comment_parser.add_argument("--pr", type=pull_request, required=True)
    comment_parser.add_argument("--head", type=commit, required=True, help="the head commit, in full")
    comment_parser.add_argument(
        "--plan", choices=(PUBLISH, REMOVE), required=True, help="what `plan` printed"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command. A failure's message goes out through `say`, and exits 1. A usage error exits 2."""
    return run_command(dispatch, argv, say)


def dispatch(argv: Sequence[str] | None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check":
        check(args.folder)
        return 0
    repo = repository()
    if args.command == "plan":
        chosen = plan(repo, args)
        assert chosen in (PUBLISH, REMOVE, NONE), chosen
        print(f"plan={chosen}")
        if chosen != NONE:
            print(f"pr={args.pr}")
    else:
        assert args.command == "comment", args.command
        comment(repo, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
