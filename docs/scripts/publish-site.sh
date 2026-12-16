#!/usr/bin/env bash
# Publish the docs site on the gh-pages branch, which GitHub Pages serves:
# main's docs, and a preview for each pull request that changes the docs.
# .github/workflows/docs-site.yml runs this, and
# backend/tests/docs/test_publish_site.py tests it.
#
#   bash docs/scripts/publish-site.sh site <site-dir>
#   bash docs/scripts/publish-site.sh preview <pr-number> <site-dir>
#   bash docs/scripts/publish-site.sh remove <pr-number>
#
# A preview is the directory pr-preview/pr-<number>/ on the branch, and main's
# docs are everything else on it. The branch is kept as a single commit with
# no history: every publish replaces it, so a clone of the repo carries the
# site and the open previews and nothing older.
#
# Two runs can publish at the same moment. Each attempt builds its commit on
# the branch as it has just fetched it, and pushes with a lease on that
# commit. A push that lost the race is refused, and the attempt is made again
# on the newer branch.
#
# The commit is built in a temporary index, so the checkout this runs in is
# left as it was.
#
# Environment:
#   PUBLISH_REMOTE  the remote to publish to (default: origin)
#   PREVIEW_CLOSED  numbers of closed pull requests, separated by spaces. Any
#                   preview one of them still has goes in the same push, which
#                   is how a preview whose own removal failed gets swept up.
#   PUBLISH_BACKOFF seconds to wait after losing a race (default: 0 to 3, at
#                   random). The tests set it to 0.

set -euo pipefail

usage() {
  echo "usage: publish-site.sh site <site-dir> | preview <pr-number> <site-dir> | remove <pr-number>" >&2
  exit 2
}

mode="${1:-}"
pr=""
site=""
case "$mode" in
  site) [[ $# -eq 2 ]] || usage; site="$2" ;;
  preview) [[ $# -eq 3 ]] || usage; pr="$2"; site="$3" ;;
  remove) [[ $# -eq 2 ]] || usage; pr="$2" ;;
  *) usage ;;
esac
closed="${PREVIEW_CLOSED:-}"
[[ "$mode" == site || "$pr" =~ ^[0-9]+$ ]] || usage
[[ "$closed" =~ ^[0-9[:space:]]*$ ]] || usage
if [[ "$mode" != remove ]]; then
  [[ -f "$site/index.html" ]] || { echo "publish-site: no index.html in '$site'" >&2; exit 1; }
  site="$(cd "$site" && pwd)"
fi
if [[ "$mode" == site && -e "$site/pr-preview" ]]; then
  echo "publish-site: the site has a pr-preview of its own, which is where the previews go" >&2
  exit 1
fi
# What this run does, for the commit and the log.
what="$mode${pr:+ pr-$pr}"

REMOTE="${PUBLISH_REMOTE:-origin}"
BRANCH=gh-pages
# Each round of a race has one winner, so this is also how many publishes can
# collide and all still land.
ATTEMPTS=10

# The paths given to git below are the branch's, from its root.
cd "$(git rev-parse --show-toplevel)"
git_dir="$(git rev-parse --absolute-git-dir)"
tmp="$(mktemp -d)"
# The branch is fetched to a ref of this run's own, not FETCH_HEAD, which
# every fetch in the checkout writes.
fetched="refs/publish-site/$$"
trap 'git update-ref -d "$fetched"; rm -rf "$tmp"' EXIT

if [[ "$mode" != remove ]]; then
  # The site as a tree object. --force: nothing the build wrote is left out
  # because some ignore file happens to match it. The add has a line of its
  # own, so that its failure stops the script: inside a $( ) set -e doesn't
  # reach a command before the last. The site isn't the checkout, so the
  # checkout's sparse rules don't apply to it: core.sparseCheckout=false.
  (cd "$site" && GIT_INDEX_FILE="$tmp/site-index" git -c core.sparseCheckout=false \
    --git-dir="$git_dir" --work-tree=. add --all --force .)
  site_tree="$(GIT_INDEX_FILE="$tmp/site-index" git --git-dir="$git_dir" write-tree)"
fi

export GIT_INDEX_FILE="$tmp/index"
for ((attempt = 1; attempt <= ATTEMPTS; attempt++)); do
  # ls-remote says whether the branch exists, where a failed fetch could mean
  # either. Assigned on its own line so that a remote that can't be reached
  # stops the script instead of reading as "no branch".
  heads="$(git ls-remote --heads "$REMOTE" "refs/heads/$BRANCH")"
  base=""
  if [[ -n "$heads" ]]; then
    git fetch --quiet --no-write-fetch-head "$REMOTE" "+refs/heads/$BRANCH:$fetched"
    base="$(git rev-parse "$fetched")"
  elif [[ "$mode" == remove ]]; then
    echo "publish-site: no $BRANCH branch, so nothing to remove"
    exit 0
  fi

  if [[ "$mode" == site ]]; then
    # main's docs replace everything on the branch but the previews.
    git read-tree "$site_tree"
    if [[ -n "$base" ]] && previews="$(git rev-parse --verify --quiet "$base:pr-preview")"; then
      git read-tree --prefix=pr-preview/ "$previews"
    fi
  elif [[ -n "$base" ]]; then
    git read-tree "$base"
  else
    git read-tree --empty
  fi

  for number in $pr $closed; do
    git rm -r -f --cached --quiet --ignore-unmatch -- "pr-preview/pr-$number"
  done
  if [[ "$mode" == preview ]]; then
    git read-tree --prefix="pr-preview/pr-$pr/" "$site_tree"
  fi
  # Without this file GitHub Pages runs the branch through Jekyll.
  git update-index --add --cacheinfo "100644,$(git hash-object -w --stdin </dev/null),.nojekyll"

  tree="$(git write-tree)"
  if [[ -n "$base" && "$tree" == "$(git rev-parse "$base^{tree}")" ]]; then
    echo "publish-site: $BRANCH already matches; nothing to push"
    exit 0
  fi

  commit="$(git commit-tree "$tree" -m "Docs site ($what)")"
  # An empty lease value means the branch must not exist yet.
  if git push --quiet "$REMOTE" "$commit:refs/heads/$BRANCH" \
    --force-with-lease="refs/heads/$BRANCH:$base"; then
    echo "publish-site: $what, $BRANCH is now $commit"
    exit 0
  fi
  echo "publish-site: $BRANCH moved during attempt $attempt of $ATTEMPTS" >&2
  # Not a fixed wait unless one is asked for: the runs that lost together
  # would collide again together.
  sleep "${PUBLISH_BACKOFF:-$((RANDOM % 4))}"
done

echo "publish-site: gave up after $ATTEMPTS attempts" >&2
exit 1
