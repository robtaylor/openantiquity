#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Give a pull request one of the ten preview apps on Fly.io, deploy it there, and give it up.

    uv run infra/fly_previews.py [--dry-run] claim --pr N [--wait SECONDS] [--github-output]
    uv run infra/fly_previews.py [--dry-run] deploy --pr N --commit SHA [--slot NN] [--source CHECKOUT]
    uv run infra/fly_previews.py [--dry-run] release --pr N
    uv run infra/fly_previews.py status

    claim     print the pull request's slot, 01 to 10, taking the lowest free
              one if it has none: once the template machine is stopped, fork
              the template volume and start the slot's database machine on
              the fork. Exits 3 when all ten are taken. With --github-output
              it prints `slot=NN` and `url=...`, or `full=true` and exits 0,
              as lines for `$GITHUB_OUTPUT`. It adds `serves=<commit>` when
              the pull request held the slot before this claim, and the
              slot's app has machines, all of them deployed for this pull
              request and running an image labelled with that one whole
              commit id. It reads them with the slot's own token, for 60 s
              at most. A listing that fails or hangs is said, and gives no
              `serves` and no failure
    deploy    deploy the commit to the slot's app. It builds this checkout, or
              the one --source names, with that checkout's infra/Dockerfile.
              The app's settings are always this script's own
              infra/fly/preview.toml. With --slot it deploys to that slot,
              asks the database app nothing, and reads that slot's token from
              FLY_SLOT_TOKEN. Without it, the slot is the one the pull request
              holds. Every line fly prints goes out through `say`, behind
              `fly | `. It builds on Fly's Depot builder with a cache of the
              app's own: --depot=true, --builder-pool=false, --depot-scope=app
    release   destroy the slot's app's machines, its database machine and its
              volumes. The app stays. A pull request with no slot is not an error
    status    one line for each slot: free, or which pull request holds it

Which pull request holds a slot is read from Fly and kept nowhere else: the
slot's database machine, `preview-NN` in the database app, carries the
metadata `pr=N`. Fly refuses a second machine of one name in an app, so two
pull requests that pick the same free slot at once can't both have it: the
one Fly refuses removes its fork and tries the next slot.

Settings come from infra/fly/preview-slots.toml. `--dry-run` prints the fly
commands instead of running them and asks Fly nothing, so the slot it shows is
01 and the ids it can't know are placeholders.

The previews' workflow runs `main`'s copy of this script and gives the pull
request's checkout as --source, and the slot `claim` printed as --slot. That
checkout isn't trusted. Nothing in it is run here, and fly is given it only as
a folder to build. Its preview.toml is never used: fly reads a `[[files]]`
entry's `local_path` on the machine that deploys and puts that file in the
app. A link in it that leaves the tree, or goes nowhere, is refused, since a
build could carry off the file it names.

GitHub's runner reads some lines of a step's output as commands to it. Every
line of text this script didn't write all of itself goes out through `say`:
fly's output, a file's name from the tree, and what fly, a database or an
error says. A failure exits 1 with its message said that way. A usage error
exits 2, and `claim` exits 3 when all ten are taken.

Nothing here reads or prints a secret. Each app's deploy token is read from
the environment, `FLY_TOKEN_PREVIEWS_DB` for the database app and
`FLY_TOKEN_PREVIEW_01` to `_10` for the preview apps, and reaches fly only as
`FLY_API_TOKEN` in the environment of a fly that acts on that app. With
--slot, the slot's token is read from `FLY_SLOT_TOKEN` instead. When a token is
unset, fly runs on the caller's own login. On GitHub's runners, where
`GITHUB_ACTIONS` is `true`, a missing token is an error instead.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
import tomllib
import traceback
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple, NoReturn, TextIO

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS = Path(__file__).resolve().parent / "fly" / "preview-slots.toml"
PREVIEW_CONFIG = Path(__file__).resolve().parent / "fly" / "preview.toml"
# The one file a deploy takes by name from the checkout it builds, as a path inside it.
DOCKERFILE = Path("infra") / "Dockerfile"

# Exit statuses besides 0, 1 for a failure, and argparse's 2.
ALL_TAKEN = 3
COMMIT = re.compile(r"[0-9a-f]{40}")
# What Fly says when an app already has a machine of the name asked for.
NAME_TAKEN = "unique machine name violation"
PR_KEY = "pr"
GROUP_KEY = "fly_process_group"
# Fly's own token variables. Only the one for the app acted on is passed on.
TOKEN_NAMES = ("FLY_API_TOKEN", "FLY_ACCESS_TOKEN")
DB_TOKEN = "FLY_TOKEN_PREVIEWS_DB"
APP_TOKEN = "FLY_TOKEN_PREVIEW_{slot}"
# The one token `deploy --slot` reads, for whichever slot it is given.
SLOT_TOKEN = "FLY_SLOT_TOKEN"
# GitHub's runner reads some lines of a step's output as commands to it (actions/runner,
# ActionCommand.cs and ActionCommandManager.cs): `::name::` when it starts a line once leading
# whitespace is trimmed, and `##[name]` anywhere in a line. Commands such as set-output, add-mask and
# add-matcher are still honoured. So every line of text this script didn't write all of itself goes
# out through `say`: it splits the text where the runner would, puts a prefix that isn't blank before
# each line, so none starts with `::`, and breaks every `##[` into `## [`.
MESSAGE_PREFIX = "fly_previews: "
# What goes before each line fly prints while it deploys.
OUTPUT_PREFIX = "fly | "
# Where the runner ends a line: a carriage return as well, which a build's progress lines use.
LINE_END = re.compile(rb"\r\n|\r|\n")
TEXT_LINE_END = re.compile(r"\r\n|\r|\n")
READY_INTERVAL_S = 5
# How often a claim asks whether the template has stopped.
TEMPLATE_POLL_S = 5
# What pg_isready prints for a server that is up but not yet taking
# connections: starting up, shutting down, or in recovery.
REJECTING = "rejecting connections"
# A volume Fly still has attached just after its machine is destroyed is tried again.
VOLUME_TRIES = 4
VOLUME_RETRY_S = 2
# A slot's volume that nothing mounts and that is older than this belongs to
# nobody. Younger, it may be a fork whose claim hasn't started its machine yet.
OWNERLESS_AGE = timedelta(minutes=15)
# The longest one `fly ssh console` into a database may take, so a hung call
# can't overrun the claim's wait.
SSH_TIMEOUT_S = 60
LISTING_TRIES = 5
# The longest the listing of a slot's app for `serves` may take. One that runs longer gives no `serves`.
SERVES_TIMEOUT_S = 60
# What a deploy sets to the pull request's number in the app's environment (`deploy_command`).
PREVIEW_ENV = "FIELDCLUB_PREVIEW"
LISTING_RETRY_S = 2


class FlyError(SystemExit):
    """fly failed; what it said is in the message."""


class Claim(NamedTuple):
    """The slot a claim gives, and whether the pull request already held it before this claim."""

    slot: str
    held: bool


@dataclass(frozen=True)
class Settings:
    region: str
    app_prefix: str
    slots: int
    db_app: str
    template: str
    image: str
    size: str
    memory_mb: int
    mount: str
    pgdata: str
    command: list[str]
    site_database: str
    leftover_databases: list[str]
    stop_timeout: str
    stop_signal: str
    ready_wait_s: int
    template_wait_s: int

    @classmethod
    def read(cls, path: Path = SETTINGS) -> Settings:
        data = tomllib.loads(path.read_text())
        db = data["database"]
        settings = cls(
            region=data["region"],
            app_prefix=data["app_prefix"],
            slots=int(data["slots"]),
            db_app=db["app"],
            template=db["template"],
            image=db["image"],
            size=db["size"],
            memory_mb=int(db["memory_mb"]),
            mount=db["mount"],
            pgdata=db["pgdata"],
            command=[str(part) for part in db["command"]],
            site_database=db["site_database"],
            leftover_databases=[str(name) for name in db["leftover_databases"]],
            stop_timeout=db["stop_timeout"],
            stop_signal=db["stop_signal"],
            ready_wait_s=int(db["ready_wait_s"]),
            template_wait_s=int(db["template_wait_s"]),
        )
        assert 1 <= settings.slots <= 99, "a slot is two digits"
        assert "@sha256:" in settings.image, "the database image is pinned by its digest"
        assert settings.pgdata.startswith(settings.mount + "/"), "PGDATA is inside the volume"
        # The template's name must never be one a slot could have.
        assert not settings.template.startswith("preview"), "the template's name is not a slot's"
        assert settings.site_database not in settings.leftover_databases, "the site's copy is never dropped"
        assert all(re.fullmatch(r"[a-z_]+", name) for name in settings.leftover_databases)
        assert settings.template_wait_s >= 0, "the template's wait is a number of seconds"
        return settings

    def names(self) -> list[str]:
        return [f"{slot:02d}" for slot in range(1, self.slots + 1)]

    def app(self, slot: str) -> str:
        return f"{self.app_prefix}{slot}"

    def machine_name(self, slot: str) -> str:
        return f"preview-{slot}"

    def volume_name(self, slot: str) -> str:
        # Volume names take underscores, not hyphens.
        return f"preview_{slot}"

    def known_apps(self) -> frozenset[str]:
        return frozenset([self.db_app, *(self.app(slot) for slot in self.names())])

    def token_name(self, app: str) -> str:
        if app == self.db_app:
            return DB_TOKEN
        slot = app.removeprefix(self.app_prefix)
        assert self.app(slot) == app, app
        assert slot in self.names(), app
        return APP_TOKEN.format(slot=slot)


class Fly:
    """Runs fly against the apps the settings name, each with its own token, or prints what it would run."""

    def __init__(self, settings: Settings, dry_run: bool, slot_token_for: str | None = None) -> None:
        self.settings = settings
        self.dry_run = dry_run
        # The app whose token is read from SLOT_TOKEN, not from its own name.
        self.slot_token_for = slot_token_for

    def _app_of(self, command: Sequence[str]) -> str:
        apps = [command[i + 1] for i, arg in enumerate(command) if arg == "--app"]
        if len(apps) != 1 or apps[0] not in self.settings.known_apps():
            # Every command names its app, and only one of the apps the settings list.
            raise SystemExit(f"Refusing a fly command for {apps or 'no app'}: {shlex.join(command)}")
        # `app` is an alias of `apps`.
        if command[1:2] in (["app"], ["apps"]):
            raise SystemExit(f"Refusing to act on an app itself: {shlex.join(command)}")
        return apps[0]

    def _env(self, app: str) -> dict[str, str]:
        env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith("FLY_TOKEN_") and name not in (*TOKEN_NAMES, SLOT_TOKEN)
        }
        name = SLOT_TOKEN if app == self.slot_token_for else self.settings.token_name(app)
        token = os.environ.get(name)
        if token:
            env["FLY_API_TOKEN"] = token
        elif os.environ.get("GITHUB_ACTIONS") == "true":
            # A run on GitHub acts as the app or not at all, never as whatever login the runner has.
            raise SystemExit(
                f"{name} is empty, so nothing was run for {app}. On GitHub each app needs its token."
            )
        else:
            # No token for this app: fly uses the caller's own login.
            env.update({name: os.environ[name] for name in TOKEN_NAMES if name in os.environ})
        return env

    def run(
        self, *args: str, check: bool = True, timeout: float | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run a command that changes something. In a dry run, print it and report success.

        A command that runs past `timeout` seconds is stopped and reported as status 124.
        """
        command = ["fly", *args]
        app = self._app_of(command)
        if self.dry_run:
            print(shlex.join(command))
            return subprocess.CompletedProcess(command, 0, "", "")
        try:
            result = subprocess.run(
                command, env=self._env(app), capture_output=True, text=True, check=False, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess(command, 124, "", f"timed out after {timeout} s")
        if check and result.returncode != 0:
            raise FlyError(f"fly {' '.join(args[:2])} failed for {app}: {result.stderr.strip()}")
        return result

    def stream(self, *args: str) -> int:
        """Run a long command whose output the caller should see as it comes, such as a deploy.

        Each line it prints, on either stream, is printed behind OUTPUT_PREFIX. Returns fly's status.
        """
        command = ["fly", *args]
        app = self._app_of(command)
        if self.dry_run:
            print(shlex.join(command))
            return 0
        env = self._env(app)
        with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as running:
            assert running.stdout is not None
            pending = b""
            while chunk := os.read(running.stdout.fileno(), 65536):
                *lines, pending = LINE_END.split(pending + chunk)
                for line in lines:
                    print_fly_line(line)
            if pending:
                print_fly_line(pending)
            return running.wait()

    def listed(self, kind: str, app: str, timeout: float | None = None) -> list[dict[str, Any]]:
        """`fly machine list` or `fly volumes list` as JSON. A dry run lists nothing.

        One that runs past `timeout` seconds fails, as `run` says.
        """
        if self.dry_run:
            return []
        result = self.run(kind, "list", "--app", app, "--json", timeout=timeout)
        found = json.loads(result.stdout or "[]")
        assert isinstance(found, list), f"fly {kind} list gave {type(found).__name__}, not a list"
        return found


def say(text: str, prefix: str = MESSAGE_PREFIX, *, file: TextIO | None = None) -> None:
    """Print text that may hold what someone else wrote, so that no line of it is a command to the runner.

    Standard error unless `file` is given. The prefix must not be blank.
    """
    assert prefix.strip(), "a blank prefix would let a line start with ::"
    out = sys.stderr if file is None else file
    for line in TEXT_LINE_END.split(text):
        print(prefix + line.replace("##[", "## ["), file=out, flush=True)


def print_fly_line(line: bytes) -> None:
    say(line.decode(errors="replace"), OUTPUT_PREFIX, file=sys.stdout)


def _field(entry: dict[str, Any], name: str) -> Any:
    return next((value for key, value in entry.items() if key.lower() == name), None)


def metadata(machine: dict[str, Any]) -> dict[str, str]:
    config = _field(machine, "config") or {}
    return {str(k): str(v) for k, v in (_field(config, "metadata") or {}).items()}


def slot_name(value: str) -> str:
    """A slot as the settings name it, such as 05."""
    names = Settings.read().names()
    if value not in names:
        raise argparse.ArgumentTypeError(
            f"the slot {value!r} isn't one of the {len(names)}, {names[0]} to {names[-1]}"
        )
    return value


def pull_request(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise argparse.ArgumentTypeError(f"{value!r} isn't a pull request's number")
    return value


def slot_machines(settings: Settings, machines: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each taken slot's database machine, by slot. The template is never one."""
    by_name = {settings.machine_name(slot): slot for slot in settings.names()}
    taken: dict[str, dict[str, Any]] = {}
    for machine in machines:
        slot = by_name.get(str(_field(machine, "name")))
        if slot is not None:
            taken[slot] = machine
    return taken


def held_by(settings: Settings, machines: list[dict[str, Any]], pr: str) -> list[tuple[str, dict[str, Any]]]:
    """Each slot whose database machine carries `pr=<pr>`, lowest first, with its machine."""
    for machine in machines:
        if metadata(machine).get(PR_KEY) == pr and _field(machine, "name") == settings.template:
            raise SystemExit(f"The template machine carries {PR_KEY}={pr}. Fix its metadata by hand.")
    return sorted(
        (slot, machine)
        for slot, machine in slot_machines(settings, machines).items()
        if metadata(machine).get(PR_KEY) == pr
    )


def created(volume: dict[str, Any]) -> datetime | None:
    """When fly says the volume was made, from `created_at`, or None when it doesn't say."""
    value = _field(volume, "created_at")
    try:
        made = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return made if made.tzinfo else made.replace(tzinfo=UTC)


def ownerless(settings: Settings, volumes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The slots' volumes that belong to nobody: no machine has them attached
    (`attached_machine_id`), and they are older than OWNERLESS_AGE (`created_at`).

    A claim that dies between its fork and its machine, or a release that dies
    between its database machine and its volumes, leaves one. The age keeps a
    fork whose claim hasn't yet started its machine. A volume whose age or
    attachment fly doesn't give is kept.
    """
    names = {settings.volume_name(slot) for slot in settings.names()}
    now = datetime.now(UTC)
    found = []
    for volume in volumes:
        made = created(volume)
        if (
            _field(volume, "name") in names
            # Fails closed: a listing without the field marks nothing.
            and any(key.lower() == "attached_machine_id" for key in volume)
            and not _field(volume, "attached_machine_id")
            and "destroy" not in str(_field(volume, "state"))
            and made is not None
            and now - made > OWNERLESS_AGE
        ):
            found.append(volume)
    assert all(_field(v, "name") != settings.template for v in found)
    return found


def sweep(fly: Fly) -> None:
    """Destroy the volumes that belong to nobody. `claim` and `release` do this first."""
    for volume in ownerless(fly.settings, fly.listed("volumes", fly.settings.db_app)):
        say(f"Removing {_field(volume, 'name')} {_field(volume, 'id')}, which belongs to nobody.")
        try:
            destroy_volume(fly, str(_field(volume, "id")))
        except SystemExit as refused:
            # One leftover mustn't stop every pull request's claim and release.
            say(f"Warning: {refused.code}")


def run_command(settings: Settings, slot: str, volume_id: str, pr: str) -> list[str]:
    """The `fly machine run` for a slot's database, on its fork."""
    group = settings.machine_name(slot)
    flags = ["--app", settings.db_app, "--region", settings.region, "--name", group]
    flags += ["--vm-size", settings.size, "--vm-memory", str(settings.memory_mb)]
    flags += [
        "--volume",
        f"{volume_id}:{settings.mount}",
        "--env",
        f"PGDATA={settings.pgdata}",
    ]
    # The group names the machine's address, preview-NN.process.<db app>.internal,
    # which the slot's app's DATABASE_URL already holds.
    flags += ["--metadata", f"{GROUP_KEY}={group}", "--metadata", f"{PR_KEY}={pr}"]
    flags += ["--restart", "always", "--detach"]
    stop = {"stop_config": {"timeout": settings.stop_timeout, "signal": settings.stop_signal}}
    flags += ["--machine-config", json.dumps(stop)]
    # `--` ends fly's own flags, so postgres's `-c` reach postgres.
    return ["machine", "run", settings.image, *flags, "--", *settings.command]


def in_database(
    fly: Fly, machine_id: str, command: Sequence[str], timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a command inside a database machine. Its local connections need no password.

    It is stopped after `timeout` seconds, SSH_TIMEOUT_S at most.
    """
    limit = SSH_TIMEOUT_S if timeout is None else min(SSH_TIMEOUT_S, timeout)
    return fly.run(
        "ssh",
        "console",
        "--app",
        fly.settings.db_app,
        "--machine",
        machine_id,
        "--command",
        shlex.join(command),
        check=False,
        timeout=limit,
    )


def wait_until_ready(fly: Fly, machine_id: str, wait_s: int, pr: str) -> None:
    deadline = time.monotonic() + wait_s
    while True:
        # A call that times out counts as not ready yet, and never runs past the deadline by much.
        left = max(1.0, deadline - time.monotonic())
        answer = in_database(fly, machine_id, ["pg_isready", "-U", "postgres"], timeout=left)
        if answer.returncode == 0 and (fly.dry_run or "accepting connections" in answer.stdout):
            return
        if time.monotonic() >= deadline:
            said = (answer.stdout + answer.stderr).strip() or "nothing"
            if REJECTING in answer.stdout:
                raise SystemExit(
                    f"The database machine {machine_id} didn't pass pg_isready within {wait_s} s: "
                    f"it said {said}, which Postgres says while it starts up, shuts down or replays "
                    f"its log. `fly logs --app {fly.settings.db_app} --machine {machine_id} --no-tail` "
                    "shows which. A replay can take hours when the template wasn't shut down cleanly "
                    f"before the fork. `release --pr {pr}` and a new run give a new fork."
                )
            raise SystemExit(
                f"The database machine {machine_id} didn't pass pg_isready within {wait_s} s. It said: {said}"
            )
        time.sleep(min(READY_INTERVAL_S, max(0.0, deadline - time.monotonic())))


def prepare(fly: Fly, machine_id: str, wait_s: int, pr: str) -> None:
    """Wait for a new database, and drop what a nightly copy left.

    A copy that failed can leave its databases on a stopped template.
    """
    wait_until_ready(fly, machine_id, wait_s, pr)
    for name in fly.settings.leftover_databases:
        sql = f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"
        dropped = in_database(fly, machine_id, ["psql", "-U", "postgres", "-d", "postgres", "-c", sql])
        if dropped.returncode != 0:
            raise FlyError(f"Dropping {name} failed: {dropped.stderr.strip() or 'fly said nothing'}")


def template_volume(fly: Fly) -> str:
    if fly.dry_run:
        return "<template volume id>"
    settings = fly.settings
    found = [v for v in fly.listed("volumes", settings.db_app) if _field(v, "name") == settings.template]
    if len(found) != 1:
        raise SystemExit(f"{settings.db_app} has {len(found)} volumes named {settings.template}, not one.")
    return str(_field(found[0], "id"))


def template_state(fly: Fly) -> str:
    """The template machine's state, as `fly machine list` gives it."""
    settings = fly.settings
    found = [m for m in fly.listed("machine", settings.db_app) if _field(m, "name") == settings.template]
    if len(found) != 1:
        raise SystemExit(f"{settings.db_app} has {len(found)} machines named {settings.template}, not one.")
    return str(_field(found[0], "state"))


def wait_for_stopped_template(fly: Fly, deadline: float, announced: bool) -> bool:
    """Return once the template machine is stopped, or stop the claim at `deadline`.

    A fork of a running template's volume holds the log written since its last
    checkpoint, and its Postgres replays all of it before it takes a connection:
    on 2026-12-06 a fork taken mid-copy had 1.8 GB to replay at 0.1 MB a second.
    A fork of a template that was stopped cleanly starts at once. A template
    Fly killed at its stop timeout, or one that crashed, also reads `stopped`
    and leaves log to replay; this can't see that, and the claim then fails if
    the replay outlasts `ready_wait_s`, saying what pg_isready said. The template could be woken in
    the second or two between this reading and the fork; such a fork has only
    seconds of log to replay, so that race is left.

    Says once on standard error that it is waiting, and returns whether it has.
    """
    if fly.dry_run:
        return announced
    settings = fly.settings
    while (state := template_state(fly)) != "stopped":
        if time.monotonic() >= deadline:
            raise SystemExit(
                f"The template machine {settings.template} in {settings.db_app} is still {state} after "
                f"{settings.template_wait_s} s, so nothing was made. A nightly copy stops the template "
                "when it ends, about twenty minutes after it starts: if one may be at work, run this job "
                "again then. If the template still runs after that, a copy was cut off before it could "
                'stop it. Run the "Template check" workflow, or `uv run infra/fly_snapshot.py age`: it '
                "stops a template no copy is using and leaves alone one that a copy is using. Then run "
                'this job again. infra/README.md, "The nightly copy", says more.'
            )
        if not announced:
            say(
                f"The template machine {settings.template} is {state}: waiting for the nightly copy "
                f"to finish, for up to {settings.template_wait_s} s."
            )
            announced = True
        time.sleep(min(TEMPLATE_POLL_S, max(0.0, deadline - time.monotonic())))
    return announced


def destroy_volume(fly: Fly, volume_id: str) -> None:
    """Destroy a volume, trying again while Fly still has it attached to a machine just destroyed."""
    stderr = ""
    for attempt in range(1, VOLUME_TRIES + 1):
        result = fly.run("volumes", "destroy", volume_id, "--app", fly.settings.db_app, "--yes", check=False)
        if result.returncode == 0:
            return
        stderr = result.stderr.strip()
        if attempt < VOLUME_TRIES:
            time.sleep(VOLUME_RETRY_S)
    raise FlyError(
        f"the volume {volume_id} is left in {fly.settings.db_app}: fly would not destroy it "
        f"({stderr}). Once nothing mounts it and it is 15 minutes old, the next claim "
        "or release removes it, or destroy it by hand."
    )


def take(fly: Fly, slot: str, template_id: str, pr: str) -> str | None:
    """Fork the template and start the slot's database on it.

    Returns the machine's id, or None when another pull request took the slot first.
    """
    settings = fly.settings
    forked = fly.run(
        "volumes",
        "fork",
        template_id,
        "--app",
        settings.db_app,
        "--name",
        settings.volume_name(slot),
        "--json",
    )
    fork_id = "<fork volume id>" if fly.dry_run else str(_field(json.loads(forked.stdout), "id"))
    assert fork_id != template_id, "a fork is a new volume"
    started = fly.run(*run_command(settings, slot, fork_id, pr), check=False)
    if started.returncode == 0:
        return "<machine id>" if fly.dry_run else machine_id_of(fly, slot, pr)
    taken = NAME_TAKEN in started.stderr
    try:
        # Fly may have made the machine before it failed. It goes first, or the
        # fork stays attached. A machine of the name another pull request
        # holds carries that one's number, and is left alone.
        if not taken:
            for held_slot, machine in held_by(settings, fly.listed("machine", settings.db_app), pr):
                if held_slot == slot:
                    destroy_machine(fly, settings.db_app, str(_field(machine, "id")))
        destroy_volume(fly, fork_id)
    except SystemExit as cleanup:
        # The first error is the one that matters; this one is said beside it.
        say(f"Cleaning up slot {slot} failed too: {cleanup.code}")
    if taken:
        say(f"Slot {slot} was taken meanwhile; trying the next.")
        return None
    raise FlyError(f"Starting the database for slot {slot} failed: {started.stderr.strip()}")


def machine_id_of(fly: Fly, slot: str, pr: str) -> str:
    """The new database machine's id. Fly's listing can lag behind a machine just made."""
    for attempt in range(1, LISTING_TRIES + 1):
        for held_slot, machine in held_by(fly.settings, fly.listed("machine", fly.settings.db_app), pr):
            if held_slot == slot:
                return str(_field(machine, "id"))
        if attempt < LISTING_TRIES:
            time.sleep(LISTING_RETRY_S)
    raise SystemExit(
        f"Started slot {slot}'s database, but fly doesn't list it for pull request {pr}. "
        "The next claim prepares it."
    )


def destroy_machine(fly: Fly, app: str, machine_id: str) -> None:
    fly.run("machine", "destroy", machine_id, "--app", app, "--force")


def keep_one(fly: Fly, pr: str, machines: list[dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    """The pull request's slot. If it holds more than one, the lowest is kept and the rest freed."""
    held = held_by(fly.settings, machines, pr)
    for slot, database in held[1:]:
        say(f"Pull request {pr} holds slot {slot} as well as {held[0][0]}; freeing {slot}.")
        free(fly, slot, database)
    return held[0] if held else None


def claim(fly: Fly, pr: str, wait_s: int) -> Claim:
    settings = fly.settings
    sweep(fly)
    machines = fly.listed("machine", settings.db_app)
    held = keep_one(fly, pr, machines)
    if held is not None:
        # An earlier run may have died before its database was ready. Doing it again is harmless.
        slot, database = held
        prepare(fly, str(_field(database, "id")), wait_s, pr)
        return Claim(slot, held=True)
    taken = slot_machines(settings, machines)
    free_slots = [slot for slot in settings.names() if slot not in taken]
    if not free_slots:
        raise SystemExit(ALL_TAKEN)
    template_id = template_volume(fly)
    deadline = time.monotonic() + settings.template_wait_s
    announced = False
    for slot in free_slots:
        # Read again for each slot: losing one to another pull request lets time pass.
        announced = wait_for_stopped_template(fly, deadline, announced)
        machine_id = take(fly, slot, template_id, pr)
        if machine_id is not None:
            prepare(fly, machine_id, wait_s, pr)
            return Claim(slot, held=False)
        if fly.dry_run:
            break
    raise SystemExit(ALL_TAKEN)


def serves(fly: Fly, slot: str, pr: str) -> str | None:
    """The commit of pull request `pr` that the slot's app serves, or None when that isn't one whole
    commit id of that pull request's.

    Asked only of a slot the pull request held before its claim: a slot taken fresh can still run an
    earlier holder's machine. A deploy labels its image with the commit and sets `FIELDCLUB_PREVIEW`
    to the pull request's number (`deploy_command`), and `fly machine list` gives them back as each
    machine's `image_ref.tag` and `config.env`. Every machine must carry the same commit and this
    pull request's number, and an app with no machine serves nothing. The app is asked with the
    slot's own token, for SERVES_TIMEOUT_S at most. A listing that fails, hangs or can't be read is
    said and gives None: it never fails the claim. A dry run asks nothing.
    """
    if fly.dry_run:
        return None
    app = fly.settings.app(slot)
    try:
        machines = fly.listed("machine", app, timeout=SERVES_TIMEOUT_S)
    except (SystemExit, ValueError, AssertionError) as failed:
        say(f"Fly didn't list {app}'s machines, so what it serves isn't known: {failed}")
        return None
    if not machines:
        say(f"{app} has no machine, so it serves nothing.")
        return None
    for found in machines:
        env = _field(found, "config") if isinstance(found, dict) else None
        env = _field(env, "env") if isinstance(env, dict) else None
        if not isinstance(env, dict) or env.get(PREVIEW_ENV) != pr:
            say(f"A machine of {app} wasn't deployed for pull request {pr}, so it serves no build of its.")
            return None
    tags = {
        _field(image, "tag") if isinstance(image, dict) else None
        for image in (_field(m, "image_ref") if isinstance(m, dict) else None for m in machines)
    }
    if len(tags) != 1:
        say(f"{app}'s machines don't all carry one image label, so it serves no one commit.")
        return None
    (tag,) = tags
    if not isinstance(tag, str) or not COMMIT.fullmatch(tag):
        say(f"{app}'s image isn't labelled with a whole commit id, so it serves no one commit.")
        return None
    return tag


def slot_of(fly: Fly, pr: str) -> str | None:
    if fly.dry_run:
        say("Dry run: Fly is not asked, so slot 01 stands for the pull request's slot.")
        return "01"
    held = keep_one(fly, pr, fly.listed("machine", fly.settings.db_app))
    return held[0] if held else None


def _stays_inside(link: Path, tree: Path) -> bool:
    try:
        target = link.resolve(strict=True)
    except (OSError, RuntimeError):
        # It goes nowhere, or round in a ring.
        return False
    return target.is_relative_to(tree)


def source_tree(given: str | None) -> Path:
    """The checkout a deploy builds: this script's own, or another the caller names.

    A named checkout is a pull request's, which nobody may have read. Nothing in it is
    run here. Fly is given it as a folder to build, with its own Dockerfile, so what it
    could still do is name a file of the runner's through a link. A link that leaves
    the tree is refused, wherever in the tree it is.
    """
    if given is None:
        return REPO_ROOT
    tree = Path(given).resolve()
    if not tree.is_dir():
        raise SystemExit(f"{given!r} isn't a folder to build.")
    # os.walk lists a link to a folder without going into it.
    for folder, folders, files in os.walk(tree):
        for name in (*folders, *files):
            path = Path(folder) / name
            if path.is_symlink() and not _stays_inside(path, tree):
                raise SystemExit(
                    f"{str(path.relative_to(tree))!r} in {str(tree)!r} is a link that leaves the tree "
                    "or goes nowhere. "
                    "A deploy builds only the tree's own files."
                )
    if not (tree / DOCKERFILE).is_file():
        raise SystemExit(f"{str(DOCKERFILE)!r} isn't a file in {str(tree)!r}.")
    return tree


def deploy_command(settings: Settings, slot: str, pr: str, commit: str, tree: Path) -> list[str]:
    """Build the tree on Fly's builder and deploy it as one machine of the slot's app."""
    app = settings.app(slot)
    env = {
        "FIELDCLUB_PUBLIC_URL": f"https://{app}.fly.dev",
        # The pull request's, not the slot's: a closed pull request's objects
        # stay until the bucket's expiry rule removes them, and the next pull
        # request in the slot mustn't be shown them.
        "FIELDCLUB_S3_PREFIX": f"pr-{pr}",
        PREVIEW_ENV: pr,
    }
    return [
        "deploy",
        str(tree),
        "--app",
        app,
        "--config",
        str(PREVIEW_CONFIG),
        # Given here rather than in preview.toml, so it doesn't depend on
        # where fly resolves a path in the file from.
        "--dockerfile",
        str(tree / DOCKERFILE),
        "--remote-only",
        "--ha=false",
        # Fly's Depot builder with a cache of the app's own. flyctl 0.5.8 leaves Depot and its pooled
        # builder to a choice on Fly's side by default, and uses the scope only when Depot is on and
        # the pool is off. An organisation's shared cache would let a preview's build, through the
        # Dockerfile's cache mounts, leave files that a live build then uses.
        "--depot=true",
        "--builder-pool=false",
        "--depot-scope=app",
        # The apps' addresses are allocated once, at set-up.
        "--no-public-ips",
        "--image-label",
        commit,
        "--wait-timeout",
        "10m",
        *[flag for name, value in env.items() for flag in ("--env", f"{name}={value}")],
    ]


def deploy(fly: Fly, pr: str, commit: str, tree: Path, slot: str | None = None) -> int:
    """Deploy to `slot`, or to the slot the pull request holds when none is given."""
    if slot is None:
        slot = slot_of(fly, pr)
    if slot is None:
        raise SystemExit(f"Pull request {pr} has no preview. Run `claim --pr {pr}` first.")
    assert slot in fly.settings.names(), slot
    say(f"Deploying {commit} to {fly.settings.app(slot)}.")
    return fly.stream(*deploy_command(fly.settings, slot, pr, commit, tree))


def free(fly: Fly, slot: str, database: dict[str, Any]) -> None:
    """Destroy a slot's app's machines, its database machine, then its volumes."""
    settings = fly.settings
    name = str(_field(database, "name"))
    assert name == settings.machine_name(slot), name
    assert name != settings.template, name
    # The volumes are listed before the database machine goes. Until it goes no
    # claim can take the slot, so a fork another run makes for it afterwards
    # isn't in this list and is left alone.
    volumes = [
        volume
        for volume in fly.listed("volumes", settings.db_app)
        if _field(volume, "name") == settings.volume_name(slot)
    ]
    if fly.dry_run:
        app_machines: list[dict[str, Any]] = [{"id": "<app machine id>"}]
        volumes = [{"id": "<volume id>", "name": settings.volume_name(slot)}]
    else:
        app_machines = fly.listed("machine", settings.app(slot))
    for machine in app_machines:
        destroy_machine(fly, settings.app(slot), str(_field(machine, "id")))
    destroy_machine(fly, settings.db_app, str(_field(database, "id")))
    # The database machine is gone, so the slot is free whatever happens to its volumes.
    for volume in volumes:
        assert _field(volume, "name") != settings.template
        try:
            destroy_volume(fly, str(_field(volume, "id")))
        except SystemExit as refused:
            say(f"Warning: slot {slot} is free, but {refused.code}")


def release(fly: Fly, pr: str) -> None:
    settings = fly.settings
    sweep(fly)
    if fly.dry_run:
        held = [("01", {"id": "<database machine id>", "name": settings.machine_name("01")})]
    else:
        held = held_by(settings, fly.listed("machine", settings.db_app), pr)
    if not held:
        print(f"Pull request {pr} has no preview: nothing to release.")
        return
    for slot, database in held:
        free(fly, slot, database)
        print(f"Released slot {slot} from pull request {pr}.")


def status(fly: Fly) -> None:
    settings = fly.settings
    taken = slot_machines(settings, fly.listed("machine", settings.db_app))
    for slot in settings.names():
        machine = taken.get(slot)
        if machine is None:
            print(f"{slot} free")
            continue
        pr = metadata(machine).get(PR_KEY)
        holder = f"pull request {pr}" if pr else "taken, with no pull request recorded"
        print(f"{slot} {holder}, since {_field(machine, 'created_at') or 'a time fly did not report'}")
    for volume in ownerless(settings, fly.listed("volumes", settings.db_app)):
        print(
            f"{_field(volume, 'name')} {_field(volume, 'id')} belongs to nobody, made "
            f"{_field(volume, 'created_at')}. The next claim or release removes it."
        )


class Parser(argparse.ArgumentParser):
    """argparse, with its errors said through `say`: an error quotes back the value it refused."""

    def error(self, message: str) -> NoReturn:
        say(self.format_usage().strip())
        say(f"{self.prog}: error: {message}")
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(prog="fly_previews.py", description="Run OpenAntiquity's previews on Fly.io.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the fly commands instead of running them",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    claim_parser = commands.add_parser(
        "claim", help="print the pull request's slot, taking one if it has none"
    )
    claim_parser.add_argument("--pr", type=pull_request, required=True)
    claim_parser.add_argument(
        "--github-output",
        action="store_true",
        help="print slot= and url=, or full=true and exit 0, as lines for $GITHUB_OUTPUT",
    )
    claim_parser.add_argument(
        "--wait",
        type=int,
        help="seconds to wait for a new database (default: the settings' ready_wait_s)",
    )
    deploy_parser = commands.add_parser("deploy", help="deploy a commit to the pull request's slot")
    deploy_parser.add_argument("--pr", type=pull_request, required=True)
    deploy_parser.add_argument("--commit", required=True, help="the whole commit id to deploy")
    deploy_parser.add_argument(
        "--slot",
        type=slot_name,
        help="the slot to deploy to, as claim printed it, such as 05. The database app isn't asked",
    )
    deploy_parser.add_argument(
        "--source", help="the checkout to build, when it isn't this script's own. It is treated as untrusted"
    )
    commands.add_parser("release", help="give the pull request's slot up").add_argument(
        "--pr", type=pull_request, required=True
    )
    commands.add_parser("status", help="what holds each slot")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command. A failure's message goes out through `say`, and exits 1.

    The statuses the commands give of their own stay: 2 for a usage error, 3 when `claim` finds all ten
    taken, and fly's own from `deploy`.
    """
    try:
        return dispatch(argv)
    except SystemExit as stop:
        if stop.code is None or isinstance(stop.code, int):
            raise
        say(str(stop.code))
        return 1
    except Exception:
        say(traceback.format_exc())
        return 1


def dispatch(argv: Sequence[str] | None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.read()
    slot_app = settings.app(args.slot) if args.command == "deploy" and args.slot is not None else None
    fly = Fly(settings, dry_run=args.dry_run, slot_token_for=slot_app)
    if args.command == "claim":
        wait_s = fly.settings.ready_wait_s if args.wait is None else args.wait
        try:
            slot, held = claim(fly, args.pr, max(0, wait_s))
        except SystemExit as stop:
            if stop.code != ALL_TAKEN:
                raise
            say(f"All {fly.settings.slots} previews are taken, so pull request {args.pr} has none.")
            if args.github_output:
                print("full=true")
                return 0
            return ALL_TAKEN
        if args.github_output:
            if slot not in fly.settings.names():
                raise SystemExit(f"claim gave {slot!r}, which isn't a slot.")
            print(f"slot={slot}")
            print(f"url=https://{fly.settings.app(slot)}.fly.dev")
            commit = serves(fly, slot, args.pr) if held else None
            if commit is not None:
                assert COMMIT.fullmatch(commit), commit
                print(f"serves={commit}")
        else:
            print(slot)
    elif args.command == "deploy":
        if not COMMIT.fullmatch(args.commit):
            raise SystemExit(f"{args.commit!r} isn't a whole commit id. Give all 40 characters.")
        return deploy(fly, args.pr, args.commit, source_tree(args.source), args.slot)
    elif args.command == "release":
        release(fly, args.pr)
    else:
        if fly.dry_run:
            raise SystemExit("status only reads, so it has no dry run.")
        status(fly)
    return 0


if __name__ == "__main__":
    sys.exit(main())
