"""`.github/workflows/preview.yml` runs from `main` and treats a pull request's tree as data.

The workflow reaches eleven Fly deploy tokens, and one of them can read a copy
of the whole live database. Anyone who can push a branch can open a pull
request, so nothing the branch holds may run on the runner or choose what runs
there. These tests are allow-lists: each says what one part of the workflow may
be, so that anything added to it fails until a test says it may be there.

The four jobs split the work by what each may hold:

    decide   no environment and no secret: asks GitHub what the run does
    slots    the eleven tokens: claims or releases a slot, never checks out the pull request,
             and records no deployment
    deploy   one slot's token: builds the pull request's tree as data, and records the deployment
    report   no secret: writes the comment

It runs on two events. `pull_request_target` is a pull request's own: opened, reopened, pushed to or
closed. `workflow_run` is CI's run being requested, and the workflow acts on it only when that run was
for a review, since a review's own run has the pull request's context, which the `preview` environment
refuses. From that event only the head commit is a lookup key for the script, and the pull request's
number names the concurrency group.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    evaluate,
    expressions,
    interpolated,
    jobs,
    load_script,
    load_workflow,
    secrets_named,
    steps,
    strings,
    text_of,
    triggers,
    truthy,
)

WORKFLOW = load_workflow("preview.yml")
JOBS = jobs(WORKFLOW)
FLY_PREVIEWS = load_script(REPO_ROOT / "infra" / "fly_previews.py")
PREVIEW_PR = load_script(REPO_ROOT / "infra" / "preview_pr.py")

CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP_FLYCTL = "superfly/flyctl-actions/setup-flyctl@ed8efb33836e8b2096c7fd3ba1c8afe303ebbff1"
# A pull request's event names its number and head. CI's run for a review names the head, which the
# script looks the pull request up by, and the number GitHub took the run to be for, which the script
# checks against the one it found.
PR = "${{ github.event.pull_request.number || github.event.workflow_run.pull_requests[0].number }}"
HEAD_SHA = "${{ github.event.pull_request.head.sha || github.event.workflow_run.head_sha }}"
ACTION = "${{ github.event_name == 'workflow_run' && 'review' || github.event.action }}"

# `main`, as the commit the run's workflow came from: the only code that runs.
CHECK_OUT_MAIN = {
    "name": "Check out main",
    "uses": CHECKOUT,
    "with": {
        "ref": "${{ github.sha }}",
        "path": "trusted",
        "sparse-checkout": "infra",
        "fetch-depth": 1,
        "persist-credentials": False,
    },
}
# The pull request's head commit, as files with no history and no credentials.
CHECK_OUT_THE_PULL_REQUEST = {
    "repository": "${{ github.repository }}",
    "ref": HEAD_SHA,
    "path": "pr",
    "persist-credentials": False,
    "fetch-depth": 1,
}
# The `run:` blocks that aren't one line running a script of `main`'s.
LINK_FLY = (
    "if ! command -v fly >/dev/null; then\n"
    '  mkdir -p "$RUNNER_TEMP/bin"\n'
    '  ln -sf "$(command -v flyctl)" "$RUNNER_TEMP/bin/fly"\n'
    '  echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH"\n'
    "fi\n"
)
WAKE = (
    "curl --fail --silent --show-error --max-time 60 --retry 2 --retry-delay 5 "
    '--output /dev/null "$URL/healthz"'
)
# Keeps the preview, by giving `kept`, only when it answers. One that doesn't is built again, so the step
# never fails.
KEEP = (
    "if curl --fail --silent --show-error --max-time 60 --retry 2 --retry-delay 5 "
    '--output /dev/null "$URL/healthz"; then\n'
    '  echo "kept=$SERVES" >> "$GITHUB_OUTPUT"\n'
    "else\n"
    '  echo "The preview didn\'t answer, so it is built again."\n'
    "fi\n"
)
# Asks `same-build` for two minutes at most, and writes one of two fixed lines itself, so nothing the
# script prints reaches `$GITHUB_OUTPUT`. A usage error, a crash, a hang or any other answer builds, and
# the step can't fail. `timeout` is in coreutils on GitHub's Ubuntu runners.
SAME = (
    'if answer="$(timeout -k 10 120 python3 trusted/infra/preview_pr.py same-build --pr "$PR" '
    '--serves "$SERVES" --head "$HEAD_SHA" --action "$ACTION" --attempt "$ATTEMPT")" '
    '&& [ "$answer" = "build=no" ]; then\n'
    '  echo "build=no" >> "$GITHUB_OUTPUT"\n'
    "else\n"
    '  echo "build=yes" >> "$GITHUB_OUTPUT"\n'
    "fi\n"
)
SLOT_TOKEN = "secrets[format('FLY_TOKEN_PREVIEW_{0}', needs.slots.outputs.slot)]"
STEP_KEYS = {"name", "id", "if", "uses", "with", "env", "run"}
# Every name a step's `env` may set. None that a shell or an interpreter reads, such as BASH_ENV.
STEP_ENV_NAMES = {
    "GH_TOKEN",
    "ACTION",
    "SENDER",
    "ACTOR",
    "AUTHOR",
    "HEAD_SHA",
    "PR",
    "URL",
    "PLAN",
    "SLOTS_RESULT",
    "DEPLOY_RESULT",
    "FULL",
    "FLY_SLOT_TOKEN",
    "SERVES",
    "KEPT",
    "ATTEMPT",
}
# A review's run is the owner's when they sent the review and started the attempt of CI's run. The
# workflow has to write this twice, since a job's `if` and the concurrency group can't share an expression.
OWNERS_REVIEW = (
    "github.event.workflow_run.actor.login == github.repository_owner"
    " && github.event.workflow_run.triggering_actor.login == github.repository_owner"
)
CONCURRENCY_GROUP = (
    "preview-${{ github.event.pull_request.number"
    " || (github.event.workflow_run.event == 'pull_request_review'"
    f" && {OWNERS_REVIEW}"
    " && github.event.workflow_run.pull_requests[0].number)"
    " || format('run-{0}', github.run_id) }}"
)
DECIDE_IF = (
    "(github.event_name == 'pull_request_target' && "
    "github.event.pull_request.head.repo.full_name == github.repository) || "
    "(github.event_name == 'workflow_run' && github.event.workflow_run.event == 'pull_request_review' && "
    f"{OWNERS_REVIEW} && "
    "github.event.workflow_run.pull_requests[0].number)"
)

# "Re-run failed jobs" keeps the first attempt's plan and doesn't ask `decide` who is behind it, and
# anyone with write access can press it. So the jobs after `decide` go on for a later attempt only
# when the repository's owner started it.
OWNERS_RE_RUN = "(github.run_attempt == 1 || github.triggering_actor == github.repository_owner)"

EXPECTED_JOBS: dict[str, dict[str, Any]] = {
    "decide": {
        "if": DECIDE_IF,
        "permissions": {"contents": "read", "pull-requests": "read"},
        "outputs": {"plan": "${{ steps.plan.outputs.plan }}"},
    },
    "slots": {
        "needs": "decide",
        "if": (
            "(needs.decide.outputs.plan == 'deploy' || needs.decide.outputs.plan == 'release') && "
            + OWNERS_RE_RUN
        ),
        "environment": {"name": "preview", "deployment": False},
        "permissions": {"contents": "read"},
        "env": {"PR": PR},
        "outputs": {
            "slot": "${{ steps.claim.outputs.slot }}",
            "url": "${{ steps.claim.outputs.url }}",
            "full": "${{ steps.claim.outputs.full }}",
            "kept": "${{ steps.keep.outputs.kept }}",
        },
    },
    "deploy": {
        "needs": ["decide", "slots"],
        # Not when `slots` kept the preview: GitHub would record a deployment for a build that didn't happen.
        "if": f"needs.slots.outputs.slot != '' && needs.slots.outputs.kept == '' && {OWNERS_RE_RUN}",
        "environment": {"name": "preview", "url": "${{ needs.slots.outputs.url }}"},
        "permissions": {"contents": "read"},
        "env": {"PR": PR, "HEAD_SHA": HEAD_SHA, "SLOT": "${{ needs.slots.outputs.slot }}"},
    },
    "report": {
        "needs": ["decide", "slots", "deploy"],
        # Not for a run the first job skipped: a fork's pull request, or CI's run for anything but a
        # review. Nor for someone else's re-run, which would write a comment about jobs that were
        # skipped for it.
        "if": "${{ !cancelled() && needs.decide.result != 'skipped' && " + OWNERS_RE_RUN + " }}",
        "permissions": {"contents": "read", "pull-requests": "write"},
        "env": {"PR": PR, "HEAD_SHA": HEAD_SHA},
    },
}
# What each job is besides the keys pinned above. Nothing else: no container, services or defaults.
COMMON_JOB_KEYS = {"name", "runs-on", "timeout-minutes", "steps"}

# A path under the pull request's checkout: `pr` as a whole word of a path, not `--pr`, `PR` or `pr-7`.
PR_PATH = re.compile(r"(?:^|[\s\"'=:/])pr(?=/|$|[\s\"'])")
# Every value of `github.` the workflow may read. A pull request's title, body and the like are not among
# them, nor anything else a person outside the repository can write.
GITHUB_CONTEXT = frozenset(
    {
        "github.event.action",
        "github.event.pull_request.head.repo.full_name",
        "github.event.pull_request.head.sha",
        "github.event.pull_request.number",
        "github.event.pull_request.user.login",
        "github.event.sender.login",
        # CI's run for a review: who sent it, who started the attempt, what it was for, its head commit and
        # the pull requests GitHub took it to be for. The script trusts the head alone, as a key.
        "github.event.workflow_run.actor.login",
        "github.event.workflow_run.event",
        "github.event.workflow_run.head_sha",
        "github.event.workflow_run.pull_requests",
        "github.event.workflow_run.triggering_actor.login",
        "github.event_name",
        "github.repository",
        # GitHub's own: the owner's login and the attempt's number, for who may run a run again.
        "github.repository_owner",
        "github.run_attempt",
        "github.run_id",
        "github.sha",
        "github.token",
        "github.triggering_actor",
    }
)
# Text an author chose. It may only be handed to `plan`, which never prints it. The head branch's name
# isn't read at all.
CHOSEN_BY_THEM = ("github.event.pull_request.user.login",)


def conditions(value: Any) -> list[str]:
    """Every `if:` in a value parsed from YAML, which is an expression with or without `${{ }}`."""
    if isinstance(value, dict):
        own = [value["if"]] if isinstance(value.get("if"), str) else []
        return own + [found for key, inner in value.items() if key != "if" for found in conditions(inner)]
    if isinstance(value, list):
        return [found for inner in value for found in conditions(inner)]
    return []


def every_expression() -> list[str]:
    return expressions(WORKFLOW) + conditions(WORKFLOW)


def without_steps(job: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in job.items() if key != "steps"}


def every_step() -> list[tuple[str, dict[str, Any]]]:
    return [(name, step) for name in JOBS for step in steps(WORKFLOW, name)]


def the_step(job: str, name: str) -> dict[str, Any]:
    (found,) = [step for step in steps(WORKFLOW, job) if step.get("name") == name]
    return found


def the_eleven_tokens() -> set[str]:
    """The token names the previews script reads, from its own settings."""
    settings = FLY_PREVIEWS.Settings.read()
    apps = [settings.db_app, *(settings.app(slot) for slot in settings.names())]
    return {settings.token_name(app) for app in apps}


# The workflow


def test_it_runs_on_four_actions_of_a_pull_request_and_on_ci_s_run_being_requested() -> None:
    """No `labeled`: the `preview` label is retired. `requested` doesn't fire on a re-run of CI."""
    assert triggers(WORKFLOW) == {
        "pull_request_target": {"types": ["opened", "reopened", "synchronize", "closed"]},
        "workflow_run": {"workflows": ["CI"], "types": ["requested"]},
    }


def test_the_workflow_it_follows_is_ci() -> None:
    assert load_workflow("ci.yml")["name"] == "CI"
    assert "pull_request_review" in triggers(load_workflow("ci.yml"))


def test_the_workflow_is_these_keys_and_grants_nothing() -> None:
    """No `env` or `defaults` that every step would carry."""
    assert set(WORKFLOW) - {"on", True} == {"name", "permissions", "concurrency", "jobs"}
    assert WORKFLOW["permissions"] == {}


def test_one_run_waits_for_each_pull_request_and_ci_s_other_runs_never_take_its_place() -> None:
    """GitHub runs one run of a group and keeps one waiting, and a newer run replaces the one waiting.

    A run for a pull request's event and one for the owner's review of it share a group, so the slot's
    claim is never made twice at once. CI's run for a push or a pull request, and its run for anyone
    else's review, do nothing here, so each has a group of its own and can't replace a waiting run. The
    newest run reads the pull request as GitHub has it.
    """
    assert WORKFLOW["concurrency"] == {"group": CONCURRENCY_GROUP, "cancel-in-progress": False}


# The jobs


def test_there_are_four_jobs() -> None:
    assert set(JOBS) == set(EXPECTED_JOBS)


def test_each_job_is_exactly_what_it_should_be() -> None:
    """Its condition, its permissions, its environment, its `env` and what it gives the jobs after it."""
    for name, expected in EXPECTED_JOBS.items():
        job = JOBS[name]
        assert set(job) == COMMON_JOB_KEYS | set(expected), name
        assert {key: job[key] for key in expected} == expected, name


def test_only_slots_and_deploy_use_the_environment_that_holds_the_tokens() -> None:
    assert [name for name, job in JOBS.items() if "environment" in job] == ["slots", "deploy"]


def test_only_a_deploy_records_a_deployment() -> None:
    """Claiming or releasing a slot isn't a deployment, so `slots` names the environment for its secrets
    with `deployment: false`, and the pull request's timeline lists only the deploy, once, with its address.

    The word `false` itself, once in the file. `EXPECTED_JOBS` can't pin that: the reader these tests use
    also takes `no` and `off` for false, and `0` equals it, and GitHub's reader may take none of them so.
    """
    text = (REPO_ROOT / ".github" / "workflows" / "preview.yml").read_text()
    assert re.findall(r"^ *deployment:.*$", text, re.MULTILINE) == ["      deployment: false"]
    assert JOBS["slots"]["environment"]["deployment"] is False
    assert "deployment" not in JOBS["deploy"]["environment"]


def test_each_job_has_a_time_limit() -> None:
    for name, job in JOBS.items():
        assert isinstance(job["timeout-minutes"], int), name
        assert job["runs-on"] == "ubuntu-24.04", name


# The steps


def test_a_step_has_no_keys_but_these() -> None:
    """No `working-directory`, `shell`, `continue-on-error` or anything else that changes how it runs."""
    for job, step in every_step():
        assert set(step) <= STEP_KEYS, (job, step.get("name"))
        assert "name" in step, job


def test_the_actions_used_are_exactly_these_two() -> None:
    assert {step["uses"] for _, step in every_step() if "uses" in step} == {CHECKOUT, SETUP_FLYCTL}


def test_flyctl_is_the_pinned_version() -> None:
    installs = [step for _, step in every_step() if step.get("uses") == SETUP_FLYCTL]
    assert installs
    assert all(step["with"] == {"version": "0.5.8"} for step in installs)


def test_every_run_is_a_script_of_main_s_or_one_of_four_fixed_blocks() -> None:
    # A flag's value is a variable the step's `env` sets, or the one folder `deploy` builds.
    value = r'(="\$[A-Z_]+"| "\$[A-Z_]+"| "\$GITHUB_WORKSPACE/pr")'
    one_line = re.compile(rf"python3 trusted/infra/[a-z_]+\.py [a-z][a-z-]*( --[a-z-]+{value}?)*")
    for job, step in every_step():
        run = step.get("run")
        if run is None or run in (LINK_FLY, WAKE, KEEP, SAME):
            continue
        assert one_line.fullmatch(run.removesuffix(' >> "$GITHUB_OUTPUT"')), (job, step["name"])


def test_the_fixed_blocks_are_where_they_belong() -> None:
    links = [job for job, step in every_step() if step.get("run") == LINK_FLY]
    wakes = [job for job, step in every_step() if step.get("run") == WAKE]
    keeps = [job for job, step in every_step() if step.get("run") == KEEP]
    assert links == ["slots", "deploy"]
    assert wakes == ["deploy"]
    assert keeps == ["slots"]
    assert [job for job, step in every_step() if step.get("run") == SAME] == ["slots"]


def test_every_step_env_sets_a_known_name_to_one_expression() -> None:
    allowed = STEP_ENV_NAMES | the_eleven_tokens()
    for job, step in every_step():
        for name, value in step.get("env", {}).items():
            assert name in allowed, (job, step["name"], name)
            assert re.fullmatch(r"\$\{\{ .+ \}\}", str(value)), (job, step["name"], name)


def test_each_script_the_workflow_runs_is_on_main() -> None:
    ran = {
        found
        for _, step in every_step()
        for found in re.findall(r"trusted/infra/([a-z_]+\.py)", step.get("run", ""))
    }
    assert ran == {"fly_previews.py", "preview_pr.py"}
    for script in ran:
        assert (REPO_ROOT / "infra" / script).is_file(), script


# Checkouts


def test_main_is_checked_out_without_credentials_first_in_every_job() -> None:
    for name in JOBS:
        assert steps(WORKFLOW, name)[0] == CHECK_OUT_MAIN, name
        mains = [step for step in steps(WORKFLOW, name) if step.get("with", {}).get("path") == "trusted"]
        assert mains == [CHECK_OUT_MAIN], name


def test_the_pull_request_is_checked_out_as_data_in_the_deploy_job_alone() -> None:
    found = [(job, step) for job, step in every_step() if step.get("with", {}).get("path") == "pr"]
    assert [job for job, _ in found] == ["deploy"]
    ((_, step),) = found
    assert step["uses"] == CHECKOUT
    assert step["with"] == CHECK_OUT_THE_PULL_REQUEST
    assert "if" not in step


def test_the_only_checkout_folders_are_trusted_and_pr() -> None:
    paths = {step["with"].get("path") for _, step in every_step() if step.get("uses") == CHECKOUT}
    assert paths == {"trusted", "pr"}


def test_no_checkout_is_told_to_take_a_fork_s_ref() -> None:
    assert not [text for text in strings(WORKFLOW) if "allow-unsafe-pr-checkout" in text]


# Secrets


def test_the_secrets_named_are_exactly_these() -> None:
    """Every expression that mentions secrets, with the job and step that hold it.

    The claim and the release hold the eleven tokens, and the deploy its slot's. `decide` and `report`
    hold none, nor does any job's own `env`, `outputs` or `environment`, nor any condition.
    """
    eleven = sorted(f"secrets.{name}" for name in the_eleven_tokens())
    found = [
        (job, step.get("name"), expression)
        for job, step in every_step()
        for expression in secrets_named(step)
    ]
    assert sorted(found) == sorted(
        [
            *[("slots", "Release the preview", token) for token in eleven],
            *[("slots", "Claim a slot", token) for token in eleven],
            ("deploy", "Deploy", SLOT_TOKEN),
        ]
    )
    for name, job in JOBS.items():
        assert secrets_named(without_steps(job)) == [], name
    assert not [condition for condition in conditions(WORKFLOW) if "secrets" in condition]


def test_the_claim_and_the_release_name_the_script_s_eleven_tokens() -> None:
    release, claim = the_step("slots", "Release the preview"), the_step("slots", "Claim a slot")
    expected = {name: f"${{{{ secrets.{name} }}}}" for name in the_eleven_tokens()}
    assert release["env"] == claim["env"] == expected


def test_the_claim_and_the_release_wait_for_their_plan() -> None:
    assert the_step("slots", "Release the preview")["if"] == "needs.decide.outputs.plan == 'release'"
    assert the_step("slots", "Claim a slot")["if"] == "needs.decide.outputs.plan == 'deploy'"


def test_the_deploy_holds_its_slot_s_token_under_the_one_name_the_script_reads() -> None:
    deploy = the_step("deploy", "Deploy")
    assert deploy["env"] == {FLY_PREVIEWS.SLOT_TOKEN: "${{ " + SLOT_TOKEN + " }}"}


# The pull request's tree


def test_only_the_deploy_job_names_the_pull_request_s_checkout() -> None:
    """As the checkout's path, and as the folder `deploy` builds. Nothing there is run, sourced or read."""
    for name, job in JOBS.items():
        if name != "deploy":
            assert [text for text in strings(job) if PR_PATH.search(text)] == [], name
    named = [text for text in strings(JOBS["deploy"]) if PR_PATH.search(text)]
    assert named == ["pr", the_step("deploy", "Deploy")["run"]]
    assert the_step("deploy", "Deploy")["run"].endswith('--source "$GITHUB_WORKSPACE/pr"')


# What the workflow reads from the event


def test_the_workflow_reads_nothing_from_github_but_what_it_needs() -> None:
    read = {found for inner in every_expression() for found in re.findall(r"github(?:\.[\w-]+)+", inner)}
    assert read <= GITHUB_CONTEXT, sorted(read - GITHUB_CONTEXT)


def test_text_a_pusher_chose_goes_to_the_plan_alone() -> None:
    plan_step = the_step("decide", "Decide what the run does")
    for value in CHOSEN_BY_THEM:
        holders = [text for text in strings(WORKFLOW) if value in text]
        assert holders == [f"${{{{ {value} }}}}"], value
        assert f"${{{{ {value} }}}}" in plan_step["env"].values()


def test_what_ci_s_run_names_goes_to_steps_through_env_alone() -> None:
    """The head commit, the number and the action are each one expression, held by a job's or a step's
    `env`, the deploy's checkout, the first job's condition and the group. None is in a shell line."""
    holders = {text for text in strings(WORKFLOW) if "workflow_run" in text}
    # The trigger's own name besides.
    assert holders == {"workflow_run", PR, HEAD_SHA, ACTION, DECIDE_IF, CONCURRENCY_GROUP}
    for job, step in every_step():
        assert "workflow_run" not in step.get("run", ""), (job, step["name"])


def test_only_a_deploy_or_a_release_reaches_the_tokens() -> None:
    """A wait for a go-ahead starts neither job that has the `preview` environment.

    The plan is only ever compared for equality, or handed whole to the comment.
    """
    holders = [text for text in strings(WORKFLOW) if "decide.outputs.plan" in text]
    compared = r"needs\.decide\.outputs\.plan == '([a-z]+)'"
    named = set(re.findall(compared, " ".join(holders)))
    assert named == {"deploy", "release"}
    assert named < set(PREVIEW_PR.PLANS)
    for text in holders:
        rest = re.sub(compared, "", text).replace("${{ needs.decide.outputs.plan }}", "")
        assert "outputs.plan" not in rest, text


# Strings spelled in two places


def test_every_address_a_claim_can_give_is_one_the_comment_accepts() -> None:
    settings = FLY_PREVIEWS.Settings.read()
    for slot in settings.names():
        assert PREVIEW_PR.PREVIEW_URL.fullmatch(f"https://{settings.app(slot)}.fly.dev"), slot


# Which run acts, and on what

REPOSITORY = "example/site"
OWNER = REPOSITORY.split("/")[0]
COMMIT = "a" * 40


def target(action: str = "synchronize", head_repo: str = REPOSITORY) -> dict[str, Any]:
    """The contexts of a `pull_request_target` run for pull request 7."""
    pull_request = {
        "number": 7,
        "head": {"sha": COMMIT, "repo": {"full_name": head_repo}},
        "user": {"login": "alice"},
    }
    event = {"action": action, "pull_request": pull_request, "sender": {"login": "alice"}}
    return {
        "github": {
            "event_name": "pull_request_target",
            "repository": REPOSITORY,
            "run_id": 900,
            "event": event,
        }
    }


def requested(
    for_event: str = "pull_request_review",
    numbers: tuple[int, ...] = (7,),
    by: str | None = OWNER,
    attempt_by: str | None = None,
    sender: str = "carol",
) -> dict[str, Any]:
    """The contexts of a `workflow_run` run for CI's run on `for_event`, which `by` started: for a
    review, whoever sent it. `attempt_by` started the attempt the event is for, and is `by` unless
    given. None for `by` is an event that names nobody. The event's sender is someone else again
    unless given, so a condition that reads the sender can't pass for one that reads who started
    the run."""
    run: dict[str, Any] = {
        "event": for_event,
        "head_sha": COMMIT,
        "pull_requests": [{"number": n} for n in numbers],
    }
    if by is not None:
        run["actor"] = {"login": by}
        run["triggering_actor"] = {"login": attempt_by or by}
    event = {"action": "requested", "workflow_run": run, "sender": {"login": sender}}
    return {
        "github": {
            "event_name": "workflow_run",
            "repository": REPOSITORY,
            "repository_owner": OWNER,
            "run_id": 900,
            "event": event,
        }
    }


# CI's runs as the workflow hears of them, each with whether it is for the owner's review of a pull
# request. Both tests below read this one list, so the group and the first job can't come to disagree:
# a run in a pull request's group that no job acts for could still replace a run that waits there.
CI_S_RUNS: list[tuple[str, dict[str, Any], bool]] = [
    ("the owner's review", requested(), True),
    ("the owner's, in capitals", requested(by="EXAMPLE"), True),
    ("a review of two", requested(numbers=(7, 8)), True),
    ("a review naming no pull request", requested(numbers=()), False),
    ("a stranger's review", requested(by="mallory"), False),
    ("a collaborator's review", requested(by="example-robot"), False),
    ("a login that starts as the owner's does", requested(by="example2"), False),
    ("a review naming nobody", requested(by=None), False),
    ("a stranger's, sent on by the owner", requested(by="mallory", sender=OWNER), False),
    ("a collaborator's attempt", requested(attempt_by="example-robot"), False),
    ("the owner's attempt of a stranger's", requested(by="mallory", attempt_by=OWNER), False),
    ("ci-s-run-for-a-pull-request", requested("pull_request"), False),
    ("ci-s-run-for-a-push", requested("push"), False),
]


@pytest.mark.parametrize(
    ("contexts", "group"),
    [
        pytest.param(target(), "preview-7", id="a push"),
        pytest.param(target("closed"), "preview-7", id="a closing"),
        *(
            pytest.param(contexts, "preview-7" if owners else "preview-run-900", id=name)
            for name, contexts, owners in CI_S_RUNS
        ),
    ],
)
def test_the_owner_s_review_shares_its_pull_request_s_group_and_every_other_run_has_its_own(
    contexts: dict[str, Any], group: str
) -> None:
    """Anyone may review a public pull request, and a newer run replaces the one that waits in a group.
    So only the owner's review joins the pull request's group, and nobody else's can take a waiting
    run's place. A wrong number puts the owner's review in another pull request's group, where it can
    replace a run that waits and then does nothing. A missing one gives it a group of its own."""
    assert interpolated(WORKFLOW["concurrency"]["group"], contexts) == group


@pytest.mark.parametrize(
    ("contexts", "acts"),
    [
        pytest.param(target(), True, id="a push"),
        pytest.param(target(head_repo="someone/fork"), False, id="a fork's push"),
        *(pytest.param(contexts, owners, id=name) for name, contexts, owners in CI_S_RUNS),
        pytest.param({"github": {"event_name": "workflow_dispatch", "event": {}}}, False, id="another event"),
    ],
)
def test_the_first_job_acts_on_a_pull_request_of_ours_and_on_ci_s_run_for_the_owner_s_review(
    contexts: dict[str, Any], acts: bool
) -> None:
    """A review by anyone but the owner runs no job, and nor does an attempt of CI's run that someone
    else started."""
    assert truthy(evaluate(JOBS["decide"]["if"], contexts)) is acts


@pytest.mark.parametrize(
    ("contexts", "values"),
    [
        pytest.param(target("opened"), {"ACTION": "opened", "PR": "7", "HEAD_SHA": COMMIT}, id="opened"),
        pytest.param(target(), {"ACTION": "synchronize", "PR": "7", "HEAD_SHA": COMMIT}, id="a push"),
        pytest.param(requested(), {"ACTION": "review", "PR": "7", "HEAD_SHA": COMMIT}, id="a review"),
    ],
)
def test_the_plan_is_given_the_action_the_number_and_the_head(
    contexts: dict[str, Any], values: dict[str, str]
) -> None:
    env = the_step("decide", "Decide what the run does")["env"]
    assert {name: text_of(evaluate(env[name], contexts)) for name in values} == values
    assert the_step("decide", "Decide what the run does")["run"] == (
        'python3 trusted/infra/preview_pr.py plan --action="$ACTION" --sender="$SENDER" '
        '--actor="$ACTOR" --author="$AUTHOR" --head="$HEAD_SHA" --pr="$PR" >> "$GITHUB_OUTPUT"'
    )


def test_every_job_names_the_same_pull_request_and_head() -> None:
    """Each job's `env` and the deploy's checkout read them the one way, for both events."""
    for name in ("slots", "deploy", "report"):
        assert JOBS[name]["env"]["PR"] == PR, name
    for name in ("deploy", "report"):
        assert JOBS[name]["env"]["HEAD_SHA"] == HEAD_SHA, name
    assert the_step("decide", "Decide what the run does")["env"]["ACTION"] == ACTION
    assert the_step("slots", SAME_BUILD["name"])["env"]["ACTION"] == ACTION
    assert the_step("report", "Write the comment")["env"]["ACTION"] == ACTION


# A push of documents alone keeps the preview


SAME_BUILD = {
    "name": "Ask whether the push leaves the build as it was",
    "id": "same",
    "if": "steps.claim.outputs.serves != ''",
    "env": {
        "GH_TOKEN": "${{ github.token }}",
        "SERVES": "${{ steps.claim.outputs.serves }}",
        "HEAD_SHA": HEAD_SHA,
        "ACTION": ACTION,
        # A later attempt of a review's run builds the head the slot already serves.
        "ATTEMPT": "${{ github.run_attempt }}",
    },
    "run": SAME,
}
KEEP_STEP = {
    "name": "Keep the preview if it answers",
    "id": "keep",
    # A skipped `same` gives no output, and `same` writes `build=no` only as its last act.
    "if": "steps.same.outputs.build == 'no'",
    "env": {"URL": "${{ steps.claim.outputs.url }}", "SERVES": "${{ steps.claim.outputs.serves }}"},
    "run": KEEP,
}


def test_the_slots_job_asks_whether_to_build_and_keeps_a_preview_that_answers_after_the_claim() -> None:
    """Only when the claim said what the slot serves. The comparison is with that, never the push's
    `before`, which a run that did nothing or failed leaves behind what is served."""
    names = [step["name"] for step in steps(WORKFLOW, "slots")]
    assert names[names.index("Claim a slot") :] == ["Claim a slot", SAME_BUILD["name"], KEEP_STEP["name"]]
    assert the_step("slots", SAME_BUILD["name"]) == SAME_BUILD
    assert the_step("slots", KEEP_STEP["name"]) == KEEP_STEP


def test_the_slots_job_is_given_nothing_new_but_the_workflow_s_own_token() -> None:
    """Its permissions and outputs are pinned in `EXPECTED_JOBS`. The workflow's token is in the one step
    that asks GitHub, and no step but the claim and the release holds a Fly token."""
    holders = [(job, step["name"]) for job, step in every_step() if "GH_TOKEN" in step.get("env", {})]
    assert holders == [
        ("decide", "Decide what the run does"),
        ("slots", SAME_BUILD["name"]),
        ("report", "Write the comment"),
    ]
    assert all(
        step["env"]["GH_TOKEN"] == "${{ github.token }}"
        for _, step in every_step()
        if "GH_TOKEN" in step.get("env", {})
    )
    assert JOBS["slots"]["permissions"] == {"contents": "read"}
    assert "environment" not in JOBS["decide"]
    assert secrets_named(JOBS["decide"]) == []


def test_a_kept_preview_records_no_deployment_and_is_reported() -> None:
    assert "needs.slots.outputs.kept == ''" in JOBS["deploy"]["if"]
    write = the_step("report", "Write the comment")
    assert write["env"]["KEPT"] == "${{ needs.slots.outputs.kept }}"
    assert write["run"].endswith('--full="$FULL" --url="$URL" --kept="$KEPT"')


def test_what_the_slot_serves_is_only_ever_compared_or_handed_on() -> None:
    """`serves` is a whole commit id `claim` checked. It goes to `same-build`, and to the step that keeps
    the preview, which gives it as `kept`."""
    holders = sorted(text for text in strings(WORKFLOW) if "outputs.serves" in text)
    assert holders == sorted(
        [
            SAME_BUILD["if"],
            SAME_BUILD["env"]["SERVES"],
            KEEP_STEP["env"]["SERVES"],
        ]
    )
    assert FLY_PREVIEWS.COMMIT.pattern == PREVIEW_PR.COMMIT.pattern


def test_the_same_step_writes_nothing_to_the_output_but_one_of_two_fixed_lines() -> None:
    lines = [line.strip() for line in SAME.splitlines() if "GITHUB_OUTPUT" in line]
    assert lines == ['echo "build=no" >> "$GITHUB_OUTPUT"', 'echo "build=yes" >> "$GITHUB_OUTPUT"']
    assert SAME.count("GITHUB_OUTPUT") == 2


# What the script prints and its status, and what the step then writes.
ANSWERS = [
    ("print('build=no')", 0, "build=no"),
    ("print('build=yes')", 0, "build=yes"),
    ("print('build=no'); raise SystemExit(1)", 1, "build=yes"),
    ("raise SystemExit(2)", 2, "build=yes"),
    ("raise RuntimeError('crash')", 1, "build=yes"),
    ("print('build=no'); print('kept=x')", 0, "build=yes"),
    ("print('kept=x\\nbuild=no')", 0, "build=yes"),
    ("print(' build=no')", 0, "build=yes"),
    ("pass", 0, "build=yes"),
    # Cut off at the limit after it had answered: `timeout` gives 124, and what was printed isn't trusted.
    ("print('build=no')", 124, "build=yes"),
]


@pytest.mark.parametrize(("program", "status", "written"), ANSWERS)
def test_the_same_step_builds_on_any_answer_but_a_plain_no_and_never_fails(
    tmp_path: Path, program: str, status: int, written: str
) -> None:
    """Run as GitHub runs a step, `bash -e`, with a stand-in for the script and one for `timeout`
    that runs its command, since macOS may have none. Told to, the stand-in ends with 124 afterwards,
    as `timeout` does for a command it cut off."""
    script = tmp_path / "work" / "trusted" / "infra" / "preview_pr.py"
    script.parent.mkdir(parents=True)
    script.write_text(f"import sys\nassert sys.argv[1] == 'same-build', sys.argv\n{program}\n")
    (tmp_path / "bin").mkdir()
    stand_in = tmp_path / "bin" / "timeout"
    # Called as `timeout -k 10 120 python3 ...`: the options and the limit are dropped.
    stand_in.write_text('#!/bin/bash\nshift 3\n"$@"\nstatus=$?\nexit "${CUT_OFF:-$status}"\n')
    stand_in.chmod(0o755)
    output = tmp_path / "output"
    environ = {
        "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "GITHUB_OUTPUT": str(output),
        "PR": "7",
        "SERVES": "5" * 40,
        "HEAD_SHA": "6" * 40,
        "ACTION": "synchronize",
        "ATTEMPT": "1",
    }
    if status == 124:
        environ["CUT_OFF"] = "124"

    done = subprocess.run(
        ["bash", "-e", "-c", SAME],
        cwd=script.parents[2],
        env=environ,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 0, (status, done.stderr)
    assert output.read_text() == f"{written}\n"
