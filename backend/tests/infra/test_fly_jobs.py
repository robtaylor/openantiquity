"""`infra/fly_jobs.py` builds the jobs app's image and starts each job as a Fly machine in that app.

The script is run for real, with the repository's own infra/fly/jobs.toml,
against a stand-in `fly` that records what it was called with.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tomllib
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from fieldclub.services.refresh import RUN_LIMIT
from tests.infra.support import load_script, script_env, use_env

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "infra" / "fly_jobs.py"
SETTINGS = tomllib.loads((REPO_ROOT / "infra" / "fly" / "jobs.toml").read_text())
IMAGE = "registry.fly.io/openantiquity-jobs:" + "a" * 40

FAKE_FLY = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_FLY_LOG"], "a") as out:
    out.write(json.dumps(args) + "\\n")
if args[:2] == ["machine", "list"]:
    with open(os.environ["FAKE_FLY_LOG"]) as log:
        looks = sum(1 for line in log if json.loads(line)[:2] == ["machine", "list"])
    later = os.environ.get("FAKE_FLY_MACHINES_LATER")
    # The first look gets one listing. Given a later one, every look after it gets that.
    print(later if later and looks > 1 else os.environ.get("FAKE_FLY_MACHINES", "[]"))
if args[1:2] == [os.environ.get("FAKE_FLY_FAIL")]:
    with open(os.environ["FAKE_FLY_LOG"]) as log:
        tries = sum(1 for line in log if json.loads(line)[:2] == args[:2])
    # Given a number, only that many tries fail. Without one, every try does.
    if tries <= int(os.environ.get("FAKE_FLY_FAIL_FIRST", tries)):
        sys.exit(1)
sys.exit(int(os.environ.get("FAKE_FLY_STATUS", "0")))
"""


@pytest.fixture
def fly(tmp_path: Path) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stand_in = bin_dir / "fly"
    stand_in.write_text(FAKE_FLY)
    stand_in.chmod(stand_in.stat().st_mode | stat.S_IXUSR)
    return {"bin": bin_dir, "log": tmp_path / "fly.jsonl"}


def run(fly: dict[str, Path], *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    environ = {
        **os.environ,
        "PATH": f"{fly['bin']}{os.pathsep}{os.environ['PATH']}",
        "FAKE_FLY_LOG": str(fly["log"]),
        **env,
    }
    command = [sys.executable, str(SCRIPT), *args]
    return subprocess.run(command, env=environ, capture_output=True, text=True, timeout=60, check=False)


class Clock:
    """The script's clock, which only its own sleeps move on.

    So a wait takes no time, and a machine too busy to start the stand-in `fly` at once can't use
    a wait up before the script has looked twice.
    """

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        assert seconds >= 0
        self.now += seconds


def run_here(
    fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch, *args: str, clock: Clock | None = None, **env: str
) -> int | str:
    """The script's exit status, or what it stopped with, run in this process on a clock of its own."""
    script = load_script(SCRIPT)
    monkeypatch.setattr(script, "time", clock or Clock())
    monkeypatch.setattr(script, "LOOK_EVERY_S", 0.05)
    use_env(monkeypatch, script_env(fly["bin"], FAKE_FLY_LOG=str(fly["log"]), **env))
    try:
        return script.main(list(args))
    except SystemExit as stop:
        return stop.code or 0


def calls(fly: dict[str, Path]) -> list[list[str]]:
    if not fly["log"].exists():
        return []
    return [json.loads(line) for line in fly["log"].read_text().splitlines()]


def started(fly: dict[str, Path]) -> list[str]:
    """The one `fly machine run` or `update` the script made. A `machine start` after it isn't counted."""
    made = [call for call in calls(fly) if call[:2] in (["machine", "run"], ["machine", "update"])]
    assert len(made) == 1, made
    return made[0]


def flag(call: list[str], name: str) -> list[str]:
    """Every value given to a flag, in order."""
    return [call[i + 1] for i, arg in enumerate(call) if arg == name]


def limited(call: list[str]) -> tuple[str, list[str]]:
    """The time limit and the command the machine runs: after the image and `--`, under `timeout`."""
    separator = call.index("--")
    assert call[separator - 1] == IMAGE
    command = call[separator + 1 :]
    assert command[:2] == ["timeout", "--kill-after=2m"], command
    return command[2], command[3:]


def job_command(call: list[str]) -> list[str]:
    return limited(call)[1]


def test_an_ingest_is_a_machine_that_runs_once_and_is_removed(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "ingest", "he-nhle-scheduled-monuments")

    assert result.returncode == 0, result.stderr
    call = started(fly)
    assert call[:2] == ["machine", "run"]
    assert flag(call, "--app") == [SETTINGS["app"]]
    assert flag(call, "--region") == ["lhr"]
    assert "--rm" in call
    assert flag(call, "--restart") == ["no"]
    assert job_command(call) == ["fieldclub-ingest", "run", "he-nhle-scheduled-monuments"]


def test_every_setting_in_the_file_is_given_and_nothing_secret(fly: dict[str, Path]) -> None:
    run(fly, "--image", IMAGE, "sources")

    given = dict(pair.split("=", 1) for pair in flag(started(fly), "--env"))
    assert given == SETTINGS["env"]
    secret_names = {"FIELDCLUB_SECRET_KEY", "DATABASE_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}
    assert not secret_names & given.keys()
    assert not [name for name in given if name.startswith("DEFRA_SFTP_")]


def test_mirror_shares_run_on_one_machine_with_the_pinned_host_key(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "mirror", "1", "3")

    assert result.returncode == 0, result.stderr
    call = started(fly)
    assert job_command(call) == [
        "python",
        "/app/jobs/mirror_shard.py",
        "--shares",
        "4",
        "--share",
        "1",
        "--share",
        "3",
    ]
    assert flag(call, "--file-secret") == ["/tmp/fieldclub/var/defra_known_hosts=DEFRA_KNOWN_HOSTS_B64"]
    assert flag(call, "--name") == ["mirror-1-3"]


@pytest.mark.parametrize("shares", [["0"], ["5"]])
def test_a_share_out_of_range_is_refused(fly: dict[str, Path], shares: list[str]) -> None:
    result = run(fly, "--image", IMAGE, "mirror", *shares)

    assert result.returncode != 0
    assert calls(fly) == []


def test_the_national_build_gets_16_gb_and_room_on_disk(fly: dict[str, Path]) -> None:
    run(fly, "--image", IMAGE, "national")

    call = started(fly)
    assert flag(call, "--vm-size") == ["performance-8x"]
    assert flag(call, "--vm-memory") == []
    assert flag(call, "--rootfs-size") == ["20"]
    assert job_command(call) == ["fieldclub-terrain", "national", "build", "--skip-sources"]


def test_any_other_command_keeps_its_own_flags(fly: dict[str, Path]) -> None:
    run(
        fly,
        "--image",
        IMAGE,
        "run",
        "fieldclub-jobs",
        "add-channel",
        "UCabcdefghijklmnopqrstuv",
        "--title",
        "X",
    )

    assert job_command(started(fly)) == [
        "fieldclub-jobs",
        "add-channel",
        "UCabcdefghijklmnopqrstuv",
        "--title",
        "X",
    ]


def test_a_source_key_that_is_not_one_is_refused(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "ingest", "--all; rm")

    assert result.returncode != 0
    assert calls(fly) == []


def test_schedule_makes_the_hourly_machine_with_the_volume_when_there_is_none(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "schedule")

    assert result.returncode == 0, result.stderr
    call = started(fly)
    assert call[:2] == ["machine", "run"]
    assert flag(call, "--name") == ["due"]
    assert flag(call, "--schedule") == ["hourly"]
    assert flag(call, "--restart") == ["no"]
    assert "--rm" not in call
    assert flag(call, "--volume") == [f"{SETTINGS['schedule']['volume']}:{SETTINGS['schedule']['mount']}"]
    assert f"FIELDCLUB_VAR_DIR={SETTINGS['schedule']['mount']}/var" in flag(call, "--env")
    assert job_command(call) == ["fieldclub-jobs", "due"]


def machines(*entries: dict[str, Any]) -> str:
    return json.dumps(list(entries))


def test_schedule_moves_the_machine_there_is_to_the_new_image(fly: dict[str, Path]) -> None:
    listing = machines(
        {"id": "e784079b449483", "name": "due", "state": "stopped"},
        {"id": "148ed193b95e89", "name": "mirror-1-3", "state": "started"},
    )

    result = run(fly, "--image", IMAGE, "schedule", FAKE_FLY_MACHINES=listing)

    assert result.returncode == 0, result.stderr
    call = started(fly)
    assert call[:3] == ["machine", "update", "e784079b449483"]
    assert flag(call, "--image") == [IMAGE]
    assert flag(call, "--schedule") == ["hourly"]
    assert "--skip-start" in call
    assert "--yes" in call
    # On 2026-11-12 the machine wasn't started by its schedule after such an update,
    # for two hours, until it was started by hand. So it is started once, after the update.
    after = calls(fly)[calls(fly).index(call) + 1 :]
    assert [step[:3] for step in after] == [["machine", "start", "e784079b449483"]]
    assert flag(after[0], "--app") == [SETTINGS["app"]]


STOPPED = {"id": "e784079b449483", "name": "due", "state": "stopped"}
RUNNING = STOPPED | {"state": "started"}
# A further try of the update: a look at the machine, then the update.
AGAIN = [["machine", "list"], ["machine", "update"]]


def test_schedule_doesnt_start_the_machine_when_its_update_failed(
    fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    status = run_here(
        fly,
        monkeypatch,
        "--image",
        IMAGE,
        "schedule",
        FAKE_FLY_MACHINES=machines(STOPPED),
        FAKE_FLY_FAIL="update",
    )

    assert status == 1
    # Tried three times, with a look at the machine before each further try, and never started.
    assert [call[:2] for call in calls(fly)] == [["machine", "list"], ["machine", "update"], *AGAIN, *AGAIN]


def test_schedule_tries_the_update_again_when_the_image_isn_t_there_yet(
    fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """On 2026-11-24 a machine started seconds after the build failed with MANIFEST_UNKNOWN, and the
    same command half a minute later worked. A deploy moves the machine straight after its build."""
    status = run_here(
        fly,
        monkeypatch,
        *("--image", IMAGE, "schedule"),
        FAKE_FLY_MACHINES=machines(STOPPED),
        FAKE_FLY_FAIL="update",
        FAKE_FLY_FAIL_FIRST="2",
    )

    assert status == 0
    made = [call[:2] for call in calls(fly)]
    assert made == [["machine", "list"], ["machine", "update"], *AGAIN, *AGAIN, ["machine", "start"]]
    # Every try is the same command.
    assert len({tuple(call) for call in calls(fly) if call[:2] == ["machine", "update"]}) == 1


def test_schedule_doesnt_try_the_update_again_once_the_machine_has_started(
    fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fly's hourly start can land between a failed update and the next try, and updating a started
    machine stops it. So each further try looks first, and refuses as the first look does."""

    class NotingClock(Clock):
        def sleep(self, seconds: float) -> None:
            super().sleep(seconds)
            with fly["log"].open("a") as out:
                out.write('["sleep"]\n')

    # The look comes after the wait, just before the try, or the start could land between them.
    status = run_here(
        fly,
        monkeypatch,
        *("--image", IMAGE, "schedule"),
        clock=NotingClock(),
        FAKE_FLY_MACHINES=machines(STOPPED),
        FAKE_FLY_MACHINES_LATER=machines(RUNNING),
        FAKE_FLY_FAIL="update",
        FAKE_FLY_FAIL_FIRST="1",
    )

    assert isinstance(status, str)
    assert "Run this again once" in status
    assert [call[:2] for call in calls(fly)] == [
        ["machine", "list"],
        ["machine", "update"],
        ["sleep"],
        ["machine", "list"],
    ]


def test_only_the_update_is_tried_again(fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """A machine that `fly machine run` half made would be made twice."""
    status = run_here(fly, monkeypatch, "--image", IMAGE, "schedule", FAKE_FLY_FAIL="run")

    assert status == 1
    assert [call[:2] for call in calls(fly)] == [["machine", "list"], ["machine", "run"]]


@pytest.mark.parametrize("state", ["started", "starting", "replacing", None])
def test_schedule_leaves_the_hourly_machine_alone_while_it_runs(
    fly: dict[str, Path], state: str | None
) -> None:
    # Updating a started machine stops it, which would cut a refresh short.
    entry: dict[str, Any] = {"id": "e784079b449483", "name": "due"}
    if state is not None:
        entry["state"] = state
    result = run(fly, "--image", IMAGE, "schedule", FAKE_FLY_MACHINES=machines(entry))

    assert result.returncode != 0
    assert "Run this again once" in result.stderr
    assert [call[:2] for call in calls(fly)] == [["machine", "list"]]


def test_schedule_asked_to_wait_moves_the_machine_once_it_has_stopped(
    fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    # A deploy that lands while the hour's run is under way waits for it, and doesn't cut it short.
    status = run_here(
        fly,
        monkeypatch,
        *("--image", IMAGE, "schedule", "--wait-idle", "30"),
        FAKE_FLY_MACHINES=machines(RUNNING),
        FAKE_FLY_MACHINES_LATER=machines(STOPPED),
    )

    assert status == 0
    assert [call[:2] for call in calls(fly)] == [
        ["machine", "list"],
        ["machine", "list"],
        ["machine", "update"],
        ["machine", "start"],
    ]


def test_schedule_asked_to_wait_gives_up_when_the_machine_is_still_running(
    fly: dict[str, Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status = run_here(
        fly,
        monkeypatch,
        "--image",
        IMAGE,
        "schedule",
        "--wait-idle",
        "0.3",
        FAKE_FLY_MACHINES=machines(RUNNING),
    )

    assert isinstance(status, str)
    assert "Run this again once" in status
    looks = [call[:2] for call in calls(fly)]
    # Every 0.05 s for 0.3 s, by the script's own clock.
    assert len(looks) >= 6, "it didn't look for as long as it was given"
    assert set(map(tuple, looks)) == {("machine", "list")}
    # It says once that it is waiting, not at every look.
    assert capsys.readouterr().out.count("Waiting") == 1


@pytest.mark.parametrize("wait", ["-1", "nan", "inf"])
def test_a_wait_that_isn_t_a_length_of_time_is_refused(fly: dict[str, Path], wait: str) -> None:
    # `nan` would wait for ever: no time is ever past it.
    result = run(fly, "--image", IMAGE, "schedule", "--wait-idle", wait, FAKE_FLY_MACHINES=machines(RUNNING))

    assert result.returncode != 0
    assert "--wait-idle" in result.stderr
    assert calls(fly) == []


@pytest.mark.parametrize(
    ("args", "limit"),
    [
        (["sources"], "15m"),
        (["ingest", "he-nhle-scheduled-monuments"], "6h"),
        (["mirror", "2"], "5h"),
        (["mirror", "1", "3"], "10h"),
        (["national"], "6h"),
        (["run", "fieldclub-terrain", "info"], "1h"),
        (["schedule"], "6h"),
    ],
)
def test_every_job_has_a_time_limit(fly: dict[str, Path], args: list[str], limit: str) -> None:
    # A hung job would otherwise run, and be billed, until someone looked.
    result = run(fly, "--image", IMAGE, *args)

    assert result.returncode == 0, result.stderr
    assert limited(started(fly))[0] == limit


@pytest.mark.parametrize("args", [["schedule"], ["ingest", "he-nhle-scheduled-monuments"]])
def test_a_refresh_and_a_run_by_hand_get_the_limit_the_refresh_report_counts_on(
    fly: dict[str, Path], args: list[str]
) -> None:
    """`services.refresh` calls a run lost, and a night's refresh over, by this limit."""
    result = run(fly, "--image", IMAGE, *args)

    assert result.returncode == 0, result.stderr
    assert limited(started(fly))[0] == f"{RUN_LIMIT // timedelta(hours=1)}h"


def test_build_pushes_the_commit_s_image_to_the_jobs_app_only(fly: dict[str, Path]) -> None:
    commit = "b" * 40
    result = run(fly, "--commit", commit, "--dry-run", "build")

    assert result.returncode == 0, result.stderr
    assert calls(fly) == []
    printed = result.stdout.splitlines()[-1].split()
    assert printed[:2] == ["fly", "deploy"]
    assert flag(printed, "--app") == [SETTINGS["app"]]
    assert flag(printed, "--image-label") == [commit]
    assert {"--build-only", "--push"} <= set(printed)
    assert flag(printed, "--config") == [str(REPO_ROOT / "fly.toml")]
    # A build cache of the app's own, as the web app's deploy asks for.
    assert {"--depot=true", "--builder-pool=false", "--depot-scope=app"} <= set(printed)


def test_build_refuses_a_whole_image_reference(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "build")

    assert result.returncode != 0
    assert calls(fly) == []


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_build_refuses_a_checkout_that_isn_t_exactly_the_commit(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("infra_fly_jobs", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    _git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("a")
    _git(tmp_path, "add", "a.txt")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "a")
    head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    module.check_clean(tmp_path, head)
    with pytest.raises(SystemExit, match="not"):
        module.check_clean(tmp_path, "c" * 40)
    (tmp_path / "a.txt").write_text("changed")
    with pytest.raises(SystemExit, match="clean checkout"):
        module.check_clean(tmp_path, head)


def test_schedule_refuses_to_guess_between_two_hourly_machines(fly: dict[str, Path]) -> None:
    listing = machines({"ID": "e784079b449483", "Name": "due"}, {"ID": "148ed193b95e89", "Name": "due"})

    result = run(fly, "--image", IMAGE, "schedule", FAKE_FLY_MACHINES=listing)

    assert result.returncode != 0
    assert "2 machines named due" in result.stderr
    assert [call[:2] for call in calls(fly)] == [["machine", "list"]]


def test_the_image_is_the_jobs_app_s_image_of_head_by_default(fly: dict[str, Path]) -> None:
    head = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()

    run(fly, "sources")

    call = started(fly)
    assert call[call.index("--") - 1] == f"registry.fly.io/{SETTINGS['app']}:{head}"


def test_a_short_commit_is_refused(fly: dict[str, Path]) -> None:
    result = run(fly, "--commit", "abc1234", "sources")

    assert result.returncode != 0
    assert calls(fly) == []


def test_dry_run_prints_the_command_and_runs_nothing(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "--dry-run", "national")

    assert result.returncode == 0, result.stderr
    assert "fly machine run" in result.stdout
    assert "performance-8x" in result.stdout
    assert calls(fly) == []


def test_fly_s_exit_status_is_passed_on(fly: dict[str, Path]) -> None:
    result = run(fly, "--image", IMAGE, "sources", FAKE_FLY_STATUS="3")

    assert result.returncode == 3
