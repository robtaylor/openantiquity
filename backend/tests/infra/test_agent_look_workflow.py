"""`.github/workflows/agent-look.yml` keeps the owner's Claude credential away from strangers' text.

The repository is public and an issue's text is written by anyone. These tests
pin what the workflow is made of, as exact sets where they can: the jobs and
their permissions, where a secret is named, what each step is given, and the
flags the agent runs with. A change to any of them is a change to a test. They
also check that the label, the brief's path and the schema are the script's
own, and the issue forms that say an agent may answer.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "agent-look.yml"
SCRIPT = REPO_ROOT / "infra" / "agent_issue.py"
FORMS = REPO_ROOT / ".github" / "ISSUE_TEMPLATE"
# The action, pinned to the commit its tag v1 named when this workflow was written.
CLAUDE_ACTION = "anthropics/claude-code-action@d305b0f28abc435c6c13fb5a49abec683fbfc74f"
SECRET = "CLAUDE_CODE_OAUTH_TOKEN"
TOOLS = {"Read", "Grep", "Glob"}
DENIED = {
    "Bash",
    "Edit",
    "Write",
    "NotebookEdit",
    "WebFetch",
    "WebSearch",
    "Read(//proc/**)",
    "Read(//sys/**)",
    "Read(**/.git/**)",
}


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("agent_issue", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent_issue = load_script()


@functools.cache
def workflow() -> dict[Any, Any]:
    """The workflow as PyYAML reads it. YAML 1.1 reads the key `on` as `True`, so keys aren't all text."""
    return yaml.safe_load(WORKFLOW.read_text())


def jobs() -> dict[str, dict[str, Any]]:
    return workflow()["jobs"]


def steps(job: str) -> list[dict[str, Any]]:
    return jobs()[job]["steps"]


def step(job: str, step_id: str) -> dict[str, Any]:
    [found] = [each for each in steps(job) if each.get("id") == step_id]
    return found


def claude_step() -> dict[str, Any]:
    return step("look", "claude")


def claude_args() -> list[str]:
    return shlex.split(claude_step()["with"]["claude_args"], comments=True)


def flag_values(args: list[str], name: str) -> list[str]:
    """Every value given after a flag, up to the next flag, as the action reads them."""
    values: list[str] = []
    for at, arg in enumerate(args):
        if arg != name:
            continue
        for value in args[at + 1 :]:
            if value.startswith("--"):
                break
            values.append(value)
    return values


def strings(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], str]]:
    """Every text value in the workflow, with where it is."""
    if isinstance(value, str):
        return [(path, value)]
    if isinstance(value, dict):
        return [found for key, inner in value.items() for found in strings(inner, (*path, key))]
    if isinstance(value, list):
        return [found for at, inner in enumerate(value) for found in strings(inner, (*path, at))]
    return []


def place(path: tuple[Any, ...]) -> tuple[str, str]:
    """The job and the step a value is in, by the step's id or name."""
    if len(path) < 2 or path[0] != "jobs":
        return ("workflow", "-")
    job = str(path[1])
    if len(path) >= 4 and path[2] == "steps":
        found = steps(job)[path[3]]
        return (job, str(found.get("id") or found.get("name") or path[3]))
    return (job, "-")


def test_it_runs_only_when_an_issue_is_labelled() -> None:
    triggers = workflow().get(True) or workflow()["on"]
    assert triggers == {"issues": {"types": ["labeled"]}}


def test_the_workflow_grants_nothing_by_default() -> None:
    assert workflow()["permissions"] == {}


def test_it_has_three_jobs_and_each_has_a_time_limit() -> None:
    assert set(jobs()) == {"gate", "look", "post"}
    assert 5 <= jobs()["look"]["timeout-minutes"] <= 10
    for name in ("gate", "post"):
        assert 1 <= jobs()[name]["timeout-minutes"] <= 5


def test_the_gate_answers_only_for_the_label_on_an_issue_from_a_person() -> None:
    assert jobs()["gate"]["if"] == (
        "github.event.label.name == 'agent:look' && !github.event.issue.pull_request "
        "&& github.event.sender.type == 'User'"
    )
    assert f"== '{agent_issue.LABEL}'" in jobs()["gate"]["if"], "the script's label is the workflow's"


def test_the_gate_asks_the_script() -> None:
    gate = jobs()["gate"]
    assert gate["permissions"] == {"contents": "read"}
    ask = step("gate", "ask")
    assert ask["run"].strip() == 'python3 infra/agent_issue.py gate >> "$GITHUB_OUTPUT"'
    assert ask["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "GH_REPO": "${{ github.repository }}",
        "SENDER": "${{ github.event.sender.login }}",
        "RUN_ATTEMPT": "${{ github.run_attempt }}",
        "RUNNER_DEBUG": "${{ runner.debug }}",
    }
    assert gate["outputs"] == {"allowed": "${{ steps.ask.outputs.allowed }}"}


def test_the_look_runs_only_on_the_gates_yes_in_the_agent_environment() -> None:
    look = jobs()["look"]
    assert look["needs"] == "gate"
    assert look["if"] == "needs.gate.outputs.allowed == 'yes'"
    assert look["environment"] == "agent"
    assert look["permissions"] == {"contents": "read", "issues": "read"}


def test_only_the_look_names_an_environment() -> None:
    assert [name for name, job in jobs().items() if "environment" in job] == ["look"]


def test_the_claude_token_is_the_one_secret_named_and_only_in_the_agents_step() -> None:
    """Every text that mentions secrets, wherever it is, including `secrets['X']` and `toJSON(secrets)`."""
    named = set()
    for path, text in strings(workflow()):
        expressions = re.findall(r"\$\{\{.*?\}\}", text, flags=re.DOTALL) or [text]
        named |= {(*place(path), found) for found in expressions if re.search(r"\bsecrets\b", found)}
    assert named == {("look", "claude", f"${{{{ secrets.{SECRET} }}}}")}


def test_the_look_writes_the_brief_runs_the_agent_and_checks_the_answer_in_that_order() -> None:
    assert [each.get("id") for each in steps("look")] == [None, "brief", "claude", "check"]
    brief = step("look", "brief")
    assert brief["run"].strip() == 'python3 infra/agent_issue.py brief >> "$GITHUB_OUTPUT"'
    assert brief["env"] == {"GH_TOKEN": "${{ github.token }}", "GH_REPO": "${{ github.repository }}"}
    check = step("look", "check")
    assert check["if"] == "${{ !cancelled() }}"
    assert check["run"].strip() == "python3 infra/agent_issue.py check"
    assert check["env"] == {"EXECUTION_FILE": "${{ steps.claude.outputs.execution_file }}"}
    assert jobs()["look"]["outputs"] == {
        "answer": "${{ steps.check.outputs.answer }}",
        "withheld": "${{ steps.check.outputs.withheld }}",
        "comments": "${{ steps.brief.outputs.comments }}",
        "labelled_at": "${{ steps.brief.outputs.labelled_at }}",
    }


def test_the_post_can_write_issues_and_read_the_script() -> None:
    post = jobs()["post"]
    assert post["permissions"] == {"contents": "read", "issues": "write"}
    assert post["needs"] == ["gate", "look"]
    # It runs when the look failed too, to say so and give the label back, but never without the gate's yes.
    assert post["if"] == "always() && needs.gate.outputs.allowed == 'yes'"
    [run] = [each for each in post["steps"] if "run" in each]
    assert run["run"].strip() == "python3 infra/agent_issue.py comment"
    assert run["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "GH_REPO": "${{ github.repository }}",
        "ANSWER": "${{ needs.look.outputs.answer }}",
        "WITHHELD": "${{ needs.look.outputs.withheld }}",
        "COMMENTS": "${{ needs.look.outputs.comments }}",
        "LABELLED_AT": "${{ needs.look.outputs.labelled_at }}",
    }


def test_the_agent_step_is_given_these_inputs_and_no_others() -> None:
    given = claude_step()["with"]
    assert set(given) == {"claude_code_oauth_token", "github_token", "prompt", "claude_args"}
    assert given["claude_code_oauth_token"] == f"${{{{ secrets.{SECRET} }}}}"
    assert given["github_token"] == "${{ github.token }}"


def test_the_prompt_names_the_briefs_path_and_the_limit_on_files() -> None:
    prompt = claude_step()["with"]["prompt"]
    assert str(agent_issue.BRIEF_PATH) in prompt
    assert f"at most {agent_issue.FILES_MAX}" in prompt


def test_no_expression_reaches_a_shell_line_or_the_agents_instructions() -> None:
    """Event values reach a script only through `env:`: an expression in a shell line is pasted in raw."""
    for name, job in jobs().items():
        for each in job["steps"]:
            assert "${{" not in each.get("run", ""), f"{name}: {each.get('name')}"
    for key in ("prompt", "claude_args"):
        assert "${{" not in claude_step()["with"][key], key


def test_the_agent_runs_with_these_flags_and_no_others() -> None:
    args = claude_args()
    assert {arg for arg in args if arg.startswith("--")} == {
        "--model",
        "--max-turns",
        "--restricted",
        "--tools",
        "--strict-mcp-config",
        "--permission-mode",
        "--allowedTools",
        "--disallowedTools",
        "--json-schema",
    }
    assert flag_values(args, "--model") == ["claude-sonnet-5-5"]
    [turns] = flag_values(args, "--max-turns")
    assert 1 <= int(turns) <= 40
    # A flag with no value must be followed by another flag, or the action takes the next word as its value.
    assert flag_values(args, "--restricted") == []
    assert flag_values(args, "--strict-mcp-config") == []


def test_the_agent_has_only_the_tools_that_read_files() -> None:
    args = claude_args()
    assert flag_values(args, "--tools") == ["Read,Grep,Glob"]
    # Without this the action runs auto mode, where a review can pass a tool the allow list leaves out.
    assert flag_values(args, "--permission-mode") == ["default"]
    allowed = {tool for value in flag_values(args, "--allowedTools") for tool in value.split(",")}
    assert allowed == TOOLS
    denied = {tool for value in flag_values(args, "--disallowedTools") for tool in value.split(",")}
    assert denied == DENIED


def test_the_tools_check_allows_are_the_workflows_and_the_schemas_own() -> None:
    """`check` refuses a session with any other tool. `--json-schema` gives the session `StructuredOutput`."""
    [given] = flag_values(claude_args(), "--tools")
    assert {*given.split(","), "StructuredOutput"} == agent_issue.SESSION_TOOLS


def test_the_schema_given_to_the_agent_is_the_one_the_script_checks() -> None:
    [given] = flag_values(claude_args(), "--json-schema")
    assert json.loads(given) == agent_issue.SCHEMA


def test_every_action_is_pinned_by_a_full_commit_id() -> None:
    uses = re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)(.*)$", WORKFLOW.read_text(), flags=re.MULTILINE)
    assert uses
    for action, comment in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action), action
        assert re.fullmatch(r"\s*# v?\d+(\.\d+)*", comment), f"{action} has no version comment"
    assert claude_step()["uses"] == CLAUDE_ACTION


def test_every_checkout_leaves_no_credential_of_its_own() -> None:
    checkouts = [
        each
        for job in jobs().values()
        for each in job["steps"]
        if str(each.get("uses", "")).startswith("actions/checkout@")
    ]
    assert len(checkouts) == 3
    for each in checkouts:
        assert each["with"] == {"persist-credentials": False}


def test_one_look_runs_at_a_time_and_none_is_cancelled_while_it_runs() -> None:
    assert jobs()["look"]["concurrency"] == {"group": "agent-look", "cancel-in-progress": False}


def test_actionlint_passes_where_it_is_installed() -> None:
    """CI has no actionlint, so this runs only where it is installed."""
    actionlint = shutil.which("actionlint")
    if actionlint is None:
        pytest.skip("actionlint isn't installed here")
    done = subprocess.run(
        [actionlint, str(WORKFLOW)], cwd=REPO_ROOT, capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr


# --- the issue forms -----------------------------------------------------------------------------

AGENT_NOTE = "an AI agent (Claude) may answer"
PERSONAL = "personal details"


@pytest.mark.parametrize(
    ("form", "label"),
    [
        pytest.param("bug.yml", "bug", id="bug"),
        pytest.param("enhancement.yml", "enhancement", id="enhancement"),
    ],
)
def test_each_form_says_an_agent_may_answer_and_asks_for_no_personal_details(form: str, label: str) -> None:
    text = (FORMS / form).read_text()
    parsed = yaml.safe_load(text)
    assert parsed["labels"] == [label]
    assert AGENT_NOTE in text
    assert "maintainer" in text
    assert PERSONAL in text


def test_the_bug_form_asks_for_steps_what_happened_what_was_expected_and_the_page() -> None:
    parsed = yaml.safe_load((FORMS / "bug.yml").read_text())
    ids = [item.get("id") for item in parsed["body"] if item["type"] != "markdown"]
    assert ids == ["steps", "happened", "expected", "page"]


def test_blank_issues_stay_open_for_the_sites_report_a_problem_link() -> None:
    """The site opens `issues/new?title=…&body=…`, which needs a blank issue to land in."""
    config = yaml.safe_load((FORMS / "config.yml").read_text())
    assert config["blank_issues_enabled"] is True
