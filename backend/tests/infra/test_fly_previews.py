"""`infra/fly_previews.py` gives a pull request one of ten preview apps, deploys it there and gives it up.

The script's `main` is run in this process, with the repository's own settings,
against a stand-in `fly` on `PATH` that keeps the machines and volumes of each
app in a file and records every call, with the token it was given. One test
runs it as a program, as the workflow does.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess
import sys
import tomllib
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    assert_no_runner_commands,
    flag,
    install_stand_in,
    jobs,
    load_workflow,
    logged_calls,
    run_main,
    script_env,
    use_env,
)
from tests.infra.support import load_script as load_infra_script

SCRIPT = REPO_ROOT / "infra" / "fly_previews.py"
SETTINGS = tomllib.loads((REPO_ROOT / "infra" / "fly" / "preview-slots.toml").read_text())
DB_APP = "openantiquity-previews-db"
APPS = [f"openantiquity-preview-{slot:02d}" for slot in range(1, 11)]
COMMIT = "c" * 40
# What `claim` exits with when every slot is taken: its own, not argparse's 2 or a failure's 1.
ALL_TAKEN = 3

FAKE_FLY = r"""#!/usr/bin/env python3
import json, os, sys
from datetime import datetime, timezone
args = sys.argv[1:]
state_path = os.environ["FAKE_FLY_STATE"]
with open(state_path) as f:
    state = json.load(f)
with open(os.environ["FAKE_FLY_LOG"], "a") as out:
    out.write(json.dumps({"args": args, "token": os.environ.get("FLY_API_TOKEN")}) + "\n")

def value(*names):
    for i, arg in enumerate(args):
        if arg in names:
            return args[i + 1]
    return None

def values(*names):
    return [args[i + 1] for i, arg in enumerate(args) if arg in names]

app_name = value("--app", "-a")
app = state["apps"].setdefault(app_name, {"machines": [], "volumes": []})

def save():
    with open(state_path, "w") as f:
        json.dump(state, f)

def fail(message):
    save()
    sys.exit(message)

state["counter"] = state.get("counter", 0) + 1
if args[:2] == ["machine", "list"] and app_name in state.get("list_fails", {}):
    fail(state["list_fails"][app_name])
elif args[:2] == ["machine", "list"] and app_name in state.get("list_hangs", []):
    import time
    time.sleep(30)
elif args[:2] == ["machine", "list"] and app_name in state.get("list_prints", {}):
    print(state["list_prints"][app_name])
elif args[:2] == ["machine", "list"]:
    # The template shows its state as it is for this many listings, then stopped.
    if "template_stops_after" in state:
        if state["template_stops_after"] > 0:
            state["template_stops_after"] -= 1
        else:
            del state["template_stops_after"]
            for m in app["machines"]:
                if m["name"] == "template":
                    m["state"] = "stopped"
    print(json.dumps(app["machines"]))
elif args[:2] == ["volumes", "list"]:
    print(json.dumps(app["volumes"]))
elif args[:2] == ["volumes", "fork"]:
    if args[2] not in [v["id"] for v in app["volumes"]]:
        fail("Error: volume not found")
    volume = {
        "id": f"vol_fork{state['counter']}", "name": value("--name", "-n"), "state": "hydrating",
        "attached_machine_id": None, "created_at": datetime.now(timezone.utc).isoformat(),
    }
    app["volumes"].append(volume)
    # A copy wakes the template just after this fork, and it runs for this many listings.
    if "wake_template_on_fork" in state:
        state["template_stops_after"] = state.pop("wake_template_on_fork")
        for m in app["machines"]:
            if m["name"] == "template":
                m["state"] = "started"
    print(json.dumps(volume))
elif args[:2] == ["machine", "run"]:
    name = value("--name", "-n")
    if name in state.get("taken", []) or name in [m["name"] for m in app["machines"]]:
        fail("Error: could not create machine: unique machine name violation")
    if state.get("fail_run"):
        fail("Error: out of capacity in lhr")
    metadata = dict(pair.split("=", 1) for pair in values("--metadata", "-m"))
    machine_id = f"m{state['counter']}"
    mounted = [spec.split(":", 1)[0] for spec in values("--volume", "-v")]
    for volume in app["volumes"]:
        if volume["id"] in mounted:
            volume["attached_machine_id"] = machine_id
    made = {
        "id": machine_id, "name": name, "state": "started",
        "created_at": "2026-12-05T10:00:00Z", "config": {"metadata": metadata},
    }
    if state.get("listing_lags"):
        state["lagging"] = made
    else:
        app["machines"].append(made)
    if state.get("fail_run_after_create"):
        fail("Error: timeout waiting for machine to start")
elif args[:2] == ["machine", "destroy"]:
    app["machines"] = [m for m in app["machines"] if m["id"] != args[2]]
    for volume in app["volumes"]:
        if volume.get("attached_machine_id") == args[2]:
            volume["attached_machine_id"] = None
    # Another run forks a volume for the slot while this one releases it.
    if app_name.endswith("-db") and state.get("fork_during_release"):
        app["volumes"].append(state.pop("fork_during_release"))
    if state.get("die_after_machine_destroy"):
        fail("Error: the runner was stopped")
elif args[:2] == ["volumes", "destroy"]:
    if state.get("volume_destroy_failures", 0) > 0:
        state["volume_destroy_failures"] -= 1
        fail("Error: volume is attached to a machine")
    app["volumes"] = [v for v in app["volumes"] if v["id"] != args[2]]
elif args[:2] == ["ssh", "console"]:
    command = value("--command", "-C")
    if state.get("hang_on") and state["hang_on"] in command:
        import time
        time.sleep(30)
    if "pg_isready" in command:
        if state.get("isready_silent"):
            pass
        elif state.get("not_ready"):
            print("/var/run/postgresql:5432 - no response")
            fail(2)
        elif state.get("recovering"):
            # What pg_isready prints for a server still in recovery.
            print("/var/run/postgresql:5432 - rejecting connections")
            fail(1)
        else:
            print("/var/run/postgresql:5432 - accepting connections")
    elif "DROP DATABASE" in command and state.get("fail_drop"):
        # A preview's code is a superuser here, so this text can be anything it chooses.
        print(state.get("drop_error", "ERROR: permission denied"), file=sys.stderr)
        fail(1)
elif args[:1] == ["deploy"]:
    # What the build prints, written as it comes, carriage returns and all.
    sys.stdout.write(state.get("deploy_prints", ""))
    sys.stdout.flush()
    sys.stderr.write(state.get("deploy_prints_err", ""))
    sys.stderr.flush()
    if state.get("fail_deploy"):
        fail(state.get("deploy_exit", 1))
if state.get("lagging") and args[:2] == ["machine", "list"]:
    # The listing catches up after the first time it is read.
    app["machines"].append(state.pop("lagging"))
save()
"""


def machine(
    name: str,
    metadata: dict[str, str] | None = None,
    machine_id: str | None = None,
    state: str = "started",
) -> dict[str, Any]:
    return {
        "id": machine_id or f"id-{name}",
        "name": name,
        "state": state,
        "created_at": "2026-12-04T09:30:00Z",
        "config": {"metadata": metadata or {}},
    }


def slot_machine(slot: int, pr: int) -> dict[str, Any]:
    group = f"preview-{slot:02d}"
    return machine(group, {"fly_process_group": group, "pr": str(pr)})


def slot_volume(slot: int, volume_id: str, minutes_old: int, attached: str | None = None) -> dict[str, Any]:
    """A slot's volume as `fly volumes list --json` gives it."""
    made = datetime.now(UTC) - timedelta(minutes=minutes_old)
    return {
        "id": volume_id,
        "name": f"preview_{slot:02d}",
        "state": "created",
        "attached_machine_id": attached,
        "created_at": made.isoformat().replace("+00:00", "Z"),
    }


# The template sleeps between nightly copies.
TEMPLATE_MACHINE = machine("template", {"fly_process_group": "template"}, "id-template", "stopped")
TEMPLATE_VOLUME = {
    "id": "vol_template",
    "name": "template",
    "state": "created",
    "attached_machine_id": None,
    "created_at": "2026-11-01T00:00:00Z",
}


class Fly:
    """The stand-in's state, and what it was asked."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        install_stand_in(self.bin, "fly", FAKE_FLY)
        self.state_path = root / "state.json"
        self.log = root / "fly.jsonl"
        self.write(
            {
                "apps": {
                    DB_APP: {"machines": [TEMPLATE_MACHINE], "volumes": [TEMPLATE_VOLUME]},
                    **{app: {"machines": [], "volumes": []} for app in APPS},
                }
            }
        )

    def read(self) -> dict[str, Any]:
        return json.loads(self.state_path.read_text())

    def write(self, state: dict[str, Any]) -> None:
        self.state_path.write_text(json.dumps(state))

    def update(self, **values: Any) -> None:
        self.write(self.read() | values)

    def add(self, app: str, kind: str, *entries: dict[str, Any]) -> None:
        state = self.read()
        state["apps"][app][kind].extend(entries)
        self.write(state)

    def template_state(self, value: str) -> None:
        state = self.read()
        for found in state["apps"][DB_APP]["machines"]:
            if found["name"] == "template":
                found["state"] = value
        self.write(state)

    def machines(self, app: str = DB_APP) -> list[dict[str, Any]]:
        return self.read()["apps"][app]["machines"]

    def volumes(self, app: str = DB_APP) -> list[dict[str, Any]]:
        return self.read()["apps"][app]["volumes"]

    def calls(self) -> list[dict[str, Any]]:
        return logged_calls(self.log)

    def commands(self) -> list[list[str]]:
        return [call["args"] for call in self.calls()]


@pytest.fixture
def fly(tmp_path: Path) -> Fly:
    return Fly(tmp_path)


# Every token the script reads, which a test gives only when it means to.
TOKEN_PREFIXES = ("FLY_TOKEN_", "FLY_API_TOKEN", "FLY_ACCESS_TOKEN", "FLY_SLOT_TOKEN")


def fly_env(fly: Fly, **env: str) -> dict[str, str]:
    return script_env(
        fly.bin, drop=TOKEN_PREFIXES, FAKE_FLY_STATE=str(fly.state_path), FAKE_FLY_LOG=str(fly.log), **env
    )


def run(fly: Fly, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run the script's `main` with `args`, and `env` added to the environment."""
    return run_main(SCRIPT, args, fly_env(fly, **env))


def made(fly: Fly, *head: str) -> list[list[str]]:
    return [command for command in fly.commands() if command[: len(head)] == list(head)]


# claim


def test_claim_takes_the_lowest_free_slot_and_starts_its_database_on_a_fork(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(1, 7), slot_machine(3, 9))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "02"
    (fork,) = made(fly, "volumes", "fork")
    assert fork[2] == "vol_template"
    assert flag(fork, "--app") == [DB_APP]
    assert flag(fork, "--name") == ["preview_02"]
    (started,) = made(fly, "machine", "run")
    assert started[2] == SETTINGS["database"]["image"]
    assert flag(started, "--app") == [DB_APP]
    assert flag(started, "--name") == ["preview-02"]
    assert flag(started, "--metadata") == ["fly_process_group=preview-02", "pr=42"]
    (forked,) = [volume for volume in fly.volumes() if volume["name"] == "preview_02"]
    assert flag(started, "--volume") == [f"{forked['id']}:{SETTINGS['database']['mount']}"]
    assert flag(started, "--vm-size") == ["shared-cpu-1x"]
    assert flag(started, "--vm-memory") == ["1024"]
    assert flag(started, "--env") == ["PGDATA=/var/lib/postgresql/data/pgdata"]
    # Postgres gets time to shut down cleanly when the machine is stopped.
    (config,) = flag(started, "--machine-config")
    assert json.loads(config) == {"stop_config": {"timeout": "120s", "signal": "SIGINT"}}
    command = started[started.index("--") + 1 :]
    assert command[:3] == ["postgres", "-c", "wal_level=minimal"]


def test_claim_waits_for_the_database_and_drops_a_half_made_copy(fly: Fly) -> None:
    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    entered = made(fly, "ssh", "console")
    assert [flag(command, "--app") for command in entered] == [[DB_APP]] * len(entered)
    (machine_id,) = {flag(command, "--machine")[0] for command in entered}
    assert machine_id == next(m["id"] for m in fly.machines() if m["name"] == "preview-01")
    asked = [flag(command, "--command")[0] for command in entered]
    assert "pg_isready -U postgres" in asked[0]
    # Both leftovers of a nightly copy the fork may hold.
    assert "DROP DATABASE IF EXISTS incoming WITH (FORCE)" in " ".join(asked[1:])
    assert "DROP DATABASE IF EXISTS site_old WITH (FORCE)" in " ".join(asked[1:])


def test_a_second_claim_for_the_same_pull_request_makes_nothing(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(1, 7), slot_machine(4, 42))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "04"
    assert made(fly, "volumes", "fork") == []
    assert made(fly, "machine", "run") == []


def test_a_slot_taken_meanwhile_moves_the_claim_on_and_removes_the_fork(fly: Fly) -> None:
    # Another pull request made preview-01 between this one's list and its run.
    fly.update(taken=["preview-01"])

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "02"
    forks = made(fly, "volumes", "fork")
    assert [flag(command, "--name") for command in forks] == [["preview_01"], ["preview_02"]]
    assert [volume["name"] for volume in fly.volumes()] == ["template", "preview_02"]
    (destroyed,) = made(fly, "volumes", "destroy")
    assert flag(destroyed, "--app") == [DB_APP]
    assert destroyed[2].startswith("vol_fork")


def test_any_other_failure_removes_the_fork_and_stops(fly: Fly) -> None:
    fly.update(fail_run=True)

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode not in (0, ALL_TAKEN)
    assert len(made(fly, "volumes", "fork")) == 1
    assert [volume["name"] for volume in fly.volumes()] == ["template"]
    assert "out of capacity" in result.stderr


def test_when_all_ten_are_taken_claim_says_so_with_its_own_status(fly: Fly) -> None:
    fly.add(DB_APP, "machines", *(slot_machine(slot, 100 + slot) for slot in range(1, 11)))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == ALL_TAKEN
    assert "All 10 previews are taken" in result.stderr
    assert made(fly, "volumes", "fork") == []


def test_a_database_that_never_answers_fails_the_claim_after_the_wait(fly: Fly) -> None:
    fly.update(not_ready=True)

    result = run(fly, "claim", "--pr", "42", "--wait", "0")

    assert result.returncode not in (0, ALL_TAKEN)
    assert "pg_isready" in result.stderr
    assert not [c for c in fly.commands() if "DROP DATABASE" in " ".join(c)]


def test_a_pull_request_number_must_be_a_number(fly: Fly) -> None:
    result = run(fly, "claim", "--pr", "42; rm -rf /")

    assert result.returncode != 0
    assert fly.calls() == []


# deploy


def test_deploy_sends_the_commit_to_the_pull_request_s_app(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(3, 42))

    result = run(fly, "deploy", "--pr", "42", "--commit", COMMIT)

    assert result.returncode == 0, result.stderr
    (deploy,) = made(fly, "deploy")
    assert deploy[1] == str(REPO_ROOT)
    assert flag(deploy, "--app") == ["openantiquity-preview-03"]
    assert flag(deploy, "--config") == [str(REPO_ROOT / "infra" / "fly" / "preview.toml")]
    assert flag(deploy, "--dockerfile") == [str(REPO_ROOT / "infra" / "Dockerfile")]
    assert flag(deploy, "--image-label") == [COMMIT]
    assert flag(deploy, "--wait-timeout") == ["10m"]
    assert "--remote-only" in deploy
    assert "--ha=false" in deploy
    # Fly's Depot builder, not its pooled one, with a cache of the app's own: the scope is ignored
    # without a word unless Depot is on and the pool is off.
    assert {"--depot=true", "--builder-pool=false", "--depot-scope=app"} <= set(deploy)
    # The apps' addresses are allocated once, at set-up; a deploy never adds one.
    assert "--no-public-ips" in deploy
    assert flag(deploy, "--env") == [
        "FIELDCLUB_PUBLIC_URL=https://openantiquity-preview-03.fly.dev",
        # The pull request's own prefix: the next pull request in the slot starts empty.
        "FIELDCLUB_S3_PREFIX=pr-42",
        "FIELDCLUB_PREVIEW=42",
    ]
    assert made(fly, "volumes", "fork") == []


def test_deploy_without_a_slot_is_refused(fly: Fly) -> None:
    result = run(fly, "deploy", "--pr", "42", "--commit", COMMIT)

    assert result.returncode != 0
    assert made(fly, "deploy") == []
    assert "claim" in result.stderr


def test_deploy_passes_fly_s_failure_on(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(3, 42))
    fly.update(fail_deploy=True)

    assert run(fly, "deploy", "--pr", "42", "--commit", COMMIT).returncode == 1


def a_tree(root: Path) -> Path:
    """A pull request's checkout: a Dockerfile to build with, and settings of its own that must go unused."""
    (root / "infra" / "fly").mkdir(parents=True)
    # Fly's tool reads a `local_path` on the machine that deploys and puts the file in the app.
    (root / "infra" / "fly" / "preview.toml").write_text(
        '[[files]]\nguest_path = "/app/taken"\nlocal_path = "/proc/self/environ"\n'
    )
    (root / "infra" / "Dockerfile").write_text("FROM scratch\n")
    return root.resolve()


def deploy_from(fly: Fly, tree: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Deploy pull request 42, which holds slot 03, from `tree`, with any other flags and environment."""
    fly.add(DB_APP, "machines", slot_machine(3, 42))
    return run(fly, "deploy", "--pr", "42", "--commit", COMMIT, "--source", str(tree), *args, **env)


# With and without `--slot`: the workflow gives it, and a person deploying by hand need not.
WITH_AND_WITHOUT_SLOT = pytest.mark.parametrize("slot", [(), ("--slot", "03")], ids=["held", "given"])


@WITH_AND_WITHOUT_SLOT
def test_deploy_builds_the_tree_it_is_given_with_the_script_s_own_settings(
    fly: Fly, tmp_path: Path, slot: tuple[str, ...]
) -> None:
    """The workflow runs `main`'s copy of the script and hands it the pull request's checkout."""
    tree = a_tree(tmp_path / "pr")

    result = deploy_from(fly, tree, *slot)

    assert result.returncode == 0, result.stderr
    (deploy,) = made(fly, "deploy")
    assert deploy[1] == str(tree)
    assert flag(deploy, "--app") == ["openantiquity-preview-03"]
    assert flag(deploy, "--dockerfile") == [str(tree / "infra" / "Dockerfile")]
    # Never the tree's own preview.toml: its settings are read on the runner, not on Fly.
    assert flag(deploy, "--config") == [str(REPO_ROOT / "infra" / "fly" / "preview.toml")]
    assert flag(deploy, "--image-label") == [COMMIT]
    assert "FIELDCLUB_PUBLIC_URL=https://openantiquity-preview-03.fly.dev" in flag(deploy, "--env")


@WITH_AND_WITHOUT_SLOT
def test_a_tree_without_a_dockerfile_is_refused(fly: Fly, tmp_path: Path, slot: tuple[str, ...]) -> None:
    tree = a_tree(tmp_path / "pr")
    (tree / "infra" / "Dockerfile").unlink()

    result = deploy_from(fly, tree, *slot)

    assert result.returncode != 0
    assert fly.calls() == []
    assert "infra/Dockerfile" in result.stderr


@pytest.mark.parametrize("linked", ["infra/Dockerfile", "infra", "frontend/public/logo.svg", "docs"])
def test_a_tree_with_a_link_that_leaves_it_is_refused(fly: Fly, tmp_path: Path, linked: str) -> None:
    """The tree isn't trusted: a link could put a file of the runner's into what fly builds."""
    outside = a_tree(tmp_path / "outside")
    (outside / "secret").write_text("")
    tree = a_tree(tmp_path / "pr")
    link = tree / linked
    if link.is_dir():
        target = outside / "infra"
        shutil.rmtree(link)
    else:
        target = outside / "secret"
        link.unlink(missing_ok=True)
        link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)

    result = deploy_from(fly, tree)

    assert result.returncode != 0
    assert fly.calls() == []
    assert linked in result.stderr


def test_a_link_that_goes_nowhere_or_round_in_a_ring_is_refused(fly: Fly, tmp_path: Path) -> None:
    tree = a_tree(tmp_path / "pr")
    (tree / "ring").symlink_to(tree / "ring")

    result = deploy_from(fly, tree)

    assert result.returncode != 0
    assert fly.calls() == []
    assert "ring" in result.stderr


def test_a_link_that_stays_inside_the_tree_is_built(fly: Fly, tmp_path: Path) -> None:
    tree = a_tree(tmp_path / "pr")
    (tree / "Dockerfile.same").symlink_to(Path("infra") / "Dockerfile")

    result = deploy_from(fly, tree)

    assert result.returncode == 0, result.stderr
    assert len(made(fly, "deploy")) == 1


def test_a_source_that_isnt_a_folder_is_refused(fly: Fly, tmp_path: Path) -> None:
    result = run(fly, "deploy", "--pr", "42", "--commit", COMMIT, "--source", str(tmp_path / "nowhere"))

    assert result.returncode != 0
    assert fly.calls() == []


# deploy --slot


def test_deploy_to_a_slot_asks_the_database_app_nothing_and_uses_the_slot_s_token_alone(fly: Fly) -> None:
    """The workflow's deploy step holds one token, under one fixed name, whatever the slot."""
    result = run(
        fly,
        "deploy",
        "--pr",
        "42",
        "--commit",
        COMMIT,
        "--slot",
        "05",
        FLY_SLOT_TOKEN="FlyV1 secret-slot",
        **tokens(),
    )

    assert result.returncode == 0, result.stderr
    (call,) = fly.calls()
    assert call["args"][0] == "deploy"
    assert flag(call["args"], "--app") == ["openantiquity-preview-05"]
    assert call["token"] == "FlyV1 secret-slot"


def test_a_slot_s_own_token_name_isnt_read_with_slot(fly: Fly) -> None:
    """With `--slot` the token is `FLY_SLOT_TOKEN` alone, so the workflow can't give the wrong one."""
    result = run(
        fly, "deploy", "--pr", "42", "--commit", COMMIT, "--slot", "05", FLY_TOKEN_PREVIEW_05="FlyV1 app-05"
    )

    assert result.returncode == 0, result.stderr
    assert [call["token"] for call in fly.calls()] == [None]


@pytest.mark.parametrize("slot", ["5", "00", "11", "99", "005", "0a", "-1", " 05", "05 ", ""])
def test_a_slot_that_isnt_one_of_the_ten_is_refused(fly: Fly, slot: str) -> None:
    result = run(fly, "deploy", "--pr", "42", "--commit", COMMIT, f"--slot={slot}")

    assert result.returncode != 0
    assert fly.calls() == []
    # Refused for what it is, not as a flag the script doesn't know.
    assert "unrecognized arguments" not in result.stderr
    assert "isn't one of the" in result.stderr


def test_a_slot_with_a_tree_that_leaves_itself_is_refused(fly: Fly, tmp_path: Path) -> None:
    tree = a_tree(tmp_path / "pr")
    (tree / "away").symlink_to(tmp_path)

    result = deploy_from(fly, tree, "--slot", "07")

    assert result.returncode != 0
    assert fly.calls() == []


def test_a_dry_run_to_a_slot_shows_that_slot(fly: Fly) -> None:
    result = run(fly, "--dry-run", "deploy", "--pr", "42", "--commit", COMMIT, "--slot", "04")

    assert result.returncode == 0, result.stderr
    assert "--app openantiquity-preview-04" in result.stdout
    assert "slot 01 stands for" not in result.stderr
    assert fly.calls() == []


# On GitHub's runners


@pytest.mark.parametrize(
    ("args", "name"),
    [
        (["claim", "--pr", "42"], "FLY_TOKEN_PREVIEWS_DB"),
        (["release", "--pr", "42"], "FLY_TOKEN_PREVIEWS_DB"),
        (["deploy", "--pr", "42", "--commit", COMMIT, "--slot", "05"], "FLY_SLOT_TOKEN"),
    ],
)
def test_on_github_a_missing_token_is_an_error_and_never_the_runner_s_own_login(
    fly: Fly, args: list[str], name: str
) -> None:
    result = run(fly, *args, GITHUB_ACTIONS="true")

    assert result.returncode not in (0, ALL_TAKEN)
    assert fly.calls() == []
    assert name in result.stderr


def test_on_github_a_token_that_is_there_is_used(fly: Fly) -> None:
    result = run(
        fly,
        "deploy",
        "--pr",
        "42",
        "--commit",
        COMMIT,
        "--slot",
        "05",
        GITHUB_ACTIONS="true",
        FLY_SLOT_TOKEN="t",
    )

    assert result.returncode == 0, result.stderr
    assert [call["token"] for call in fly.calls()] == ["t"]


# claim for the workflow


def test_claim_for_the_workflow_prints_the_slot_and_its_address(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(1, 7))

    result = run(fly, "claim", "--pr", "42", "--github-output")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["slot=02", "url=https://openantiquity-preview-02.fly.dev"]


def test_claim_for_the_workflow_when_all_ten_are_taken_says_so_and_passes(fly: Fly) -> None:
    fly.add(DB_APP, "machines", *(slot_machine(slot, 100 + slot) for slot in range(1, 11)))

    result = run(fly, "claim", "--pr", "42", "--github-output")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["full=true"]
    assert "All 10 previews are taken" in result.stderr


def web_machine(machine_id: str, tag: Any = COMMIT, pr: Any = "42", **image_ref: Any) -> dict[str, Any]:
    """A preview app's machine as `fly machine list --json` gives it. A deploy labels its image with the
    commit, and Fly gives that label back as `image_ref.tag`. It sets `FIELDCLUB_PREVIEW` to the pull
    request's number, which Fly gives back in `config.env`. As on slot 01's app on 2026-12-15, a
    preview nobody has visited lately is listed while suspended."""
    found = machine("web", machine_id=machine_id, state="suspended")
    found["config"]["env"] = {"FIELDCLUB_PUBLIC_URL": "https://openantiquity-preview-04.fly.dev"}
    if pr is not None:
        found["config"]["env"]["FIELDCLUB_PREVIEW"] = pr
    found["image_ref"] = {
        "registry": "registry.fly.io",
        "repository": "openantiquity-preview-04",
        "tag": tag,
        "digest": "sha256:" + "d" * 64,
        "labels": {},
    } | image_ref
    return found


def claim_serving(fly: Fly, *machines: dict[str, Any], **env: str) -> subprocess.CompletedProcess[str]:
    """Claim for pull request 42, which holds slot 04, whose app has `machines`."""
    fly.add(DB_APP, "machines", slot_machine(4, 42))
    fly.add(APPS[3], "machines", *machines)
    return run(fly, "claim", "--pr", "42", "--github-output", **env)


SLOT_04 = ["slot=04", "url=https://openantiquity-preview-04.fly.dev"]


def test_claim_for_the_workflow_says_which_commit_the_slot_serves(fly: Fly) -> None:
    result = claim_serving(fly, web_machine("w1"), **tokens())

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [*SLOT_04, f"serves={COMMIT}"]
    (listing,) = [
        call for call in fly.calls() if call["args"][:2] == ["machine", "list"] and APPS[3] in call["args"]
    ]
    assert listing["args"] == ["machine", "list", "--app", APPS[3], "--json"]
    assert listing["token"] == tokens()["FLY_TOKEN_PREVIEW_04"]


def test_two_machines_that_serve_one_commit_give_it(fly: Fly) -> None:
    result = claim_serving(fly, web_machine("w1"), web_machine("w2"))

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [*SLOT_04, f"serves={COMMIT}"]


@pytest.mark.parametrize(
    "machines",
    [
        [],
        [web_machine("w1"), web_machine("w2", "e" * 40)],
        [web_machine("w1"), machine("web", machine_id="w2")],
        [machine("web", machine_id="w1")],
        [web_machine("w1", None)],
        [web_machine("w1") | {"image_ref": None}],
        [web_machine("w1") | {"image_ref": "registry.fly.io/x:" + COMMIT}],
    ],
    ids=["none", "two-commits", "one-without-image", "no-image-ref", "no-tag", "null-image-ref", "text"],
)
def test_a_slot_that_serves_no_one_commit_gives_no_serves(fly: Fly, machines: list[dict[str, Any]]) -> None:
    result = claim_serving(fly, *machines)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == SLOT_04


@pytest.mark.parametrize(
    "tag",
    ["latest", "deployment-01ABC", COMMIT[:39], COMMIT.upper(), COMMIT + "c", "", f"{COMMIT}\nslot=09", 7],
)
def test_a_tag_that_isnt_a_whole_commit_gives_no_serves(fly: Fly, tag: Any) -> None:
    result = claim_serving(fly, web_machine("w1", tag))

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == SLOT_04


LISTING_SAYS = "Error: boom\n::set-output name=serves::" + COMMIT + "\nso ##[set-output name=slot]09"


def test_a_listing_that_fails_gives_no_serves_and_the_claim_still_passes(fly: Fly) -> None:
    fly.update(list_fails={APPS[3]: LISTING_SAYS})

    result = claim_serving(fly, web_machine("w1"))

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == SLOT_04
    assert "so what it serves isn't known" in result.stderr
    assert_no_runner_commands(result.stdout + result.stderr)


@pytest.mark.parametrize("printed", ["not json", "{}", '"x"', "[1]"])
def test_a_listing_that_cant_be_read_gives_no_serves(fly: Fly, printed: str) -> None:
    fly.update(list_prints={APPS[3]: printed})

    result = claim_serving(fly, web_machine("w1"))

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == SLOT_04


def test_a_slot_taken_fresh_gives_no_serves_whatever_its_app_still_runs(fly: Fly) -> None:
    """A free slot can keep an earlier holder's machine: destroying its database machine directly, and
    not through `release`, leaves the app's, and so does Fly losing a database machine. Even one that
    names this pull request isn't trusted, since this claim made the slot's database anew."""
    fly.add(APPS[0], "machines", web_machine("w1"), web_machine("w2", pr="7"))

    result = run(fly, "claim", "--pr", "42", "--github-output")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["slot=01", "url=https://openantiquity-preview-01.fly.dev"]
    assert [call for call in fly.calls() if APPS[0] in call["args"]] == []


@pytest.mark.parametrize(
    "machines",
    [
        [web_machine("w1", pr="43")],
        [web_machine("w1"), web_machine("w2", pr="43")],
        [web_machine("w1", pr=None)],
        [web_machine("w1", pr=42)],
        [web_machine("w1", pr="042")],
        [web_machine("w1") | {"config": None}],
        [{key: value for key, value in web_machine("w1").items() if key != "config"}],
        [web_machine("w1") | {"config": {"metadata": {}}}],
        [web_machine("w1") | {"config": {"env": None}}],
    ],
    ids=[
        "another",
        "one-of-two-another",
        "no-preview",
        "a-number",
        "padded",
        "null-config",
        "no-config",
        "no-env",
        "null-env",
    ],
)
def test_a_held_slot_whose_machines_dont_all_name_this_pull_request_gives_no_serves(
    fly: Fly, machines: list[dict[str, Any]]
) -> None:
    result = claim_serving(fly, *machines)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == SLOT_04


def test_a_listing_that_hangs_gives_no_serves_and_the_claim_still_passes(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fly.add(DB_APP, "machines", slot_machine(4, 42))
    fly.add(APPS[3], "machines", web_machine("w1"))
    fly.update(list_hangs=[APPS[3]])
    script = load_script()
    monkeypatch.setattr(script, "SERVES_TIMEOUT_S", 1)
    use_env(monkeypatch, fly_env(fly))

    assert script.main(["claim", "--pr", "42", "--github-output"]) == 0

    out, err = capsys.readouterr()
    assert out.splitlines() == SLOT_04
    assert "so what it serves isn't known" in err


def test_on_github_a_missing_slot_token_gives_no_serves_and_lists_nothing(fly: Fly) -> None:
    """The database app's token claims. The slot's own is missing, so its app isn't asked."""
    result = claim_serving(
        fly, web_machine("w1"), GITHUB_ACTIONS="true", FLY_TOKEN_PREVIEWS_DB="FlyV1 secret-db"
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == SLOT_04
    assert [call for call in fly.calls() if APPS[3] in call["args"]] == []
    assert "FLY_TOKEN_PREVIEW_04" in result.stderr


def test_a_dry_run_claim_for_the_workflow_asks_fly_nothing_and_gives_no_serves(fly: Fly) -> None:
    fly.add(APPS[0], "machines", web_machine("w1"))

    result = run(fly, "--dry-run", "claim", "--pr", "42", "--github-output")

    assert result.returncode == 0, result.stderr
    assert fly.calls() == []
    assert not [line for line in result.stdout.splitlines() if line.startswith("serves=")]


def test_a_claim_not_for_the_workflow_prints_the_slot_alone(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(4, 42))
    fly.add(APPS[3], "machines", web_machine("w1"))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["04"]
    assert [call for call in fly.calls() if APPS[3] in call["args"]] == []


@pytest.mark.parametrize("given", ["1", "011", "1a", "11", "01\nurl=https://example.com"])
def test_claim_for_the_workflow_refuses_to_print_what_isnt_a_slot(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], given: str
) -> None:
    script = load_script()
    monkeypatch.setattr(script, "claim", lambda *_: script.Claim(given, held=False))

    assert script.main(["claim", "--pr", "42", "--github-output"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "isn't a slot" in err


# What fly prints while it deploys


BUILD_LOG = "::set-output name=x::y\n::error::z\n##[error]w\nprogress\r::warning::v\n  ::notice::u\nlast"


@WITH_AND_WITHOUT_SLOT
def test_no_line_fly_prints_while_it_deploys_can_be_read_as_a_command_to_the_runner(
    fly: Fly, tmp_path: Path, slot: tuple[str, ...]
) -> None:
    """The build's log is the pull request's to write. The runner reads `::name::` at the start of a line,
    once leading whitespace is trimmed, and `##[name]` anywhere in a line."""
    fly.update(deploy_prints=BUILD_LOG)

    result = deploy_from(fly, a_tree(tmp_path / "pr"), *slot)

    assert result.returncode == 0, result.stderr
    printed = (result.stdout + result.stderr).splitlines()
    for line in printed:
        assert not line.lstrip().startswith(("::", "##[")), line
    assert "fly | ::error::z" in printed
    assert "fly | ::warning::v" in printed
    assert "fly | last" in printed


def test_no_line_fly_prints_on_standard_error_can_be_read_as_a_command(fly: Fly, tmp_path: Path) -> None:
    """The runner reads `##[name]` anywhere in a line, so a prefix alone doesn't stop it."""
    fly.update(deploy_prints_err="::error::x\nsome ##[warning]y here\n##[warning]z\n")

    result = deploy_from(fly, a_tree(tmp_path / "pr"), "--slot", "03")

    assert result.returncode == 0, result.stderr
    assert_no_runner_commands(result.stdout + result.stderr)
    # The build's log still reaches the reader, behind the prefix.
    assert "fly | ::error::x" in result.stdout.splitlines()
    assert "fly | some ## [warning]y here" in result.stdout.splitlines()


@pytest.mark.parametrize("end", ["\n", "\r", "\r\n"])
def test_a_link_whose_name_holds_a_command_is_refused_without_giving_it(
    fly: Fly, tmp_path: Path, end: str
) -> None:
    """Git allows a newline in a file's name, and the refusal names the file."""
    tree = a_tree(tmp_path / "pr")
    name = f"x{end}::warning title=t::m"
    (tree / name).symlink_to(tmp_path)

    result = deploy_from(fly, tree, "--slot", "03")

    assert result.returncode != 0
    assert fly.calls() == []
    assert_no_runner_commands(result.stdout + result.stderr)
    # Quoted, so the name stays on one line and a reader sees what it holds.
    assert repr(name) in result.stderr


def test_a_dangling_link_inside_the_tree_is_refused(fly: Fly, tmp_path: Path) -> None:
    """A link to a file that isn't there yet could be made to point anywhere by the time it is read."""
    tree = a_tree(tmp_path / "pr")
    (tree / "later").symlink_to(tree / "not-yet")

    result = deploy_from(fly, tree)

    assert result.returncode != 0
    assert fly.calls() == []
    assert "later" in result.stderr


DATABASE_SAYS = "ERROR: no\n::set-output name=slot::05\nso ##[set-output name=slot]05\n"


def test_what_the_database_says_when_a_claim_fails_is_never_a_command(fly: Fly) -> None:
    """A preview's code is a superuser on the shared database machine, so it chooses that text."""
    fly.update(fail_drop=True, drop_error=DATABASE_SAYS)

    result = run(fly, "claim", "--pr", "42", "--github-output")

    assert result.returncode == 1
    assert result.stdout == ""
    assert_no_runner_commands(result.stdout + result.stderr)
    assert "ERROR: no" in result.stderr


def test_an_error_nobody_foresaw_is_printed_safely_and_fails(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()

    def broken(*_: Any) -> None:
        raise ValueError("::error::boom ##[warning]x")

    monkeypatch.setattr(script, "status", broken)
    use_env(monkeypatch, fly_env(fly))

    assert script.main(["status"]) == 1

    out, err = capsys.readouterr()
    assert "ValueError" in err
    assert_no_runner_commands(out + err)


@pytest.mark.parametrize("value", ["##[error]x", "05\n::error::x"])
def test_a_flag_s_value_quoted_back_in_a_usage_error_is_never_a_command(fly: Fly, value: str) -> None:
    result = run(fly, "deploy", "--pr", "42", "--commit", COMMIT, f"--slot={value}")

    assert result.returncode == 2
    assert fly.calls() == []
    assert_no_runner_commands(result.stdout + result.stderr)


def test_a_deploy_fails_with_fly_s_own_status(fly: Fly, tmp_path: Path) -> None:
    fly.update(fail_deploy=True, deploy_exit=7, deploy_prints="half a build\n")

    result = deploy_from(fly, a_tree(tmp_path / "pr"), "--slot", "03")

    assert result.returncode == 7
    assert "fly | half a build" in result.stdout.splitlines()


def test_the_script_runs_as_a_program_as_the_workflow_runs_it(fly: Fly, tmp_path: Path) -> None:
    """The one test that starts the script as its own process, with the environment GitHub gives."""
    tree = a_tree(tmp_path / "pr")
    fly.update(deploy_prints="::error::from the build\n")
    environ = fly_env(fly, GITHUB_ACTIONS="true", FLY_SLOT_TOKEN="FlyV1 secret-slot")

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "deploy",
            "--pr",
            "42",
            "--commit",
            COMMIT,
            "--slot",
            "07",
            "--source",
            str(tree),
        ],
        env=environ,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    (call,) = fly.calls()
    assert call["token"] == "FlyV1 secret-slot"
    assert flag(call["args"], "--app") == ["openantiquity-preview-07"]
    assert "fly | ::error::from the build" in result.stdout.splitlines()


def test_a_short_commit_is_refused(fly: Fly) -> None:
    result = run(fly, "deploy", "--pr", "42", "--commit", "abc123")

    assert result.returncode != 0
    assert fly.calls() == []


# release


def test_release_removes_the_preview_s_machines_its_database_and_its_volumes(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(2, 7), slot_machine(3, 42))
    fly.add(
        DB_APP,
        "volumes",
        {"id": "vol_a", "name": "preview_03", "state": "created"},
        # A fork a failed claim left behind.
        {"id": "vol_b", "name": "preview_03", "state": "created"},
        {"id": "vol_c", "name": "preview_02", "state": "created"},
    )
    app = "openantiquity-preview-03"
    fly.add(app, "machines", machine("web-1", machine_id="w1"), machine("web-2", machine_id="w2"))

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert fly.machines(app) == []
    assert [m["name"] for m in fly.machines()] == ["template", "preview-02"]
    assert [v["id"] for v in fly.volumes()] == ["vol_template", "vol_c"]
    destroyed = [c for c in fly.commands() if c[1:2] == ["destroy"]]
    # The app's machines first, then the database, then its volumes.
    assert [(c[0], c[2]) for c in destroyed] == [
        ("machine", "w1"),
        ("machine", "w2"),
        ("machine", "id-preview-03"),
        ("volumes", "vol_a"),
        ("volumes", "vol_b"),
    ]


def test_release_of_a_pull_request_with_no_slot_is_not_an_error(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(2, 7))

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert [c for c in fly.commands() if c[1:2] == ["destroy"]] == []
    assert "no preview" in result.stdout


def test_release_never_names_another_app_and_never_destroys_the_template(fly: Fly) -> None:
    # A template carrying the pull request's metadata must still be left alone.
    template = machine("template", {"fly_process_group": "template", "pr": "42"}, "id-template")
    fly.write({"apps": {DB_APP: {"machines": [template], "volumes": [TEMPLATE_VOLUME]}}})

    result = run(fly, "release", "--pr", "42")

    assert result.returncode != 0
    assert fly.machines() == [template]
    assert fly.volumes() == [TEMPLATE_VOLUME]
    for command in fly.commands():
        assert flag(command, "--app", "-a")[0] in {DB_APP, *APPS}
        assert "apps" not in command[:1]


def test_release_leaves_the_template_alone(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(3, 42))

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert TEMPLATE_VOLUME in fly.volumes()
    assert TEMPLATE_MACHINE in fly.machines()


# status


def test_status_says_what_holds_each_slot(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(2, 42))

    result = run(fly, "status")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 10
    assert lines[0] == "01 free"
    assert lines[1] == "02 pull request 42, since 2026-12-04T09:30:00Z"
    assert made(fly, "machine", "list") == [["machine", "list", "--app", DB_APP, "--json"]]


# tokens and dry runs


def tokens() -> dict[str, str]:
    found = {f"FLY_TOKEN_PREVIEW_{slot:02d}": f"FlyV1 secret-app-{slot:02d}" for slot in range(1, 11)}
    return found | {"FLY_TOKEN_PREVIEWS_DB": "FlyV1 secret-db"}


def test_each_app_gets_its_own_token_and_no_token_is_ever_shown(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(5, 42))
    fly.add("openantiquity-preview-05", "machines", machine("web", machine_id="w1"))
    every = tokens()

    results = [
        run(fly, "claim", "--pr", "43", **every),
        run(fly, "deploy", "--pr", "42", "--commit", COMMIT, **every),
        run(fly, "release", "--pr", "42", **every),
        run(fly, "status", **every),
    ]

    for result in results:
        assert result.returncode == 0, result.stderr
        for token in every.values():
            assert token not in result.stdout + result.stderr
    for call in fly.calls():
        app = flag(call["args"], "--app")[0]
        expected = "FLY_TOKEN_PREVIEWS_DB" if app == DB_APP else f"FLY_TOKEN_PREVIEW_{app[-2:]}"
        assert call["token"] == every[expected], call["args"]
        for token in every.values():
            assert token not in " ".join(call["args"])


def test_without_tokens_fly_runs_on_the_caller_s_own_login(fly: Fly) -> None:
    run(fly, "status")

    assert fly.calls()
    assert [call["token"] for call in fly.calls()] == [None] * len(fly.calls())


def test_another_app_s_token_never_reaches_fly(fly: Fly) -> None:
    # Only the one token for the app named is given; the others are kept out of fly's environment.
    fly.add(DB_APP, "machines", slot_machine(5, 42))
    log = fly.bin.parent / "env.txt"
    (fly.bin / "fly").write_text(
        FAKE_FLY + f"\nopen({str(log)!r}, 'a').write(' '.join(sorted(os.environ)) + '\\n')\n"
    )

    run(fly, "deploy", "--pr", "42", "--commit", COMMIT, **tokens())
    run(
        fly,
        "deploy",
        "--pr",
        "42",
        "--commit",
        COMMIT,
        "--slot",
        "05",
        FLY_SLOT_TOKEN="FlyV1 slot",
        **tokens(),
    )

    names = log.read_text().split()
    assert names
    # fly is given its one token as FLY_API_TOKEN, and none of the names the script reads.
    assert not [name for name in names if name.startswith("FLY_TOKEN_") or name == "FLY_SLOT_TOKEN"]


@pytest.mark.parametrize(
    "args",
    [
        ["claim", "--pr", "42"],
        ["deploy", "--pr", "42", "--commit", COMMIT],
        ["release", "--pr", "42"],
    ],
)
def test_dry_run_asks_fly_nothing(fly: Fly, args: list[str]) -> None:
    result = run(fly, "--dry-run", *args, **tokens())

    assert result.returncode == 0, result.stderr
    assert fly.calls() == []
    assert "fly " in result.stdout
    for token in tokens().values():
        assert token not in result.stdout + result.stderr


# A claim or release cut short


def drops(fly: Fly) -> list[str]:
    return [c for call in made(fly, "ssh", "console") if "DROP" in (c := flag(call, "--command")[0])]


def test_a_claim_run_again_after_a_partial_claim_prepares_the_database(fly: Fly) -> None:
    # The first run started the machine and died before the database was ready.
    fly.add(DB_APP, "machines", slot_machine(2, 42))
    fly.add(DB_APP, "volumes", slot_volume(2, "vol_2", 30, attached="id-preview-02"))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "02"
    assert made(fly, "volumes", "fork") == []
    entered = made(fly, "ssh", "console")
    assert {flag(c, "--machine")[0] for c in entered} == {"id-preview-02"}
    assert "pg_isready" in flag(entered[0], "--command")[0]
    assert len(drops(fly)) == 2


def test_a_held_slot_whose_database_never_answers_stays_held(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(2, 42))
    fly.update(not_ready=True)

    result = run(fly, "claim", "--pr", "42", "--wait", "0")

    assert result.returncode not in (0, ALL_TAKEN)
    assert [m["name"] for m in fly.machines()] == ["template", "preview-02"]


def test_a_listing_that_lags_behind_the_new_machine_still_prepares_it(fly: Fly) -> None:
    fly.update(listing_lags=True)

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "01"
    assert len(drops(fly)) == 2


def test_all_ten_taken_by_others_meanwhile_leaves_no_fork(fly: Fly) -> None:
    fly.update(taken=[f"preview-{slot:02d}" for slot in range(1, 11)])

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == ALL_TAKEN, result.stderr
    assert len(made(fly, "volumes", "fork")) == 10
    assert fly.volumes() == [TEMPLATE_VOLUME]


def test_a_drop_that_fails_fails_the_claim_and_keeps_the_slot(fly: Fly) -> None:
    fly.update(fail_drop=True)

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode not in (0, ALL_TAKEN)
    assert "incoming" in result.stderr
    assert "preview-01" in [m["name"] for m in fly.machines()]


def test_pg_isready_that_exits_0_without_accepting_is_not_ready(fly: Fly) -> None:
    fly.update(isready_silent=True)

    result = run(fly, "claim", "--pr", "42", "--wait", "0")

    assert result.returncode not in (0, ALL_TAKEN)
    assert drops(fly) == []


def test_a_machine_made_by_a_failed_run_goes_before_its_fork_and_the_first_error_is_kept(fly: Fly) -> None:
    fly.update(fail_run_after_create=True)

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode not in (0, ALL_TAKEN)
    assert "timeout waiting for machine to start" in result.stderr
    assert [m["name"] for m in fly.machines()] == ["template"]
    assert fly.volumes() == [TEMPLATE_VOLUME]
    destroyed = [c[0] for c in fly.commands() if c[1:2] == ["destroy"]]
    assert destroyed == ["machine", "volumes"]


def test_a_volume_still_attached_is_destroyed_on_a_later_try(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(3, 42))
    fly.add(DB_APP, "volumes", slot_volume(3, "vol_3", 30, attached="id-preview-03"))
    fly.update(volume_destroy_failures=1)

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert fly.volumes() == [TEMPLATE_VOLUME]
    assert len(made(fly, "volumes", "destroy")) == 2


def test_a_volume_that_won_t_go_is_named_as_left(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(3, 42))
    fly.add(DB_APP, "volumes", slot_volume(3, "vol_3", 30, attached="id-preview-03"))
    fly.update(volume_destroy_failures=99)

    result = run(fly, "release", "--pr", "42")

    # The database machine is gone, so the slot is free: the release succeeds and warns.
    assert result.returncode == 0, result.stderr
    assert [m["name"] for m in fly.machines()] == ["template"]
    assert "vol_3" in result.stderr
    assert "next claim or release removes it" in result.stderr
    assert "held" not in result.stderr


def test_a_leftover_fly_won_t_destroy_doesn_t_stop_a_claim(fly: Fly) -> None:
    fly.add(DB_APP, "volumes", slot_volume(4, "vol_old", 30))
    fly.update(volume_destroy_failures=4)

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "01"
    assert "vol_old" in result.stderr


def test_a_volume_with_no_attachment_field_is_kept(fly: Fly) -> None:
    """A renamed field must not mark every running preview's volume as nobody's."""
    volume = slot_volume(4, "vol_unknown", 60)
    del volume["attached_machine_id"]
    fly.add(DB_APP, "volumes", volume)

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert "vol_unknown" in [v["id"] for v in fly.volumes()]


def test_a_release_run_again_after_dying_half_way_finishes(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(3, 42))
    fly.add(DB_APP, "volumes", slot_volume(3, "vol_3", 30, attached="id-preview-03"))
    fly.update(die_after_machine_destroy=True)
    first = run(fly, "release", "--pr", "42")
    assert first.returncode != 0
    # The database machine went; its volume didn't.
    assert [v["id"] for v in fly.volumes()] == ["vol_template", "vol_3"]
    fly.update(die_after_machine_destroy=False)

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert fly.volumes() == [TEMPLATE_VOLUME]


# Volumes that belong to nobody


def test_an_old_volume_nothing_mounts_is_removed_before_a_claim(fly: Fly) -> None:
    fly.add(
        DB_APP,
        "volumes",
        slot_volume(4, "vol_old", 16),
        # Just forked by a claim that hasn't started its machine yet.
        slot_volume(5, "vol_new", 2),
        # Mounted by a slot's machine.
        slot_volume(6, "vol_used", 60, attached="id-preview-06"),
    )
    fly.add(DB_APP, "machines", slot_machine(6, 7))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    ids = [v["id"] for v in fly.volumes()]
    assert "vol_old" not in ids
    assert {"vol_template", "vol_new", "vol_used"} <= set(ids)
    # Before anything else is made.
    first_destroy = fly.commands().index(["volumes", "destroy", "vol_old", "--app", DB_APP, "--yes"])
    assert first_destroy < fly.commands().index(made(fly, "volumes", "fork")[0])


def test_release_removes_volumes_that_belong_to_nobody_even_with_no_slot(fly: Fly) -> None:
    fly.add(DB_APP, "volumes", slot_volume(4, "vol_old", 20), slot_volume(4, "vol_new", 1))

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert [v["id"] for v in fly.volumes()] == ["vol_template", "vol_new"]


def test_release_leaves_a_fork_made_while_it_runs(fly: Fly) -> None:
    """Volumes are listed before the database machine goes, so a claim's new fork isn't among them."""
    fly.add(DB_APP, "machines", slot_machine(3, 42))
    fly.add(DB_APP, "volumes", slot_volume(3, "vol_3", 30, attached="id-preview-03"))
    fly.update(fork_during_release=slot_volume(3, "vol_other_claim", 0))

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert [v["id"] for v in fly.volumes()] == ["vol_template", "vol_other_claim"]


def test_status_lists_volumes_that_belong_to_nobody(fly: Fly) -> None:
    fly.add(DB_APP, "volumes", slot_volume(4, "vol_old", 20))

    result = run(fly, "status")

    lines = result.stdout.strip().splitlines()
    assert len(lines) == 11
    assert lines[-1].startswith("preview_04 vol_old belongs to nobody")
    assert made(fly, "volumes", "destroy") == []


# A pull request that holds two slots


def test_release_frees_every_slot_a_pull_request_holds(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(2, 42), slot_machine(5, 42), slot_machine(6, 7))

    result = run(fly, "release", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert [m["name"] for m in fly.machines()] == ["template", "preview-06"]


@pytest.mark.parametrize("args", [["claim", "--pr", "42"], ["deploy", "--pr", "42", "--commit", COMMIT]])
def test_claim_and_deploy_keep_the_lower_of_two_slots_and_free_the_other(fly: Fly, args: list[str]) -> None:
    fly.add(DB_APP, "machines", slot_machine(5, 42), slot_machine(2, 42))
    fly.add("openantiquity-preview-05", "machines", machine("web", machine_id="w5"))

    result = run(fly, *args)

    assert result.returncode == 0, result.stderr
    assert [m["name"] for m in fly.machines()] == ["template", "preview-02"]
    assert fly.machines("openantiquity-preview-05") == []
    if args[0] == "deploy":
        assert flag(made(fly, "deploy")[0], "--app") == ["openantiquity-preview-02"]


# The guard on apps


def load_script() -> Any:
    return load_infra_script(SCRIPT)


@pytest.mark.parametrize(
    "command",
    [
        ["fly", "machine", "destroy", "x", "--app", "openantiquity", "--force"],
        ["fly", "machine", "list", "--app", "openantiquity-jobs", "--json"],
        ["fly", "machine", "list", "--json"],
        ["fly", "apps", "destroy", "openantiquity-preview-01", "--app", "openantiquity-preview-01"],
        # `app` is an alias of `apps`.
        ["fly", "app", "destroy", "openantiquity-preview-01", "--app", "openantiquity-preview-01"],
    ],
)
def test_no_command_reaches_an_app_outside_the_eleven_or_acts_on_an_app_itself(command: list[str]) -> None:
    script = load_script()
    fly = script.Fly(script.Settings.read(), dry_run=True)

    with pytest.raises(SystemExit):
        fly._app_of(command)


# A `fly ssh console` that hangs


def claim_in_process(fly: Fly, monkeypatch: pytest.MonkeyPatch, *args: str) -> Any:
    """Run `claim` in this process, with a one-second limit on each call into a database."""
    script = load_script()
    monkeypatch.setattr(script, "SSH_TIMEOUT_S", 1)
    use_env(monkeypatch, fly_env(fly))
    return script.main(["claim", "--pr", "42", *args])


def test_a_hung_pg_isready_counts_as_not_ready(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fly.update(hang_on="pg_isready")

    assert claim_in_process(fly, monkeypatch, "--wait", "2") == 1

    assert "pg_isready" in capsys.readouterr().err
    assert len(made(fly, "ssh", "console")) >= 2
    assert drops(fly) == []


def test_a_hung_drop_fails_the_claim_and_says_so(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fly.update(hang_on="DROP")

    assert claim_in_process(fly, monkeypatch) == 1

    assert "timed out" in capsys.readouterr().err


# A template that is running


def test_the_longest_claim_and_deploy_fit_in_their_jobs() -> None:
    """A job that runs out of time is cancelled, and the comment then says the preview failed."""
    limits = {name: job["timeout-minutes"] * 60 for name, job in jobs(load_workflow("preview.yml")).items()}
    script = load_script()
    deploy = script.deploy_command(script.Settings.read(), "01", "42", COMMIT, REPO_ROOT)
    (deploy_wait,) = flag(deploy, "--wait-timeout")
    assert deploy_wait.endswith("m")
    database = SETTINGS["database"]
    # A copy took nineteen minutes on 2026-12-05, so a claim must outwait one.
    assert database["template_wait_s"] > 19 * 60
    # Ten minutes for the drops, the sweep and the rest.
    assert database["template_wait_s"] + database["ready_wait_s"] + 10 * 60 <= limits["slots"]
    # Twenty minutes for the remote build, which has no limit of its own, and the wake.
    assert int(deploy_wait[:-1]) * 60 + 20 * 60 <= limits["deploy"]


def claim_waiting(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, template_wait_s: int = 1500, pr: str = "42"
) -> int:
    """Run `claim` in this process, asking for the template's state every 0.05 s."""
    script = load_script()
    monkeypatch.setattr(script, "TEMPLATE_POLL_S", 0.05)
    settings = dataclasses.replace(script.Settings.read(), template_wait_s=template_wait_s)
    monkeypatch.setattr(script.Settings, "read", lambda *_: settings)
    use_env(monkeypatch, fly_env(fly))
    return script.main(["claim", "--pr", pr])


def machine_lists(fly: Fly) -> list[int]:
    """Where in the calls each listing of the database app's machines falls."""
    return [
        i
        for i, c in enumerate(fly.commands())
        if c[:2] == ["machine", "list"] and flag(c, "--app") == [DB_APP]
    ]


def test_a_claim_forks_only_once_the_template_has_stopped(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fly.template_state("started")
    fly.update(template_stops_after=4)

    assert claim_waiting(fly, monkeypatch) == 0

    commands = fly.commands()
    fork = commands.index(made(fly, "volumes", "fork")[0])
    # The fifth listing is the first to show the template stopped, and the fork comes after it.
    assert len([i for i in machine_lists(fly) if i < fork]) == 5
    assert len(made(fly, "machine", "run")) == 1
    out, err = capsys.readouterr()
    # The workflow reads the slot from standard output, so it holds nothing else.
    assert out == "01\n"
    assert err.count("waiting for the nightly copy") == 1


def test_a_template_that_never_stops_fails_the_claim_having_made_nothing(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fly.template_state("started")

    assert claim_waiting(fly, monkeypatch, template_wait_s=1) == 1

    message = " ".join(capsys.readouterr().err.split())
    assert "template" in message
    assert "still started after 1 s" in message
    # What a person reading the failed run can do.
    assert "run this job again" in message
    assert '"Template check"' in message
    assert "uv run infra/fly_snapshot.py age" in message
    assert '"The nightly copy"' in message
    assert made(fly, "volumes", "fork") == []
    assert made(fly, "machine", "run") == []
    assert [m["name"] for m in fly.machines()] == ["template"]
    assert len(machine_lists(fly)) > 2


def test_a_pull_request_that_holds_a_slot_does_not_wait_for_the_template(fly: Fly) -> None:
    fly.template_state("started")
    fly.add(DB_APP, "machines", slot_machine(4, 42))

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "04\n"
    assert "waiting" not in result.stderr
    assert made(fly, "volumes", "fork") == []


@pytest.mark.parametrize("templates", [0, 2])
def test_a_claim_with_no_template_machine_or_two_makes_nothing(fly: Fly, templates: int) -> None:
    state = fly.read()
    state["apps"][DB_APP]["machines"] = [
        machine("template", machine_id=f"id-template-{n}", state="stopped") for n in range(templates)
    ]
    fly.write(state)

    result = run(fly, "claim", "--pr", "42")

    assert result.returncode not in (0, ALL_TAKEN)
    assert f"{templates} machines named template" in result.stderr
    assert made(fly, "volumes", "fork") == []
    assert made(fly, "machine", "run") == []


@pytest.mark.parametrize("state", ["created", "starting", "stopping", "suspended", "replacing"])
def test_a_template_in_any_state_but_stopped_is_waited_for(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], state: str
) -> None:
    fly.template_state(state)

    assert claim_waiting(fly, monkeypatch, template_wait_s=0) == 1

    assert f"still {state}" in capsys.readouterr().err

    assert made(fly, "volumes", "fork") == []
    assert made(fly, "machine", "run") == []


def test_the_template_is_read_again_before_a_second_slot_is_tried(
    fly: Fly, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Slot 01 is lost to another pull request, and a copy wakes the template meanwhile.
    fly.update(taken=["preview-01"], wake_template_on_fork=3)

    assert claim_waiting(fly, monkeypatch) == 0

    first, second = (fly.commands().index(c) for c in made(fly, "volumes", "fork"))
    # Three listings show it running, and the fourth, stopped, comes before the second fork.
    assert len([i for i in machine_lists(fly) if first < i < second]) == 4


def test_one_template_wait_covers_every_slot_tried(
    fly: Fly, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = [0.0]

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    fake_time = types.SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep)
    script = load_script()
    monkeypatch.setattr(script, "time", fake_time)
    settings = dataclasses.replace(script.Settings.read(), template_wait_s=100)
    monkeypatch.setattr(script.Settings, "read", lambda *_: settings)
    use_env(monkeypatch, fly_env(fly))
    # The template runs for about half the wait, stops, and is woken for good after the first fork.
    fly.template_state("started")
    fly.update(taken=["preview-01"], template_stops_after=10, wake_template_on_fork=10_000)

    assert script.main(["claim", "--pr", "42"]) == 1

    assert "still started" in capsys.readouterr().err

    (fork,) = (fly.commands().index(c) for c in made(fly, "volumes", "fork"))
    assert clock[0] <= 100
    # About half the wait was left after the first fork, at one reading every five seconds.
    assert len([i for i in machine_lists(fly) if i > fork]) <= 12


def test_a_database_replaying_its_log_says_so_and_how_to_get_a_clean_one(fly: Fly) -> None:
    fly.add(DB_APP, "machines", slot_machine(2, 42))
    fly.update(recovering=True)

    result = run(fly, "claim", "--pr", "42", "--wait", "0")

    assert result.returncode not in (0, ALL_TAKEN)
    assert "starts up, shuts down or replays its log" in result.stderr
    assert "running when it was forked" not in result.stderr
    assert f"fly logs --app {DB_APP} --machine id-preview-02" in result.stderr
    assert "hours" in result.stderr
    assert "release --pr 42" in result.stderr
    assert [m["name"] for m in fly.machines()] == ["template", "preview-02"]
