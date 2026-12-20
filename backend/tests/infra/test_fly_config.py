"""The Fly configuration files agree with the application and with each other.

They can't be checked against Fly here, so these check what can be: that the
settings in each file start the application as a Fly machine would, and that
the numbers argued in infra/README.md hold together.
"""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from typing import Any

import pytest

from fieldclub.config import Environment
from fieldclub.terrain.workers import TileWorkers
from tests.helpers import settings

REPO_ROOT = Path(__file__).resolve().parents[3]
WEB = tomllib.loads((REPO_ROOT / "fly.toml").read_text())
JOBS = tomllib.loads((REPO_ROOT / "infra" / "fly" / "jobs.toml").read_text())
PREVIEW = tomllib.loads((REPO_ROOT / "infra" / "fly" / "preview.toml").read_text())
# What `infra/fly_previews.py deploy` passes for slot 03, beside the file's own settings.
# FIELDCLUB_PREVIEW is left out: the application may not know it yet, and ignores it.
PREVIEW_DEPLOY = {
    "FIELDCLUB_PUBLIC_URL": "https://openantiquity-preview-03.fly.dev",
    "FIELDCLUB_S3_PREFIX": "pr-42",
}
# A preview app's own database, a machine in openantiquity-previews-db.
PREVIEW_DATABASE = "postgres://postgres:pw@preview-03.process.openantiquity-previews-db.internal:5432/site"

# What a machine has besides the file's settings: Fly's own variables and the
# web app's secrets, with made-up values. A test of the jobs app removes what
# that app lacks.
ON_A_MACHINE = {
    "FLY_APP_NAME": "openantiquity",
    "FLY_MACHINE_ID": "e784079b449483",
    "FIELDCLUB_SECRET_KEY": "a-long-random-value-for-the-test-only",
    "DATABASE_URL": "postgres://fly-user:pw@pgbouncer.k8x2rq1yjv5lpwzd.flympg.net/fly-db",
    "AWS_ACCESS_KEY_ID": "tid_test",
    "AWS_SECRET_ACCESS_KEY": "tsec_test",
}


# The most tiles one map asks for at once: a fresh screen is 12 to 20 of them.
ONE_SCREEN_OF_TILES = 20
SMALL_SCREEN_OF_TILES = 12


@pytest.fixture
def machine(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in list(os.environ):
        if name.startswith(("FIELDCLUB_", "AWS_", "FLY_", "DEFRA_")) or name in ("DATABASE_URL", "PORT"):
            monkeypatch.delenv(name)
    for name, value in ON_A_MACHINE.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def start(machine: pytest.MonkeyPatch, env: dict[str, Any]) -> Any:
    for name, value in env.items():
        machine.setenv(name, str(value))
    return settings()


def test_the_web_app_s_settings_start_the_service(machine: pytest.MonkeyPatch) -> None:
    config = start(machine, WEB["env"])

    assert config.env is Environment.PROD
    assert config.client_ip_header == "Fly-Client-IP"
    assert config.database_url.startswith("postgresql+psycopg://fly-user:pw@direct.")
    assert config.storage_backend == "s3"
    assert config.s3_namespace_buckets == {"media": "openantiquity-photos"}
    assert "openantiquity.org" not in config.redirect_hosts
    assert config.report_email == "help@openantiquity.org"


def test_every_app_gives_the_contact_on_the_site_s_own_domain() -> None:
    # The about page shows it, and every fetch from an upstream service carries it.
    contacts = {env["FIELDCLUB_CONTACT"] for env in (WEB["env"], JOBS["env"], PREVIEW["env"])}
    assert contacts == {"help@openantiquity.org"}


def test_every_job_s_settings_start(machine: pytest.MonkeyPatch) -> None:
    # The jobs sign nobody in, so the jobs app is never given the session key.
    machine.delenv("FIELDCLUB_SECRET_KEY")

    config = start(machine, JOBS["env"])

    assert config.env is Environment.PROD
    assert config.secret_key is None
    assert config.terrain_mirror == WEB["env"]["FIELDCLUB_TERRAIN_MIRROR"]
    assert config.terrain_national == WEB["env"]["FIELDCLUB_TERRAIN_NATIONAL"]


def test_no_secret_is_written_in_either_file() -> None:
    secrets = set(ON_A_MACHINE) | {
        "FIELDCLUB_SMTP_PASSWORD",
        "FIELDCLUB_GOOGLE_CLIENT_SECRET",
        "FIELDCLUB_MICROSOFT_CLIENT_SECRET",
        "FIELDCLUB_FACEBOOK_APP_SECRET",
        "FIELDCLUB_OSM_CLIENT_SECRET",
        "FIELDCLUB_APPLE_PRIVATE_KEY",
        "FIELDCLUB_DATABASE_URL",
    }
    for env in (WEB["env"], JOBS["env"], PREVIEW["env"]):
        assert not secrets & env.keys()
        assert not [name for name in env if name.startswith(("DEFRA_", "FLY_"))]


def test_the_service_listens_where_fly_sends_requests() -> None:
    dockerfile = (REPO_ROOT / "infra" / "Dockerfile").read_text()

    assert WEB["http_service"]["internal_port"] == 8080
    assert "PORT=8080" in dockerfile
    assert (REPO_ROOT / WEB["build"]["dockerfile"]).is_file()


def test_machines_are_suspended_and_small_enough_to_be() -> None:
    service = WEB["http_service"]
    (vm,) = WEB["vm"]

    assert service["auto_stop_machines"] == "suspend"
    assert service["force_https"] is True
    # Fly suspends a machine of 2 GB or less with no swap.
    assert vm["memory"] == "2gb"
    assert "swap_size_mb" not in WEB


def test_streams_leave_room_for_everything_else() -> None:
    limits = WEB["http_service"]["concurrency"]

    assert limits["type"] == "requests"
    assert limits["soft_limit"] < limits["hard_limit"]
    streams = int(WEB["env"]["FIELDCLUB_EVENTS_MAX_STREAMS"])
    assert streams == limits["hard_limit"] - 4
    # The application refuses to start when one address may hold more than a quarter of them.
    assert int(WEB["env"]["FIELDCLUB_EVENTS_MAX_PER_ADDRESS"]) == streams // 4


def test_tiles_alone_never_take_a_machine_past_its_soft_limit(machine: pytest.MonkeyPatch) -> None:
    """The tiles in hand fit one screen and stay inside the soft limit (fly.toml says why)."""
    config = start(machine, WEB["env"])
    pool = TileWorkers(config.terrain_render_workers, config.terrain_render_queue)
    pool.close()

    assert ONE_SCREEN_OF_TILES <= pool.capacity <= WEB["http_service"]["concurrency"]["soft_limit"]


@pytest.mark.parametrize("env", [WEB["env"], PREVIEW["env"]], ids=["the live site", "a preview"])
def test_a_small_screen_of_cold_tiles_is_all_drawn_at_once(
    machine: pytest.MonkeyPatch, env: dict[str, str]
) -> None:
    """A cold tile spends its time waiting for the bucket, not on a core, so there are more tile threads
    than cores: measured on the live site on 2026-12-20, half of a screen's tiles waited over a second
    for one of four threads."""
    config = start(machine, env)
    assert config.terrain_render_workers >= SMALL_SCREEN_OF_TILES


def test_health_checks_ask_the_route_the_application_has() -> None:
    (check,) = WEB["http_service"]["checks"]

    assert check["path"] == "/healthz"


def test_a_release_checks_the_mirror_and_makes_the_schema_once() -> None:
    scripts = tomllib.loads((REPO_ROOT / "backend" / "pyproject.toml").read_text())["project"]["scripts"]

    assert WEB["deploy"]["release_command"] == "fieldclub-release"
    assert scripts["fieldclub-release"] == "fieldclub.release:main"


def test_the_shutdown_fits_inside_fly_s_wait() -> None:
    assert WEB["kill_signal"] == "SIGTERM"
    assert int(WEB["env"]["FIELDCLUB_SHUTDOWN_GRACE_S"]) < WEB["kill_timeout"] <= 300


def test_every_other_name_has_a_redirect_and_the_site_is_not_one() -> None:
    names = json.loads(WEB["env"]["FIELDCLUB_REDIRECT_HOSTS"])

    assert sorted(names) == sorted(
        [
            "www.openantiquity.org",
            "openantiquity.com",
            "www.openantiquity.com",
            "openantiquity.co.uk",
            "www.openantiquity.co.uk",
        ]
    )


def test_the_jobs_run_an_image_of_their_own_app_s_repository() -> None:
    # Not the web app's, which the deploy token in GitHub can push to.
    assert JOBS["image_repository"] == f"registry.fly.io/{JOBS['app']}"
    assert JOBS["region"] == WEB["primary_region"] == "lhr"
    assert JOBS["app"] != WEB["app"]


def test_the_service_listens_only_where_fly_s_proxy_reaches_it() -> None:
    """The image binds IPv4 only, and nothing on Fly overrides it.

    Fly's private network (6PN) is IPv6 and bypasses the proxy, and a service
    is reachable on it only when it binds the machine's 6PN address. Bound to
    0.0.0.0, every request comes through the proxy, which overwrites
    `Fly-Client-IP`, so another machine in the organisation can't choose the
    address that rate limits and bans rest on. Binding `::` or
    `fly-local-6pn` would undo that.
    """
    dockerfile = (REPO_ROOT / "infra" / "Dockerfile").read_text()
    assert "FIELDCLUB_HOST=0.0.0.0" in dockerfile
    for config in (WEB, JOBS, PREVIEW):
        assert "FIELDCLUB_HOST" not in config.get("env", {})


def test_the_web_app_adds_nothing_to_the_mirror(machine: pytest.MonkeyPatch) -> None:
    # It has no supply login, and its key only reads the elevation bucket.
    assert start(machine, WEB["env"]).terrain_api_fetch is False
    assert "FIELDCLUB_TERRAIN_API_FETCH" not in JOBS["env"]


def test_a_preview_s_settings_start_the_service_on_its_own_database(machine: pytest.MonkeyPatch) -> None:
    machine.setenv("FLY_APP_NAME", "openantiquity-preview-03")
    machine.setenv("DATABASE_URL", PREVIEW_DATABASE)

    config = start(machine, PREVIEW["env"] | PREVIEW_DEPLOY)

    assert config.env is Environment.PROD
    assert config.public_url == "https://openantiquity-preview-03.fly.dev"
    assert "openantiquity-previews-db.internal" in config.database_url
    assert "flympg" not in config.database_url
    # Every preview shares one bucket, each under its own prefix, photos too.
    assert config.s3_bucket == "openantiquity-previews"
    assert config.s3_prefix == "pr-42"
    assert config.s3_namespace_buckets == {}
    # It reads the live elevation and adds nothing to it.
    assert config.terrain_mirror == WEB["env"]["FIELDCLUB_TERRAIN_MIRROR"]
    assert config.terrain_national == WEB["env"]["FIELDCLUB_TERRAIN_NATIONAL"]
    assert config.terrain_api_fetch is False
    assert config.redirect_hosts == []


def test_what_a_deploy_passes_is_not_written_in_the_preview_s_file() -> None:
    assert "app" not in PREVIEW
    assert "build" not in PREVIEW
    for name in (*PREVIEW_DEPLOY, "FIELDCLUB_PREVIEW", "FIELDCLUB_REDIRECT_HOSTS"):
        assert name not in PREVIEW["env"]
    assert PREVIEW["primary_region"] == WEB["primary_region"]


def test_a_preview_is_one_machine_that_suspends() -> None:
    service = PREVIEW["http_service"]
    (vm,) = PREVIEW["vm"]

    assert service["auto_stop_machines"] == "suspend"
    assert service["min_machines_running"] == 0
    assert service["force_https"] is True
    assert service["internal_port"] == WEB["http_service"]["internal_port"]
    assert [check["path"] for check in service["checks"]] == ["/healthz"]
    assert int(vm["memory"].removesuffix("gb")) <= 2
    assert "swap_size_mb" not in PREVIEW


def test_a_preview_s_release_makes_the_schema_and_skips_the_mirror_check() -> None:
    assert PREVIEW["deploy"]["release_command"] == "python -m fieldclub.db"
    assert (REPO_ROOT / "backend" / "src" / "fieldclub" / "db.py").is_file()


def test_a_preview_shares_the_live_site_s_numbers() -> None:
    """preview.toml leaves fly.toml to argue the numbers they share, so they must stay the same."""
    shared = [name for name in PREVIEW["env"] if name.startswith(("FIELDCLUB_EVENTS_", "FIELDCLUB_TERRAIN_"))]
    shared += ["FIELDCLUB_SHUTDOWN_GRACE_S", "FIELDCLUB_CLIENT_IP_HEADER", "FIELDCLUB_TERMS_URL"]
    for name in shared:
        assert PREVIEW["env"][name] == WEB["env"][name], name
    assert PREVIEW["http_service"]["concurrency"] == WEB["http_service"]["concurrency"]
    assert PREVIEW["kill_timeout"] == WEB["kill_timeout"]
