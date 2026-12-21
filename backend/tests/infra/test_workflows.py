"""Wherever a workflow installs flyctl, it answers to `fly` as well.

The scripts in `infra/` run `fly`. The action that installs flyctl may install
only `flyctl`, and `template-check.yml` failed on its first run on GitHub with
"No such file or directory: 'fly'". So the step after every install links the
two names. The rule is tied to the install, not to the scripts a workflow runs
today, so a script added to a workflow later finds a `fly` already there.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.infra.support import (
    REPO_ROOT,
    WORKFLOW_FILES,
    event_only_gate,
    every_job,
    flag,
    install_stand_in,
    is_code,
    jobs,
    load_workflow,
    script_env,
    secrets_named,
    steps,
    triggers,
)

GITHUB_DIR = REPO_ROOT / ".github"
# The workflows, and any action of the repository's own, whose steps are written the same way.
WORKFLOWS = sorted(
    path
    for pattern in ("workflows/*.yml", "workflows/*.yaml", "actions/**/action.yml", "actions/**/action.yaml")
    for path in GITHUB_DIR.glob(pattern)
)

INSTALL = "superfly/flyctl-actions/setup-flyctl@"
LINK = 'ln -sf "$(command -v flyctl)" "$RUNNER_TEMP/bin/fly"'
ON_THE_PATH = 'echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH"'


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def installs(text: str) -> list[tuple[list[str], list[str]]]:
    """For each step that installs flyctl: its own lines, and those of the step after it in the same job.

    An install that ends its job is followed by no step, and gives an empty list.
    An install with no step around it isn't one this can read, and is left out:
    `install_lines` counts it all the same, and `faults` compares the two.
    """
    lines = text.splitlines()
    found: list[tuple[list[str], list[str]]] = []
    for at, line in enumerate(lines):
        if INSTALL not in line or not is_code(line):
            continue
        # The install's step starts at the nearest line above that opens a list item.
        start = next((i for i in range(at, -1, -1) if lines[i].lstrip().startswith("- ")), None)
        if start is None:
            continue
        indent = indent_of(lines[start])
        install = [lines[start]]
        following: list[str] = []
        steps_seen = 0
        for later in lines[start + 1 :]:
            if is_code(later) and indent_of(later) < indent:
                break  # the job has ended
            if is_code(later) and indent_of(later) == indent and later.lstrip().startswith("- "):
                steps_seen += 1
                if steps_seen == 2:
                    break
            (following if steps_seen else install).append(later)
        found.append((install, following))
    return found


def install_lines(text: str) -> int:
    """How many lines install flyctl, counted without reading the steps."""
    return len(re.findall(rf"^(?!\s*#).*{re.escape(INSTALL)}", text, flags=re.MULTILINE))


def keys_of(step: list[str]) -> set[str]:
    """The step's own keys, such as `name` and `run`. Lines of a script under `run: |` aren't keys."""
    if not step:
        return set()
    first = step[0].replace("- ", "  ", 1)
    depth = indent_of(first)
    own = [line for line in [first, *step[1:]] if is_code(line) and indent_of(line) == depth]
    return {line.strip().split(":", 1)[0] for line in own if ":" in line}


def unsure(step: list[str]) -> set[str]:
    """The keys that let a step be skipped, or fail without failing its job."""
    return keys_of(step) & {"if", "continue-on-error"}


def links_fly(step: list[str]) -> bool:
    """Whether the step links `fly` to flyctl, puts the link on the path, and can't be skipped."""
    body = "\n".join(step)
    return LINK in body and ON_THE_PATH in body and not unsure(step)


def faults(text: str) -> list[str]:
    """Each way one workflow's text breaks the rule. Empty when it keeps it."""
    found = installs(text)
    said: list[str] = []
    if len(found) != install_lines(text):
        said.append(
            f"it names the action that installs flyctl {install_lines(text)} times, "
            f"and {len(found)} of them could be read as a step"
        )
    for install, step in found:
        if unsure(install):
            said.append(f"it installs flyctl in a step with {sorted(unsure(install))} of its own")
        if not links_fly(step):
            said.append(
                "the step after it installs flyctl must hold these two lines, as 'Make flyctl answer to fly' "
                f"does in preview.yml, with no `if` or `continue-on-error`: {LINK} and {ON_THE_PATH}. "
                f"It got: {step[:1]}"
            )
    return said


INSTALL_STEP = "      - uses: superfly/flyctl-actions/setup-flyctl@abc # 1.6\n"
LINK_STEP = "      - name: Make flyctl answer to fly\n"
LINK_LINE = '            ln -sf "$(command -v flyctl)" "$RUNNER_TEMP/bin/fly"\n'
PATH_LINE = '            echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH"\n'
GOOD = f"""\
jobs:
  one:
    steps:
{INSTALL_STEP}        with:
          version: "0.5.8"

      # The script runs `fly`.
{LINK_STEP}        run: |
          if ! command -v fly >/dev/null; then
            mkdir -p "$RUNNER_TEMP/bin"
{LINK_LINE}{PATH_LINE}          fi

      - name: Use it
        run: fly version
"""


def changed(old: str, new: str) -> str:
    """GOOD with one passage replaced, which must be there once."""
    assert GOOD.count(old) == 1
    return GOOD.replace(old, new)


def test_an_install_followed_by_the_link_keeps_the_rule() -> None:
    ((install, step),) = installs(GOOD)
    assert install[0] == INSTALL_STEP.rstrip("\n")
    assert step[0] == LINK_STEP.rstrip("\n")
    assert "Use it" not in "\n".join(step)
    assert faults(GOOD) == []


def test_an_install_written_as_a_named_step_is_read() -> None:
    named = changed(INSTALL_STEP, "      - name: Install flyctl\n  " + INSTALL_STEP.replace("- ", "  ", 1))
    ((install, step),) = installs(named)
    assert install[0].strip() == "- name: Install flyctl"
    assert step[0] == LINK_STEP.rstrip("\n")
    assert faults(named) == []


def test_another_step_before_the_link_breaks_the_rule() -> None:
    late = changed("      # The script runs `fly`.\n", "      - name: Too soon\n        run: fly version\n\n")
    ((_, step),) = installs(late)
    assert step[0].strip() == "- name: Too soon"
    (fault,) = faults(late)
    assert "Too soon" in fault


@pytest.mark.parametrize("line", [LINK_LINE, PATH_LINE])
def test_a_link_step_without_either_of_its_two_lines_breaks_the_rule(line: str) -> None:
    half = changed(line, "")
    ((_, step),) = installs(half)
    assert step[0] == LINK_STEP.rstrip("\n")
    (fault,) = faults(half)
    assert "must hold these two lines" in fault
    assert LINK in fault
    assert ON_THE_PATH in fault


@pytest.mark.parametrize(
    "opening",
    [
        LINK_STEP + "        if: false\n",
        "      - if: false\n        name: Make flyctl answer to fly\n",
        LINK_STEP + "        continue-on-error: true\n",
    ],
)
def test_a_link_that_may_be_skipped_or_fail_unnoticed_breaks_the_rule(opening: str) -> None:
    sometimes = changed(LINK_STEP, opening)
    ((_, step),) = installs(sometimes)
    assert LINK in "\n".join(step)
    (fault,) = faults(sometimes)
    assert "with no `if` or `continue-on-error`" in fault


@pytest.mark.parametrize(
    ("key", "line"),
    [
        ("if", "        if: github.event_name == 'push'\n"),
        ("continue-on-error", "        continue-on-error: true\n"),
    ],
)
def test_an_install_that_may_be_skipped_or_fail_unnoticed_breaks_the_rule(key: str, line: str) -> None:
    sometimes = changed(INSTALL_STEP, INSTALL_STEP + line)
    (fault,) = faults(sometimes)
    assert f"installs flyctl in a step with ['{key}']" in fault


def test_a_script_line_that_starts_like_a_key_isnt_one() -> None:
    wordy = changed(PATH_LINE, PATH_LINE + "            if: true\n            continue-on-error: true\n")
    ((_, step),) = installs(wordy)
    assert keys_of(step) == {"name", "run"}
    assert faults(wordy) == []


def test_the_link_isnt_taken_from_the_next_job() -> None:
    two_jobs = f"""\
jobs:
  one:
    steps:
{INSTALL_STEP}  two:
    steps:
{LINK_STEP}        run: |
{LINK_LINE}{PATH_LINE}"""
    assert [step for _, step in installs(two_jobs)] == [[]]
    assert len(faults(two_jobs)) == 1


def test_an_install_in_a_comment_isnt_one() -> None:
    commented = """\
    steps:
      - name: Something else
        # uses: superfly/flyctl-actions/setup-flyctl@abc
        run: "true"
"""
    assert installs(commented) == []
    assert install_lines(commented) == 0
    assert faults(commented) == []


def test_an_install_outside_any_step_breaks_the_rule() -> None:
    loose = "run: curl -L https://example.invalid/superfly/flyctl-actions/setup-flyctl@abc\n"
    assert installs(loose) == []
    (fault,) = faults(loose)
    assert "1 times, and 0 of them" in fault


def test_some_workflow_installs_flyctl() -> None:
    assert any(installs(path.read_text()) for path in WORKFLOWS), (
        "no workflow installs flyctl by the action this test looks for: has its name changed?"
    )


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_every_install_of_flyctl_is_followed_by_the_step_that_links_fly(path: Path) -> None:
    assert faults(path.read_text()) == [], path.name


# Rules for every workflow


# An action pinned by a whole commit id, with the version that commit is as a comment.
PINNED = re.compile(r"\s*-?\s*uses:\s*[\w.-]+/[\w./-]+@[0-9a-f]{40} # v?[0-9]+(?:\.[0-9]+)*\s*")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_every_action_is_pinned_by_a_whole_commit_with_its_version_beside_it(path: Path) -> None:
    """A tag can be moved to other code. A commit id can't, and the comment says what it is."""
    text = path.read_text().splitlines()
    lines = [line for line in text if is_code(line) and re.match(r"\s*-?\s*uses:", line)]
    for line in lines:
        assert PINNED.fullmatch(line), line


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_no_run_block_holds_an_expression(path: Path) -> None:
    """A value from the event reaches a script through `env`, so it is never read as shell."""
    workflow = yaml.safe_load(path.read_text())
    for job in (workflow.get("jobs") or {}).values():
        for step in job.get("steps", []):
            assert "${{" not in str(step.get("run", "")), (path.name, step.get("name"))
    action_steps = (workflow.get("runs") or {}).get("steps", [])
    for step in action_steps:
        assert "${{" not in str(step.get("run", "")), (path.name, step.get("name"))


def test_production_asks_for_a_build_cache_of_its_own() -> None:
    """flyctl 0.5.8 uses `--depot-scope` only when Depot is on and Fly's pooled builder is off, and
    otherwise ignores it without a word. Both of those default to a choice made on Fly's side."""
    workflow = yaml.safe_load((GITHUB_DIR / "workflows" / "deploy.yml").read_text())
    runs = [str(step.get("run", "")) for job in workflow["jobs"].values() for step in job.get("steps", [])]
    (line,) = [run for run in runs if run.startswith("flyctl deploy")]
    assert {"--depot=true", "--builder-pool=false", "--depot-scope=app"} <= set(line.split())


# A job after a gate runs only on a run's first attempt. "Re-run failed jobs" doesn't run the gate
# again, so a job that needs it would run on the first attempt's answer.
FIRST_ATTEMPT = "github.run_attempt == 1"


def re_run_faults(workflow: dict[Any, Any]) -> list[str]:
    """Every job that needs `gate` and doesn't refuse a re-run itself, unless the gate decides from the
    event alone (`support.event_only_gate`): a re-run has the first attempt's event, so such a gate
    gives the same answer, and the jobs after it may run again."""
    every = workflow.get("jobs") or {}
    if "gate" in every and event_only_gate(every["gate"]):
        return []
    faults = []
    for name, job in every.items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        if "gate" in needs and FIRST_ATTEMPT not in job.get("if", ""):
            faults.append(name)
    return faults


def test_a_job_after_the_gate_without_the_first_attempt_check_is_a_fault() -> None:
    workflow = {
        "jobs": {
            "gate": {},
            "alone": {"needs": "gate", "if": "needs.gate.outputs.allowed == 'yes'"},
            "listed": {"needs": ["gate", "alone"]},
            "guarded": {"needs": "gate", "if": f"always() && {FIRST_ATTEMPT}"},
            "elsewhere": {"needs": "build"},
        }
    }
    assert re_run_faults(workflow) == ["alone", "listed"]


def test_jobs_after_a_gate_decided_by_the_event_alone_may_be_re_run() -> None:
    decided = {
        "steps": [{"run": "true"}],
        "outputs": {"run": "${{ github.event_name == 'push' && 'yes' || 'no' }}"},
    }
    asks = {"steps": [{"run": "python3 x.py"}], "outputs": decided["outputs"]}
    after = {"needs": "gate", "if": "needs.gate.outputs.run == 'yes'"}
    assert re_run_faults({"jobs": {"gate": decided, "after": after}}) == []
    assert re_run_faults({"jobs": {"gate": asks, "after": after}}) == ["after"]


def test_some_workflow_has_a_gate() -> None:
    gated = {
        path.name for path in WORKFLOWS if "gate" in (yaml.safe_load(path.read_text()).get("jobs") or {})
    }
    assert {"agent-look.yml", "agent-fix.yml"} <= gated


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_every_job_after_a_gate_refuses_a_re_run(path: Path) -> None:
    assert re_run_faults(yaml.safe_load(path.read_text())) == [], path.name


def test_each_deploy_token_is_given_to_its_own_job_alone() -> None:
    """The web app's token can't choose what runs beside Defra's login, and the jobs app's can't
    replace the site. Each job names one of them, by its plain name, and nothing above the jobs
    hands either to both."""
    workflow = load_workflow("deploy.yml")
    assert secrets_named({key: value for key, value in workflow.items() if key != "jobs"}) == []
    named = {name: set(secrets_named(job)) for name, job in jobs(workflow).items()}
    assert named == {"deploy": {"secrets.FLY_API_TOKEN"}, "jobs_app": {"secrets.FLY_API_TOKEN_JOBS"}}


def test_the_jobs_app_follows_the_site_and_its_steps_fit_inside_its_time_limit() -> None:
    workflow = load_workflow("deploy.yml")
    job = jobs(workflow)["jobs_app"]
    # The site's deploy runs the schema step, which the jobs of the same commit count on.
    assert job["needs"] == "deploy"
    by_job = [
        (step, word)
        for step in steps(workflow, "jobs_app")
        if "fly_jobs.py" in str(step.get("run", ""))
        for word in str(step["run"]).split()
        if word in {"build", "schedule"}
    ]
    assert [word for _, word in by_job] == ["build", "schedule"]
    (build, _), (schedule, _) = by_job
    # A step that runs out of time fails, and the last step then says how to finish by hand. A job
    # that runs out of time is cancelled, and may say nothing. So each long step has a limit of its
    # own, and together they end before the job's does.
    limits = [build["timeout-minutes"], schedule["timeout-minutes"]]
    assert sum(limits) + 5 <= job["timeout-minutes"]
    wait = flag(str(schedule["run"]).split(), "--wait-idle")
    assert len(wait) == 1
    # The wait ends, and the machine is moved, inside the step's own limit.
    assert int(wait[0]) + 180 <= schedule["timeout-minutes"] * 60
    last = steps(workflow, "jobs_app")[-1]
    assert last["if"] == "failure() || cancelled()"
    assert "fly_jobs.py" in last["run"]


RUN_COMMIT = "a" * 40
# Stands in for `curl`: notes what it was asked, prints the body it is given, and ends as it is told.
SITE = """#!/bin/sh
printf '%s\\n' "$*" >> "$SITE_LOG"
printf '%s' "$SITE_BODY"
exit "${SITE_STATUS:-0}"
"""


def serves_check() -> dict[str, Any]:
    """The step of the jobs app's job that asks the site which commit it serves."""
    named = [
        step
        for step in steps(load_workflow("deploy.yml"), "jobs_app")
        if "api/v1/meta" in str(step.get("run", ""))
    ]
    assert len(named) == 1
    return named[0]


def test_the_check_that_the_site_serves_the_commit_comes_first_and_can_t_be_passed_over() -> None:
    """A run again uses its own commit. After a later deploy, an old run's job run again would move
    the jobs app back behind the site. The site says which commit it serves, so the job asks first."""
    check = serves_check()
    # It holds no token, always runs, and a failure of it fails the job.
    assert not {"env", "if", "continue-on-error"} & check.keys()
    order = [str(step.get("run", "")) for step in steps(load_workflow("deploy.yml"), "jobs_app")]
    assert order.index(check["run"]) < min(i for i, text in enumerate(order) if "fly_jobs.py" in text)


@pytest.mark.parametrize(
    ("body", "curl_status", "passes", "says"),
    [
        (json.dumps({"app": {"commit": RUN_COMMIT, "name": "MARKER"}}), 0, True, ""),
        (json.dumps({"app": {"commit": "b" * 40, "name": "MARKER"}}), 0, False, "serves another commit"),
        # Whatever isn't a whole commit id is no answer, and isn't taken for a later deploy.
        (json.dumps({"app": {"commit": None, "name": "MARKER"}}), 0, False, "Couldn't read"),
        (json.dumps({"app": {"commit": RUN_COMMIT[:7], "name": "MARKER"}}), 0, False, "Couldn't read"),
        (json.dumps({"app": {"commit": RUN_COMMIT.upper(), "name": "MARKER"}}), 0, False, "Couldn't read"),
        (json.dumps({"app": {"commit": RUN_COMMIT + "\n::error::MARKER"}}), 0, False, "Couldn't read"),
        (json.dumps({"app": {"name": "MARKER"}}), 0, False, "Couldn't read"),
        (json.dumps({"app": "MARKER"}), 0, False, "Couldn't read"),
        ("<html>MARKER</html>", 0, False, "Couldn't read"),
        ("", 22, False, "Couldn't read"),
        # A body that curl gave before it failed isn't trusted.
        (json.dumps({"app": {"commit": RUN_COMMIT}})[:30], 18, False, "Couldn't read"),
    ],
)
def test_the_jobs_app_is_moved_only_while_the_site_serves_the_run_s_commit(
    tmp_path: Path, body: str, curl_status: int, passes: bool, says: str
) -> None:
    """The step's own shell, run as GitHub runs it, against a stand-in for the site."""
    bin_dir = tmp_path / "bin"
    install_stand_in(bin_dir, "curl", SITE)
    log = tmp_path / "asked"
    done = subprocess.run(
        ["bash", "-e", "-c", serves_check()["run"]],
        env=script_env(
            bin_dir, GITHUB_SHA=RUN_COMMIT, SITE_BODY=body, SITE_STATUS=str(curl_status), SITE_LOG=str(log)
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert "https://openantiquity.org/api/v1/meta" in log.read_text()
    assert (done.returncode == 0) is passes, done
    assert says in done.stdout
    # What the site answers is never printed: only this run's own two messages are.
    assert "MARKER" not in done.stdout + done.stderr
    own = ("::error::The site serves another commit", "::error::Couldn't read which commit")
    assert all(line.startswith(own) for line in done.stdout.splitlines()), done.stdout


def test_a_deploy_that_fails_after_the_site_is_live_says_the_jobs_app_was_left() -> None:
    """A step after the deploy can fail with the site already on the commit. The jobs app's job is
    then skipped, and its own word on how to finish is never written."""
    deploy = steps(load_workflow("deploy.yml"), "deploy")
    ids = [step.get("id") for step in deploy]
    assert ids.count("site") == 1
    assert "flyctl deploy" in deploy[ids.index("site")]["run"]
    last = deploy[-1]
    assert last["if"] == "failure() && steps.site.outcome == 'success'"
    assert "GITHUB_STEP_SUMMARY" in last["run"]
    assert "jobs app" in last["run"]


# Anyone with write access can start a workflow that has `workflow_dispatch`, and can run again any run
# of any trigger: all of it, or one job alone on the other jobs' old outputs. A collaborator isn't a
# maintainer. So a job that is given an environment says in its own `if` who may start that attempt,
# and GitHub reads the `if` before it hands the environment over. `triggering_actor` is whoever
# started this attempt, where `actor` stays the person who started the first.
OWNER_STARTED = "github.triggering_actor == github.repository_owner"
OWNER_ONLY = {
    ("deploy.yml", "deploy"): f"github.ref == 'refs/heads/main' && {OWNER_STARTED}",
    ("deploy.yml", "jobs_app"): f"github.ref == 'refs/heads/main' && {OWNER_STARTED}",
    ("agent-lockdown-check.yml", "check"): OWNER_STARTED,
    (
        "template-check.yml",
        "check",
    ): f"{OWNER_STARTED} || (github.event_name == 'schedule' && {FIRST_ATTEMPT})",
}
# A workflow whose dispatch comes from the workflow's own token, which no person starts, so its jobs can't
# name the owner as the attempt's starter. Its gate goes on for a dispatch on `main` alone, from that
# token or the owner, by the condition given here, and every job after it runs on a first attempt alone.
# `test_agent_fix_workflow.py` pins the whole condition.
DISPATCHED_BY_A_WORKFLOW = {
    "agent-fix.yml": (
        "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main' "
        "&& (github.actor == 'github-actions[bot]' || github.actor == github.repository_owner)"
    ),
}
# Every job that is given an environment. A new one fails the test until someone who has read who can
# start it adds it here. The rule itself is a tripwire and no more: it looks for a guard against a later
# attempt, and it is the gate's part (`gate`, `decide`) to refuse a first one. Each of these has its
# exact condition pinned, here or in its own workflow's tests.
HELD = {
    ("agent-fix.yml", "fix"),
    ("agent-fix.yml", "open"),
    ("agent-look.yml", "look"),
    ("preview.yml", "slots"),
    ("preview.yml", "deploy"),
    *OWNER_ONLY,
}
# What starts a run today. Each has been read for who can fire it, and a new kind hasn't.
# `pull_request_review` is anyone's who may review, but it runs a pull request's own copy of the workflow
# in that pull request's context, as `pull_request` does, and CI's gate reads who sent the review.
# `workflow_run` is anyone's who can start a CI run, a stranger's review of a pull request included. It
# runs `main`'s copy of the workflow with its secrets, so `preview.yml` runs no job unless the owner
# sent the review and started the attempt, trusts only the head commit the event names, as a key to look
# a pull request up by, and has its plan read the reviews from GitHub. `docs-site.yml` runs on CI's run
# completing, with a token that can write `gh-pages` and comment, and no secret. Its `preview` job runs
# only for a run from a branch of this repository whose record names a pull request, and for a review's
# run only when the owner sent the review and started the attempt. Its plan counts the pull request only
# when GitHub lists it as the one open one into `main` with the run's head, asks GitHub who is behind a
# push or for a go-ahead naming the head, and only then fetches the run's artifact, as data that is
# checked and never run. Its `publish` job refuses a `workflow_run` run, whose ref is `main` too.
KNOWN_TRIGGERS = {
    "issues",
    "pull_request",
    "pull_request_review",
    "pull_request_target",
    "push",
    "schedule",
    "workflow_dispatch",
    "workflow_run",
}


def test_every_job_with_an_environment_says_who_may_start_it() -> None:
    held = [(file, name, job) for file, name, job, _ in every_job() if "environment" in job]
    assert {(file, name) for file, name, _ in held} == HELD, "a job has gained or lost an environment"
    for file, name, job in held:
        condition = job.get("if", "")
        if file in DISPATCHED_BY_A_WORKFLOW:
            assert FIRST_ATTEMPT in condition, (file, name)
            assert "needs.gate.outputs.allowed == 'yes'" in condition, (file, name)
            assert DISPATCHED_BY_A_WORKFLOW[file] in jobs(load_workflow(file))["gate"]["if"], file
        elif "workflow_dispatch" in triggers(load_workflow(file)):
            # Started by hand, a first attempt is anyone's with write access.
            assert OWNER_STARTED in condition, (file, name)
        else:
            assert OWNER_STARTED in condition or FIRST_ATTEMPT in condition, (file, name)
        if (file, name) in OWNER_ONLY:
            assert condition == OWNER_ONLY[(file, name)], (file, name)


# The jobs whose token may start a workflow. `agent-fix.yml` lets a dispatch from `github-actions[bot]`
# start a build, which runs a paid session, and the workflow's own token of any job holding
# `actions: write` dispatches as that bot. A job given it is added here once that is read.
# `agent-landed.yml`'s `dispatch` runs `main`'s script alone, reads only GitHub's own facts about the
# push and its pull requests, and dispatches `agent-fix.yml` for a plan a maintainer landed.
ACTIONS_WRITERS: set[tuple[str, str]] = {("agent-landed.yml", "dispatch")}


def grants_actions_write(permissions: Any) -> bool:
    """Whether a `permissions:` value lets the token start a workflow. None, no `permissions:` at either
    level, counts, since a repository's default token may."""
    if permissions is None or permissions == "write-all":
        return True
    return isinstance(permissions, dict) and permissions.get("actions") == "write"


def test_no_job_holds_actions_write_but_those_listed() -> None:
    holders = set()
    for path in WORKFLOW_FILES:
        workflow = yaml.safe_load(path.read_text())
        if "permissions" in workflow and grants_actions_write(workflow["permissions"]):
            holders.add((path.name, "(the workflow)"))
    holders |= {(file, name) for file, name, _, given in every_job() if grants_actions_write(given)}
    assert holders == ACTIONS_WRITERS, (
        "agent-fix.yml trusts a dispatch from github-actions[bot], so any job holding actions: write "
        f"can start a paid build session: {sorted(holders - ACTIONS_WRITERS)}"
    )


def test_no_workflow_starts_on_a_trigger_nobody_has_read() -> None:
    for path in WORKFLOW_FILES:
        found = triggers(load_workflow(path.name))
        names = {found} if isinstance(found, str) else set(found)
        assert names <= KNOWN_TRIGGERS, path.name


@pytest.mark.parametrize(
    "expression",
    [
        "secrets.fly_api_token_jobs",
        "SECRETS.FLY_API_TOKEN_JOBS",
        "secrets['FLY_API_TOKEN_JOBS']",
        "toJSON(Secrets)",
    ],
)
def test_a_secret_is_found_however_its_name_is_written(expression: str) -> None:
    """GitHub reads `secrets` without regard to case, so the shared reader must too."""
    assert secrets_named({"env": {"TOKEN": f"${{{{ {expression} }}}}"}}) == [expression]
