#!/usr/bin/env bash
# Deploy a commit of main to the Jetson (CONTRIBUTING.md, steps 6 and 7; owner decision of 2026-12-08:
# shipping is the merge, then this GitHub Actions run of the merged commit). The deploy itself is
# .github/workflows/deploy.yml on the Jetson's own runner, started here on demand: this script
# dispatches it, waits for it and asks the public health URL. ops/ship.sh calls it after a merge.
#
#   ops/deploy-checked.sh                    origin/main, after a fetch
#   ops/deploy-checked.sh <ref>              another commit that is on origin/main
#   ops/deploy-checked.sh --dry-run [<ref>]  say what would be dispatched, start nothing
#   ops/deploy-checked.sh --allow-branch <ref>   the tip of a branch hotfix/<name> that is NOT on
#                                                origin/main: deploy.yml accepts nothing else off main
#
# Then: gh workflow run deploy.yml -f ref=<full sha> (a hot fix: -f ref=hotfix/<name> -f
# allow_branch=true); the run is found by the time of the dispatch
# and the commit of main the workflow runs from; gh run watch until it ends; its conclusion; on
# success, the public health URL (docs/runbooks/public-url.md, Tailscale: https://jobapp.taild83d16.ts.net, or
# DEPLOY_HEALTH_URL) must answer.
# The figures of the stack come from the run too, not from ssh: its last step
# (ops/jetson-verify.sh) prints one line JOBAPP-VERIFY services=... result=ok|fail, which this
# script reads from the run's log (gh run view <id> --log, only that line) and prints, after a
# success as after a failure; ops/ship.sh reads it from this output. A run without the line (a
# deploy step that failed, logs GitHub has not published yet) prints none; the deploy's result is
# the run's.
#
# Every git and gh call is bounded: DEPLOY_GH_SECONDS (default 60) each, DEPLOY_WATCH_SECONDS
# (default 3000, deploy.yml's own limit is 45 minutes) for gh run watch. A call that does not end
# in time fails the deploy with its reason, exit 1.
#
# Exit status: 0 deployed and healthy (or a dry run that would dispatch), 1 refused or the deploy
# failed, 64 wrong arguments.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROG="ops/deploy-checked.sh"
WORKFLOW="deploy.yml"
HEALTH_URL="${DEPLOY_HEALTH_URL:-https://jobapp.taild83d16.ts.net/api/health}"
POLL_SECONDS="${DEPLOY_POLL_SECONDS:-2}"
GH_SECONDS="${DEPLOY_GH_SECONDS:-60}"
WATCH_SECONDS="${DEPLOY_WATCH_SECONDS:-3000}"
# The line of ops/jetson-verify.sh, matched exactly: keys in lower case, values of one token.
VERIFY_RE='JOBAPP-VERIFY services=[0-9]+( [a-z_]+=[A-Za-z0-9_.:,-]+)*'
# A line of `gh run view --log` is <job> TAB <step> TAB <time ending in Z> SPACE <line>: the figures
# count only as a whole line right after that prefix, never inside another line (the Preflight
# prints the commit subject).
TAB=$'\t'
CR=$'\r'
LOG_LINE_RE="^[^${TAB}]*${TAB}[^${TAB}]*${TAB}[^ ${TAB}]*Z (${VERIFY_RE})${CR}?\$"

die() {
  printf '%s: %s\n' "$PROG" "$*" >&2
  exit 1
}
usage_error() {
  printf '%s: %s\n' "$PROG" "$*" >&2
  printf 'usage: %s [--dry-run] [--allow-branch] [<ref>]\n' "$PROG" >&2
  exit 64
}
info() { printf '   %s\n' "$*"; }
# bounded <seconds> <command ...>: SIGALRM ends the command in time (the alarm survives exec), exit 142.
bounded() { perl -e 'alarm shift @ARGV; exec @ARGV or die "exec: $!\n"' "$@"; }
bounded_git() { bounded "$GH_SECONDS" git -C "$ROOT" "$@"; }
bounded_gh() { bounded "$GH_SECONDS" gh "$@"; }
TIMED_OUT=142

DRY_RUN=0
ALLOW_BRANCH=0
REF=""
while (($#)); do
  case "$1" in
  --dry-run) DRY_RUN=1 ;;
  --allow-branch) ALLOW_BRANCH=1 ;;
  -h | --help)
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  -*) usage_error "unknown argument: $1" ;;
  *)
    [[ -z "$REF" ]] || usage_error "one ref at most, got '$REF' and '$1'"
    REF="$1"
    ;;
  esac
  shift
done
REF="${REF:-origin/main}"

bounded_git fetch -q origin 2>/dev/null ||
  die "git fetch origin failed or did not end in $GH_SECONDS s: what is on main cannot be known, nothing was dispatched"
sha="$(bounded_git rev-parse --verify -q "$REF^{commit}")" || die "$REF names no commit"
main_sha="$(bounded_git rev-parse --verify -q 'origin/main^{commit}')" || die "origin/main names no commit"

# What deploy.yml is dispatched with: the full sha of a commit of main, or a hot fix branch by its
# name with allow_branch (deploy.yml refuses any other ref that is not on main, and checks there
# that the branch's tip is still this commit).
DISPATCH=(-f "ref=$sha")
off_main=0
bounded_git merge-base --is-ancestor "$sha" "$main_sha" || off_main=$?
((off_main != TIMED_OUT)) || die "git merge-base did not end in $GH_SECONDS s: nothing was dispatched"
if ((off_main)); then
  ((ALLOW_BRANCH)) || die "refused: $REF ($sha) is not on origin/main. Only main is deployed; --allow-branch deploys a hotfix/<name> branch on purpose."
  branch="${REF#origin/}"
  [[ "$branch" =~ ^hotfix/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$ && "$branch" != *..* ]] ||
    die "refused: --allow-branch deploys a branch named hotfix/<name> only (deploy.yml refuses anything else off main), got '$REF'"
  [[ "$(bounded_git rev-parse --verify -q "refs/remotes/origin/$branch^{commit}" || true)" == "$sha" ]] ||
    die "refused: $REF is not the tip of origin/$branch: push the branch, then deploy it by that name"
  DISPATCH=(-f "ref=$branch" -f allow_branch=true)
  info "NOTE: $sha is not on origin/main (--allow-branch, the branch $branch)"
fi

info "commit $sha"
if ((DRY_RUN)); then
  info "dry run, nothing started. It would run:"
  printf 'gh workflow run %s %s\n' "$WORKFLOW" "${DISPATCH[*]}"
  info "then wait for that run and ask $HEALTH_URL"
  exit 0
fi

command -v gh >/dev/null || die "gh is not installed"
cd "$ROOT"
since="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
dispatched=0
bounded_gh workflow run "$WORKFLOW" "${DISPATCH[@]}" >/dev/null || dispatched=$?
((dispatched != TIMED_OUT)) ||
  die "the dispatch of $WORKFLOW did not end in $GH_SECONDS s: it may have started a run, look with gh run list --workflow $WORKFLOW before dispatching again"
((dispatched == 0)) || die "the dispatch of $WORKFLOW failed, nothing was deployed"
info "dispatched $WORKFLOW for $sha at $since"

# The run of a dispatch has the commit of main the workflow file comes from as its head, and is
# created after the dispatch: the first such run is ours (the workflow's concurrency group lets
# one deploy of a ref run at a time).
run=""
for _ in $(seq 1 30); do
  run="$(bounded_gh run list --workflow "$WORKFLOW" --event workflow_dispatch --limit 10 \
    --json databaseId,createdAt,headSha \
    --jq "[.[] | select(.createdAt >= \"$since\" and .headSha == \"$main_sha\")] | sort_by(.createdAt) | .[0].databaseId // empty")" || run=""
  [[ -z "$run" ]] || break
  sleep "$POLL_SECONDS"
done
[[ -n "$run" ]] || die "the run of the dispatch did not appear after 30 looks (gh run list --workflow $WORKFLOW): its result is unknown, look before dispatching again"
info "run $run: waiting for the Jetson"
# Its exit status is the run's, read below; only a watch that did not end is a failure here.
watched=0
bounded "$WATCH_SECONDS" gh run watch "$run" --exit-status >/dev/null 2>&1 || watched=$?
((watched != TIMED_OUT)) || die "gh run watch $run did not end in $WATCH_SECONDS s: the deploy's result is unknown, gh run view $run"
conclusion="$(bounded_gh run view "$run" --json conclusion,url --jq '.conclusion + " " + .url')" ||
  die "gh cannot read the conclusion of run $run (failed or no answer in $GH_SECONDS s): gh run view $run"
info "deploy: $conclusion"
# The log of a run that just ended can take a few seconds to be published: a few tries.
verify=""
for _ in 1 2 3 4 5; do
  if log="$(bounded_gh run view "$run" --log 2>/dev/null)"; then
    verify="$(sed -nE "s/$LOG_LINE_RE/\1/p" <<<"$log" | tail -n 1 || true)"
    break
  fi
  sleep "$POLL_SECONDS"
done
log=""
[[ -z "$verify" ]] || printf '%s\n' "$verify"
[[ "$conclusion" == success\ * ]] || die "the deploy did not succeed (${conclusion%% *}): gh run view $run --log-failed"

curl -fsS --max-time 20 --retry 5 --retry-delay 3 --retry-all-errors -o /dev/null "$HEALTH_URL" ||
  die "the deploy succeeded and $HEALTH_URL does not answer"
info "healthy: $HEALTH_URL"
printf 'DEPLOYED %s\n' "$sha"
