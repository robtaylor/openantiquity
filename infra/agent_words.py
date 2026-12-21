"""The words of the fix run's comment on the issue, of the description of its pull request, and of the
brief's sections for a plan run and a build run.

`infra/agent_fix.py comment` posts what `comment_body` makes from the earlier jobs' results, and
`infra/agent_fix.py open` sends what `pull_request_body` makes as the description. Both quote the
agent's own words through `framed`, which escapes, defuses and cuts them. The names these share with
the rest of `agent_fix.py`, the label, the states `open` writes and the kind of run the gate decided,
are kept here too, so this module never imports `agent_fix.py`.

What the run fetched from the web is said from the hosts and the count `push` worked out from the
runner's record, never from the agent's words: `fetched_summary` makes what `push` hands on,
`handed_fetched` holds it to that shape again, and `fetched_line` says it, each host in a code span,
held to `HOST_NAME`, so none can become a link or a mention. A host shaped like a credential is counted
and never named, so it can't withhold the pull request or the comment.

`main`'s copies of four scripts beside this file give the rest: `agent_issue.py` the cleaning, the
defusing and the cutting, `agent_rules.py` the report's schema and the two skills, `agent_runner.py`
how a session ends, and `agent_fetch.py` the fetcher's record and caps. Nothing here starts a process.
Standard library only.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

# The copies beside this file are the ones imported, whatever the working folder holds.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_fetch
import agent_issue
import agent_rules
from agent_rules import (
    BASE_BRANCH,
    BUILD_HEADING,
    ENHANCEMENT,
    DOCS_NAV,
    FINISHED_OUTCOMES,
    FIXED_OUTCOME,
    OUTCOMES,
    PLAN,
    PLAN_OUTCOME,
    PLAN_HEADING,
    REPORT_SCHEMA,
    STOPPED,
    handoff_of,
    outcome_fits,
    work_branch,
)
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
# The notice in its place on a run that `workflow_dispatch` started, which no label did.
DISPATCHED_NOTICE = (
    "**An AI agent (Claude) wrote this comment, in a run started without the label to build this "
    "issue's plan, which has landed. It can be wrong. A maintainer reads its work before anything is "
    "done.**"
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
UNDECIDED = (
    "The run couldn't tell whether this issue's plan has landed, so no agent was started. The run failed, "
    f"so the owner is told. A maintainer can add the label `{LABEL}` again once the run has been looked at."
)
# The notice a plan's pull request opens with, which closes no issue.
PR_PLAN_NOTICE = (
    "**An AI agent (Claude) wrote this plan and this description, after a maintainer asked it to work on "
    "the issue the plan is for. It can be wrong. A maintainer reads it before it lands.**"
)
# What the comment on a plan run's pushed work says of the run, and of a finished plan.
PLAN_RUN = (
    f"The issue is labelled `{ENHANCEMENT}` and no plan for it had landed, so this was a plan run, which "
    "writes a plan and no code."
)
PLAN_NEXT = (
    "A maintainer reads the plan on its pull request. To have it changed, a maintainer writes on this issue "
    f"what to change and adds the label `{LABEL}` again, and the next run changes it on the same branch. "
    "Landing the plan's pull request is the approval, and starts the run that builds what the plan says. "
    f"After that, a maintainer adds the label `{LABEL}` only to have a build carry on."
)
# The environment variable that carries what the gate decided to every later job.
KIND_INPUT = "KIND"
# The environment `comment` reads, from the earlier jobs' results and outputs.
COMMENT_INPUTS = (
    KIND_INPUT,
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
    "PAST_DEADLINE",
    "FETCHED",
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


class UndecidedError(UndescribedError):
    """The gate didn't say what the run is, as when its step that decides failed, so no agent started."""


class StaleBranchError(UndescribedError):
    """The plan landed in `plan_pr`, but the issue's code branch, `branch`, holds work from before it, so
    no agent started."""

    def __init__(self, message: str, branch: str, plan_pr: int) -> None:
        super().__init__(message)
        self.branch = branch
        self.plan_pr = plan_pr


class UndescribedPullError(UndescribedError):
    """`open` gave a pull request's number or state that doesn't add up, so one may have been made from
    `branch`."""

    def __init__(self, message: str, branch: str) -> None:
        super().__init__(message)
        self.branch = branch


def one_line(text_: str, limit: int) -> str:
    """The text cleaned, its white space and line breaks collapsed to single spaces, and cut."""
    return " ".join(agent_issue.cleaned(text_).split())[:limit]


def pull_request_address(repo: str, number: int) -> str:
    return f"https://github.com/{repo}/pull/{number}"


def stale_words(repo: str, branch: str, plan_pr: int) -> str:
    """What the comment says when a build's code branch holds work from before the plan landed."""
    return (
        f"This issue's plan has landed, in {pull_request_address(repo, plan_pr)}, but the branch `{branch}` "
        f"holds work from before the plan, so no agent was started. To build the plan from `{BASE_BRANCH}`, "
        f"a maintainer deletes that branch and adds the label `{LABEL}` again. The run failed, so the owner "
        "is told."
    )


def handed_kind(error: type[Exception]) -> tuple[str, int | None]:
    """The kind of run the gate decided, and the plan's pull request for a build run, from `KIND`.
    Raises `error` for any value the gate doesn't write, so no job guesses what the run is."""
    found = agent_rules.kind_of(os.environ.get(KIND_INPUT, ""))
    if found is None:
        raise error("The kind of run the gate decided isn't one it writes, so the run is held to nothing.")
    return found


def plan_section() -> list[str]:
    """The brief's section for a plan run, outside the issue's frame as the deadline is."""
    return [
        f"## {PLAN_HEADING}",
        "",
        (
            f"The issue is labelled {ENHANCEMENT}, and no plan for it has landed on {BASE_BRANCH}, so this "
            "run writes the plan and no code. Follow this section in place of the steps for code in your "
            "instructions."
        ),
        "",
        (
            'Write the plan under docs/plans/, as the "Plan before code" section of CLAUDE.md asks, and a '
            "decision record with the status Proposed where the plan makes a choice. For a small feature "
            "the plan may be no more than an entry under ## Implementation status in the feature's area doc. "
            "You judge whether the feature is small. An area doc outside docs/, such as Hosting's, "
            "infra/README.md, can't be changed in a plan run, so a plan for such an area goes under "
            "docs/plans/."
        ),
        "",
        (
            f"Change nothing outside docs/, and nothing under it but Markdown files and {DOCS_NAV}: the work "
            "is refused otherwise. Call neither skill, since a plan changes no code. Run uv run "
            "docs/scripts/doctool.py lint and uv run docs/scripts/build-book.py --check, fix what they find, "
            "and commit. Then give the outcome plan, with a title for the plan's pull request."
        ),
        "",
    ]


def dispatched_head(number: int, mark: str) -> list[str]:
    """The start of a dispatched build's brief, which holds none of the issue's text, and the frame's two
    lines with nothing between them, so the prompt reads the sections after it as it reads any brief's."""
    assert type(number) is int and number > 0, "an issue has a number"
    return [
        f"# Issue {number}, whose plan has landed",
        "",
        (
            f"This run was started without the label, to build the plan for issue {number}, which has "
            f"landed on {BASE_BRANCH}. A maintainer read the plan and landed it. None of the issue's text is in "
            "this file: not its title, its body or its comments. So nothing lies between the two marked "
            "lines below."
        ),
        "",
        f"----- begin issue text {mark} -----",
        f"{agent_rules.ISSUE_TEXT_END} {mark} -----",
        "",
    ]


def build_section(plan_pr: int, landed: str | None = None) -> list[str]:
    """The brief's section for a build run, which names the plan's pull request, and for a dispatched
    run the commit it landed as."""
    assert type(plan_pr) is int and plan_pr > 0, "a plan's pull request has a number"
    assert landed is None or SHA.fullmatch(landed), "a plan landed as a commit"
    as_commit = f", as commit {landed}" if landed else ""
    return [
        f"## {BUILD_HEADING}",
        "",
        (
            f"The issue is labelled {ENHANCEMENT}, and its plan landed on {BASE_BRANCH} in pull request "
            f"{plan_pr}{as_commit}. Its commits are on {BASE_BRANCH}: git log origin/main shows them. Build what the "
            "plan says, following the steps in your instructions, and record in the plan where the "
            "implementation departs from it."
        ),
        "",
    ]


def handed_skills(given: str, error: type[Exception]) -> list[str]:
    """The skills that ran, as `push` handed them on. Raises `error` when they aren't said as `push`
    says them."""
    ran = agent_issue.parsed(given)
    if not agent_rules.skills_run_fits(ran):
        raise error("Which skills ran isn't said as `push` says it.")
    return ran


# --- what the run fetched ------------------------------------------------------------------------------

# The most hosts the comment and the pull request name. The rest are counted.
HOSTS_SHOWN = 10
# What `push` hands on: how many fetches the record is of, the first hosts a site answered from, and how
# many more there were.
FETCHED_FIELDS = ("fetches", "hosts", "more")
# A host as the front writes one, the pattern the fetcher's records are held to, so in a code span it is
# shown as it is.
HOST_NAME = agent_fetch.HOST_NAME
# The most hosts the records of a run can name: each of a fetch's requests can be to another host.
HOPS_MAX = agent_fetch.REDIRECTS_MAX + 1


def host_fits(host: object) -> bool:
    return isinstance(host, str) and len(host) <= agent_fetch.HOST_MAX and bool(HOST_NAME.fullmatch(host))


def nameable(host: str) -> bool:
    """Whether a host may be named in the comment: it fits `HOST_NAME` and isn't shaped like a credential.
    Any site can redirect to a name of the agent's choosing behind wildcard DNS, and a name the tripwire
    trips would withhold the pull request and the whole comment."""
    return host_fits(host) and agent_issue.tripwire(host) is None


def fetched_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """What `push` hands on of records that `agent_sandbox.fetched_fits`: the count of fetches, the first
    `HOSTS_SHOWN` hosts a site answered from that are `nameable`, and how many more answered, those left out
    for their shape among them."""
    hosts = agent_fetch.hosts_of(records)
    assert all(host_fits(host) for host in hosts), "a record a site answered holds a host's name"
    shown = [host for host in hosts if nameable(host)][:HOSTS_SHOWN]
    return {"fetches": agent_fetch.fetches_of(records), "hosts": shown, "more": len(hosts) - len(shown)}


def handed_fetched(given: str, error: type[Exception]) -> dict[str, Any] | None:
    """What the run fetched, as `push` handed it on: None for no record, as `null`, or what
    `fetched_summary` makes. Raises `error` for anything else."""
    if given == "null":
        return None
    found = agent_issue.parsed(given)

    def count(value: Any, most: int) -> bool:
        return type(value) is int and 0 <= value <= most

    fits = (
        isinstance(found, dict)
        and set(found) == set(FETCHED_FIELDS)
        and count(found["fetches"], agent_fetch.FETCHES_MAX)
        and isinstance(found["hosts"], list)
        and len(found["hosts"]) <= HOSTS_SHOWN
        and all(nameable(host) for host in found["hosts"])
        and len(set(found["hosts"])) == len(found["hosts"])
        and count(found["more"], agent_fetch.FETCHES_MAX * HOPS_MAX)
        and len(found["hosts"]) + found["more"] <= found["fetches"] * HOPS_MAX
    )
    if not fits:
        raise error("What the run fetched isn't said as `push` says it.")
    return found


def fetched_line(handed: dict[str, Any] | None) -> str:
    """The line on what the run fetched, from what `handed_fetched` read: none for no fetch. Each host is
    in a code span, which `HOST_NAME` keeps whole."""
    if handed is None:
        return "The run kept no record of what the agent fetched from the web, so none of it is listed here."
    count = handed["fetches"]
    if not count:
        return ""
    fetches = f"{count} fetch{'' if count == 1 else 'es'}"
    if not handed["hosts"] and handed["more"]:
        # Every host that answered was left out for its shape.
        unnamed = "which isn't" if handed["more"] == 1 else "which aren't"
        hosts = agent_issue.counted(handed["more"], "host")
        return f"The run's own record shows {fetches} from the web. {hosts} answered, {unnamed} named here."
    names = [f"`{host}`" for host in handed["hosts"]]
    if handed["more"]:
        names.append(agent_issue.counted(handed["more"], "other host"))
    if not names:
        answered = "it" if count == 1 else "any of them"
        return f"The run's own record shows {fetches} from the web, and no site answered {answered}."
    hosts = "The host that answered" if len(names) == 1 else "The hosts that answered"
    return f"The run's own record shows {fetches} from the web. {hosts}: {agent_rules.listed(names)}."


def with_fetched(opening: str, handed: dict[str, Any] | None) -> str:
    """`opening`, and the line on what the run fetched after it when there is one."""
    line = fetched_line(handed)
    return f"{opening}\n\n{line}" if line else opening


def pull_request_body(
    number: int,
    repo: str,
    report: dict[str, str],
    ran: list[str],
    kind: str,
    plan_pr: int | None,
    *,
    fetched: dict[str, Any] | None,
) -> str:
    """The pull request's description: the notice, the line that closes the issue, what the log says of
    the two skills, and the agent's summary, account of the review and first test, quoted, defused and
    cut as the comment's are. A build run's names the plan's pull request too.

    A plan's says it is part of the issue, closes nothing, and says nothing of the two skills, which a
    plan run doesn't call. A later run pushes to the pull request it finds open and never rewrites this,
    so it says it is of the run that opened it, and nothing in it can pass for a fact about a later head
    commit. What the run fetched follows, from `fetched`, as the comment says it."""
    assert type(number) is int, "the issue's number is a number, never text"
    assert (plan_pr is not None) == (kind == agent_rules.BUILD), "a build run alone has a plan's number"
    if kind == PLAN:
        opening = (
            f"This pull request is the plan for issue #{number}, and part of that issue's work. It leaves "
            "the issue open. Landing it starts the run that builds what the plan says. After that, a "
            f"maintainer adds the label `{LABEL}` to the issue only to have a build carry on.\n\n"
            f"{PR_OF_ITS_RUN}"
        )
        opening = with_fetched(opening, fetched)
        return framed(opening, report, "", repo, notice=PR_PLAN_NOTICE, cut_note=PR_CUT_NOTE)
    built = f"It builds the plan that landed in #{plan_pr}.\n\n" if plan_pr is not None else ""
    opening = with_fetched(f"Closes #{number}.\n\n{built}{PR_OF_ITS_RUN} {skills_lines(ran)}", fetched)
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


def look_first(branch: str) -> str:
    return f"Look for a pull request from `{branch}` before opening another."


def compare_link(repo: str, branch: str) -> str:
    return f"https://github.com/{repo}/compare/{BASE_BRANCH}...{branch}?expand=1"


def pushed_lines(number: int, report: dict[str, str], env: dict[str, str], branch: str) -> str:
    """What opens the comment on work pushed to `branch`, from `comment_body`'s inputs."""
    commit, commits, files, handed = (env[n] for n in ("COMMIT", "COMMITS", "FILES", "HANDOFF"))
    if env["BRANCH"] != branch or not SHA.fullmatch(commit):
        raise UndescribedError("The branch or the commit pushed isn't one this run pushes.")
    if not re.fullmatch(r"\d{1,6}", commits) or not re.fullmatch(r"\d{1,6}", files):
        raise UndescribedError("The counts of commits and files aren't counts.")
    if handed not in ("yes", "no"):
        raise UndescribedError("Whether the handoff is there isn't said.")
    what = (
        f"{agent_issue.counted(int(commits), 'commit')}, changing {agent_issue.counted(int(files), 'file')}, "
        f"to the branch `{branch}` at commit `{commit[:12]}`"
    )
    handoff = handoff_of(number)
    notes = (
        f"Its notes for the next run are in `{handoff}` on that branch."
        if handed == "yes"
        else f"No handoff is at `{handoff}` on that branch, so the next run starts from the commits alone."
    )
    if report["outcome"] == FIXED_OUTCOME:
        opening = f"The agent finished its work and pushed {what}."
    elif report["outcome"] == PLAN_OUTCOME:
        opening = f"The agent finished the plan and pushed {what}."
    elif report["outcome"] == "unfinished":
        # The agent says unfinished whether or not its deadline came. Only `push`'s reading of the
        # runner's own times names it.
        if env["PAST_DEADLINE"] not in ("yes", "no"):
            raise UndescribedError("Whether the deadline passed isn't said.")
        late = ", after its deadline had passed," if env["PAST_DEADLINE"] == "yes" else ","
        opening = f"The agent stopped before it finished{late} and pushed {what}. {notes} {AGAIN}"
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


def closing_lines(repo: str, report: dict[str, str], env: dict[str, str], branch: str) -> tuple[str, bool]:
    """The last part of the comment on work pushed to `branch`, and whether it turns the run red, looked
    up from `open`'s result, the state it wrote and whether it gave a number. Anything else can't be
    described."""
    link = f"A maintainer reads the diff before opening the pull request: {compare_link(repo, branch)}"
    look = look_first(branch)
    pr = env["PR_NUMBER"]
    given = "no" if not pr else "yes" if re.fullmatch(r"[1-9]\d{0,8}", pr) else "bad"
    address = pull_request_address(repo, int(pr)) if given == "yes" else ""
    other = (
        f"The run opened no pull request, because one is already open from this branch: {address}\n\n"
        "The run carries on only with a pull request the project's machine account opened onto `main`, and "
        "this isn't one. Its title and description are its opener's and not the agent's, so read them "
        "too: a description can close an issue when the pull request lands. Whoever opened it, CI and the "
        "preview wait for this push until the repository's owner sends a review of its new head commit that "
        "approves it or whose first line is `/preview`, so read its new commits first."
    )
    stopped = (
        "The run was stopped before it could say whether a pull request was opened, so look for one from "
        f"`{branch}` before opening another. The run failed, so the owner is told. {link}"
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
        raise UndescribedPullError("What the job that opens the pull request said doesn't add up.", branch)
    if found is None:
        raise UndescribedError("What the job that opens the pull request said doesn't add up.")
    if address and report["outcome"] not in FINISHED_OUTCOMES:
        raise UndescribedError("A pull request was given for work that doesn't open one.")
    return found


def comment_body(number: int, repo: str, notice: str = NOTICE) -> tuple[str, bool]:
    """The comment, opening with `notice`, and whether the run should show red once it is posted."""
    env = {name: os.environ.get(name, "") for name in COMMENT_INPUTS}
    if (stale := agent_rules.stale_of(env[KIND_INPUT])) is not None:
        branch = agent_rules.branch_of(number)
        raise StaleBranchError(f"{branch} holds work from before pull request {stale}.", branch, stale)
    kind, _ = handed_kind(UndecidedError)
    branch = work_branch(number, kind)
    if env["WITHHELD"]:
        return f"{notice}\n\n{WITHHELD}", True
    if reason := env["REFUSED"]:
        # This script's own words, but handed on by a job that held the agent's data: escaped as the
        # summary is.
        said = agent_issue.defused(escaped(one_line(reason, 500)), repo)
        words = f"The agent's work was checked before it was pushed, and refused: {said} Nothing was pushed."
        return f"{notice}\n\n{words}", True
    if env["STARTED"] == "no":
        words = (
            "The fix job failed before the agent started. Nothing was pushed. A maintainer can add the label "
            f"`{LABEL}` again once the run has been looked at."
        )
        return f"{notice}\n\n{words}", env["FIX_RESULT"] == "success"
    if env["PUSHED"] in ("yes", "no"):
        report = agent_issue.parsed(env["REPORT"])
        known = (*OUTCOMES, STOPPED)
        if not isinstance(report, dict) or set(report) != set(REPORT_SCHEMA["properties"]):
            raise UndescribedError("The report isn't one `push` gives.")
        if report["outcome"] not in known or not all(isinstance(v, str) for v in report.values()):
            raise UndescribedError("The report isn't one `push` gives.")
        stopped = report["outcome"] == STOPPED
        if not outcome_fits(report["outcome"], kind):
            raise UndescribedError("The report's outcome doesn't go with the kind of run the gate decided.")
        if env["ENDED"] not in ((LIMIT, ERROR) if stopped else (REPORTED,)):
            raise UndescribedError("How the session ended doesn't go with the report `push` gives.")
        # An error ends the session early, and the owner is told. The time limit is the run working as
        # designed.
        red = stopped and env["ENDED"] == ERROR
        # From the runner's record, as `push` handed it on, and never from the agent's words.
        fetched = handed_fetched(env["FETCHED"], UndescribedError)
        if env["PUSHED"] == "yes":
            ran = handed_skills(env["SKILLS_RUN"], UndescribedError)
            # A plan run calls neither skill, so its comment says what the run was in their place.
            if kind == PLAN:
                said = PLAN_RUN + (f" {PLAN_NEXT}" if report["outcome"] == PLAN_OUTCOME else "")
            else:
                said = skills_lines(ran)
            opening = with_fetched(f"{pushed_lines(number, report, env, branch)}\n\n{said}", fetched)
            closing, unopened = closing_lines(repo, report, env, branch)
            return framed(opening, report, closing, repo, notice=notice), red or unopened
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
        return framed(with_fetched(opening, fetched), report, closing, repo, notice=notice), red
    if env["FIX_RESULT"] == "cancelled":
        words = (
            f"This run was cancelled. Nothing was pushed. A maintainer can add the label `{LABEL}` again to "
            "try again."
        )
        return f"{notice}\n\n{words}", False
    fix, pushing = (RESULT_WORDS.get(env[name], "didn't run") for name in ("FIX_RESULT", "PUSH_RESULT"))
    words = (
        f"The run ended before the agent's work could be checked and pushed: the job that ran the agent "
        f"{fix}, and the job that pushes {pushing}. Nothing was pushed. A maintainer can add the label "
        f"`{LABEL}` again once the run has been looked at."
    )
    return f"{notice}\n\n{words}", env["FIX_RESULT"] == env["PUSH_RESULT"] == "success"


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


# --- the rebase after a push to main -----------------------------------------------------------------
# `agent_landed.py rebase` comments on an agent's pull request once for each head: the one it pushed, or
# the one it couldn't rebase. Each comment holds this script's words, commit ids and decision numbers
# alone, and nothing GitHub or the branch gave, so nothing in it needs escaping.

REBASE_NOTICE = (
    "**The workflow that runs after each push to `main` wrote this comment. No AI agent took part in it.**"
)
REBASE_REASON = (
    "This pull request conflicted with `main`, or added a decision record whose number `main` holds."
)
REBASE_NEXT = (
    "CI and the preview don't run on the new head until the owner's go-ahead review names it. An earlier "
    "review names a commit that is no longer the head."
)
# Why a pull request wasn't rebased, by the key `agent_landed.NotRebasedError` carries.
NOT_REBASED_WHY = {
    "git_files": (
        "a commit on the branch adds, changes or removes a `.gitattributes` or `.gitmodules` file, which "
        "would change how git reads the branch."
    ),
    "merge": (
        "the branch holds a merge commit. A rebase would drop the merge and replay what it merged, losing "
        "any change the merge itself made, so a branch with a merge is rebased by hand."
    ),
    "root": "the branch holds a commit with no parent, which a rebase would replay as it stands.",
    "stale": (
        "it is an issue's code branch with work from before the plan, which has since landed for that "
        "issue. Rebased onto `main`, the branch would hold the plan and read as a build of it, so a build "
        "would carry on from that work."
    ),
    "plan_unknown": (
        "it is an issue's code branch, and the workflow couldn't tell from GitHub whether the issue's plan "
        "has landed and whether the branch holds it."
    ),
    "link": "a commit on the branch adds a symbolic link.",
    "submodule": "a commit on the branch adds a submodule.",
    "history": "the branch shares no history with `main`.",
    "commits": "the branch has more commits than the workflow rebases.",
    "conflict": (
        "the rebase stopped on a conflict that keeping both sides' rows of the decision index doesn't settle."
    ),
    "renumber": "renumbering a decision record whose number `main` holds failed.",
    "checks": "`main`'s checks of the docs failed on the rebased branch. The run's log says what they found.",
    "push": "GitHub refused the push, which named the head the workflow had fetched.",
    "error": "something went wrong partway through. The run's log says what.",
}


def rebase_mark(head: str) -> str:
    """The hidden line that says which head a comment is about, so each head gets one."""
    assert SHA.fullmatch(head), "a head is a commit"
    return f"<!-- agent-landed: {head} -->"


def rebased_comment(head: str, base: str, renamed: dict[str, str]) -> str:
    """The comment for a branch the workflow rebased and pushed, naming its new head and each decision
    number it changed."""
    assert SHA.fullmatch(head), "a head is a commit"
    assert SHA.fullmatch(base), "a base is a commit"
    assert all(re.fullmatch(r"[0-9]{4}", n) for pair in renamed.items() for n in pair), "numbers"
    said = f"{REBASE_REASON} So the branch was rebased onto `main` at {base}, and pushed."
    lines = [REBASE_NOTICE, "", f"{said} Its new head is {head}.", ""]
    if renamed:
        pairs = ", ".join(f"{old} is now {new}" for old, new in sorted(renamed.items()))
        lines += [
            (
                f"Decision records renumbered, since `main` holds their numbers: {pairs}. The words "
                '"Decision" and an old number were changed to match on the lines this branch added, and '
                "on no other line."
            ),
            "",
        ]
    lines += [REBASE_NEXT, "", rebase_mark(head), ""]
    return "\n".join(lines)


def not_rebased_comment(head: str, why: str) -> str:
    """The comment for a pull request the workflow couldn't rebase, which it left as it was."""
    assert why in NOT_REBASED_WHY, "a reason of this script's own"
    said = (
        f"{REBASE_REASON} The workflow couldn't rebase its head, {head}, because "
        f"{NOT_REBASED_WHY[why]} The branch was left as it was. A maintainer rebases it by hand."
    )
    return "\n".join([REBASE_NOTICE, "", said, "", rebase_mark(head), ""])
