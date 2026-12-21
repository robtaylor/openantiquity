"""`.github/workflows/agent-fix.yml` runs an agent that writes code for an issue in a sandbox systemd makes.

The repository is public and an issue's text is written by anyone. The agent
reads it and runs commands, so every command of its runs as the user `agent` in
a transient systemd unit, which the job checks with a probe before any step
names a secret. The job that runs it holds no token that can write and restores
no cache, and everything it hands on is data a later job checks on a fresh
runner.
These tests are allow-lists in the manner of `test_preview_workflow.py`: each
says what one part of the workflow may be, so anything added to it fails until
a test says it may be there.

    gate    contents: read, issues: read, pull-requests: read. The look run's gate, for
            `agent:fix`, or a dispatched build's, then what the run is, which every later job is
            held to
    fix     contents: read, issues: read, the `agent` environment and the API key
            in one step. Checks the sandbox, runs the session in it, packs
    push    contents: write. Checks the bundle as a stranger's and pushes it
    open    contents: read, the `agent-pr` environment and the machine account's token
            in one step. Opens the pull request for finished work as that account
    report  contents: read, issues: write. One comment, and the label comes off
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    WORKFLOWS_DIR,
    evaluate,
    expressions,
    interpolated,
    jobs,
    load_script,
    load_workflow,
    secrets_named,
    steps,
    strings,
    triggers,
)

NAME = "agent-fix.yml"
agent_issue = load_script(REPO_ROOT / "infra" / "agent_issue.py")
agent_sandbox = load_script(REPO_ROOT / "infra" / "agent_sandbox.py")
agent_runner = load_script(REPO_ROOT / "infra" / "agent_runner.py")
agent_words = load_script(REPO_ROOT / "infra" / "agent_words.py")
agent_fix = load_script(REPO_ROOT / "infra" / "agent_fix.py")

CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP_UV = "astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2"
SETUP_NODE = "actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1"
UPLOAD = "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
# New to the repository: the commit behind v8.0.2, which fails a download whose hash doesn't match.
DOWNLOAD = "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333"
SECRET = "ANTHROPIC_API_KEY"
# The machine account's token, which opens the pull request. Never the API key's job's.
PR_SECRET = "AGENT_PR_TOKEN"
RUNNER = '"$RUNNER_TEMP/trusted/infra/agent_runner.py"'
CHECK = '"$RUNNER_TEMP/trusted/infra/agent_check.py"'
FIX = '"$RUNNER_TEMP/trusted/infra/agent_fix.py"'
FIRST_ATTEMPT = "github.run_attempt == 1"

CHECK_OUT_MAIN = {
    "ref": "${{ github.sha }}",
    "path": "trusted",
    "sparse-checkout": "infra",
    "fetch-depth": 1,
    "persist-credentials": False,
}
MOVE = '/usr/bin/mv trusted "$RUNNER_TEMP/trusted"\n'
# The fix job's shell, named by its full path, reading no profile.
FIX_SHELL = "/usr/bin/bash --noprofile --norc -eo pipefail {0}"
CONCURRENCY_GROUP = (
    "agent-fix-${{ github.event.issue.number || inputs.issue }}"
    "${{ github.event_name == 'issues' && github.event.label.name != 'agent:fix' && '-other-label' || '' }}"
    "${{ github.event_name == 'workflow_dispatch' && (github.ref != 'refs/heads/main' "
    "|| (github.actor != 'github-actions[bot]' && github.actor != github.repository_owner)) "
    "&& '-unchecked' || '' }}"
)
# A build of a landed plan, which a workflow on `main` dispatches with the issue's number.
DISPATCH = {
    "inputs": {
        "issue": {
            "description": "The number of the issue whose landed plan the run builds",
            "required": True,
            "type": "string",
        }
    }
}
GATE_IF = (
    "(github.event.label.name == 'agent:fix' && !github.event.issue.pull_request "
    "&& github.event.sender.type == 'User') || (github.event_name == 'workflow_dispatch' "
    "&& github.ref == 'refs/heads/main' && (github.actor == 'github-actions[bot]' "
    "|| github.actor == github.repository_owner))"
)


@functools.cache
def workflow() -> dict[Any, Any]:
    return load_workflow(NAME)


@functools.cache
def ci() -> dict[Any, Any]:
    return load_workflow("ci.yml")


def the_jobs() -> dict[str, dict[str, Any]]:
    return jobs(workflow())


def step(job: str, step_id: str, flow: dict[Any, Any] | None = None) -> dict[str, Any]:
    [found] = [each for each in steps(flow or workflow(), job) if each.get("id") == step_id]
    return found


def every_step(flow: dict[Any, Any] | None = None) -> list[tuple[str, dict[str, Any]]]:
    flow = flow or workflow()
    return [(name, each) for name in jobs(flow) for each in steps(flow, name)]


# --- the workflow --------------------------------------------------------------------------------


def test_it_runs_only_when_an_issue_is_labelled_or_a_build_is_dispatched() -> None:
    assert triggers(workflow()) == {"issues": {"types": ["labeled"]}, "workflow_dispatch": DISPATCH}


def test_the_workflow_is_these_keys_and_grants_nothing() -> None:
    assert set(workflow()) - {"on", True} == {"name", "run-name", "permissions", "concurrency", "jobs"}
    assert workflow()["permissions"] == {}


def test_a_run_is_titled_for_its_issue() -> None:
    """Without a title of `main`'s a run has its issue's, which anyone writes."""
    assert workflow()["run-name"] == "Agent fix for issue ${{ github.event.issue.number || inputs.issue }}"


def test_runs_for_one_issue_never_overlap_and_another_label_cant_displace_one() -> None:
    assert workflow()["concurrency"] == {"group": CONCURRENCY_GROUP, "cancel-in-progress": False}
    assert [name for name, job in the_jobs().items() if "concurrency" in job] == []
    assert f"!= '{agent_words.LABEL}'" in CONCURRENCY_GROUP


def labelled_context(label: str = "agent:fix", number: int = 7) -> dict[str, Any]:
    return {
        "github": {"event_name": "issues", "event": {"label": {"name": label}, "issue": {"number": number}}}
    }


def dispatched_context(issue: str = "7", **github: Any) -> dict[str, Any]:
    context = {"event_name": "workflow_dispatch", "event": {"inputs": {"issue": issue}}, **github}
    return {"github": context, "inputs": {"issue": issue}}


def test_a_dispatched_run_and_a_labels_run_for_one_issue_share_a_group_and_a_name() -> None:
    """The suffix for another label is for an `issues` event alone: a dispatch names no label."""
    group = workflow()["concurrency"]["group"]
    name = workflow()["run-name"]
    admitted = dispatched_context(ref="refs/heads/main", actor="github-actions[bot]", repository_owner="o")
    assert interpolated(group, labelled_context()) == "agent-fix-7"
    assert interpolated(group, admitted) == "agent-fix-7"
    assert interpolated(group, labelled_context("bug")) == "agent-fix-7-other-label"
    assert interpolated(name, labelled_context()) == "Agent fix for issue 7"
    assert interpolated(name, dispatched_context()) == "Agent fix for issue 7"


@pytest.mark.parametrize(
    ("github", "group"),
    [
        pytest.param({"ref": "refs/heads/main", "actor": "github-actions[bot]"}, "agent-fix-7", id="the bot"),
        pytest.param({"ref": "refs/heads/main", "actor": "The-Owner"}, "agent-fix-7", id="the owner"),
        pytest.param(
            {"ref": "refs/heads/main", "actor": "a-collaborator"}, "agent-fix-7-unchecked", id="anyone else"
        ),
        pytest.param(
            {"ref": "refs/heads/claude/issue-7", "actor": "github-actions[bot]"},
            "agent-fix-7-unchecked",
            id="another branch",
        ),
        pytest.param({"ref": "refs/tags/v1", "actor": "the-owner"}, "agent-fix-7-unchecked", id="a tag"),
    ],
)
def test_a_dispatch_the_gate_refuses_has_a_group_of_its_own(github: dict[str, str], group: str) -> None:
    """So it can't take the place of a run waiting for the same issue."""
    context = dispatched_context(repository_owner="the-owner", **github)
    assert interpolated(workflow()["concurrency"]["group"], context) == group
    assert bool(evaluate(the_jobs()["gate"]["if"], context)) is (group == "agent-fix-7")


def test_the_input_is_read_only_for_the_runs_name_and_its_group() -> None:
    """The scripts read the input from the event's file, so no step is given it."""
    read = [inner for inner in expressions(workflow()) if "inputs" in inner]
    assert read == [
        "github.event.issue.number || inputs.issue",
        "github.event.issue.number || inputs.issue",
    ]
    assert not [job for job in the_jobs().values() if "inputs" in str(job)]


def test_it_has_five_jobs() -> None:
    assert list(the_jobs()) == ["gate", "fix", "push", "open", "report"]


def test_each_jobs_permissions_are_exactly_these() -> None:
    assert {name: job["permissions"] for name, job in the_jobs().items()} == {
        "gate": {"contents": "read", "issues": "read", "pull-requests": "read"},
        "fix": {"contents": "read", "issues": "read"},
        "push": {"contents": "write"},
        "open": {"contents": "read"},
        "report": {"contents": "read", "issues": "write"},
    }


def test_each_job_has_a_time_limit_and_fixs_fits_every_one_of_its_steps() -> None:
    limits = {name: job["timeout-minutes"] for name, job in the_jobs().items()}
    for name in ("gate", "push", "open", "report"):
        assert 1 <= limits[name] <= 15, name
    assert limits["open"] == 5
    # A slow step before the session then can't end the job in the middle of the session.
    each = [step["timeout-minutes"] for step in steps(workflow(), "fix")]
    assert limits["fix"] >= sum(each)
    # Ten minutes more, for the database's container to start and for the steps GitHub adds.
    assert limits["fix"] == sum(each) + 10
    for name, job in the_jobs().items():
        assert job["runs-on"] == "ubuntu-24.04", name


def test_the_session_stops_itself_before_its_step_and_its_step_before_the_job() -> None:
    session = step("fix", "session")
    assert session["timeout-minutes"] == 141
    assert agent_fix.DEADLINE_MINUTES < agent_sandbox.SESSION_LIMIT_SECONDS // 60 < session["timeout-minutes"]
    # The session's unit, the longest the script then takes to stop it, and the fetcher's start and stop,
    # end a minute before the step.
    overrun = (
        agent_sandbox.SESSION_LIMIT_SECONDS
        + agent_sandbox.OVERRUN_MAX_SECONDS
        + agent_sandbox.FETCHER_WAITS_SECONDS
    )
    assert overrun + 60 <= session["timeout-minutes"] * 60
    # By the fewest whole minutes: a minute less wouldn't hold them.
    assert overrun + 60 > (session["timeout-minutes"] - 1) * 60


def test_every_step_of_fix_has_a_limit_and_no_other_jobs_step_has_one() -> None:
    for each in steps(workflow(), "fix"):
        assert isinstance(each.get("timeout-minutes"), int), each["id"]
        assert 1 <= each["timeout-minutes"] <= step("fix", "session")["timeout-minutes"], each["id"]
    assert {job for job, each in every_step() if "timeout-minutes" in each} == {"fix"}
    # On GitHub's runner these took 9 s, 51 s, 1 s and 4 s.
    before = ("tools", "check", "clone", "install")
    assert {name: step("fix", name)["timeout-minutes"] for name in before} == {
        "tools": 5,
        "check": 12,
        "clone": 10,
        "install": 15,
    }


def test_only_fix_and_open_name_an_environment_and_each_its_own() -> None:
    """The API key's environment and the machine account's are kept apart, so no job holds both."""
    named = {name: job["environment"] for name, job in the_jobs().items() if "environment" in job}
    assert named == {"fix": "agent", "open": "agent-pr"}


# --- gate ----------------------------------------------------------------------------------------


def test_the_gate_answers_only_for_the_label_from_a_person_or_a_dispatch_on_main_from_the_bot_or_owner() -> (
    None
):
    gate = the_jobs()["gate"]
    assert gate["if"] == GATE_IF
    # `kind` writes `allowed=no` for a dispatch it finds nothing to build for, and nothing else.
    assert gate["outputs"] == {
        "allowed": "${{ steps.kind.outputs.allowed || steps.ask.outputs.allowed }}",
        "kind": "${{ steps.kind.outputs.kind }}",
        "landed": "${{ steps.kind.outputs.landed }}",
    }


OWNER = "the-owner"


@pytest.mark.parametrize(
    ("context", "goes_on"),
    [
        pytest.param(labelled_context(), True, id="the label"),
        pytest.param(labelled_context("bug"), False, id="another label"),
        pytest.param(
            dispatched_context(ref="refs/heads/main", actor="github-actions[bot]", repository_owner=OWNER),
            True,
            id="the bot's dispatch on main",
        ),
        pytest.param(
            dispatched_context(ref="refs/heads/main", actor="The-Owner", repository_owner=OWNER),
            True,
            id="the owner's dispatch on main",
        ),
        pytest.param(
            dispatched_context(ref="refs/heads/main", actor="a-collaborator", repository_owner=OWNER),
            False,
            id="anyone else's dispatch",
        ),
        pytest.param(
            dispatched_context(ref="refs/heads/main", actor="dependabot[bot]", repository_owner=OWNER),
            False,
            id="another bot's dispatch",
        ),
        pytest.param(
            dispatched_context(
                ref="refs/heads/claude/issue-7", actor="github-actions[bot]", repository_owner=OWNER
            ),
            False,
            id="a dispatch on another branch",
        ),
        pytest.param(
            dispatched_context(ref="refs/tags/main", actor=OWNER, repository_owner=OWNER),
            False,
            id="a dispatch on a tag",
        ),
    ],
)
def test_the_gate_goes_on_for_these_alone(context: dict[str, Any], goes_on: bool) -> None:
    labelled = context["github"]["event"].get("label")
    if labelled is not None:
        context["github"]["event"]["sender"] = {"type": "User"}
    assert bool(evaluate(the_jobs()["gate"]["if"], context)) is goes_on


@pytest.mark.parametrize(
    ("ask", "kind", "allowed"),
    [("yes", None, "yes"), ("no", None, "no"), (None, None, None), ("yes", "no", "no")],
)
def test_the_gates_answer_is_the_asks_unless_kind_found_nothing_to_build(
    ask: str | None, kind: str | None, allowed: str | None
) -> None:
    context = {"steps": {"ask": {"outputs": {"allowed": ask}}, "kind": {"outputs": {"allowed": kind}}}}
    assert evaluate(the_jobs()["gate"]["outputs"]["allowed"], context) == allowed


def test_the_gate_is_the_look_runs_given_the_fix_runs_label() -> None:
    ask = step("gate", "ask")
    assert ask["run"].strip() == 'python3 infra/agent_issue.py gate --label agent:fix >> "$GITHUB_OUTPUT"'
    looks = [each for each in steps(load_workflow("agent-look.yml"), "gate") if each.get("id") == "ask"]
    assert ask["env"] == looks[0]["env"]


def test_the_gate_decides_what_the_run_is_once_the_labeller_has_passed() -> None:
    """Once, on a clean runner with no agent, before any session starts. A failure fails the gate, and
    then no later job runs."""
    assert [each.get("id") for each in steps(workflow(), "gate")] == [None, "ask", "kind"]
    decide = step("gate", "kind")
    assert decide["if"] == "steps.ask.outputs.allowed == 'yes'"
    assert decide["run"] == "python3 infra/agent_fix.py kind"
    assert decide["env"] == {"GH_TOKEN": "${{ github.token }}", "GH_REPO": "${{ github.repository }}"}


KIND = "${{ needs.gate.outputs.kind }}"


def test_every_job_after_the_gate_is_held_to_its_one_answer_and_never_asks_again() -> None:
    given = {(job, str(each.get("id"))) for job, each in every_step() if "KIND" in each.get("env", {})}
    assert given == {
        ("fix", "branch"),
        ("fix", "brief"),
        ("push", "push"),
        ("open", "open"),
        ("report", "comment"),
    }
    for job, step_id in given:
        assert step(job, step_id)["env"]["KIND"] == KIND, (job, step_id)
        needs = the_jobs()[job]["needs"]
        assert "gate" in ([needs] if isinstance(needs, str) else needs), job
    assert agent_words.KIND_INPUT == "KIND"


# --- fix -----------------------------------------------------------------------------------------


def test_fix_runs_only_on_the_gates_yes() -> None:
    fix = the_jobs()["fix"]
    assert fix["needs"] == "gate"
    # A build run whose code branch holds work from before the plan starts no agent.
    assert fix["if"] == (
        "needs.gate.outputs.allowed == 'yes' && !startsWith(needs.gate.outputs.kind, 'stale') "
        f"&& {FIRST_ATTEMPT}"
    )
    assert set(fix) == {
        "name",
        "needs",
        "if",
        "runs-on",
        "timeout-minutes",
        "defaults",
        "environment",
        "permissions",
        "services",
        "steps",
    }


# Where the database's container looks names up: an address kept for documents, which leads nowhere.
# Docker's own resolver asks on a container's behalf from outside it, which its firewall doesn't stop.
NOWHERE_DNS = "--dns 192.0.2.1"
# The agent's database role can run programs in the container. Without this capability none of them
# opens a raw socket, so none forges a packet on the bridge it shares with the runner.
NO_RAW_SOCKETS = "--cap-drop NET_RAW"


def test_fix_has_the_database_as_ci_has_it_but_with_a_resolver_that_leads_nowhere_and_no_raw_sockets() -> (
    None
):
    services = the_jobs()["fix"]["services"]
    options = services["db"]["options"]
    ours = f" {NOWHERE_DNS} {NO_RAW_SOCKETS}"
    assert options.endswith(ours)
    assert options.count("--dns") == 1
    assert options.count("--cap-") == 1
    db = {**services["db"], "options": options.removesuffix(ours)}
    assert {**services, "db": db} == ci()["jobs"]["backend"]["services"]


def test_fix_takes_these_steps_in_this_order() -> None:
    assert [each.get("id") for each in steps(workflow(), "fix")] == [
        "trusted",
        "move",
        "branch",
        "uv",
        "node",
        "tools",
        "check",
        "clone",
        "install",
        "brief",
        "session",
        "pack",
        "upload",
    ]


def test_the_sandbox_is_checked_before_the_clone_and_before_any_step_that_names_a_secret() -> None:
    ids = [each.get("id") for each in steps(workflow(), "fix")]
    named = [at for at, each in enumerate(steps(workflow(), "fix")) if secrets_named(each)]
    assert named
    assert ids.index("check") < ids.index("clone")
    assert ids.index("check") < min(named)
    assert "env" not in step("fix", "check")


def test_mains_scripts_are_checked_out_and_moved_out_of_the_workspace_first() -> None:
    assert step("fix", "trusted")["uses"] == CHECKOUT
    assert step("fix", "trusted")["with"] == CHECK_OUT_MAIN
    assert step("fix", "move")["run"] == MOVE


def test_no_checkout_puts_the_agents_branch_on_the_runner() -> None:
    checkouts = [(job, each) for job, each in every_step() if each.get("uses") == CHECKOUT]
    for job, each in checkouts:
        assert each["with"]["persist-credentials"] is False, job
        assert each["with"].get("ref") in (None, "${{ github.sha }}"), job


def test_each_step_of_fix_runs_one_command_of_mains_scripts() -> None:
    expected = {
        "branch": f"/usr/bin/python3 {FIX} branch",
        "tools": f"/usr/bin/python3 {RUNNER} tools",
        "check": f"/usr/bin/python3 {CHECK} check",
        "clone": f"/usr/bin/python3 {RUNNER} clone",
        "install": f"/usr/bin/python3 {RUNNER} install",
        "brief": f"/usr/bin/python3 {FIX} brief --deliver",
        "session": f"/usr/bin/python3 {RUNNER} session",
        "pack": f"/usr/bin/python3 {RUNNER} pack",
    }
    for step_id, run in expected.items():
        assert step("fix", step_id)["run"] == run, step_id


def test_fix_names_python_and_its_shell_by_their_full_paths() -> None:
    # Folders on the runner's `PATH` can be written by anyone, so no step of `fix` looks a program up there.
    assert the_jobs()["fix"]["defaults"] == {"run": {"shell": FIX_SHELL}}
    for each in steps(workflow(), "fix"):
        if "run" in each:
            assert each["run"].startswith(("/usr/bin/python3 ", "/usr/bin/mv ")), each["id"]
            assert each["run"] == MOVE or each["run"].count("\n") == 0, each["id"]


def test_each_step_of_fix_is_given_exactly_this() -> None:
    sha = "${{ steps.branch.outputs.sha }}"
    repo = "${{ github.repository }}"
    expected_env = {
        "branch": {"GH_REPO": repo, "KIND": KIND},
        "clone": {"GH_REPO": repo, "SHA": sha},
        "install": {"SHA": sha},
        "brief": {
            "GH_TOKEN": "${{ github.token }}",
            "GH_REPO": repo,
            "REF": "${{ steps.branch.outputs.ref }}",
            "SHA": sha,
            "KIND": KIND,
            "LANDED": "${{ needs.gate.outputs.landed }}",
        },
        "session": {SECRET: f"${{{{ secrets.{SECRET} }}}}"},
        "pack": {"SHA": sha},
    }
    for each in steps(workflow(), "fix"):
        assert each.get("env", {}) == expected_env.get(each["id"], {}), each["id"]


def test_the_toolchains_restore_no_cache_and_pnpm_comes_from_the_script() -> None:
    uv = step("fix", "uv")
    assert uv["uses"] == SETUP_UV
    assert uv["with"] == {
        "version": ci()["jobs"]["backend"]["steps"][1]["with"]["version"],
        "enable-cache": False,
    }
    node = step("fix", "node")
    assert node["uses"] == SETUP_NODE
    assert node["with"] == {
        "node-version": ci()["jobs"]["frontend"]["steps"][2]["with"]["node-version"],
        "package-manager-cache": False,
    }
    assert not [each for _, each in every_step() if str(each.get("uses", "")).startswith("pnpm/")]


def test_no_cache_is_named_anywhere_in_the_workflow() -> None:
    uses = {each["uses"].split("@")[0] for _, each in every_step() if "uses" in each}
    assert not [name for name in uses if name.startswith("actions/cache")]
    allowed = {("enable-cache", False), ("package-manager-cache", False)}
    for job, each in every_step():
        for key, value in each.get("with", {}).items():
            if "cache" in str(key):
                assert (key, value) in allowed, (job, each.get("id"))
    assert not [
        t
        for t in strings(workflow())
        if "cache" in t.lower() and t not in ("enable-cache", "package-manager-cache")
    ]


def test_the_session_and_open_are_the_only_steps_that_name_a_secret_and_the_agent_has_no_github_token() -> (
    None
):
    found = [(job, each.get("id"), named) for job, each in every_step() for named in secrets_named(each)]
    assert found == [("fix", "session", f"secrets.{SECRET}"), ("open", "open", f"secrets.{PR_SECRET}")]
    assert "GH_TOKEN" not in step("fix", "session").get("env", {})
    assert "GITHUB_TOKEN" not in step("fix", "session").get("env", {})
    for name, job in the_jobs().items():
        assert secrets_named({k: v for k, v in job.items() if k != "steps"}) == [], name


def test_the_action_isnt_used() -> None:
    assert not [each for _, each in every_step() if "claude-code-action" in str(each.get("uses", ""))]


def test_the_work_is_packed_and_handed_on_whatever_the_session_did() -> None:
    assert step("fix", "pack")["if"] == "${{ !cancelled() }}"
    upload = step("fix", "upload")
    assert upload["if"] == "${{ !cancelled() }}"
    assert upload["uses"] == UPLOAD
    assert upload["with"] == {
        "name": "agent-fix",
        "path": f"${{{{ runner.temp }}}}/{agent_runner.WORK_OUT}",
        "retention-days": 1,
        "if-no-files-found": "error",
    }


# --- push ----------------------------------------------------------------------------------------

PUSH_OUTPUTS = (
    "pushed",
    "started",
    "branch",
    "commit",
    "commits",
    "files",
    "handoff",
    "report",
    "ended",
    "skills_run",
    "past_deadline",
    "fetched",
    "refused",
    "withheld",
)


def test_push_runs_on_a_fresh_runner_when_fix_ran_and_wasnt_cancelled() -> None:
    push = the_jobs()["push"]
    assert push["needs"] == ["gate", "fix"]
    assert push["if"] == (
        "${{ !cancelled() && needs.gate.outputs.allowed == 'yes' && github.run_attempt == 1 "
        "&& needs.fix.result != 'cancelled' && needs.fix.result != 'skipped' }}"
    )
    assert "environment" not in push
    assert "services" not in push
    assert push["outputs"] == {name: f"${{{{ steps.push.outputs.{name} }}}}" for name in PUSH_OUTPUTS}


def test_push_checks_out_main_fetches_the_work_beside_it_and_runs_mains_script() -> None:
    assert [each.get("id") for each in steps(workflow(), "push")] == ["checkout", "download", "push"]
    assert step("push", "checkout")["with"] == {"fetch-depth": 0, "persist-credentials": False}
    download = step("push", "download")
    assert download["uses"] == DOWNLOAD
    assert download["with"] == {"name": "agent-fix", "path": f"${{{{ runner.temp }}}}/{agent_fix.WORK_IN}"}
    push = step("push", "push")
    assert push["run"] == "python3 infra/agent_fix.py push"
    assert push["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "GH_REPO": "${{ github.repository }}",
        "KIND": KIND,
    }


# --- report --------------------------------------------------------------------------------------


def test_report_runs_after_every_job_on_the_gates_yes() -> None:
    report = the_jobs()["report"]
    assert report["needs"] == ["gate", "fix", "push", "open"]
    # Also when the gate failed after its yes, deciding what the run is: the comment then says so, and
    # the label comes off.
    assert report["if"] == f"always() && needs.gate.outputs.allowed == 'yes' && {FIRST_ATTEMPT}"
    assert [each.get("id") for each in steps(workflow(), "report")] == ["checkout", "comment"]
    assert step("report", "checkout")["with"] == {"persist-credentials": False}


def test_report_is_given_what_the_jobs_before_it_say() -> None:
    comment = step("report", "comment")
    assert comment["run"] == "python3 infra/agent_fix.py comment"
    from_push = {name.upper(): f"${{{{ needs.push.outputs.{name} }}}}" for name in PUSH_OUTPUTS}
    assert comment["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "GH_REPO": "${{ github.repository }}",
        "KIND": KIND,
        "FIX_RESULT": "${{ needs.fix.result }}",
        "PUSH_RESULT": "${{ needs.push.result }}",
        **from_push,
        "OPEN_RESULT": "${{ needs.open.result }}",
        "PR_NUMBER": "${{ needs.open.outputs.number }}",
        "PR_STATE": "${{ needs.open.outputs.state }}",
    }
    assert set(comment["env"]) - {"GH_TOKEN", "GH_REPO"} == set(agent_words.COMMENT_INPUTS)


# --- what the whole workflow holds ---------------------------------------------------------------


def test_push_and_report_name_no_anthropic_secret() -> None:
    for name in ("push", "report", "gate"):
        text = str(the_jobs()[name])
        assert "ANTHROPIC" not in text, name
        assert "secrets" not in text, name


def test_every_action_is_pinned_by_a_full_commit_id() -> None:
    text = (WORKFLOWS_DIR / NAME).read_text()
    uses = re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)(.*)$", text, flags=re.MULTILINE)
    assert uses
    for action, comment in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action), action
        assert re.fullmatch(r"\s*# v?\d+(\.\d+)*", comment), f"{action} has no version comment"
    assert {each["uses"] for _, each in every_step() if "uses" in each} == {
        CHECKOUT,
        SETUP_UV,
        SETUP_NODE,
        UPLOAD,
        DOWNLOAD,
    }


def test_no_event_value_reaches_a_shell_line() -> None:
    for job, each in every_step():
        assert "${{" not in each.get("run", ""), (job, each.get("id"))


def test_every_run_is_the_move_or_one_line_running_a_script_of_mains() -> None:
    one_line = re.compile(
        r"(/usr/bin/)?python3 "
        r'(infra/agent_(issue|fix)\.py|"\$RUNNER_TEMP/trusted/infra/agent_(fix|runner|check)\.py") '
        r"[a-z]+( --label agent:fix| --deliver)?"
    )
    for job, each in every_step():
        run = each.get("run")
        if run is None or run == MOVE:
            continue
        if each.get("id") == "ask":
            # The gate's answer is the one output a shell line writes, as the look run's gate does.
            assert run.strip().endswith(' >> "$GITHUB_OUTPUT"'), job
            run = run.strip().removesuffix(' >> "$GITHUB_OUTPUT"')
        assert one_line.fullmatch(run.strip()), (job, each.get("id"))
        assert "GITHUB_OUTPUT" not in run, (job, each.get("id"))


def test_a_step_has_no_keys_but_these() -> None:
    allowed = {"name", "id", "if", "uses", "with", "env", "run", "timeout-minutes"}
    for job, each in every_step():
        assert set(each) <= allowed, (job, each.get("id"))


def test_the_workflow_reads_nothing_from_the_event_but_what_it_needs() -> None:
    read = {found for inner in expressions(workflow()) for found in re.findall(r"github(?:\.[\w-]+)+", inner)}
    conditions = [job.get("if", "") for job in the_jobs().values()]
    read |= {found for text in conditions for found in re.findall(r"github(?:\.[\w-]+)+", text)}
    assert read <= {
        "github.actor",
        "github.event_name",
        "github.ref",
        "github.repository_owner",
        "github.event.sender.login",
        "github.event.label.name",
        "github.event.issue.pull_request",
        "github.event.issue.number",
        "github.event.sender.type",
        "github.repository",
        "github.run_attempt",
        "github.sha",
        "github.token",
    }, sorted(read)


def test_actionlint_passes_where_it_is_installed() -> None:
    """CI has no actionlint, so this runs only where it is installed."""
    actionlint = shutil.which("actionlint")
    if actionlint is None:
        pytest.skip("actionlint isn't installed here")
    done = subprocess.run(
        [actionlint, str(WORKFLOWS_DIR / NAME)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


# --- open ----------------------------------------------------------------------------------------

OPEN_IF = (
    "${{ !cancelled() && needs.gate.outputs.allowed == 'yes' && github.run_attempt == 1 "
    "&& needs.push.result == 'success' && needs.push.outputs.pushed == 'yes' "
    "&& (fromJSON(needs.push.outputs.report || '{}').outcome == 'fixed' "
    "|| fromJSON(needs.push.outputs.report || '{}').outcome == 'plan') }}"
)


def test_open_runs_only_for_finished_work_that_push_pushed() -> None:
    """Finished code, or a plan run's finished plan. Unfinished, stopped, refused or withheld work opens
    nothing. A report is JSON only when `push` wrote one, so `fromJSON` is given `{}` in its place and
    never an empty string."""
    job = the_jobs()["open"]
    assert job["needs"] == ["gate", "push"]
    assert job["if"] == OPEN_IF
    assert set(job) == {
        "name",
        "needs",
        "if",
        "runs-on",
        "timeout-minutes",
        "environment",
        "permissions",
        "outputs",
        "steps",
    }
    assert job["outputs"] == {
        "number": "${{ steps.open.outputs.number }}",
        "state": "${{ steps.open.outputs.state }}",
    }


def test_open_checks_out_main_and_runs_mains_script_with_the_token_in_that_step_alone() -> None:
    assert [each.get("id") for each in steps(workflow(), "open")] == ["checkout", "open"]
    checkout = step("open", "checkout")
    assert checkout["uses"] == CHECKOUT
    # `agent_fix.py` imports nothing outside `infra/`, as the previews' checkouts of `main` hold.
    assert checkout["with"] == {"sparse-checkout": "infra", "persist-credentials": False}
    opening = step("open", "open")
    assert opening["run"] == "python3 infra/agent_fix.py open"
    assert opening["env"] == {
        "GH_TOKEN": f"${{{{ secrets.{PR_SECRET} }}}}",
        "GH_REPO": "${{ github.repository }}",
        "KIND": KIND,
        "PUSHED": "${{ needs.push.outputs.pushed }}",
        "BRANCH": "${{ needs.push.outputs.branch }}",
        "REPORT": "${{ needs.push.outputs.report }}",
        "SKILLS_RUN": "${{ needs.push.outputs.skills_run }}",
        "FETCHED": "${{ needs.push.outputs.fetched }}",
    }
    assert set(opening["env"]) - {"GH_TOKEN", "GH_REPO"} == set(agent_fix.OPEN_INPUTS)


def test_the_machine_accounts_token_is_named_once_in_the_whole_file() -> None:
    text = (WORKFLOWS_DIR / NAME).read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert code.count(PR_SECRET) == 1
    named = [(job, each.get("id")) for job, each in every_step() if PR_SECRET in str(each)]
    assert named == [("open", "open")]


def test_fix_names_no_github_secret_and_no_token_of_githubs_reaches_the_session() -> None:
    assert secrets_named(the_jobs()["fix"]) == [f"secrets.{SECRET}"]
    assert PR_SECRET not in str(the_jobs()["fix"])
    assert the_jobs()["fix"]["environment"] != the_jobs()["open"]["environment"]


def test_open_needs_nothing_outside_infra_so_its_sparse_checkout_holds_the_script() -> None:
    """`agent_fix.py` and every script it imports, in turn, import the standard library and `infra/`."""
    import ast
    import sys

    infra = REPO_ROOT / "infra"
    seen: set[str] = set()
    todo = ["agent_fix"]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        tree = ast.parse((infra / f"{name}.py").read_text())
        for node in ast.walk(tree):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            for imported in names:
                top = imported.split(".")[0]
                if top in sys.stdlib_module_names or top == "__future__":
                    continue
                assert (infra / f"{top}.py").is_file(), f"{name} imports {imported}, which isn't in infra/"
                todo.append(top)
    assert seen == {
        "agent_fix",
        "agent_issue",
        "agent_rules",
        "agent_runner",
        "agent_sandbox",
        "agent_api",
        "agent_fetch",
        "agent_time",
        "agent_words",
        "ci_changes",
    }
