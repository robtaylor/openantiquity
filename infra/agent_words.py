"""The words of the fix run's comment on the issue and of the description of its pull request.

`infra/agent_fix.py comment` posts what `comment_body` makes from the earlier jobs' results, and
`infra/agent_fix.py open` sends what `pull_request_body` makes as the description. Both quote the
agent's own words through `framed`, which escapes, defuses and cuts them. The names these share with
the rest of `agent_fix.py`, the label and the states `open` writes, are kept here too, so this module
never imports `agent_fix.py`.

`main`'s copies of three scripts beside this file give the rest: `agent_issue.py` the cleaning, the
defusing and the cutting, `agent_rules.py` the report's schema and the two skills, and
`agent_runner.py` how a session ends. Nothing here starts a process. Standard library only.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# The copies beside this file are the ones imported, whatever the working folder holds.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_issue
import agent_rules
from agent_rules import BASE_BRANCH, OUTCOMES, REPORT_SCHEMA, STOPPED, branch_of, handoff_of
from agent_runner import ERROR, LIMIT, REPORTED, SHA

LABEL = "agent:fix"
assert LABEL in agent_issue.LABELS, "the gate and the brief must know the fix run's label"
# What `open` says of the pull request: opened by this run, found open as the run's own, found open but
# opened by another account or onto another base, or none, with no token.
OPENED, FOUND, OTHER, NONE = "opened", "found", "other", "none"
# Where no letter or digit comes before: GitHub links a `www.` after anything else. `escaped` breaks
# such a `www.`, and `agent_fix.NOTIFYING` refuses one in a commit message.
NO_WORD_BEFORE = r"(?<![A-Za-z0-9])"

# The notice every comment of the fix run opens with.
NOTICE = (
    "**An AI agent (Claude) wrote this comment, after a maintainer asked it to work on this issue. "
    "It can be wrong. A maintainer reads its work before anything is done.**"
)
WITHHELD = (
    "The agent's work was withheld, because its report or its commits held text shaped like a "
    "credential. Nothing was pushed. The run failed, so the owner is told."
)
UNDESCRIBED = (
    "The agent's work couldn't be described, because what the run handed over doesn't add up. "
    f"The run failed, so the owner is told. A maintainer can add the label `{LABEL}` again once the run "
    "has been looked at."
)
# The report's prose, the agent's own words, each with the line the comment and the pull request's body
# put before it. Each is cleaned, cut and quoted the same way.
PROSE = {
    "summary": "The agent's own words follow. Nothing has checked them.",
    "review": "The agent's own account of the review follows. Nothing has checked it.",
}
PR_OF_ITS_RUN = (
    "The rest of this description is of the run that opened this pull request. "
    "A later run says what it did in its comment on the issue."
)
# The notice the pull request's description opens with.
PR_NOTICE = (
    "**An AI agent (Claude) wrote this change and this description, after a maintainer asked it to work "
    "on the issue it closes. It can be wrong. A maintainer reads it before it lands.**"
)
# The note where the pull request's description cuts the agent's words.
PR_CUT_NOTE = "\n\n[The agent's words were cut here to fit in one description.]"
AGAIN = f"A maintainer can add the label `{LABEL}` again to carry on."
# The environment `comment` reads, from the earlier jobs' results and outputs.
COMMENT_INPUTS = (
    "FIX_RESULT",
    "PUSH_RESULT",
    "PUSHED",
    "STARTED",
    "BRANCH",
    "COMMIT",
    "COMMITS",
    "FILES",
    "HANDOFF",
    "REPORT",
    "ENDED",
    "SKILLS_RUN",
    "WITHHELD",
    "REFUSED",
    "OPEN_RESULT",
    "PR_NUMBER",
    "PR_STATE",
)
# What the comment says of a pull request `open` opened or found.
# CI's gate takes the repository's owner alone, and the previews a maintainer.
CI_AND_PREVIEW = (
    "CI runs on it once the repository's owner sends a review of its head commit that approves it or "
    "whose first line is `/preview`, and a preview of it is made once a maintainer sends such a review."
)
# How a job's result reads in a sentence.
RESULT_WORDS = {
    "success": "finished",
    "failure": "failed or ran out of time",
    "cancelled": "was cancelled",
    "skipped": "didn't run",
}


class UndescribedError(Exception):
    """What the earlier jobs handed over doesn't add up to a comment."""


class UndescribedPullError(UndescribedError):
    """`open` gave a pull request's number or state that doesn't add up, so one may have been made."""


def one_line(text_: str, limit: int) -> str:
    """The text cleaned, its white space and line breaks collapsed to single spaces, and cut."""
    return " ".join(agent_issue.cleaned(text_).split())[:limit]


def pull_request_address(repo: str, number: int) -> str:
    return f"https://github.com/{repo}/pull/{number}"


def handed_skills(given: str, error: type[Exception]) -> list[str]:
    """The skills that ran, as `push` handed them on. Raises `error` when they aren't said as `push`
    says them."""
    ran = agent_issue.parsed(given)
    if not agent_rules.skills_run_fits(ran):
        raise error("Which skills ran isn't said as `push` says it.")
    return ran


def pull_request_body(number: int, repo: str, report: dict[str, str], ran: list[str]) -> str:
    """The pull request's description: the notice, the line that closes the issue, what the log says of
    the two skills, and the agent's summary, account of the review and first test, quoted, defused and
    cut as the comment's are.

    A later run pushes to the pull request it finds open and never rewrites this, so it says it is of
    the run that opened it, and nothing in it can pass for a fact about a later head commit."""
    assert type(number) is int, "the issue's number is a number, never text"
    opening = f"Closes #{number}.\n\n{PR_OF_ITS_RUN} {skills_lines(ran)}"
    return framed(opening, report, "", repo, notice=PR_NOTICE, cut_note=PR_CUT_NOTE)


def skills_lines(ran: list[str]) -> str:
    """Whether the work was simplified and reviewed, from the skills the log shows ran, and never from
    the agent's words."""
    return " ".join(
        f"The work was {done}: the session's log shows a run of `/{skill}`."
        if skill in ran
        else f"The work wasn't {done}: the session's log shows no run of `/{skill}`."
        for done, skill in zip(("simplified", "reviewed"), agent_rules.SKILLS, strict=True)
    )


def look_first(number: int) -> str:
    return f"Look for a pull request from `{branch_of(number)}` before opening another."


def compare_link(repo: str, number: int) -> str:
    return f"https://github.com/{repo}/compare/{BASE_BRANCH}...{branch_of(number)}?expand=1"


def pushed_lines(number: int, report: dict[str, str], env: dict[str, str]) -> str:
    """What opens the comment on pushed work, from `comment_body`'s inputs."""
    commit, commits, files, handed = (env[n] for n in ("COMMIT", "COMMITS", "FILES", "HANDOFF"))
    if env["BRANCH"] != branch_of(number) or not SHA.fullmatch(commit):
        raise UndescribedError("The branch or the commit pushed isn't one this run pushes.")
    if not re.fullmatch(r"\d{1,6}", commits) or not re.fullmatch(r"\d{1,6}", files):
        raise UndescribedError("The counts of commits and files aren't counts.")
    if handed not in ("yes", "no"):
        raise UndescribedError("Whether the handoff is there isn't said.")
    what = (
        f"{agent_issue.counted(int(commits), 'commit')}, changing {agent_issue.counted(int(files), 'file')}, "
        f"to the branch `{branch_of(number)}` at commit `{commit[:12]}`"
    )
    handoff = handoff_of(number)
    notes = (
        f"Its notes for the next run are in `{handoff}` on that branch."
        if handed == "yes"
        else f"No handoff is at `{handoff}` on that branch, so the next run starts from the commits alone."
    )
    if report["outcome"] == "fixed":
        opening = f"The agent finished its work and pushed {what}."
    elif report["outcome"] == "unfinished":
        opening = f"The agent reached its deadline before it finished, and pushed {what}. {notes} {AGAIN}"
    elif report["outcome"] == STOPPED and env["ENDED"] == LIMIT:
        opening = (
            "The agent's session reached the run's time limit before the agent gave its report. What the "
            f"agent had committed was pushed: {what}. {notes} {AGAIN}"
        )
    elif report["outcome"] == STOPPED:
        opening = (
            "The agent's session ended in an error before the agent gave its report. What the agent had "
            f"committed was pushed: {what}. {notes} The run failed, so the owner is told. {AGAIN}"
        )
    else:
        raise UndescribedError("Work was pushed for an outcome that pushes nothing.")
    return opening


def closing_lines(number: int, repo: str, report: dict[str, str], env: dict[str, str]) -> tuple[str, bool]:
    """The last part of the comment on pushed work, and whether it turns the run red, looked up from
    `open`'s result, the state it wrote and whether it gave a number. Anything else can't be described."""
    link = f"A maintainer reads the diff before opening the pull request: {compare_link(repo, number)}"
    look = look_first(number)
    pr = env["PR_NUMBER"]
    given = "no" if not pr else "yes" if re.fullmatch(r"[1-9]\d{0,8}", pr) else "bad"
    address = pull_request_address(repo, int(pr)) if given == "yes" else ""
    other = (
        f"The run opened no pull request, because one is already open from this branch: {address}\n\n"
        "The run carries on only with a pull request the project's machine account opened onto `main`, and "
        "this isn't one. Whoever opened it, CI and the preview wait for this push until the repository's "
        "owner sends a review of its new head commit that approves it or whose first line is `/preview`, "
        "so read its new commits first."
    )
    stopped = (
        "The run was stopped before it could say whether a pull request was opened, so look for one from "
        f"`{branch_of(number)}` before opening another. The run failed, so the owner is told. {link}"
    )
    table: dict[tuple[str, str, str], tuple[str, bool]] = {
        # `open` didn't run, for work that isn't finished, or ran with no token.
        ("skipped", "", "no"): (link, False),
        ("success", NONE, "no"): (link, False),
        ("success", OPENED, "yes"): (
            f"The run opened a pull request for it: {address}\n\n{CI_AND_PREVIEW}",
            False,
        ),
        (
            "success",
            FOUND,
            "yes",
        ): (f"The run's pull request for that branch was already open: {address}\n\n{CI_AND_PREVIEW}", False),
        ("success", OTHER, "yes"): (other, False),
        ("failure", "", "no"): (
            f"The pull request couldn't be opened. The run failed, so the owner is told. {look} {link}",
            True,
        ),
        ("cancelled", "", "no"): (stopped, True),
    }
    found = table.get((env["OPEN_RESULT"], env["PR_STATE"], given))
    if found is None and (pr or env["PR_STATE"]):
        raise UndescribedPullError("What the job that opens the pull request said doesn't add up.")
    if found is None:
        raise UndescribedError("What the job that opens the pull request said doesn't add up.")
    if address and report["outcome"] != "fixed":
        raise UndescribedError("A pull request was given for work that doesn't open one.")
    return found


def comment_body(number: int, repo: str) -> tuple[str, bool]:
    """The comment, and whether the run should show red once it is posted."""
    env = {name: os.environ.get(name, "") for name in COMMENT_INPUTS}
    if env["WITHHELD"]:
        return f"{NOTICE}\n\n{WITHHELD}", True
    if reason := env["REFUSED"]:
        # This script's own words, but handed on by a job that held the agent's data: escaped as the
        # summary is.
        said = agent_issue.defused(escaped(one_line(reason, 500)), repo)
        words = f"The agent's work was checked before it was pushed, and refused: {said} Nothing was pushed."
        return f"{NOTICE}\n\n{words}", True
    if env["STARTED"] == "no":
        words = (
            "The fix job failed before the agent started. Nothing was pushed. A maintainer can add the label "
            f"`{LABEL}` again once the run has been looked at."
        )
        return f"{NOTICE}\n\n{words}", env["FIX_RESULT"] == "success"
    if env["PUSHED"] in ("yes", "no"):
        report = agent_issue.parsed(env["REPORT"])
        known = (*OUTCOMES, STOPPED)
        if not isinstance(report, dict) or set(report) != set(REPORT_SCHEMA["properties"]):
            raise UndescribedError("The report isn't one `push` gives.")
        if report["outcome"] not in known or not all(isinstance(v, str) for v in report.values()):
            raise UndescribedError("The report isn't one `push` gives.")
        stopped = report["outcome"] == STOPPED
        if env["ENDED"] not in ((LIMIT, ERROR) if stopped else (REPORTED,)):
            raise UndescribedError("How the session ended doesn't go with the report `push` gives.")
        # An error ends the session early, and the owner is told. The time limit is the run working as
        # designed.
        red = stopped and env["ENDED"] == ERROR
        if env["PUSHED"] == "yes":
            ran = handed_skills(env["SKILLS_RUN"], UndescribedError)
            opening = f"{pushed_lines(number, report, env)}\n\n{skills_lines(ran)}"
            closing, unopened = closing_lines(number, repo, report, env)
            return framed(opening, report, closing, repo), red or unopened
        if report["outcome"] == "cannot_reproduce":
            opening = (
                "The agent couldn't make a test fail for the reason the issue gives, so it stopped. "
                "Nothing was pushed, and no branch was made or changed."
            )
            closing = ""
        elif stopped and env["ENDED"] == LIMIT:
            opening = (
                "The agent's session reached the run's time limit before the agent gave its report, and the "
                f"agent committed nothing. Nothing was pushed. A maintainer can add the label `{LABEL}` "
                "again to start over."
            )
            closing = ""
        elif stopped:
            # Claude Code started, but the session ended in an error before the agent gave its report,
            # and nothing was committed.
            opening = (
                "The agent's session ended without a report, and the agent committed nothing. Nothing was "
                f"pushed. The run failed, so the owner is told. A maintainer can add the label `{LABEL}` "
                "again once the run has been looked at."
            )
            closing = ""
        elif report["outcome"] == "needs_answer":
            opening = (
                "The agent needs an answer before it can go on. Nothing was pushed, and no branch was made "
                f"or changed. A maintainer can add the label `{LABEL}` again once it is answered."
            )
            closing = ""
        else:
            raise UndescribedError("Nothing was pushed for an outcome that pushes.")
        return framed(opening, report, closing, repo), red
    if env["FIX_RESULT"] == "cancelled":
        words = (
            f"This run was cancelled. Nothing was pushed. A maintainer can add the label `{LABEL}` again to "
            "try again."
        )
        return f"{NOTICE}\n\n{words}", False
    fix, pushing = (RESULT_WORDS.get(env[name], "didn't run") for name in ("FIX_RESULT", "PUSH_RESULT"))
    words = (
        f"The run ended before the agent's work could be checked and pushed: the job that ran the agent "
        f"{fix}, and the job that pushes {pushing}. Nothing was pushed. A maintainer can add the label "
        f"`{LABEL}` again once the run has been looked at."
    )
    return f"{NOTICE}\n\n{words}", env["FIX_RESULT"] == env["PUSH_RESULT"] == "success"


# Where `escaped` puts a zero-width space, as `agent_issue.defused` does for a mention: after every `@`,
# inside `://`, and before the digit of `#N` or `GH-N` and the dot of a `www.` that no letter or digit
# comes before.
UNLINKED = re.compile(
    r"(?<=@)|(?<=:)(?=//)|(?<=#)(?=\d)|(?i:(?<=gh-)(?=\d))|(?i:(?<=" + NO_WORD_BEFORE + r"www)(?=\.))"
)


def unlinked(text_: str) -> str:
    """The text with a zero-width space inside every `@`, `://`, `www.` that no letter or digit comes
    before, `#` before a digit and `GH-` before a digit, so GitHub makes no mention, address, email link
    or reference to an issue of this repository from them. Inside a code span it shows nothing."""
    return UNLINKED.sub("\u200b", text_)


def escaped(summary: str) -> str:
    """The summary with a backslash before every backslash, `[`, `]` and `<`, so no link, image,
    reference definition, autolink or HTML tag can form, and then `unlinked`."""
    return unlinked(re.sub(r"([\\\[\]<])", r"\\\1", summary))


def blockquote(text_: str) -> str:
    return "\n".join(f"> {line}" if line.strip() else ">" for line in text_.split("\n"))


def framed(
    opening: str,
    report: dict[str, str],
    closing: str,
    repo: str,
    notice: str = NOTICE,
    cut_note: str = agent_issue.CUT_NOTE,
) -> str:
    """The notice, the opening, the agent's summary and account of the review, each quoted under a line
    of its own and cut to fit, its first test, and the closing.

    The agent's words are quoted, so nothing in them can pass for this script's own lines. The summary
    and the account share the room left: each gets all it needs when both fit, and otherwise an even
    share, with what one doesn't need of its share going to the other. The test keeps its code span,
    with references broken by `unlinked` and not by backslashes, which a code span would show. The
    comment and the pull request's body are both made here, each with its own notice and note for a cut.
    """
    head = f"{notice}\n\n{opening}"
    test = agent_issue.defused(unlinked(report["first_test"].replace("`", "")), repo)
    tail = (f"\n\nThe test it wrote first: `{test}`" if test.strip() else "") + (
        f"\n\n---\n\n{closing}" if closing else ""
    )
    tail += "\n"
    parts = [
        (f"\n\n{lead}\n\n", agent_issue.defused(escaped(agent_issue.cleaned(report[field])), repo))
        for field, lead in PROSE.items()
        if report[field]
    ]
    budget = agent_issue.POSTED_MAX_BYTES - len((head + "".join(lead for lead, _ in parts) + tail).encode())
    assert budget > 2 * len(parts) * len(cut_note.encode()), "the agent's words must have room"
    rooms = shares([len(blockquote(words).encode()) for _, words in parts], budget)
    for (lead, words), room in zip(parts, rooms, strict=True):
        cut = agent_issue.fitted(words, lambda t, room=room: len(blockquote(t).encode()) <= room, cut_note)
        head += lead + blockquote(cut)
    return head + tail


def shares(sizes: list[int], budget: int) -> list[int]:
    """The room each of `sizes` gets in `budget`: all it needs when that fits in an even share of what
    is left, the smallest first, and that even share otherwise."""
    rooms = [0] * len(sizes)
    left = budget
    for done, at in enumerate(sorted(range(len(sizes)), key=lambda each: sizes[each])):
        rooms[at] = min(sizes[at], left // (len(sizes) - done))
        left -= rooms[at]
    return rooms
