#!/bin/bash
# publish.sh - push a public snapshot of this repo: the files of HEAD minus the private ones, as one new commit on top
# of the public repo's history. This repo's own history (and the private files) never leave this Mac.
#
#   tools/publish.sh [message]           message defaults to the subject of HEAD
#   tools/publish.sh --fresh [message]   the snapshot becomes a root commit (no parent) and replaces the public
#                                        history (push --force-with-lease): older public commits are no longer on main
#
# Each public commit is dated in UTC (TZ=UTC, author and committer dates in +0000), so it doesn't show your time
# zone. The author name and email come from your git config, as for any commit.
#
# Where to: `git config veil.publicRemote <url>` (once), or VEIL_PUBLIC_REMOTE=<url>. The public repo must exist
# (create it empty on GitHub first). Private files: VEIL_PRIVATE (default "CLAUDE.md"), space separated.
# Commit only what you have committed: uncommitted changes are not published.
set -euo pipefail
cd "$(dirname "$0")/.."
fresh=""
if [ "${1:-}" = --fresh ]; then fresh=1; shift; fi
REMOTE="${VEIL_PUBLIC_REMOTE:-$(git config --get veil.publicRemote || true)}"
[ -n "$REMOTE" ] || { echo "publish.sh: set the public repo once: git config veil.publicRemote <url>" >&2; exit 2; }
PRIVATE="${VEIL_PRIVATE:-CLAUDE.md}"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export GIT_INDEX_FILE="$tmp/index"
git read-tree HEAD
# shellcheck disable=SC2086  # PRIVATE is a list
git rm -q --cached --ignore-unmatch -- $PRIVATE
tree=$(git write-tree)
unset GIT_INDEX_FILE
for f in $PRIVATE; do
  if git ls-tree -r --name-only "$tree" | grep -qxF "$f"; then echo "publish.sh: $f is still in the snapshot" >&2; exit 1; fi
done
parent=(); old=""
if git fetch -q "$REMOTE" main 2>/dev/null; then
  old=$(git rev-parse FETCH_HEAD)
  if [ -z "$fresh" ]; then
    parent=(-p "$old")
    if [ "$(git rev-parse 'FETCH_HEAD^{tree}')" = "$tree" ]; then echo "publish.sh: the public repo already has these files"; exit 0; fi
  fi
fi
msg="${1:-$(git log -1 --format=%s)}"
now=$(date -u +%s)
commit=$(TZ=UTC GIT_AUTHOR_DATE="$now +0000" GIT_COMMITTER_DATE="$now +0000" git commit-tree "$tree" ${parent[@]+"${parent[@]}"} -m "$msg")
if [ -n "$fresh" ]; then
  # replaces main only if it is still what was just fetched ($old; empty = main must not exist yet)
  git push --force-with-lease="refs/heads/main:$old" "$REMOTE" "$commit:refs/heads/main"
else
  git push "$REMOTE" "$commit:refs/heads/main"
fi
echo "published $(git rev-parse --short "$commit")${fresh:+ (fresh: no parent)} to $REMOTE (files: $(git ls-tree -r --name-only "$tree" | wc -l | tr -d ' '))"
