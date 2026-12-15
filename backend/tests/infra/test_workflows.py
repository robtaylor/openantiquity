"""Wherever a workflow installs flyctl, it answers to `fly` as well.

The scripts in `infra/` run `fly`. The action that installs flyctl may install
only `flyctl`, and `template-check.yml` failed on its first run on GitHub with
"No such file or directory: 'fly'". So the step after every install links the
two names. The rule is tied to the install, not to the scripts a workflow runs
today, so a script added to a workflow later finds a `fly` already there.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.infra.support import (
    REPO_ROOT,
    WORKFLOW_FILES,
    event_only_gate,
    every_job,
    is_code,
    load_workflow,
    secrets_named,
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


# Anyone with write access can start a workflow that has `workflow_dispatch`, and can run again any run
# of any trigger: all of it, or one job alone on the other jobs' old outputs. A collaborator isn't a
# maintainer. So a job that is given an environment says in its own `if` who may start that attempt,
# and GitHub reads the `if` before it hands the environment over. `triggering_actor` is whoever
# started this attempt, where `actor` stays the person who started the first.
OWNER_STARTED = "github.triggering_actor == github.repository_owner"
OWNER_ONLY = {
    ("deploy.yml", "deploy"): f"github.ref == 'refs/heads/main' && {OWNER_STARTED}",
    ("agent-lockdown-check.yml", "check"): OWNER_STARTED,
    (
        "template-check.yml",
        "check",
    ): f"{OWNER_STARTED} || (github.event_name == 'schedule' && {FIRST_ATTEMPT})",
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
KNOWN_TRIGGERS = {
    "issues",
    "pull_request",
    "pull_request_review",
    "pull_request_target",
    "push",
    "schedule",
    "workflow_dispatch",
}


def test_every_job_with_an_environment_says_who_may_start_it() -> None:
    held = [(file, name, job) for file, name, job, _ in every_job() if "environment" in job]
    assert {(file, name) for file, name, _ in held} == HELD, "a job has gained or lost an environment"
    for file, name, job in held:
        condition = job.get("if", "")
        if "workflow_dispatch" in triggers(load_workflow(file)):
            # Started by hand, a first attempt is anyone's with write access.
            assert OWNER_STARTED in condition, (file, name)
        else:
            assert OWNER_STARTED in condition or FIRST_ATTEMPT in condition, (file, name)
        if (file, name) in OWNER_ONLY:
            assert condition == OWNER_ONLY[(file, name)], (file, name)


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
