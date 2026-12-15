"""`infra/credential_issue.py` keeps one GitHub issue open while a credential is near its expiry or past it.

The file's checks, the dates and what the issue says are tested in this process, on credentials files
each test writes. Two runs of the script as a program, with a stand-in `gh`, open the issue and close
it. How the issue is kept is `test_kept_issue.py`'s. The last tests read the real
`infra/credentials.toml`, the runbook and every workflow, so a secret can't be added to a workflow
without its expiry being recorded.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    WORKFLOW_FILES,
    flag,
    issue_gh,
    jobs,
    load_script,
    load_workflow,
    logged_calls,
    run_main,
    script_env,
    secrets_named,
    strings,
    triggers,
)

SCRIPT = REPO_ROOT / "infra" / "credential_issue.py"
CREDENTIALS = REPO_ROOT / "infra" / "credentials.toml"
RUNBOOK = REPO_ROOT / "infra" / "README.md"
script = load_script(SCRIPT)
TODAY = date(2027, 2, 4)

# 2027-02-25 is 21 days after TODAY, 2027-02-26 is 22.
WEB = """
[credential.web-deploy]
environment = "production"
secrets = ["FLY_API_TOKEN"]
what = "The web app's deploy token"
expires = 2027-02-25
renew = "12. The deploy workflow"
"""
PREVIEWS = """
[credential.preview-deploy]
environment = "preview"
secrets = ["FLY_TOKEN_PREVIEWS_DB", "FLY_TOKEN_PREVIEW_01"]
what = "The previews' deploy tokens"
expires = 2027-03-05
renew = "Renewing the previews' tokens"
"""
UNDATED = """
[credential.login]
environment = "agent"
secrets = ["CLAUDE_CODE_OAUTH_TOKEN"]
what = "The owner's Claude login token"
reason = "Nobody wrote down when it was made."
renew = "The login token"
"""


def with_date(entry: str, when: str) -> str:
    return re.sub(r"expires = \S+", f"expires = {when}", entry)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "credentials.toml"
    path.write_text(text, encoding="utf-8")
    return path


def report(tmp_path: Path, text: str, today: date = TODAY) -> Any:
    return script.report(script.read(write(tmp_path, text)), today)


def due(found: Any) -> list[str]:
    return [item.credential.key for item in found.due]


# --- which are due ---------------------------------------------------------------------------------


def test_21_days_out_is_due_and_22_is_not(tmp_path: Path) -> None:
    assert due(report(tmp_path, WEB)) == ["web-deploy"]
    assert due(report(tmp_path, with_date(WEB, "2027-02-26"))) == []


def test_an_undated_credential_is_never_due(tmp_path: Path) -> None:
    found = report(tmp_path, UNDATED + PREVIEWS, today=date(2030, 1, 1))
    assert due(found) == ["preview-deploy"], "the dated one has long expired; the undated one raises nothing"
    assert found.told() == {"preview-deploy": "expired:2027-03-05"}


def test_the_soonest_is_listed_first(tmp_path: Path) -> None:
    assert due(report(tmp_path, PREVIEWS + WEB, today=date(2027, 2, 20))) == ["web-deploy", "preview-deploy"]


# --- what the issue says ---------------------------------------------------------------------------


def test_the_body_holds_names_dates_and_the_runbook_section_alone(tmp_path: Path) -> None:
    found = report(tmp_path, WEB + PREVIEWS + UNDATED)
    assert found.title() == "1 credential expires within 21 days"
    body = found.body()
    assert "| `production` | `FLY_API_TOKEN` | expires on 2027-02-25, in 21 days |" in body
    assert 'infra/README.md, "12. The deploy workflow"' in body
    assert "infra/credentials.toml" in body
    assert "FLY_TOKEN_PREVIEW" not in body, "the previews' tokens are 29 days away"
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in body
    assert "deploy token" not in body, "the description stays in the file"
    assert "@" not in body


def test_an_expired_credential_is_said_to_be_expired(tmp_path: Path) -> None:
    found = report(tmp_path, WEB + PREVIEWS, today=date(2027, 3, 1))
    assert found.title() == "2 credentials are expiring or have expired"
    body = found.body()
    assert "expired on 2027-02-25" in body
    assert "expires on 2027-03-05, in 4 days" in body


def test_one_expired_credential_is_named_so_in_the_title(tmp_path: Path) -> None:
    assert report(tmp_path, WEB, today=date(2027, 3, 1)).title() == "1 credential has expired"


def test_the_last_day_is_said_as_today_and_one_day_as_one(tmp_path: Path) -> None:
    assert "expires today, 2027-02-25" in report(tmp_path, WEB, today=date(2027, 2, 25)).body()
    assert "expires on 2027-02-25, in 1 day |" in report(tmp_path, WEB, today=date(2027, 2, 24)).body()


def test_a_day_nearer_is_no_change_and_expiring_is(tmp_path: Path) -> None:
    first = report(tmp_path, WEB).told()
    assert report(tmp_path, WEB, today=date(2027, 2, 5)).told() == first
    assert report(tmp_path, WEB, today=date(2027, 2, 26)).told() != first


def test_the_change_names_what_came_due_and_what_left(tmp_path: Path) -> None:
    before = {"web-deploy": "expiring:2027-02-25", "gone": "expiring:2027-02-28"}
    found = report(tmp_path, with_date(WEB, "2027-05-26") + PREVIEWS, today=date(2027, 2, 20))
    change = found.change(before)
    assert "- `FLY_TOKEN_PREVIEWS_DB`, `FLY_TOKEN_PREVIEW_01` in `preview` expires on 2027-03-05" in change
    assert "- `FLY_API_TOKEN` in `production` is no longer within 21 days of its expiry." in change
    assert "- `gone`, no longer in the file, is no longer within 21 days of its expiry." in change
    assert "@" not in change


@pytest.mark.parametrize(
    "planted",
    [
        "web`-deploy",
        "line\nbreak",
        "@owner",
        "#1",
        "[a](https://example.com)",
        "<b>x</b>",
        "Web-Deploy",
        "9x",
        "",
    ],
)
def test_a_key_planted_in_the_hidden_line_never_reaches_the_comment(tmp_path: Path, planted: str) -> None:
    """Anyone who can edit the issue's body can write the hidden line. Only a key of the shape a
    credential's name has is written back."""
    change = report(tmp_path, WEB).change({planted: "expiring:2027-01-01"})
    if planted:
        assert planted not in change
    assert "- An entry no longer in the file is no longer within 21 days of its expiry." in change
    assert "@" not in change


def test_a_well_formed_key_gone_from_the_file_is_named(tmp_path: Path) -> None:
    change = report(tmp_path, WEB).change({"old-token": "expiring:2027-01-01"})
    assert "- `old-token`, no longer in the file, is no longer within 21 days of its expiry." in change


def test_a_credential_that_expires_is_said_in_the_change(tmp_path: Path) -> None:
    found = report(tmp_path, WEB, today=date(2027, 2, 26))
    assert "`FLY_API_TOKEN` in `production` expired on 2027-02-25" in found.change(
        {"web-deploy": "expiring:x"}
    )


# --- the file's checks -----------------------------------------------------------------------------

HOSTILE_HEADINGS = [
    "[a link](https://example.com)",
    "<img src=x>",
    "A | B | C",
    "<!-- the rest is hidden",
    "\uff20owner",
    "&#64;owner",
    "The login token\r",
    "infra/README.md <!-- credential-check: {} -->",
    "@owner",
    "",
    "A" * 121,
    "www.example.com",
    "See GH-12",
    "See gh-12",
    "Commit deadbeef",
    "Run 1234567",
    "See GHSA-jfh8-c2jp-5v3q",
    "see ghsa-jfh8-c2jp-5v3q",
]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (WEB.replace('what = "', 'colour = "red"\nwhat = "'), "colour"),
        ("[elsewhere]\nx = 1\n" + WEB, "elsewhere"),
        (with_date(WEB, "2027-02-30"), "isn't TOML"),
        (with_date(WEB, '"next March"'), "next March"),
        (with_date(WEB, '"2027-02-25"'), "2027-02-25"),
        (with_date(WEB, "2027-02-25T10:00:00"), "a date"),
        (WEB + PREVIEWS.replace("FLY_TOKEN_PREVIEWS_DB", "FLY_API_TOKEN"), "FLY_API_TOKEN"),
        (WEB.replace('["FLY_API_TOKEN"]', '["FLY_API_TOKEN", "FLY_API_TOKEN"]'), "FLY_API_TOKEN"),
        (re.sub(r"expires = .*\n", "", WEB), "reason"),
        (UNDATED.replace('reason = "', 'expires = 2027-01-01\nreason = "'), "reason"),
        (UNDATED.replace('reason = "Nobody wrote down when it was made."', "reason = 3"), "reason"),
        (UNDATED.replace('reason = "Nobody wrote down when it was made."', 'reason = " "'), "reason"),
        (WEB.replace('what = "The web app\'s deploy token"', "what = 3"), "what"),
        (WEB.replace('"production"', '"production @owner"'), "environment"),
        (WEB.replace('"FLY_API_TOKEN"', '"fly token"'), "fly token"),
        (WEB.replace('["FLY_API_TOKEN"]', "[]"), "secrets"),
        (WEB.replace('"production"', '"' + "p" * 61 + '"'), "environment"),
        (WEB.replace('"FLY_API_TOKEN"', '"' + "F" * 61 + '"'), "F" * 61),
        (re.sub(r"renew = .*\n", "", WEB), "renew"),
        (WEB.replace("[credential.web-deploy]", "[credential.Web_Deploy]"), "Web_Deploy"),
        ("", "no credential"),
        ("note = 1\n" + WEB, "note"),
    ],
    ids=[
        "an unknown key",
        "an unknown table",
        "a date that doesn't exist",
        "a date that doesn't parse",
        "a date written as a string",
        "a date with a time",
        "a secret listed in two entries",
        "a secret listed twice in one",
        "neither a date nor a reason",
        "a date and a reason",
        "a reason that isn't text",
        "an empty reason",
        "a description that isn't text",
        "an environment that isn't a name",
        "a secret that isn't a name",
        "no secrets",
        "an environment of 61 characters",
        "a secret's name of 61 characters",
        "no runbook section",
        "a name that isn't lower case",
        "an empty file",
        "a key outside any table",
    ],
)
def test_a_malformed_file_is_refused_naming_the_file(tmp_path: Path, text: str, said: str) -> None:
    path = write(tmp_path, text)
    with pytest.raises(script.FileError) as refused:
        script.read(path)
    assert said in str(refused.value)
    assert str(path) in str(refused.value), "the refusal names the file it was given"


@pytest.mark.parametrize("heading", HOSTILE_HEADINGS)
def test_a_runbook_section_that_isnt_plain_text_is_refused(tmp_path: Path, heading: str) -> None:
    """The heading is written into a public issue, so it may hold nothing a renderer reads as more."""
    path = write(tmp_path, WEB.replace('renew = "12. The deploy workflow"', f"renew = {json.dumps(heading)}"))
    with pytest.raises(script.FileError, match="renew"):
        script.read(path)


def test_a_file_that_isnt_utf_8_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "credentials.toml"
    path.write_bytes(WEB.replace("web app's", "web app\u2019s").encode("utf-16"))
    with pytest.raises(script.FileError, match=re.escape(str(path))):
        script.read(path)


def test_a_refusal_fails_the_run_and_calls_no_gh(tmp_path: Path) -> None:
    stand_in = issue_gh(tmp_path)
    path = write(tmp_path, with_date(WEB, '"next March"'))
    result = run_main(
        SCRIPT, ["--file", str(path)], script_env(stand_in["bin"], FAKE_GH_LOG=str(stand_in["log"]))
    )
    assert result.returncode == 1
    assert str(path) in result.stderr
    assert logged_calls(stand_in["log"]) == []


def test_a_today_that_isnt_a_date_fails_the_run(tmp_path: Path) -> None:
    stand_in = issue_gh(tmp_path)
    path = write(tmp_path, WEB)
    environ = script_env(stand_in["bin"], FAKE_GH_LOG=str(stand_in["log"]))
    result = run_main(SCRIPT, ["--file", str(path), "--today", "the fourth"], environ)
    assert result.returncode != 0
    assert logged_calls(stand_in["log"]) == []


# --- the script as a program -----------------------------------------------------------------------


def run(tmp_path: Path, text: str, today: str, *args: str, **env: str) -> tuple[Any, dict[str, Path]]:
    stand_in = issue_gh(tmp_path / "gh")
    path = write(tmp_path, text)
    environ = script_env(stand_in["bin"], FAKE_GH_LOG=str(stand_in["log"]), **env)
    command = [sys.executable, str(SCRIPT), "--file", str(path), "--today", today, *args]
    done = subprocess.run(command, env=environ, capture_output=True, text=True, timeout=60, check=False)
    return done, stand_in


def test_a_run_opens_the_issue(tmp_path: Path) -> None:
    done, stand_in = run(tmp_path, WEB + UNDATED, "2027-02-04", "--assignee", "the-owner")
    assert done.returncode == 0, done.stderr
    calls = logged_calls(stand_in["log"])
    assert [call["args"][:2] for call in calls] == [
        ["issue", "list"],
        ["label", "create"],
        ["issue", "create"],
    ]
    created = calls[-1]
    assert flag(created["args"], "--label") == ["credential-expiring"]
    assert flag(created["args"], "--assignee") == ["the-owner"]
    assert flag(created["args"], "--title") == ["1 credential expires within 21 days"]
    assert created["sent"].endswith('<!-- credential-check: {"web-deploy": "expiring:2027-02-25"} -->\n')


def test_a_run_closes_the_issue_once_the_date_is_changed(tmp_path: Path) -> None:
    opened = [{"number": 7, "body": '<!-- credential-check: {"web-deploy": "expiring:2027-02-25"} -->'}]
    done, stand_in = run(
        tmp_path, with_date(WEB, "2027-05-26"), "2027-02-04", FAKE_GH_OPEN=json.dumps(opened)
    )
    assert done.returncode == 0, done.stderr
    calls = logged_calls(stand_in["log"])
    assert [call["args"][:2] for call in calls] == [["issue", "list"], ["issue", "close"]]
    assert calls[-1]["args"][2] == "7"


# --- the real file, the runbook and the workflows --------------------------------------------------


def headings(markdown: str) -> set[str]:
    return {match.group(1).strip() for match in re.finditer(r"^#{1,6} (.+)$", markdown, re.M)}


def test_the_real_file_passes_the_checks_and_names_real_runbook_sections() -> None:
    credentials = script.read(CREDENTIALS)
    sections = headings(RUNBOOK.read_text(encoding="utf-8"))
    missing = {item.key: item.renew for item in credentials.values() if item.renew not in sections}
    assert not missing, f"not a heading in infra/README.md: {missing}"


def test_the_first_issue_opens_21_days_before_the_earliest_date() -> None:
    """Worked out from the file, so renewing a token and moving its date on fails nothing."""
    credentials = script.read(CREDENTIALS)
    dated = [item for item in credentials.values() if item.expires is not None]
    assert dated, "the file has no dated credential, so the check can never raise anything"
    earliest = min(item.expires for item in dated)
    first = earliest - timedelta(days=21)
    soonest = sorted(item.key for item in dated if item.expires == earliest)
    assert due(script.report(credentials, first - timedelta(days=1))) == []
    assert due(script.report(credentials, first)) == soonest


def runbook_section(runbook: str, heading: str) -> str:
    """A `##` section of the runbook, from its heading to the next `##` heading or the end."""
    start = runbook.find(f"\n## {heading}\n")
    assert start >= 0, f"infra/README.md has no section headed '## {heading}'"
    end = runbook.find("\n## ", start + 1)
    return runbook[start:] if end < 0 else runbook[start:end]


def test_a_section_is_read_to_the_end_when_it_is_the_last() -> None:
    runbook = "# Title\n\n## First\n\nOne.\n\n## Last\n\nTwo.\n### Inside\n\nThree.\n"
    assert runbook_section(runbook, "First") == "\n## First\n\nOne.\n"
    assert runbook_section(runbook, "Last").endswith("Three.\n")
    with pytest.raises(AssertionError, match="no section headed '## Missing'"):
        runbook_section(runbook, "Missing")


def test_no_date_is_restated_in_the_files_header_or_the_runbooks_section() -> None:
    """A date written in prose goes stale when a token is renewed: the file's entries hold the dates.

    No date at all may stand in the file's header, the comment before its first table, or in the
    runbook's "Credentials that expire", so changing an entry's date can never fail this. A comment
    beside an entry may say where its date came from.
    """
    text = CREDENTIALS.read_text(encoding="utf-8")
    header = text[: text.index("\n[")]
    section = runbook_section(RUNBOOK.read_text(encoding="utf-8"), "Credentials that expire")
    assert "Renewing the jobs app's deploy token" in section
    iso_date = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
    assert iso_date.findall(header) == []
    assert iso_date.findall(section) == []


class UnreadableSecretsError(AssertionError):
    """A workflow reaches secrets in a way this reader can't name, so it can't tell what is listed."""


# `secrets.NAME`, `secrets['NAME']`, and `secrets[format('PREFIX{0}', ...)]` for a prefix in
# `FORMAT_PREFIXES`, in a job of that prefix's environment. GitHub reads `secrets` and a secret's name
# without regard to case. Any other `secrets` in an expression, such as `secrets[inputs.name]`,
# `toJSON(secrets)` or another `format`, is unreadable: a prefix could reach a secret this file
# doesn't list, and the check would pass whatever the workflow reached.
SECRET_REFERENCE = re.compile(
    r"\bsecrets\b(?:\.(?P<dot>[A-Za-z_][A-Za-z0-9_]*)"
    r"|\[\s*'(?P<quoted>[A-Za-z_][A-Za-z0-9_]*)'\s*\]"
    r"|\[\s*format\(\s*'(?P<prefix>[A-Za-z_][A-Za-z0-9_]*)\{0\}'\s*,\s*[A-Za-z0-9_.-]+\s*\)\s*\])?",
    re.I,
)
# The one family of secrets a workflow may reach through `format`, and the environment that holds it:
# `preview.yml` reaches a slot's token as `format('FLY_TOKEN_PREVIEW_{0}', ...)`.
FORMAT_PREFIXES = {"FLY_TOKEN_PREVIEW_": "preview"}
# GitHub gives every run this one, and it never expires.
AUTOMATIC = frozenset({"GITHUB_TOKEN"})


def inherits_secrets(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            (str(key).lower() == "secrets" and str(inner).lower() == "inherit") or inherits_secrets(inner)
            for key, inner in value.items()
        )
    if isinstance(value, list):
        return any(inherits_secrets(inner) for inner in value)
    return False


def job_environment(job: Any) -> str | None:
    """The environment a job names, written as a name or as `name:` under `environment:`."""
    named = job.get("environment") if isinstance(job, dict) else None
    named = named.get("name") if isinstance(named, dict) else named
    return named if isinstance(named, str) else None


def secret_references(workflow: Any) -> tuple[set[str], set[str]]:
    """The secret names a parsed workflow uses, upper-cased, and the prefixes of names it builds with
    `format`.

    Raises on any use of secrets it can't name.
    """
    if inherits_secrets(workflow):
        raise UnreadableSecretsError("secrets: inherit passes every secret on")
    names: set[str] = set()
    prefixes: set[str] = set()
    outside = {key: value for key, value in workflow.items() if key != "jobs"}
    places = [
        (None, outside),
        *((job_environment(job), job) for job in (workflow.get("jobs") or {}).values()),
    ]
    for environment, value in places:
        for inner in secrets_named(value):
            for found in SECRET_REFERENCE.finditer(inner):
                if found["dot"] or found["quoted"]:
                    names.add((found["dot"] or found["quoted"]).upper())
                elif found["prefix"] and environment is not None:
                    prefix = found["prefix"].upper()
                    if FORMAT_PREFIXES.get(prefix) != environment:
                        raise UnreadableSecretsError(
                            f"format('{found['prefix']}{{0}}') in a job of the environment {environment!r} "
                            f"isn't on FORMAT_PREFIXES: ${{{{ {inner} }}}}"
                        )
                    prefixes.add(prefix)
                else:
                    raise UnreadableSecretsError(f"can't name the secret in ${{{{ {inner} }}}}")
    return names - AUTOMATIC, prefixes


def a_workflow(env: dict[str, str] | None = None, **job: Any) -> dict[str, Any]:
    return {
        "on": {"push": None},
        "jobs": {"a": {"runs-on": "x", **job, "steps": [{"run": "true", "env": env or {}}]}},
    }


def test_the_reader_names_every_readable_form() -> None:
    # A comment in the file is gone once it is parsed, so `secrets.IN_A_COMMENT` is never counted.
    workflow = a_workflow(
        {
            "A": "${{ secrets.ONE }}",
            "B": "${{ secrets['TWO'] }}",
            "C": "${{ secrets[format('FLY_TOKEN_PREVIEW_{0}', needs.x.outputs.slot)] }}",
            "D": "${{ secrets.GITHUB_TOKEN }}",
            "E": "${{ github.token }}",
            "F": "${{ SECRETS.FOUR }}",
            "G": "${{ Secrets['five'] }}",
            "H": "${{ secrets.six_lower }}",
        },
        environment={"name": "preview", "deployment": False},
    )
    names, prefixes = secret_references(workflow)
    assert names == {"ONE", "TWO", "FOUR", "FIVE", "SIX_LOWER"}
    assert prefixes == {"FLY_TOKEN_PREVIEW_"}


def test_the_previews_own_format_is_read() -> None:
    """`preview.yml` reaches a slot's token through `format`, in a job of the `preview` environment."""
    names, prefixes = secret_references(load_workflow("preview.yml"))
    assert prefixes == {"FLY_TOKEN_PREVIEW_"}
    assert "FLY_TOKEN_PREVIEWS_DB" in names


@pytest.mark.parametrize(
    "workflow",
    [
        a_workflow({"A": "${{ secrets[inputs.name] }}"}),
        a_workflow({"A": "${{ secrets[matrix.x] }}"}),
        a_workflow({"A": "${{ toJSON(secrets) }}"}),
        a_workflow({"A": "${{ toJSON(Secrets) }}"}),
        a_workflow({"A": "${{ secrets[format('{0}', inputs.x)] }}"}),
        a_workflow({"A": "${{ secrets[format('FLY_{0}', inputs.x)] }}"}),
        a_workflow({"A": "${{ secrets[format('FLY_TOKEN_{0}_{1}', inputs.x, inputs.y)] }}"}),
        a_workflow({"A": "${{ secrets[format('FLY_TOKEN_PREVIEW_{0}', format('{0}', inputs.x))] }}"}),
        a_workflow({"A": "${{ secrets['ONE' || 'TWO'] }}"}),
        a_workflow({"A": "${{ secrets[format('FLY_API_{0}', inputs.x)] }}"}, environment="production"),
        a_workflow(
            {"A": "${{ secrets[format('FLY_TOKEN_PREVIEW_{0}', inputs.x)] }}"}, environment="production"
        ),
        a_workflow({"A": "${{ secrets[format('FLY_TOKEN_PREVIEW_{0}', inputs.x)] }}"}),
        {
            "on": {"push": None},
            "env": {"A": "${{ secrets[format('FLY_TOKEN_PREVIEW_{0}', github.run_id)] }}"},
            "jobs": {"a": {"runs-on": "x", "environment": "preview", "steps": [{"run": "true"}]}},
        },
        {"on": {"push": None}, "jobs": {"a": {"uses": "./.github/workflows/b.yml", "secrets": "inherit"}}},
    ],
    ids=[
        "an input's name",
        "a matrix value",
        "all of them as JSON",
        "all of them as JSON, capitalised",
        "a format with no prefix",
        "a format with a short prefix",
        "a format with two placeholders",
        "a format inside a format",
        "an expression between the brackets",
        "a format whose prefix isn't on the list",
        "a listed prefix in another environment's job",
        "a listed prefix in a job with no environment",
        "a listed prefix outside any job",
        "secrets: inherit",
    ],
)
def test_the_reader_refuses_a_form_it_cannot_name(workflow: dict[str, Any]) -> None:
    with pytest.raises(UnreadableSecretsError):
        secret_references(workflow)


def test_every_secret_a_workflow_uses_has_its_expiry_recorded() -> None:
    listed = {name for item in script.read(CREDENTIALS).values() for name in item.secrets}
    assert WORKFLOW_FILES
    missing: list[str] = []
    found_any = False
    for path in WORKFLOW_FILES:
        names, prefixes = secret_references(load_workflow(path.name))
        found_any = found_any or bool(names)
        missing += [f"{path.name}: {name}" for name in sorted(names - listed)]
        missing += [
            f"{path.name}: nothing listed starts with {prefix}"
            for prefix in sorted(prefixes)
            if not any(name.startswith(prefix) for name in listed)
        ]
    assert found_any, "the reader found no secret in any workflow, so it reads nothing"
    assert not missing, "add each to infra/credentials.toml with its expiry:\n" + "\n".join(missing)


def test_every_preview_slots_token_is_listed() -> None:
    """`preview.yml` reaches a slot's token through `format`, so each slot's is named here."""
    import tomllib

    with (REPO_ROOT / "infra" / "fly" / "preview-slots.toml").open("rb") as file:
        slots = tomllib.load(file)["slots"]
    listed = {name for item in script.read(CREDENTIALS).values() for name in item.secrets}
    assert {f"FLY_TOKEN_PREVIEW_{slot:02d}" for slot in range(1, slots + 1)} <= listed


def test_the_workflow_holds_no_secret_and_runs_when_the_docs_say() -> None:
    workflow = load_workflow("credential-check.yml")
    assert workflow["permissions"] == {"contents": "read", "issues": "write"}
    for name, job in jobs(workflow).items():
        assert "environment" not in job, name
        assert "permissions" not in job, name
        assert "secrets" not in job, name
    assert secrets_named(workflow) == []
    assert "infra/credential_issue.py" in " ".join(strings(workflow))
    on = triggers(workflow)
    assert set(on) == {"schedule", "workflow_dispatch"}
    [cron] = [entry["cron"] for entry in on["schedule"]]
    minute, hour = cron.split()[:2]
    assert cron == f"{minute} {hour} * * *"
    stated = f"{int(hour):02d}:{int(minute):02d} UTC"
    for doc in (RUNBOOK, REPO_ROOT / "docs" / "architecture" / "layout-and-conventions.md"):
        assert stated in doc.read_text(encoding="utf-8"), doc
