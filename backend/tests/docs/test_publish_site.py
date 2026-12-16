"""`docs/scripts/publish-site.sh` puts the docs site on the `gh-pages` branch.

Each test runs the script with `bash`, as `.github/workflows/docs-site.yml` does, against a bare
repository made under `tmp_path` that stands in for GitHub. Nothing reaches the network. The cases are
those of `docs/scripts/publish-site.test.mjs` in the owner's tortok repository, where the script comes
from, one test for each, and two more at the end: a site with no front page, and the path the workflow
takes.

git runs with no settings of this machine's: each child's environment is built from nothing, with
`GIT_CONFIG_GLOBAL` naming a file that isn't there, `GIT_CONFIG_NOSYSTEM` set and `HOME` under `tmp_path`,
so a signing setting or a hook here can't change a result.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.infra.support import REPO_ROOT

SCRIPT = REPO_ROOT / "docs" / "scripts" / "publish-site.sh"
SITE = ["docs/page.html", "index.html"]
# Long enough for a dozen git commands on a loaded laptop, short enough that a hang fails the test.
TIMEOUT = 60


def preview(number: int) -> list[str]:
    return [f"pr-preview/pr-{number}/{file}" for file in SITE]


def command(args: list[str]) -> list[str]:
    """The script as the workflow runs it. Without the check, a missing script would pass every refusal."""
    assert SCRIPT.is_file(), f"{SCRIPT} isn't there"
    return ["bash", str(SCRIPT), *args]


@dataclass
class Places:
    remote: Path  # the bare repository
    work: Path  # the checkout the script runs in
    site: Path  # a built site
    edited: Path  # the same site after an edit: one page changed, one gone
    env: dict[str, str]

    def git(self, folder: Path, *args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(folder), *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
            timeout=TIMEOUT,
        )
        return done.stdout.strip()

    def publish(
        self, args: list[str], *, cwd: Path | None = None, extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Runs the script, and fails the test when it exits other than 0."""
        done = self.attempt(args, cwd=cwd, extra=extra)
        assert done.returncode == 0, (args, done.stdout, done.stderr)
        return done

    def attempt(
        self, args: list[str], *, cwd: Path | None = None, extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Runs the script, whatever it exits with."""
        return subprocess.run(
            command(args),
            cwd=cwd or self.work,
            env=self.env | (extra or {}),
            capture_output=True,
            text=True,
            check=False,
            timeout=TIMEOUT,
        )

    def published(self) -> list[str]:
        """Every file on the branch, in git's order."""
        return self.git(self.remote, "ls-tree", "-r", "--name-only", "gh-pages").split("\n")

    def commits(self) -> int:
        return int(self.git(self.remote, "rev-list", "--count", "gh-pages"))


@pytest.fixture
def places(tmp_path: Path) -> Places:
    home = tmp_path / "home"
    home.mkdir()
    remote = tmp_path / "remote.git"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
        "PUBLISH_BACKOFF": "0",
        "PUBLISH_REMOTE": str(remote),
    }
    found = Places(
        remote=remote,
        work=tmp_path / "work",
        site=tmp_path / "site",
        edited=tmp_path / "site-edited",
        env=env,
    )
    found.git(tmp_path, "init", "--quiet", "--bare", str(found.remote))
    found.git(tmp_path, "init", "--quiet", str(found.work))
    (found.site / "docs").mkdir(parents=True)
    (found.site / "index.html").write_text("front")
    (found.site / "docs" / "page.html").write_text("page")
    found.edited.mkdir()
    (found.edited / "index.html").write_text("front, edited")
    return found


def test_the_first_preview_makes_the_branch_and_later_ones_leave_other_previews_alone(places: Places) -> None:
    places.publish(["preview", "1", str(places.site)])
    places.publish(["preview", "2", str(places.site)])
    assert places.published() == [".nojekyll", *preview(1), *preview(2)]
    assert places.commits() == 1, "the branch keeps no history"


def test_a_preview_replaces_the_one_before_and_a_page_the_site_lost_is_gone(places: Places) -> None:
    places.publish(["preview", "1", str(places.site)])
    places.publish(["preview", "1", str(places.edited)])
    assert places.published() == [".nojekyll", "pr-preview/pr-1/index.html"]
    assert places.git(places.remote, "show", "gh-pages:pr-preview/pr-1/index.html") == "front, edited"


def test_publishing_the_same_thing_again_pushes_nothing(places: Places) -> None:
    for args in (["preview", "1", str(places.site)], ["site", str(places.site)]):
        places.publish(args)
        before = places.git(places.remote, "rev-parse", "gh-pages")
        again = places.publish(args)
        assert "nothing to push" in again.stdout
        assert places.git(places.remote, "rev-parse", "gh-pages") == before


def test_remove_takes_one_preview_and_leaves_the_rest(places: Places) -> None:
    places.publish(["preview", "1", str(places.site)])
    places.publish(["preview", "2", str(places.site)])
    places.publish(["remove", "1"])
    assert places.published() == [".nojekyll", *preview(2)]
    # A preview that isn't there is not an error.
    places.publish(["remove", "7"])


def test_remove_before_anything_is_published_leaves_no_branch_behind(places: Places) -> None:
    places.publish(["remove", "1"])
    assert places.git(places.remote, "for-each-ref", "refs/heads") == ""


def test_previews_of_closed_pull_requests_go_in_the_same_push(places: Places) -> None:
    places.publish(["preview", "1", str(places.site)])
    places.publish(["preview", "2", str(places.site)])
    places.publish(["preview", "3", str(places.site)], extra={"PREVIEW_CLOSED": "1 2 9"})
    assert places.published() == [".nojekyll", *preview(3)]
    places.publish(["preview", "4", str(places.site)])
    places.publish(["site", str(places.site)], extra={"PREVIEW_CLOSED": "3"})
    assert places.published() == [".nojekyll", *SITE, *preview(4)]


def test_the_site_takes_the_root_of_the_branch_and_the_previews_stay(places: Places) -> None:
    places.publish(["site", str(places.site)])
    assert places.published() == [".nojekyll", *SITE], "the site can be the first thing published"
    places.publish(["preview", "1", str(places.site)])
    places.publish(["site", str(places.edited)])
    assert places.published() == [".nojekyll", "index.html", *preview(1)], "a page the site lost is gone"
    assert places.git(places.remote, "show", "gh-pages:index.html") == "front, edited"
    assert places.git(places.remote, "show", "gh-pages:pr-preview/pr-1/index.html") == "front"
    assert places.commits() == 1


def test_a_preview_leaves_the_site_alone_and_so_does_removing_one(places: Places) -> None:
    places.publish(["site", str(places.site)])
    places.publish(["preview", "1", str(places.edited)])
    assert places.published() == [".nojekyll", *SITE, "pr-preview/pr-1/index.html"]
    places.publish(["remove", "1"])
    assert places.published() == [".nojekyll", *SITE]
    assert places.git(places.remote, "show", "gh-pages:index.html") == "front"


def test_a_site_with_a_pr_preview_of_its_own_is_refused(places: Places) -> None:
    (places.site / "pr-preview").mkdir()
    (places.site / "pr-preview" / "index.html").write_text("in the way")
    done = places.attempt(["site", str(places.site)])
    assert done.returncode != 0
    assert "pr-preview of its own" in done.stderr
    assert places.git(places.remote, "for-each-ref", "refs/heads") == ""


def test_it_works_from_a_subdirectory_with_a_relative_site_path(places: Places) -> None:
    sub = places.work / "sub"
    sub.mkdir()
    places.publish(["preview", "1", "../../site"], cwd=sub)
    places.publish(["preview", "1", "../../site"], cwd=sub)
    places.publish(["site", "../../site"], cwd=sub)
    places.publish(["remove", "1"], cwd=sub)
    assert places.published() == [".nojekyll", *SITE]


def test_publishes_that_collide_all_land(places: Places) -> None:
    numbers = [11, 12, 13, 14, 15]
    # Each round has one winner, so six publishes need at most six of the script's ten attempts, and
    # waiting between them only slows the test. The fixture sets PUBLISH_BACKOFF to 0.
    every = [["preview", str(number), str(places.site)] for number in numbers] + [["site", str(places.site)]]
    running = [
        subprocess.Popen(
            command(args),
            cwd=places.work,
            env=places.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for args in every
    ]
    try:
        for args, child in zip(every, running, strict=True):
            out, err = child.communicate(timeout=TIMEOUT)
            assert child.returncode == 0, (args, out, err)
    finally:
        # A child that outlived a failure or a timeout isn't left running.
        for child in running:
            if child.poll() is None:
                child.kill()
                child.communicate()
    assert places.published() == [".nojekyll", *SITE, *(file for n in numbers for file in preview(n))]
    assert places.commits() == 1
    assert places.git(places.work, "for-each-ref", "refs/publish-site") == "", "no temporary ref is left"


def test_a_remote_that_cannot_be_reached_is_an_error_in_every_mode(places: Places) -> None:
    extra = {"PUBLISH_REMOTE": str(places.remote / "nowhere")}
    for args in (["remove", "1"], ["preview", "1", str(places.site)], ["site", str(places.site)]):
        assert places.attempt(args, extra=extra).returncode != 0, f"went through: {' '.join(args)}"


def test_bad_arguments_are_refused(places: Places) -> None:
    site = str(places.site)
    nowhere = str(places.site / "nowhere")
    bad = [
        [],
        ["preview", "x", site],
        ["preview", "1"],
        ["preview", "1", nowhere],
        ["remove", "1", site],
        ["site"],
        ["site", "1", site],
        ["site", nowhere],
        ["deploy", "1", site],
    ]
    for args in bad:
        assert places.attempt(args).returncode != 0, f"accepted: {' '.join(args)}"
    assert places.attempt(["remove", "1"], extra={"PREVIEW_CLOSED": "1; rm -rf /"}).returncode != 0


def test_a_site_with_no_front_page_is_refused(places: Places) -> None:
    """Not one of tortok's cases. A build that wrote no `index.html` mustn't replace what is served."""
    (places.site / "index.html").unlink()
    for args in (["site", str(places.site)], ["preview", "1", str(places.site)]):
        done = places.attempt(args)
        assert done.returncode != 0, f"went through: {' '.join(args)}"
        assert "no index.html" in done.stderr
    assert places.git(places.remote, "for-each-ref", "refs/heads") == ""


def test_it_publishes_from_a_shallow_checkout_to_origin_and_leaves_the_checkout_as_it_was(
    places: Places, tmp_path: Path
) -> None:
    """Not one of tortok's cases: the path the workflow takes.

    `actions/checkout` leaves a shallow clone whose remote is `origin`, the build writes the site to
    `.book/html`, and the workflow names no remote. The checkout's own exclude file names `docs/` here, so
    the site's `docs/` is only published because the script adds with `--force`. The second publish finds
    the branch there and fetches it, which is when the script makes the temporary ref it must remove.
    """
    seed = tmp_path / "seed"
    places.git(tmp_path, "init", "--quiet", "--initial-branch=main", str(seed))
    (seed / ".gitignore").write_text(".book/\n")
    (seed / "page.md").write_text("first")
    places.git(seed, "add", ".gitignore", "page.md")
    places.git(seed, "commit", "--quiet", "-m", "first")
    (seed / "page.md").write_text("second")
    places.git(seed, "commit", "--quiet", "-a", "-m", "second")
    places.git(seed, "push", "--quiet", str(places.remote), "main")
    checkout = tmp_path / "checkout"
    shallow = ["--depth", "1", "--branch", "main"]
    places.git(tmp_path, "clone", "--quiet", *shallow, places.remote.as_uri(), str(checkout))
    (checkout / ".git" / "info" / "exclude").write_text("docs/\n")
    built = checkout / ".book" / "html"
    shutil.copytree(places.site, built)
    head = places.git(checkout, "rev-parse", "HEAD")
    # An empty PUBLISH_REMOTE is the script's default, `origin`.
    origin = {"PUBLISH_REMOTE": ""}

    places.publish(["site", ".book/html"], cwd=checkout, extra=origin)
    (built / "index.html").write_text("front, built again")
    places.publish(["site", ".book/html"], cwd=checkout, extra=origin)

    assert places.published() == [".nojekyll", *SITE]
    assert places.git(places.remote, "show", "gh-pages:index.html") == "front, built again"
    assert places.commits() == 1
    assert places.git(checkout, "status", "--porcelain") == ""
    assert places.git(checkout, "rev-parse", "HEAD") == head
    assert places.git(checkout, "rev-parse", "--is-shallow-repository") == "true"
    assert places.git(checkout, "for-each-ref", "refs/publish-site") == "", "no temporary ref is left"


# Staging the site. The script stages it through the checkout's own git, so neither a name git refuses
# nor the checkout's sparse settings may change what is published without a word.

# A name git refuses to add on every system, `core.protectNTFS` being on by default. `docs_preview.py
# check` passes it, so only the script stands between it and a preview with nothing in it.
REFUSED = "git~1"


def test_git_refuses_the_name_the_next_tests_plant(places: Places, tmp_path: Path) -> None:
    """The premise of the two tests after it. A git that takes the name can't show the script's fault."""
    repository = tmp_path / "premise"
    places.git(tmp_path, "init", "--quiet", str(repository))
    (repository / REFUSED).write_text("x")
    done = subprocess.run(
        ["git", "-C", str(repository), "add", "--", REFUSED],
        env=places.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=TIMEOUT,
    )
    assert done.returncode != 0, f"this git adds {REFUSED!r}, so it can't test a refused name: pick another"


@pytest.mark.parametrize("mode", ["preview", "site"])
def test_a_site_git_refuses_to_stage_fails_and_leaves_the_branch_as_it_was(places: Places, mode: str) -> None:
    """Without the check, `git add` failed inside the substitution that also wrote the tree, the script
    went on with whatever was staged, and a preview or `main`'s site was replaced by less."""
    places.publish(["site", str(places.site)])
    places.publish(["preview", "1", str(places.site)])
    before = places.git(places.remote, "rev-parse", "gh-pages")
    (places.edited / "docs").mkdir()
    (places.edited / "docs" / REFUSED).write_text("refused")
    args = ["site", str(places.edited)] if mode == "site" else ["preview", "1", str(places.edited)]

    done = places.attempt(args)

    assert done.returncode != 0, (done.stdout, done.stderr)
    assert places.git(places.remote, "rev-parse", "gh-pages") == before
    assert places.published() == [".nojekyll", *SITE, *preview(1)]


def sparse_checkout(places: Places, tmp_path: Path) -> Path:
    """A clone whose history holds `infra/` and `docs/scripts/`, made sparse to those two folders in cone
    mode, as `preview.yml`'s jobs check out."""
    seed = tmp_path / "seed"
    places.git(tmp_path, "init", "--quiet", "--initial-branch=main", str(seed))
    for name in ("infra/tool.py", "docs/scripts/publish-site.sh", "backend/app.py", "README.md"):
        (seed / name).parent.mkdir(parents=True, exist_ok=True)
        (seed / name).write_text(name)
    places.git(seed, "add", ".")
    places.git(seed, "commit", "--quiet", "-m", "first")
    places.git(seed, "push", "--quiet", str(places.remote), "main")
    checkout = tmp_path / "sparse"
    places.git(tmp_path, "clone", "--quiet", "--branch", "main", places.remote.as_uri(), str(checkout))
    places.git(checkout, "sparse-checkout", "set", "--cone", "infra", "docs/scripts")
    assert not (checkout / "backend").exists(), "the clone isn't sparse"
    return checkout


# Files at the top, in a folder inside the cone, and in folders outside it at two depths.
SPARSE_SITE = ["index.html", "top.css", "infra/in.html", "css/a.css", "architecture/deep/b.html"]


@pytest.mark.parametrize("mode", ["preview", "site"])
def test_a_sparse_checkout_publishes_the_whole_site(places: Places, tmp_path: Path, mode: str) -> None:
    checkout = sparse_checkout(places, tmp_path)
    site = tmp_path / "sparse-site"
    for name in SPARSE_SITE:
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(name)
    args = ["site", str(site)] if mode == "site" else ["preview", "1", str(site)]

    places.publish(args, cwd=checkout)

    where = "" if mode == "site" else "pr-preview/pr-1/"
    assert sorted(places.published()) == sorted([".nojekyll", *(where + name for name in SPARSE_SITE)])
