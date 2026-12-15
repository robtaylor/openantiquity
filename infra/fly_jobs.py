#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Build the jobs app's image and start OpenAntiquity's jobs as Fly machines in that app.

    uv run infra/fly_jobs.py [--commit SHA | --image REF] [--dry-run] <job> ...

    build                   build the image of HEAD and push it to the jobs app's
                            own repository (fly deploy --build-only --push)
    sources                 write the LIDAR sources rows (fieldclub-terrain sources)
    ingest <source-key>     one ingest run (fieldclub-ingest run <source-key>)
    mirror <share> ...      shares of the elevation copy, one after another
    national                build the national overview
    run <command> ...       any other command, such as `fieldclub-jobs add-channel UC...`
    schedule                make, or bring up to date, the hourly machine that
                            runs `fieldclub-jobs due`. `--wait-idle SECONDS`
                            waits that long for a run under way to end

Each job but `schedule` is a new machine that runs one command, exits, and is
removed (`--rm`), and is never restarted (`--restart no`), so a failure is seen
in its logs and is run again by hand. Every job runs under `timeout`, so one
that hangs is stopped and its machine removed instead of running, and being
billed, until someone looks. `schedule` keeps one machine named `due` that Fly
starts every hour (`--schedule hourly`). `build` and then `schedule` follow
every deploy of the site: they move that machine to the image of the commit
deployed. The deploy workflow's second job runs them, and a person can.
`schedule` refuses while `due` is running, because updating a machine stops it.
With `--wait-idle` it first waits that long for the machine to stop. The update
is tried three times, since the registry can take a moment to show an image
just pushed, and each further try checks first that the machine hasn't started.

The image is `<image_repository>:<commit>`, in the jobs app's own repository,
which only `build` pushes, from a clean checkout of the commit: the deploy
workflow's second job, with the jobs app's own deploy token, or a person. The
web app's deploy token can push to the web app's repository but not this one.
The commit is HEAD unless `--commit` names another, and `--image` gives a
whole reference instead. Settings come from
infra/fly/jobs.toml; the app's secrets reach every machine without being named.
`--dry-run` prints the fly command instead of running it. It asks Fly nothing,
so for `schedule` it prints the command that makes the hourly machine.

Nothing here reads a secret. The pinned host key reaches a mirror machine as a
file Fly writes from the app's secret `DEFRA_KNOWN_HOSTS_B64`
(infra/fly-secrets.sh).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shlex
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS = Path(__file__).resolve().parent / "fly" / "jobs.toml"

# The elevation copy is split into four shares (infra/README.md, "The elevation copy").
SHARES = 4
SCHEDULED_NAME = "due"
KNOWN_HOSTS_SECRET = "DEFRA_KNOWN_HOSTS_B64"
# Where the image tells the SFTP client to look (DEFRA_SFTP_KNOWN_HOSTS in infra/Dockerfile).
KNOWN_HOSTS_PATH = "/tmp/fieldclub/var/defra_known_hosts"
SOURCE_KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
COMMIT = re.compile(r"[0-9a-f]{40}")
# The states in which `fly machine update` interrupts nothing.
IDLE_STATES = frozenset({"created", "stopped", "suspended"})
# How often `schedule --wait-idle` asks whether the hourly machine has stopped.
LOOK_EVERY_S = 30.0
# The registry takes a moment to show an image it has just been sent: on 2026-11-24 a machine
# started seconds after `build` failed with MANIFEST_UNKNOWN, and half a minute later started.
# A deploy moves the hourly machine straight after its build, so the update is tried again.
UPDATE_TRIES = 3
TRY_AGAIN_S = 20.0
# What `timeout` is given after its limit, for the job to finish once told to stop.
KILL_AFTER = "2m"


@dataclass(frozen=True)
class Machine:
    """What one job machine is: its command and its size."""

    command: list[str]
    size: str = "shared-cpu-1x"
    # Megabytes, or None for the size's own.
    memory_mb: int | None = 2048
    rootfs_gb: int | None = None
    name: str | None = None
    files: dict[str, str] = field(default_factory=dict)
    # The longest the job may run, as `timeout` takes it, from the Cloud Run
    # job's limit where there was one.
    time_limit: str = "1h"

    def wrapped(self) -> list[str]:
        """The command under `timeout`, which ends it at `time_limit` and the machine with it."""
        return ["timeout", f"--kill-after={KILL_AFTER}", self.time_limit, *self.command]


def sources() -> Machine:
    return Machine(["fieldclub-terrain", "sources"], memory_mb=1024, name="sources", time_limit="15m")


def ingest(key: str) -> Machine:
    if not SOURCE_KEY.fullmatch(key):
        raise SystemExit(
            f"{key!r} isn't a source key. `uv run infra/fly_jobs.py run fieldclub-ingest list` lists them."
        )
    # Ingest runs took 2 GiB on Cloud Run.
    return Machine(["fieldclub-ingest", "run", key], name=f"ingest-{key}", time_limit="6h")


def mirror(shares: Sequence[int]) -> Machine:
    if not shares or any(not 1 <= share <= SHARES for share in shares):
        raise SystemExit(f"Name the shares to run, each from 1 to {SHARES}.")
    command = ["python", "/app/jobs/mirror_shard.py", "--shares", str(SHARES)]
    for share in shares:
        command += ["--share", str(share)]
    # A tile is staged and converted on the root file system; a conversion peaked at 236 MiB.
    # Cloud Run gave a share 5 hours. A share stopped short is run again and
    # fetches only what is still missing.
    return Machine(
        command,
        name="mirror-" + "-".join(map(str, shares)),
        files={KNOWN_HOSTS_PATH: KNOWN_HOSTS_SECRET},
        time_limit=f"{5 * len(shares)}h",
    )


def national() -> Machine:
    # The build stages about 8 GB of chunks and the COG in its work folder, on
    # the root file system here, and had 16 GiB of memory on Cloud Run.
    # performance-8x is the size Fly lists with 16 GB.
    return Machine(
        ["fieldclub-terrain", "national", "build", "--skip-sources"],
        size="performance-8x",
        memory_mb=None,
        rootfs_gb=20,
        name="national-build",
        time_limit="6h",
    )


def anything(command: Sequence[str]) -> Machine:
    if not command:
        raise SystemExit("Give the command to run, such as `fieldclub-jobs add-channel UC...`.")
    return Machine(list(command))


def scheduled() -> Machine:
    # The source refresh runs every due bulk source in turn, as one ingest
    # would, so it gets what an ingest gets.
    # A refresh had 6 hours on Cloud Run. Fly doesn't start the machine again while it runs.
    return Machine(["fieldclub-jobs", "due"], name=SCHEDULED_NAME, time_limit="6h")


@dataclass(frozen=True)
class Settings:
    app: str
    region: str
    image_repository: str
    env: dict[str, str]
    volume: str
    mount: str

    @classmethod
    def read(cls, path: Path = SETTINGS) -> Settings:
        data = tomllib.loads(path.read_text())
        env = {str(name): str(value) for name, value in data["env"].items()}
        assert all(not name.startswith("FLY_") for name in env), "Fly reserves FLY_ names"
        return cls(
            app=data["app"],
            region=data["region"],
            image_repository=data["image_repository"],
            env=env,
            volume=data["schedule"]["volume"],
            mount=data["schedule"]["mount"],
        )


def head_commit() -> str:
    found = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    )
    return found.stdout.strip()


def env_flags(env: dict[str, str]) -> list[str]:
    return [flag for name, value in env.items() for flag in ("--env", f"{name}={value}")]


def run_command(settings: Settings, image: str, machine: Machine) -> list[str]:
    """The `fly machine run` for a one-off job: removed when it exits, never restarted."""
    flags = ["--app", settings.app, "--region", settings.region, "--vm-size", machine.size]
    if machine.memory_mb is not None:
        flags += ["--vm-memory", str(machine.memory_mb)]
    if machine.rootfs_gb is not None:
        flags += ["--rootfs-size", str(machine.rootfs_gb)]
    if machine.name:
        flags += ["--name", machine.name]
    flags += ["--rm", "--restart", "no", *env_flags(settings.env)]
    for path, secret in machine.files.items():
        flags += ["--file-secret", f"{path}={secret}"]
    # `--` ends flyctl's own flags, so the job's flags are passed to the job.
    return ["fly", "machine", "run", *flags, image, "--", *machine.wrapped()]


def build_command(settings: Settings, commit: str) -> list[str]:
    """Build the repository with the web app's fly.toml and push it to the jobs app's repository only."""
    return [
        "fly",
        "deploy",
        str(REPO_ROOT),
        "--config",
        str(REPO_ROOT / "fly.toml"),
        "--app",
        settings.app,
        "--build-only",
        "--push",
        "--remote-only",
        # A build cache of the app's own (infra/README.md, "The build cache").
        "--depot=true",
        "--builder-pool=false",
        "--depot-scope=app",
        "--image-label",
        commit,
    ]


def check_clean(root: Path, commit: str) -> None:
    """Refuse to build anything but `commit` exactly: the image is labelled with it."""
    head = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    if head != commit:
        raise SystemExit(f"HEAD is {head}, not {commit}. Check out {commit} to build it.")
    changed = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True, check=True
    ).stdout
    if changed.strip():
        raise SystemExit("The checkout has changes git hasn't committed. Build from a clean checkout.")


def scheduled_env(settings: Settings) -> dict[str, str]:
    # Ingest downloads go under FIELDCLUB_VAR_DIR, here on the volume.
    return settings.env | {"FIELDCLUB_VAR_DIR": f"{settings.mount}/var"}


def schedule_commands(settings: Settings, image: str, existing: str | None) -> list[list[str]]:
    """Make the hourly machine, or move the one there is to `image` and start it once."""
    machine = scheduled()
    env = env_flags(scheduled_env(settings))
    if existing is None:
        flags = ["--app", settings.app, "--region", settings.region, "--vm-size", machine.size]
        flags += ["--vm-memory", str(machine.memory_mb), "--name", SCHEDULED_NAME]
        flags += [
            "--schedule",
            "hourly",
            "--restart",
            "no",
            "--volume",
            f"{settings.volume}:{settings.mount}",
        ]
        return [["fly", "machine", "run", *flags, *env, image, "--", *machine.wrapped()]]
    flags = ["--app", settings.app, "--image", image, "--schedule", "hourly", "--restart", "no"]
    # The command, with its time limit, stays as the machine was made.
    flags += [*env, "--skip-start", "--yes"]
    # On 2026-11-12 `due` was updated this way and then wasn't started by its
    # schedule for two hours. It ran on the hour again once it had been started
    # by hand. Seen once, and why isn't known, so it is started once here.
    # That runs whatever is due and stops, as any hour's start does.
    return [
        ["fly", "machine", "update", existing, *flags],
        ["fly", "machine", "start", existing, "--app", settings.app],
    ]


def _field(entry: dict[str, Any], name: str) -> Any:
    return next((value for key, value in entry.items() if key.lower() == name), None)


def find_scheduled(settings: Settings, *, wait_s: float = 0) -> str | None:
    """The id of the machine named `due`, or None when there is none. Refuses while it is running.

    Given `wait_s`, it looks again every `LOOK_EVERY_S` for that long before it refuses, so a
    deploy that lands while the hour's run is under way lets it end.
    """
    deadline = time.monotonic() + wait_s
    told = False
    while True:
        entry = _scheduled_entry(settings)
        if entry is None:
            return None
        state = _field(entry, "state")
        if state in IDLE_STATES:
            return str(_field(entry, "id"))
        said = f"The machine {SCHEDULED_NAME} is {state or 'in a state fly did not report'}."
        left = deadline - time.monotonic()
        if left <= 0:
            # Updating a started machine stops it, which would cut a refresh short.
            raise SystemExit(
                f"{said} Run this again once `fly machine list --app {settings.app}` shows it stopped."
            )
        if not told:
            print(f"{said} Waiting up to {wait_s:g} s for it to stop.", flush=True)
            told = True
        time.sleep(min(LOOK_EVERY_S, left))


def _scheduled_entry(settings: Settings) -> dict[str, Any] | None:
    """What `fly machine list` says of the machine named `due`, or None when there is none."""
    listed = subprocess.run(
        ["fly", "machine", "list", "--app", settings.app, "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if listed.returncode != 0:
        raise SystemExit(f"fly could not list the machines of {settings.app}: {listed.stderr.strip()}")
    found = [entry for entry in json.loads(listed.stdout or "[]") if _field(entry, "name") == SCHEDULED_NAME]
    if len(found) > 1:
        raise SystemExit(
            f"{settings.app} has {len(found)} machines named {SCHEDULED_NAME}. Destroy all but one."
        )
    return found[0] if found else None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fly_jobs.py", description="Start OpenAntiquity's jobs on Fly.io.")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--commit", help="the commit whose image to run (default: HEAD)")
    which.add_argument("--image", help="a whole image reference instead")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the fly commands instead of running them"
    )
    jobs = parser.add_subparsers(dest="job", required=True)
    jobs.add_parser("build", help="build the image of HEAD and push it to the jobs app's repository")
    jobs.add_parser("sources", help="write the LIDAR sources rows")
    jobs.add_parser("ingest", help="one ingest run").add_argument("source_key")
    jobs.add_parser("mirror", help="shares of the elevation copy").add_argument("shares", type=int, nargs="+")
    jobs.add_parser("national", help="build the national overview")
    jobs.add_parser("run", help="any other command").add_argument("command", nargs=argparse.REMAINDER)
    schedule = jobs.add_parser("schedule", help="make or update the hourly machine")
    schedule.add_argument(
        "--wait-idle",
        type=float,
        default=0,
        metavar="SECONDS",
        help="how long to wait for the hourly machine to stop before refusing (default: don't wait)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.read()
    commit: str | None = None
    if args.image:
        image = args.image
    else:
        named: str = args.commit or head_commit()
        if not COMMIT.fullmatch(named):
            raise SystemExit(f"{named!r} isn't a whole commit id. Give all 40 characters.")
        commit, image = named, f"{settings.image_repository}:{named}"
    print(f"App: {settings.app}. Image: {image}")
    if args.job == "build":
        if commit is None:
            raise SystemExit("build makes the image of a commit: give --commit, or nothing for HEAD.")
        if not args.dry_run:
            check_clean(REPO_ROOT, commit)
        commands = [build_command(settings, commit)]
    elif args.job == "schedule":
        if not (math.isfinite(args.wait_idle) and args.wait_idle >= 0):
            raise SystemExit("--wait-idle takes a number of seconds, nought or more.")
        existing = None if args.dry_run else find_scheduled(settings, wait_s=args.wait_idle)
        commands = schedule_commands(settings, image, existing)
    else:
        machine = {
            "sources": sources,
            "ingest": lambda: ingest(args.source_key),
            "mirror": lambda: mirror(args.shares),
            "national": national,
            "run": lambda: anything(args.command),
        }[args.job]()
        commands = [run_command(settings, image, machine)]
    if args.dry_run:
        for command in commands:
            print(shlex.join(command))
        return 0
    for command in commands:
        # Fly's hourly start can land between a failed update and the next try. This look doesn't
        # wait: a run that has started can take hours, and `schedule` is run again once it has ended.
        status = run_once_or_again(command, lambda: find_scheduled(settings))
        if status != 0:
            # What follows depends on this one: a machine whose update failed isn't started.
            return status
    return 0


def run_once_or_again(command: list[str], before_again: Callable[[], object] | None = None) -> int:
    """Run one `fly` command and give its exit status. An update of a machine is tried `UPDATE_TRIES` times.

    Only the update: it sets a machine that exists to what it is given, so a second try does no
    more than the first. A machine that `fly machine run` half made would be made twice.
    `before_again` is called before each further try, and stops them by raising.
    """
    tries = UPDATE_TRIES if command[:3] == ["fly", "machine", "update"] else 1
    status = 1
    for left in range(tries - 1, -1, -1):
        status = subprocess.run(command, check=False).returncode
        if status == 0 or left == 0:
            break
        print(f"That failed. Trying again in {TRY_AGAIN_S:g} s, {left} more time(s).", flush=True)
        time.sleep(TRY_AGAIN_S)
        if before_again is not None:
            before_again()
    return status


if __name__ == "__main__":
    sys.exit(main())
