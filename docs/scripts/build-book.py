# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Build the docs as a browsable site with mdBook.

    uv run docs/scripts/build-book.py [--ref <branch or commit>] [--title <text>]
    uv run docs/scripts/build-book.py --check
    uv run docs/scripts/build-book.py --source <checkout> --out <folder> --ref <branch>

The site is docs/ and the root markdown files, laid out as they are in the
repo so the links between them hold. Nothing it makes is committed: the source
mdBook reads is assembled in .book/src and the site is written to .book/html
(book.toml names both).

The repo's markdown is written to be read on GitHub, and mdBook needs two
things it doesn't have:

  - a SUMMARY.md naming every page, which is also the site's sidebar. It is
    generated from docs/nav.toml, which gives the sidebar's parts in reading
    order. A directory named there brings every page in it, so a new decision
    or plan needs no entry anywhere.
  - somewhere for a link out of the site to go. A link to a directory is
    pointed at that directory's README.md when the site has it. Any other
    link to something the site doesn't hold (code, LICENSE, the JSON
    work-lists) is pointed at GitHub, at --ref.

The site holds the markdown pages and raster images under docs/, the root
documents in SITE_ROOT_DOCS, and the SVG the build renders for each diagram.
Other files under docs/ are linked on GitHub, where they can be read with
their history. An SVG from the source is left out, because a browser runs the
script one may hold.

Diagrams (Decision 0058). A diagram is a .d2 file under docs/ whose name
doesn't start with "_"; one that does is a shared piece that diagrams import.
A build renders each with d2 (https://d2lang.com) to <name>.svg beside where
the diagram is in mdBook's source, and a page shows it as an image with that
target. d2 reads copies of every .d2 and image under docs/, each read as a
page is, in a temporary folder, and is given --bundle=false: an icon or an
image is a file under docs/ named by a path relative to its diagram, which d2
embeds, and nothing is fetched. d2 is found on the PATH and run by its full
path with an environment of PATH and HOME alone, D2_SECONDS for each diagram,
and the ELK layout with ELK_FLAGS. It writes into a second temporary folder,
and an SVG reaches mdBook's source only once every diagram has rendered and
passed the check below. A diagram is one board: one with layers, scenarios
or steps, for which d2 writes a folder of SVGs, fails the build. A tree with
no diagram needs no d2.

The rendered SVG is the only SVG the site carries, because the build checks
it. Opened at its own address an SVG is a document, and a browser runs what
it holds. The check reads it with html.parser, as the built pages are read,
names of elements and attributes in lower case, and fails the build for an
SVG:

  - over MAX_FILE_BYTES, or not UTF-8;
  - with a script element, its name read without any prefix;
  - with an attribute whose name begins "on";
  - with an href or xlink:href that begins "javascript:" once its entities
    are decoded, its white space and control characters removed and its
    letters lowercased;
  - with an image element whose href or xlink:href isn't a data: address,
    such as an icon named by a web address, which d2 leaves as it is.

html.parser isn't a parser of SVG: the check is a guard on what d2 0.9.0 was
seen to write. d2 opens any file an import or an icon names by an absolute
path, or by enough ".." to leave the temporary folder, so the copies bound
what this script reads and not what d2 does.

The checks. --check runs all of them and needs no mdbook; CI runs it on every
pull request. A build runs them before mdBook does.

  - docs/nav.toml places every page of the site exactly once, and each title
    it gives, and each page's own title, is a line of printable text.
  - every name the build takes under docs/ is letters and digits of any
    script, "-", "_" and ".", and doesn't start with "." or "-". A name that
    starts with "." is skipped.
  - a file the site carries is at most 1 MB, docs/ holds at most 5,000 files
    and folders, hidden ones included, and no folder is more than 32 deep.
    Each fails at the first offender.
  - each link and image in a page, as doctool.py's regular expressions read
    it, leads to a fragment, a relative path, or an http, https or mailto
    address. This is an early warning for authors: mdBook's parser reads
    links these expressions miss.
  - outside code, a page holds no raw HTML: no "<" followed by a letter, "/",
    "!" or "?", except an autolink to an http, https or mailto address and a
    closed HTML comment.

After mdBook, every page must have been rendered, every address in the site
(href, src, srcset, action, formaction, xlink:href, poster) must be a
relative path, a fragment or an http, https or mailto address as a browser
reads it, and every relative link must lead to a file in the site, or the
build fails and removes the site it wrote. That check of the built pages is
the guarantee for links. Only a full build makes it; --check doesn't.

The raw HTML check is for authors, not the boundary against a hostile page.
It reads a page through doctool.py's mask of code, which isn't mdBook's
parser, so a page can be written that passes it and still puts HTML in the
site. Publishing a stranger's pages has to choose that boundary itself.

--source and --out. This is the one statement of their contract; the rest of
the script and book.toml point here.

--source names the tree whose documents are built, by default the checkout
this script is in. Its documents and docs/nav.toml are data and nothing more.
This script, book.toml, docs/scripts/site.css and mdBook's theme come from
this script's own checkout, so a book.toml or a theme/ folder in the source
has no effect. mdBook is run by its full path with an environment of PATH,
HOME and the settings this script gives it, so no MDBOOK_ setting from
outside reaches it. Those are where it reads and writes, and with --title the
site's title for this build, given as a JSON string because mdBook reads a
setting as JSON when it can. --title takes one line of at most MAX_TITLE
printable characters, and without it the title is book.toml's. mdBook itself
is found on the caller's PATH. Under the source the build reads only regular
files with one name: a symbolic link, a file with another hard link, or
anything else that is neither a regular file nor a folder, among what it
would copy fails the build and is named, and nothing is followed out of the
source.

--out names the folder mdBook's source and the site are written to, by
default .book/ in this script's checkout. It may not be a symbolic link, lie
inside another source, or hold the source, and it must be empty or carry the
marker file a build writes there. The marker must be a regular file with one
name, and is written without following a link. A build clears only the two
folders book.toml names under .book/, and neither may be a symbolic link.
"""

from __future__ import annotations

import argparse
import functools
import html
import json
import os
import re
import shutil
import stat
import string
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote

# The linter's reading of a markdown link and of code, and its lists of root
# documents and templates, so that the site and the lint agree about them.
# The site adds only the root documents in SITE_ROOT_DOCS that the linter's
# list lacks.
from doctool import (
    ROOT_DOCS,
    TEMPLATE_NAMES,
    apply_edits,
    code_mask,
    iter_link_targets,
    line_of,
    local_links,
    local_target,
    split_target,
)

# This script's own checkout: book.toml, the stylesheet and the default source.
REPO = Path(__file__).resolve().parents[2]
DOCS = Path("docs")
NAV = DOCS / "nav.toml"
# doctool.py is a copy of an upstream file, kept as upstream has it but for
# is_rendered_diagram and its one use, as the owner's tortok repository has
# them (Decision 0058). Its list of root documents has no SECURITY.md.
SITE_ROOT_DOCS = (*ROOT_DOCS, "SECURITY.md")
RASTER = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})
CARRIED = frozenset({".md"}) | RASTER
# What d2 may read beside a diagram: every .d2, shared pieces included, and
# every image under docs/, an SVG among them. None of it goes into the site.
DIAGRAM_INPUTS = frozenset({".d2", ".svg"}) | RASTER
MAX_FILE_BYTES = 1 << 20
MAX_FILES = 5000
MAX_DEPTH = 32
MAX_TITLE = 72
MAX_SHOWN = 50
# tortok's flags for ELK, whose default gaps leave a diagram mostly white
# space. d2's in-file config can't set them.
ELK_FLAGS = (
    "--elk-nodeNodeBetweenLayers=40",
    "--elk-edgeNodeBetweenLayers=20",
    "--elk-padding=[top=44,left=20,bottom=20,right=20]",
)
D2_SECONDS = 60
# How many lines of d2's own messages a failed render shows, and how much of
# an image's address a refusal shows.
D2_LINES = 10
MAX_ADDRESS_SHOWN = 100
# Written into --out by a build, so that a later one clears only a folder this
# script made.
MARKER = ".build-book"
WEB_SCHEMES = frozenset({"http", "https", "mailto"})
URL_ATTRIBUTES = frozenset({"href", "src", "srcset", "action", "formaction", "xlink:href", "poster"})
# What a browser strips from the start of an address: space and the C0 controls.
SPACE_AND_CONTROLS = "".join(chr(code) for code in range(0x21))
SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")
REF = re.compile(r"[A-Za-z0-9._/-]+")
TAG_START = re.compile(r"(?<!\\)<(?=[A-Za-z/!?])")
AUTOLINK = re.compile(r"<(?:https?|mailto):[^<>\s]*>", re.IGNORECASE)


class BuildError(Exception):
    """A reason the build stops. `problems` says what, one line each; `what` names the part at fault."""

    what = "the build"

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


class NavError(BuildError):
    """docs/nav.toml and the pages of the site don't agree."""

    what = "the sidebar"


class SourceError(BuildError):
    """Something under --source the build won't read or publish."""

    what = "the source"


class UsageError(BuildError):
    """An argument the build won't take."""

    what = "the arguments"


class DiagramError(BuildError):
    """A diagram that can't be rendered, or whose SVG the site won't carry."""

    what = "the diagrams"


@dataclass(frozen=True)
class Nav:
    """docs/nav.toml, every path repo-relative: the front page, each part's
    heading with the pages and directories under it, and the sidebar's own
    name for whichever pages and directories have one."""

    front: Path
    parts: list[tuple[str, list[Path]]]
    titles: dict[Path, str]


def classify(path: Path) -> tuple[str, int]:
    """What is at `path`, without following a symbolic link: 'file', 'dir',
    'link', 'other' or 'missing', with a file's size."""
    try:
        status = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return "missing", 0
    if stat.S_ISLNK(status.st_mode):
        return "link", 0
    if stat.S_ISDIR(status.st_mode):
        return "dir", 0
    if stat.S_ISREG(status.st_mode):
        return "file", status.st_size
    return "other", 0


def fit_name(name: str) -> bool:
    """A name the site takes: letters and digits of any script, '-', '_' and
    '.', not starting with '.' or '-'. A name that isn't UTF-8 holds a
    surrogate, which is neither."""
    return bool(name) and name[0] not in ".-" and all(c.isalnum() or c in "-_." for c in name)


def shown(path: Path) -> str:
    """A path as a message can print it, quoted when a name in it isn't fit."""
    text = path.as_posix()
    return text if all(fit_name(part) for part in path.parts) else ascii(text)


def read_regular(source: Path, rel: Path) -> bytes:
    """The bytes of the regular file at `rel` under `source`. The file itself
    is opened without following a symbolic link and checked once open, which
    a race can't fool; the folders above it were checked by `site_files`."""
    if rel.is_absolute() or ".." in rel.parts:
        raise SourceError([f"{shown(rel)} isn't a path inside the source"])
    try:
        fd = os.open(source / rel, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        kind, _ = classify(source / rel)
        what = "is a symbolic link" if kind == "link" else f"can't be opened: {error.strerror}"
        raise SourceError([f"{shown(rel)} {what}"]) from error
    status = os.fstat(fd)
    if not stat.S_ISREG(status.st_mode):
        os.close(fd)
        raise SourceError([f"{shown(rel)} isn't a regular file"])
    if status.st_nlink > 1:
        # Git can't store a hard link, so one here is a file planted from outside.
        os.close(fd)
        raise SourceError(
            [f"{shown(rel)} has another hard link; the build reads a file only through its one name"]
        )
    with os.fdopen(fd, "rb") as file:
        data = file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise SourceError([f"{shown(rel)} is over {MAX_FILE_BYTES} bytes"])
    return data


def read_text(source: Path, rel: Path) -> str:
    try:
        return read_regular(source, rel).decode("utf-8")
    except UnicodeDecodeError as error:
        raise SourceError([f"{shown(rel)} isn't UTF-8: {error}"]) from error


def read_nav(source: Path) -> Nav:
    try:
        data = tomllib.loads(read_text(source, NAV))
    except tomllib.TOMLDecodeError as error:
        raise NavError([f"{NAV} can't be read: {error}"]) from error

    def strings(value: object) -> bool:
        return isinstance(value, list) and all(isinstance(item, str) for item in value)

    problems = []
    front, parts, titles = data.get("front"), data.get("part"), data.get("titles", {})
    if not isinstance(front, str):
        problems.append(f"{NAV}: `front` must be the path of the front page")
    if not (
        isinstance(parts, list)
        and all(
            isinstance(p, dict) and isinstance(p.get("title"), str) and strings(p.get("entries"))
            for p in parts
        )
    ):
        problems.append(f"{NAV}: `part` must be [[part]] tables, each with a `title` and a list of `entries`")
    if not (isinstance(titles, dict) and all(isinstance(title, str) for title in titles.values())):
        problems.append(f"{NAV}: `titles` must be a table of path = title")
    if problems:
        raise NavError(problems)
    assert isinstance(front, str)
    assert isinstance(parts, list)
    assert isinstance(titles, dict)
    nav = Nav(
        front=Path(front),
        parts=[(part["title"], [Path(entry) for entry in part["entries"]]) for part in parts],
        titles={Path(path): title for path, title in titles.items()},
    )
    # Each becomes a line of SUMMARY.md, where a line break would start a
    # line of nav.toml's own making, naming any file it liked.
    named = [("a part", title) for title, _ in nav.parts] + [(p.as_posix(), t) for p, t in nav.titles.items()]
    unfit = [
        f"{NAV} gives {what} a title that isn't a line of printable text"
        for what, t in named
        if not t.isprintable()
    ]
    if unfit:
        raise NavError(unfit)
    return nav


def site_files(source: Path) -> list[Path]:
    """Repo-relative paths of everything the site is built from: the root
    docs, then what docs/ holds that the site carries, without its scripts,
    its scaffolding templates and nav.toml. nav.toml doesn't decide what is
    in the site, only its order. Raises SourceError naming every symbolic
    link, every name outside the safe set and everything that is neither a
    regular file nor a folder among what it takes, or at once on the first
    thing over a cap."""
    problems: list[str] = []
    files: list[Path] = []
    taken = 0

    def refuse(rel: Path, kind: str) -> None:
        if kind == "link":
            problems.append(f"{shown(rel)} is a symbolic link; the site's build follows none")
        elif kind == "other":
            problems.append(f"{shown(rel)} isn't a regular file")

    def take_file(rel: Path, size: int) -> None:
        if size > MAX_FILE_BYTES:
            raise SourceError([f"{shown(rel)} is over {MAX_FILE_BYTES} bytes"])
        files.append(rel)

    for name in SITE_ROOT_DOCS:
        rel = Path(name)
        kind, size = classify(source / rel)
        if kind == "file":
            take_file(rel, size)
        elif kind == "dir":
            problems.append(f"{name} is a folder, not a document")
        else:
            refuse(rel, kind)
    files.sort()

    def walk(rel: Path) -> None:
        nonlocal taken
        if len(rel.parts) > MAX_DEPTH:
            raise SourceError([f"{shown(rel)} is more than {MAX_DEPTH} folders deep"])
        for name in sorted(entry.name for entry in (source / rel).iterdir()):
            child = rel / name
            # Every name counts, those skipped or refused too, so the cap bounds the work.
            taken += 1
            if taken > MAX_FILES:
                raise SourceError(
                    [f"{shown(child)} is past the limit: docs/ holds more than {MAX_FILES} files and folders"]
                )
            # A hidden file (.gitkeep) isn't part of the site, and the
            # scripts, the templates and nav.toml are its scaffolding.
            if name.startswith(".") or child in (DOCS / "scripts", NAV):
                continue
            if not fit_name(name):
                problems.append(
                    f"{shown(child)}: a name the site takes is letters, digits, '-', '_' and '.', "
                    "and doesn't start with '.' or '-'"
                )
                continue
            kind, size = classify(source / child)
            if kind == "dir":
                walk(child)
            elif kind == "file":
                if name not in TEMPLATE_NAMES and child.suffix in CARRIED:
                    take_file(child, size)
            else:
                refuse(child, kind)

    kind, _ = classify(source / DOCS)
    if kind == "dir":
        walk(DOCS)
    elif kind == "missing":
        problems.append(f"{source} has no docs/ folder")
    else:
        refuse(DOCS, kind)
    if problems:
        raise SourceError(problems)
    return files


def diagram_sources(source: Path) -> tuple[list[Path], list[Path]]:
    """The diagrams under docs/, each a .d2 file whose name doesn't start
    with "_", and every file d2 may be given beside them: each .d2, shared
    pieces included, and each image. Repo-relative, in order. site_files has
    walked docs/ first and refused what it would, so this walk skips only
    what that one skips and reads no file."""
    found: list[Path] = []

    def walk(rel: Path) -> None:
        assert len(rel.parts) <= MAX_DEPTH, "site_files refuses a deeper tree"
        for name in sorted(entry.name for entry in (source / rel).iterdir()):
            child = rel / name
            if name.startswith(".") or child == DOCS / "scripts" or not fit_name(name):
                continue
            kind, _ = classify(source / child)
            if kind == "dir":
                walk(child)
            elif kind == "file" and child.suffix in DIAGRAM_INPUTS:
                found.append(child)

    if classify(source / DOCS)[0] == "dir":
        walk(DOCS)
    drawn = [rel for rel in found if rel.suffix == ".d2" and not rel.name.startswith("_")]
    return drawn, found


def unfit_target(target: str) -> str | None:
    """Why a page mustn't link to `target`, or None when it may. The target
    is read as a browser would read it, once its entities are decoded."""
    decoded = html.unescape(target)
    if not decoded or decoded.startswith("#"):
        return None
    if any(c.isspace() or not c.isprintable() for c in decoded) or "\\" in decoded:
        return "a link with a space, a control character or a backslash in its address"
    scheme = SCHEME.match(decoded)
    if decoded.startswith("/") or (scheme and scheme.group(1).lower() not in WEB_SCHEMES):
        return "a link that isn't relative, a fragment, or an http, https or mailto address"
    return None


def page_problems(page: Path, text: str) -> list[str]:
    """What a page holds that the site won't publish: a link to anything but a
    fragment, a relative path or a web address, and raw HTML outside code.
    This is a check for authors; see the module's docstring."""
    masked, _ = code_mask(text)
    problems = [
        f"{page}:{line_of(text, span.start)}: {why}: {span.text!r}"
        for span in iter_link_targets(text, masked)
        if (why := unfit_target(span.text))
    ]
    at = 0
    while found := TAG_START.search(masked, at):
        start = found.start()
        if masked.startswith("<!--", start) and not masked.startswith(("<!-->", "<!--->"), start):
            end = masked.find("-->", start + 4)
            if end == -1:
                problems.append(f"{page}:{line_of(text, start)}: raw HTML: an HTML comment that isn't closed")
                break
            at = end + 3
        elif autolink := AUTOLINK.match(masked, start):
            at = autolink.end()
        else:
            snippet = masked[start : start + 40].split("\n", 1)[0]
            problems.append(f"{page}:{line_of(text, start)}: raw HTML: {snippet!r}")
            at = start + 1
    return problems


def unfollowed_kind(source: Path, target: Path) -> str | None:
    """'blob' for a file under `source`, 'tree' for a folder, and None when
    there is nothing there, when the path leaves `source`, or when it goes
    through a symbolic link, which isn't followed."""
    if not target.is_relative_to(source):
        return None
    path, kind = source, "dir"
    for part in target.relative_to(source).parts:
        path /= part
        kind, _ = classify(path)
        if kind not in ("file", "dir"):
            return None
    return "tree" if kind == "dir" else "blob"


def rewrite_links(
    text: str,
    page: Path,
    staged: set[Path],
    source: Path,
    repo_url: str,
    ref: str,
    probe: Callable[[Path], str | None] | None = None,
) -> str:
    """Give each of a page's links that leaves the site somewhere to go.
    `page` is the page's repo-relative path in `source`, and `probe` says what
    a target is (`unfollowed_kind`). A link to nothing, or out of the source,
    is left as it is, and fails the build as a dead link once mdBook has run."""
    probe = probe or functools.partial(unfollowed_kind, source)
    edits = []
    for span, target in local_links(text, source / page.parent):
        kind = probe(target)
        if kind is None:
            continue
        rel = target.relative_to(source)
        if rel in staged:
            continue
        path, rest = split_target(span.text)
        if rel / "README.md" in staged:
            new = f"{path.rstrip('/')}/README.md{rest}"
        else:
            new = f"{repo_url}/{kind}/{ref}/{quote(rel.as_posix())}{rest}"
        edits.append((span.start, span.end, new))
    return apply_edits(text, edits)


def title_of(text: str, page: Path) -> str:
    """A page's first heading outside fenced code, or its file's name when it has none."""
    _, in_fence = code_mask(text)
    for line, fenced in zip(text.splitlines(), in_fence, strict=True):
        if not fenced and line.startswith("# "):
            return line[2:].strip() or page.stem
    return page.stem


# "Decision 0011 — ", "Spike — ", "Plan — " and the like, at the start of a
# title. \u2014 is an em dash and \u2013 an en dash.
KIND = re.compile(r"^(?:Decision\s+(\d{4})|Spike|Plan|Handoff)\s*[:\u2014\u2013-]\s+")
# Where a title's first clause ends: a spaced dash, a colon, a semicolon or an
# opening bracket. A plan's title gives its goal after a colon.
CLAUSE_END = re.compile(r"\s[\u2014\u2013]\s|[:;]\s|\s\(")
# A decision is a statement, and its title joins clauses with commas. A
# spike's is a question, whose commas are often a list's.
DECISION_CLAUSE_END = re.compile(rf"{CLAUSE_END.pattern}|,\s")


def short_title(title: str) -> str:
    """A title as the sidebar shows it under its directory's heading: without
    the kind of doc, which the heading already names, and only as far as its
    first dash, colon, semicolon or bracket, or a decision's first comma. A
    decision keeps its number. This is a guess at a shorter name, and a title
    in nav.toml overrules it."""
    kind = KIND.match(title)
    number = kind.group(1) if kind else None
    rest = title[kind.end() :] if kind else title.strip()
    first = (DECISION_CLAUSE_END if number else CLAUSE_END).split(rest, maxsplit=1)[0].strip() or rest
    return f"{number} {first}" if number else first


def capped(title: str) -> str:
    """A title of at most MAX_TITLE characters: a longer one is cut at its last
    space before that, and ends with an ellipsis."""
    if len(title) <= MAX_TITLE:
        return title
    head = title[:MAX_TITLE]
    cut = head.rsplit(" ", 1)[0] if " " in head else head[: MAX_TITLE - 1]
    return f"{cut.rstrip()}…"


def escaped(title: str) -> str:
    """A title as markdown text: every ASCII punctuation character escaped,
    so nothing in it can end its link or start another."""
    return "".join(f"\\{c}" if c in string.punctuation else c for c in title)


def sidebar(nav: Nav, titles: dict[Path, str]) -> str:
    """SUMMARY.md, which mdBook reads as the sidebar: nav.toml's parts in
    order. `titles` holds every page with its own title. Raises NavError
    unless nav.toml places every page exactly once and every title it gives
    is used."""
    pages = sorted(titles)
    # An internal check: site_files refuses these names, so none can come from a
    # source tree. A page's path is written into SUMMARY.md unescaped.
    unfit = [shown(page) for page in pages if not all(fit_name(part) for part in page.parts)]
    if unfit:
        raise NavError([f"{page} reached the sidebar with a name site_files refuses" for page in unfit])
    dirs = sorted({parent for page in pages for parent in page.parents} - {Path()})
    folders = set(dirs)
    pages_in: defaultdict[Path, list[Path]] = defaultdict(list)
    for page in pages:
        pages_in[page.parent].append(page)
    dirs_in: defaultdict[Path, list[Path]] = defaultdict(list)
    for folder in dirs:
        dirs_in[folder.parent].append(folder)
    placed: Counter[Path] = Counter()
    named: set[Path] = set()

    def link(path: Path, own: str) -> str:
        """A link to a page, under nav.toml's title for it or else `own`. For a
        directory it leads nowhere: a heading that folds what is under it."""
        named.add(path)
        if path in titles:
            placed[path] += 1
        name = nav.titles.get(path) or capped(own)
        return f"[{escaped(name)}]({path.as_posix() if path in titles else ''})"

    def directory(depth: int, path: Path) -> list[str]:
        """A directory's lines: its README.md, or a heading when it has none,
        then its other pages under their short titles, then its subdirectories."""
        indent = "  " * depth
        readme = path / "README.md"
        if readme in titles:
            lines = [f"{indent}- {link(readme, titles[readme])}"]
        else:
            lines = [f"{indent}- {link(path, path.name.replace('-', ' ').capitalize())}"]
        lines += [
            f"{indent}  - {link(page, short_title(titles[page]))}"
            for page in pages_in[path]
            if page != readme
        ]
        for sub in dirs_in[path]:
            lines += directory(depth + 1, sub)
        return lines

    problems = []
    lines = ["# Summary", ""]
    if nav.front in titles:
        lines.append(link(nav.front, titles[nav.front]))
    else:
        problems.append(f"{NAV} has {nav.front} as the front page, which isn't a page of the site")
    for part, entries in nav.parts:
        lines += ["", f"# {escaped(part)}", ""]
        for entry in entries:
            if entry in titles:
                lines.append(f"- {link(entry, titles[entry])}")
            elif entry in folders:
                lines += directory(0, entry)
            else:
                problems.append(
                    f"{NAV} names {entry}, which is neither a page of the site nor a directory of them"
                )

    problems += [
        f"{page} isn't in {NAV}: add it where a new reader should meet it"
        for page in pages
        if not placed[page]
    ]
    problems += [f"{page} is in {NAV} {count} times" for page, count in placed.items() if count > 1]
    problems += [
        f"{NAV} gives a title to {path}, which has no line in the sidebar"
        for path in sorted(nav.titles.keys() - named)
    ]
    if problems:
        raise NavError(problems)
    return "\n".join(lines) + "\n"


class Links(HTMLParser):
    """Collects the addresses in one HTML page, by attribute, with entities decoded."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found += [(name, value) for name, value in attrs if name in URL_ATTRIBUTES and value]


def addresses(attribute: str, value: str) -> list[str]:
    """The addresses an attribute holds: one, or each candidate of a srcset."""
    if attribute != "srcset":
        return [value]
    return [candidate.split()[0] for candidate in value.split(",") if candidate.strip()]


def unsafe_address(address: str) -> bool:
    """Whether a browser would read `address` as anything but a relative path, a
    fragment or an http, https or mailto address. It strips leading space and
    control characters, drops tabs and line breaks, and ignores case. A
    backslash anywhere is refused, because a browser reads it as a slash."""
    url = re.sub(r"[\t\n\r]", "", address.lstrip(SPACE_AND_CONTROLS))
    if "\\" in url or url.startswith("//"):
        return True
    scheme = SCHEME.match(url)
    return scheme is not None and scheme.group(1).lower() not in WEB_SCHEMES


def site_problems(site: Path, pages: list[Path]) -> list[str]:
    """What is wrong with a built site: a page that wasn't rendered, which
    mdBook doesn't report, an address that isn't a relative path, a fragment
    or a web address, and a relative link that leads to no file in it. This is
    the guarantee for links, which the Markdown check only warns of early."""
    problems = [f"not rendered: {page}" for page in pages if not (site / page.with_suffix(".html")).is_file()]
    for page in sorted(site.rglob("*.html")):
        parser = Links()
        parser.feed(page.read_text(encoding="utf-8"))
        where = page.relative_to(site)
        for attribute, value in parser.found:
            unsafe = [a for a in addresses(attribute, value) if unsafe_address(a)]
            problems += [f"unsafe address in {where}: {a if a.isprintable() else ascii(a)}" for a in unsafe]
        for link in (value for attribute, value in parser.found if attribute in ("href", "src")):
            target = local_target(link, page.parent)
            if target is None:
                continue
            inside = target.is_relative_to(site)
            if inside and target.is_dir():
                target /= "index.html"
            if not (inside and target.is_file()):
                problems.append(f"dead link in {where}: {link}")
    return problems


def fail(what: str, problems: list[str]) -> int:
    print(f"build-book: {len(problems)} problem(s) with {what}:", file=sys.stderr)
    print("\n".join(f"  {line}" for line in problems[:MAX_SHOWN]), file=sys.stderr)
    if len(problems) > MAX_SHOWN:
        print(f"  … and {len(problems) - MAX_SHOWN} more", file=sys.stderr)
    return 1


def output_folders(config: dict[str, Any], out: Path, source: Path) -> tuple[Path, Path]:
    """Where mdBook's source and the site go under `out`, named as book.toml
    names them under .book/. Raises UsageError when `out` is a folder this
    script mustn't clear or write to, as the module's docstring sets out."""
    names = []
    for setting in (config["book"]["src"], config["build"]["build-dir"]):
        rel = Path(setting)
        if rel.parent != Path(".book"):
            raise UsageError([f"book.toml puts {setting} outside .book/"])
        names.append(out / rel.name)
    src, site = names

    if out.is_relative_to(source) and (source != REPO or out != REPO / ".book"):
        raise UsageError([f"--out {out} is inside the source {source}, and a build writes nothing there"])
    if source.is_relative_to(out):
        raise UsageError([f"--out {out} holds the source {source}"])
    if out.exists() and not out.is_dir():
        raise UsageError([f"--out {out} isn't a folder"])
    marker, _ = classify(out / MARKER)
    if marker == "link":
        raise UsageError([f"{out / MARKER} is a symbolic link, and a build writes it"])
    if marker == "file" and (out / MARKER).lstat().st_nlink > 1:
        raise UsageError([f"{out / MARKER} has another hard link, and a build writes it"])
    if marker not in ("file", "missing"):
        raise UsageError([f"{out / MARKER} isn't a regular file"])
    if out.is_dir() and any(out.iterdir()) and marker != "file":
        raise UsageError([f"--out {out} isn't a folder this script made, and isn't empty"])
    for folder in (src, site):
        kind, _ = classify(folder)
        if kind == "link":
            raise UsageError([f"{folder} is a symbolic link, and a build clears it"])
        if kind not in ("dir", "missing"):
            raise UsageError([f"{folder} isn't a folder, and a build clears it"])
    return src, site


def child_env() -> dict[str, str]:
    """PATH and HOME from this process's environment, and nothing else."""
    env = {"PATH": os.environ.get("PATH", os.defpath)}
    if home := os.environ.get("HOME"):
        env["HOME"] = home
    return env


def mdbook_env(src: Path, site: Path, title: str | None = None) -> dict[str, str]:
    """mdBook's whole environment: no MDBOOK_ setting from outside reaches it.
    A title, when there is one, goes as a JSON string, so mdBook never reads it
    as a number, a list or a table."""
    env = child_env() | {"MDBOOK_BOOK__SRC": str(src), "MDBOOK_BUILD__BUILD_DIR": str(site)}
    if title is not None:
        assert not unfit_title(title), "the title was checked with the arguments"
        env["MDBOOK_BOOK__TITLE"] = json.dumps(title)
    return env


def squeezed(address: str) -> str:
    """An address with its white space and control characters taken out and
    its letters lowercased, as the check of an SVG compares it."""
    return "".join(c for c in address if c.isprintable() and not c.isspace()).lower()


class SvgCheck(HTMLParser):
    """What an SVG d2 wrote holds that the site won't carry, one reason each.
    The parser gives names of elements and attributes in lower case, and
    attribute values with their entities decoded."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = tag.rpartition(":")[2]
        if element == "script":
            self.found.append("holds a script element")
        for name, value in attrs:
            if name.startswith("on"):
                self.found.append(f"holds an attribute that handles an event: {name}")
            if name not in ("href", "xlink:href"):
                continue
            address = squeezed(value or "")
            if address.startswith("javascript:"):
                self.found.append("holds a javascript: address")
            elif element == "image" and not address.startswith("data:"):
                given = (value or "")[:MAX_ADDRESS_SHOWN]
                self.found.append(
                    f"has an image named by {given if given.isprintable() else ascii(given)}, which d2 "
                    "doesn't fetch: keep it as a file under docs/, named by a path relative to the diagram"
                )


def svg_problems(diagram: Path, data: bytes) -> list[str]:
    """Why the site won't carry the SVG d2 wrote for `diagram`, a line for
    each reason naming the diagram, or nothing when it may."""
    if len(data) > MAX_FILE_BYTES:
        return [f"{shown(diagram)}: the SVG d2 wrote is over {MAX_FILE_BYTES} bytes"]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [f"{shown(diagram)}: the SVG d2 wrote isn't UTF-8"]
    check = SvgCheck()
    check.feed(text)
    check.close()
    return [f"{shown(diagram)}: the SVG d2 wrote {why}" for why in check.found]


def run_d2(d2: str, copies: Path, rel: Path, svg: Path) -> str | None:
    """Render the diagram at `rel` among `copies` to `svg`, or say why not:
    one problem, with up to D2_LINES of d2's own messages beneath it,
    indented, and a count of any left out. d2's messages name its copies,
    which are shown by their path in the source."""
    shown_rel = shown(rel)
    try:
        done = subprocess.run(
            [d2, "--layout=elk", *ELK_FLAGS, "--bundle=false", str(rel), str(svg)],
            env=child_env(),
            cwd=copies,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=D2_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"{shown_rel} took more than {D2_SECONDS} seconds to render"
    if done.returncode == 0:
        if svg.is_file():
            return None
        if svg.with_suffix("").is_dir():
            # d2 writes <name>/index.svg and an SVG for each board in place of
            # <name>.svg when a diagram has layers, scenarios or steps.
            return (
                f"{shown_rel}: d2 wrote a folder of boards, not one SVG: "
                "a diagram is one board, without layers, scenarios or steps"
            )
        return f"{shown_rel}: d2 wrote no SVG"
    said = []
    for line in (done.stderr or "").splitlines():
        # The real name first: the other can be a part of it, as /var/… is of
        # /private/var/… on macOS, and taking that out first would leave the rest.
        for prefix in (f"{copies.resolve()}{os.sep}", f"{copies}{os.sep}"):
            line = line.replace(prefix, "")
        if line.strip():
            said.append(f"    d2: {line if line.isprintable() else ascii(line)}")
    left = len(said) - D2_LINES
    if left > 0:
        said[D2_LINES:] = [f"    … and {left} more line{'s' if left > 1 else ''} from d2"]
    return "\n".join([f"{shown_rel} didn't render: d2 exited {done.returncode}", *said])


def render_diagrams(source: Path, drawn: list[Path], inputs: list[Path], d2: str, src: Path) -> None:
    """Render each diagram in `drawn` with d2 and write its SVG into `src`
    beside where its source is in the tree. d2 reads copies of `inputs` in a
    temporary folder and writes into another, so a render never meets an SVG
    copied from the source and nothing is followed out of it. Each input is
    read as a page is, and one over MAX_FILE_BYTES fails the build whether or
    not a diagram uses it. Raises DiagramError naming every diagram that
    fails, and writes nothing into `src` unless every one rendered and
    passed svg_problems."""
    assert set(drawn) <= set(inputs), "every diagram is among what d2 is given"
    rendered: dict[Path, bytes] = {}
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="build-book-diagrams-") as work:
        copies, written = Path(work) / "copies", Path(work) / "rendered"
        for rel in inputs:
            data = read_regular(source, rel)
            (copies / rel).parent.mkdir(parents=True, exist_ok=True)
            (copies / rel).write_bytes(data)
        for rel in drawn:
            svg = written / rel.with_suffix(".svg")
            svg.parent.mkdir(parents=True, exist_ok=True)
            failed = run_d2(d2, copies, rel, svg)
            if failed:
                problems.append(failed)
                continue
            with svg.open("rb") as file:
                data = file.read(MAX_FILE_BYTES + 1)
            why = svg_problems(rel, data)
            if not why:
                rendered[rel.with_suffix(".svg")] = data
            problems += why
    if problems:
        raise DiagramError(problems)
    for rel, data in rendered.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_bytes(data)


@dataclass(frozen=True)
class Build:
    """What a build writes and with what: the folders under --out, mdBook's
    full path, the repository's address and the ref links out point at."""

    src: Path
    site: Path
    mdbook: str
    repo_url: str
    ref: str
    title: str | None = None
    # d2's full path, when there is a diagram to render.
    d2: str | None = None


def write_marker(out: Path) -> None:
    """Write the marker without following a link, and only into a file with one name."""
    try:
        fd = os.open(out / MARKER, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o644)
    except OSError as error:
        raise UsageError(
            [f"{out / MARKER} can't be written without following a link: {error.strerror}"]
        ) from error
    status = os.fstat(fd)
    if not stat.S_ISREG(status.st_mode) or status.st_nlink > 1:
        os.close(fd)
        raise UsageError([f"{out / MARKER} isn't a regular file with one name"])
    os.ftruncate(fd, 0)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write("Made by docs/scripts/build-book.py, which clears and rewrites what it built here.\n")


def build(
    how: Build,
    source: Path,
    files: list[Path],
    texts: dict[Path, str],
    summary: str,
    diagrams: tuple[list[Path], list[Path]],
) -> int:
    """Assemble mdBook's source, render the diagrams into it, run mdBook, and
    check the site. `texts` holds each page's text, read once, and `diagrams`
    what diagram_sources gave. A site that fails a check is removed."""
    drawn, inputs = diagrams
    out = how.src.parent
    out.mkdir(parents=True, exist_ok=True)
    write_marker(out)
    for folder in (how.src, how.site):
        shutil.rmtree(folder, ignore_errors=True)
    if drawn:
        assert how.d2 is not None, "run finds d2 when there is a diagram"
        render_diagrams(source, drawn, inputs, how.d2, how.src)

    # A diagram's SVG is among the paths the site holds before any link is
    # rewritten, so a link to one stays relative whatever lies beside its
    # source. It isn't among the files copied from the source.
    staged = set(files) | {rel.with_suffix(".svg") for rel in drawn}
    probe = functools.cache(functools.partial(unfollowed_kind, source))
    for rel in files:
        dest = how.src / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rel in texts:
            text = rewrite_links(texts[rel], rel, staged, source, how.repo_url, how.ref, probe)
            dest.write_text(text, encoding="utf-8")
        else:
            dest.write_bytes(read_regular(source, rel))
    (how.src / "SUMMARY.md").write_text(summary, encoding="utf-8")

    # The book's root is this script's checkout, so book.toml, site.css and any
    # theme are its own. Only where mdBook reads and writes moves to --out.
    env = mdbook_env(how.src, how.site, how.title)
    if subprocess.run([how.mdbook, "build", str(REPO)], env=env, cwd=REPO, check=False).returncode:
        shutil.rmtree(how.site, ignore_errors=True)
        return fail("mdbook", ["mdbook build failed; its own messages are above"])
    problems = site_problems(how.site, list(texts))
    if problems:
        shutil.rmtree(how.site, ignore_errors=True)
        return fail("the site", problems)
    print(f"build-book: {len(texts)} pages in {how.site}")
    return 0


def unfit_ref(ref: str) -> bool:
    return not REF.fullmatch(ref) or any(segment in ("", ".", "..") for segment in ref.split("/"))


def unfit_title(title: str) -> bool:
    """Whether a site's title isn't one line of at most MAX_TITLE printable
    characters with something in it. isprintable() refuses every control
    character, and the line and paragraph separators."""
    return not title.strip() or len(title) > MAX_TITLE or not title.isprintable()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the docs as a browsable site with mdBook.")
    parser.add_argument(
        "--ref",
        default="HEAD",
        help="the branch or commit that links out of the site point at (default: the default branch)",
    )
    parser.add_argument(
        "--title",
        help=f"the site's title for this build, one line of at most {MAX_TITLE} characters "
        "(default: book.toml's)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="only run the checks on the pages and docs/nav.toml; this needs no mdbook",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=REPO,
        help="the tree whose documents are built (default: the checkout this script is in)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO / ".book",
        help="where mdBook's source and the site are written (default: .book/ in this script's checkout)",
    )
    args = parser.parse_args(argv)
    try:
        return run(args)
    except BuildError as error:
        return fail(error.what, error.problems)


def run(args: argparse.Namespace) -> int:
    """The checks, then the build: arguments and --out first, mdBook last."""
    if unfit_ref(args.ref):
        raise UsageError(
            [f"--ref {args.ref!r} isn't a branch or commit name: letters, digits, '.', '_', '-', '/'"]
        )
    if args.title is not None and unfit_title(args.title):
        raise UsageError(
            [f"--title {args.title!r} isn't one line of at most {MAX_TITLE} printable characters"]
        )
    if args.out.is_symlink():
        raise UsageError([f"--out {args.out} is a symbolic link"])
    source = args.source.resolve()
    if not source.is_dir():
        raise UsageError([f"--source {args.source} isn't a folder"])
    config = tomllib.loads((REPO / "book.toml").read_text(encoding="utf-8"))
    folders = None if args.check else output_folders(config, args.out.resolve(), source)

    files = site_files(source)
    texts = {page: read_text(source, page) for page in files if page.suffix == ".md"}
    problems = [problem for page, text in texts.items() for problem in page_problems(page, text)]
    if problems:
        raise SourceError(problems)
    titles = {page: title_of(text, page) for page, text in texts.items()}
    unprintable = [page for page, title in titles.items() if not title.isprintable()]
    if unprintable:
        raise NavError([f"{page} has a title that isn't a line of printable text" for page in unprintable])
    summary = sidebar(read_nav(source), titles)
    if folders is None:
        print(f"build-book: {NAV} places all {len(texts)} pages, and they pass the checks")
        return 0

    found = shutil.which("mdbook")
    if found is None:
        print(
            "build-book: mdbook isn't installed (https://rust-lang.github.io/mdBook/guide/installation.html)",
            file=sys.stderr,
        )
        return 1
    diagrams = diagram_sources(source)
    d2 = shutil.which("d2") if diagrams[0] else None
    if diagrams[0] and d2 is None:
        raise DiagramError(
            [f"{shown(rel)} is a diagram, and d2 isn't installed (https://d2lang.com)" for rel in diagrams[0]]
        )
    src, site = folders
    repo_url = config["output"]["html"]["git-repository-url"].rstrip("/")
    how = Build(
        src=src,
        site=site,
        mdbook=str(Path(found).absolute()),
        repo_url=repo_url,
        ref=args.ref,
        title=args.title,
        d2=str(Path(d2).absolute()) if d2 else None,
    )
    return build(how, source, files, texts, summary, diagrams)


if __name__ == "__main__":
    sys.exit(main())
