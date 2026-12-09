#!/usr/bin/env bash
# Approved pull requests to production (CONTRIBUTING.md, steps 6 and 7): merge them in order,
# then deploy the last merge commit through GitHub Actions and read the figures of the Jetson.
#
#   ops/ship.sh 281 279          these, in this order
#   ops/ship.sh --plan 281 279   say what would be done, touch nothing
#
# 1. Selection, before anything is merged. Each pull request must be open, not a draft, MERGEABLE,
#    and approved on its current head: the latest of its reviews whose body begins with
#    "REVIEW VERDICT:" and whose author has write access (association OWNER, MEMBER or
#    COLLABORATOR; a verdict by any other account is ignored and named) reads
#    "REVIEW VERDICT: APPROVE" on line 1 and "Head: <full sha>" of that head on line 2. Every #N on a line of its body that begins with "Depends on" or "Stacked on"
#    is MERGED already or comes earlier in the list. One that fails stops the run, nothing merged.
# 2. Merge, one by one: gh pr merge --repo <owner/repo> --merge --delete-branch
#    --match-head-commit <approved head> --author-email <the no-reply address of git config
#    user.email>. Before each merge after the first, the pull request is read again: a head that
#    moved, or a state that is not MERGEABLE any more, stops the run and names what merged.
# 3. Deploy: ops/deploy-checked.sh <merge commit of the last one>, which dispatches deploy.yml on
#    the Jetson's runner, waits for the run and prints its JOBAPP-VERIFY line (no ssh, owner
#    decision of 2026-10-15). A deploy that fails, or a line without result=ok, fails the run.
#
# The last line is "SHIP: OK", "SHIP: PLAN" or "SHIP: FAIL <reason>". Exit status: 0 shipped or
# planned, 1 refused or failed, 64 wrong arguments. For tests/ship_test.sh: SHIP_POLL_SECONDS
# (default 5, the wait for a mergeable state GitHub has not computed yet), SHIP_GH_SECONDS
# (default 120, the bound of one gh or git call) and SHIP_DEPLOY_SECONDS (default 3600, the bound of
# ops/deploy-checked.sh and every process it starts).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROG="ops/ship.sh"
POLL_SECONDS="${SHIP_POLL_SECONDS:-5}"
GH_SECONDS="${SHIP_GH_SECONDS:-120}"
DEPLOY_SECONDS="${SHIP_DEPLOY_SECONDS:-3600}"

say() { printf '%s\n' "$*"; }
usage_error() {
  printf '%s: %s\n' "$PROG" "$*" >&2
  printf 'usage: %s [--plan] <pull request number> ...\n' "$PROG" >&2
  exit 64
}
die() {
  say "SHIP: FAIL $*"
  printf '%s: %s\n' "$PROG" "$*" >&2
  exit 1
}
short() { printf '%s' "${1:0:7}"; }
# A gh or git call that cannot hang the run: it ends after GH_SECONDS, exit 142.
bounded() { perl "$ROOT/ops/watchdog.pl" "$GH_SECONDS" "$@"; }
bounded_gh() { bounded gh "$@"; }
# A command and all it starts, in a process group of their own killed whole after DEPLOY_SECONDS
# (exit 124): no gh run watch it started outlives the ship.
bounded_group() {
  perl -e '
    my $seconds = shift @ARGV;
    my $pid = fork() // die "fork: $!\n";
    if (!$pid) { setpgrp(0, 0); exec @ARGV or die "exec: $!\n" }
    setpgrp($pid, $pid);
    $SIG{ALRM} = sub { kill "KILL", -$pid; waitpid $pid, 0; exit 124 };
    $SIG{INT} = $SIG{TERM} = $SIG{HUP} = sub { kill "KILL", -$pid; waitpid $pid, 0; exit 130 };
    alarm $seconds;
    waitpid $pid, 0;
    exit($? & 127 ? 128 + ($? & 127) : $? >> 8);
  ' "$DEPLOY_SECONDS" "$@"
}

PLAN=0
PRS=()
while (($#)); do
  case "$1" in
  --plan) PLAN=1 ;;
  -h | --help)
    sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  -*) usage_error "unknown argument: $1" ;;
  *)
    [[ "$1" =~ ^[1-9][0-9]*$ ]] || usage_error "not a pull request number: $1"
    for n in ${PRS[@]+"${PRS[@]}"}; do [[ "$n" != "$1" ]] || usage_error "#$1 is named twice"; done
    PRS+=("$1")
    ;;
  esac
  shift
done
((${#PRS[@]})) || usage_error "name the pull requests to ship"
command -v gh >/dev/null || die "gh is not installed"
cd "$ROOT" # gh finds the repository from here

# One line: state, draft, head, mergeable, the verdict of the latest "REVIEW VERDICT:" review by an
# account with write access, the sha its line 2 names, the dependencies of the body (numbers
# separated by spaces) and the "login (association)" of every verdict by any other account, which
# never counts: the repository is public ("-" for an empty field). A line of dependencies may
# begin with list or quote marks ("- Depends on #12").
# shellcheck disable=SC2016 # a jq program: $v, $r, $l and $d are jq variables
FACTS_JQ='[.reviews[] | select((.body // "") | startswith("REVIEW VERDICT:"))] as $v
| ([$v[] | select(.authorAssociation | IN("OWNER", "MEMBER", "COLLABORATOR"))] | last) as $r
| (($r.body // "") | gsub("\r"; "") | split("\n")) as $l
| ((.body // "") | split("\n") | map(select(test("^[\\s>*_-]*(depends|stacked) on"; "i")) | [scan("#([0-9]+)") | .[0]])
   | flatten | join(" ")) as $d
| [.state, (.isDraft | tostring), .headRefOid, .mergeable,
   (($l[0] // "") | ltrimstr("REVIEW VERDICT:") | gsub("^ +| +$"; "")),
   (($l[1] // "") | ltrimstr("Head:") | gsub("^ +| +$"; "")), $d,
   ([$v[] | select(.authorAssociation | IN("OWNER", "MEMBER", "COLLABORATOR") | not)
     | "\(.author.login // "ghost") (\(.authorAssociation // "NONE"))"] | join(", "))]
| map(if . == "" or . == null then "-" else . end) | @tsv'
WHY=""
F_STATE="" F_DRAFT="" F_HEAD="" F_MERGEABLE="" F_VERDICT="" F_VHEAD="" F_DEPS="" F_IGNORED=""
check_pr() { # check_pr <n>: WHY is empty when it may ship, else the reason; F_* hold the facts
  local tries=0 out
  WHY=""
  while :; do
    if ! out="$(bounded_gh pr view "$1" --json state,isDraft,headRefOid,mergeable,reviews,body --jq "$FACTS_JQ" 2>/dev/null)"; then
      WHY="gh cannot read it"
      return 0
    fi
    IFS=$'\t' read -r F_STATE F_DRAFT F_HEAD F_MERGEABLE F_VERDICT F_VHEAD F_DEPS F_IGNORED <<<"$out"
    if [[ "$F_DEPS" == - ]]; then F_DEPS=""; fi
    if [[ "$F_IGNORED" == - ]]; then F_IGNORED=""; fi
    [[ "$F_MERGEABLE" == UNKNOWN && $tries -lt 5 ]] || break
    tries=$((tries + 1))
    sleep "$POLL_SECONDS"
  done
  if [[ "$F_STATE" != OPEN ]]; then
    WHY="it is $F_STATE"
  elif [[ "$F_DRAFT" != false ]]; then
    WHY="a draft"
  elif ! [[ "$F_HEAD" =~ ^[0-9a-f]{40}$ ]]; then
    WHY="no head commit"
  elif [[ "$F_VERDICT" == - ]]; then
    WHY="no review verdict"
  elif [[ "$F_VERDICT" != APPROVE ]]; then
    WHY="the latest verdict is $F_VERDICT"
  elif [[ "$F_VHEAD" != "$F_HEAD" ]]; then
    WHY="the approval names $F_VHEAD, the head is $(short "$F_HEAD")"
  elif [[ "$F_MERGEABLE" != MERGEABLE ]]; then
    WHY="GitHub says $F_MERGEABLE"
  fi
}
state_of() { bounded_gh pr view "$1" --json state --jq .state 2>/dev/null || say unknown; }

# --- 1. selection -----------------------------------------------------------------------------------
HEADS=()
for i in "${!PRS[@]}"; do
  n="${PRS[i]}"
  check_pr "$n"
  [[ -z "$F_IGNORED" ]] || say "ignore #$n: the REVIEW VERDICT of $F_IGNORED, an account without write access"
  [[ -z "$WHY" ]] || die "#$n cannot ship: $WHY"
  for dep in $F_DEPS; do
    earlier=0
    for m in "${PRS[@]:0:i}"; do [[ "$m" != "$dep" ]] || earlier=1; done
    ((earlier)) || [[ "$(state_of "$dep")" == MERGED ]] ||
      die "#$n depends on #$dep, which is not merged and not named before it"
  done
  HEADS+=("$F_HEAD")
  say "ready  #$n $(short "$F_HEAD") approved on its head"
done

email="$(bounded git -C "$ROOT" config user.email 2>/dev/null || true)"
[[ "$email" == *@users.noreply.github.com ]] ||
  die "git config user.email is '${email:-unset}', not a no-reply address of GitHub: the merge commits would publish it"
repo="$(bounded_gh repo view --json nameWithOwner --jq .nameWithOwner 2>/dev/null)" || die "gh cannot name the repository"

if ((PLAN)); then
  for i in "${!PRS[@]}"; do
    say "plan   gh pr merge ${PRS[i]} --repo $repo --merge --delete-branch --match-head-commit ${HEADS[i]} --author-email $email"
  done
  say "plan   then ops/deploy-checked.sh <merge commit of #${PRS[${#PRS[@]} - 1]}> and its JOBAPP-VERIFY line"
  say "SHIP: PLAN"
  exit 0
fi

# --- 2. merge ---------------------------------------------------------------------------------------
MERGED=()
stop() { die "$* (merged: ${MERGED[*]:-none}; not merged: ${PRS[*]:${#MERGED[@]}})"; }
for i in "${!PRS[@]}"; do
  n="${PRS[i]}"
  if ((i)); then
    check_pr "$n"
    [[ -z "$WHY" && "$F_HEAD" == "${HEADS[i]}" ]] || stop "#$n changed during the merges (${WHY:-head $(short "$F_HEAD")})"
  fi
  merge_status=0
  bounded_gh pr merge "$n" --repo "$repo" --merge --delete-branch --match-head-commit "${HEADS[i]}" \
    --author-email "$email" >/dev/null || merge_status=$?
  # MERGED counts whatever gh exited with: the merge may have gone through before an error.
  state="$(state_of "$n")"
  [[ "$state" == MERGED ]] || stop "#$n is $state after gh pr merge (exit $merge_status)"
  MERGED+=("$n")
  say "merge  #$n $(short "${HEADS[i]}")"
done
last="${PRS[${#PRS[@]} - 1]}"
commit="$(bounded_gh pr view "$last" --json mergeCommit --jq .mergeCommit.oid 2>/dev/null)" || commit=""
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || die "merged ${MERGED[*]}, and gh names no merge commit for #$last: deploy it with ops/deploy-checked.sh"

# --- 3. deploy --------------------------------------------------------------------------------------
say "deploy ops/deploy-checked.sh $commit"
deploy_status=0
out="$(bounded_group "$ROOT/ops/deploy-checked.sh" "$commit" </dev/null 2>&1)" || deploy_status=$?
printf '%s\n' "$out"
((deploy_status != 124)) ||
  die "merged ${MERGED[*]}, and ops/deploy-checked.sh did not end in $DEPLOY_SECONDS s: the deploy's result is unknown, gh run list --workflow deploy.yml"
reason="$(grep '^ops/deploy-checked.sh: ' <<<"$out" | tail -n 1 || true)"
((deploy_status == 0)) || die "merged ${MERGED[*]}, and ops/deploy-checked.sh failed (exit $deploy_status)${reason:+: ${reason#ops/deploy-checked.sh: }}"
verify="$(grep -E '^JOBAPP-VERIFY ' <<<"$out" | tail -n 1 || true)"
[[ -n "$verify" ]] || die "deployed $(short "$commit") without a JOBAPP-VERIFY line: ops/remote.sh status asks again"
[[ " $verify " == *" result=ok "* ]] || die "deployed $(short "$commit"), and the Jetson says: $verify"
say "SHIP: OK merged ${MERGED[*]}, deployed $(short "$commit")"
