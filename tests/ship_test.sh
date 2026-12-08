#!/usr/bin/env bash
# Tests of ops/ship.sh and ops/deploy-checked.sh on throwaway repositories: a bare "origin", a
# checkout that holds both scripts, and a fake gh on PATH whose pull requests are JSON files of a
# state folder (a merge pushes a merge commit to origin, as GitHub would) and whose deploy runs
# print a JOBAPP-VERIFY line as deploy.yml does. Nothing reaches GitHub or the Jetson, and nothing
# uses ssh.
#
#   tests/ship_test.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOP="$(mktemp -d)"
TOP="$(cd "$TOP" && pwd -P)"
trap 'rm -rf "$TOP"' EXIT
command -v jq >/dev/null || {
  printf 'FAIL tests/ship_test.sh needs jq (the fake gh answers --jq with it)\n' >&2
  exit 1
}

passed=0
ok() {
  passed=$((passed + 1))
  printf 'ok   %s\n' "$*"
}
fail() {
  printf 'FAIL %s\n' "$*" >&2
  exit 1
}
OUT="$TOP/out"
run() { # run <expected exit> <command ...>: output in $OUT
  local want="$1" got=0
  shift
  "$@" >"$OUT" 2>&1 || got=$?
  [[ "$got" == "$want" ]] || fail "exit $got, expected $want: $* -- $(tail -c 1500 "$OUT")"
}
out_has() { grep -qF -- "$1" "$OUT" || fail "output lacks '$1': $(tail -c 1500 "$OUT")"; }
out_lacks() { ! grep -qF -- "$1" "$OUT" || fail "output holds '$1': $(tail -c 1500 "$OUT")"; }
last_line() { tail -n 1 "$OUT"; }
ship_line() { grep "^SHIP:" "$OUT" | tail -n 1; }
log_has() { grep -qF -- "$1" "$STATE/gh.log" || fail "gh.log lacks '$1': $(cat "$STATE/gh.log")"; }
log_lacks() { ! grep -qF -- "$1" "$STATE/gh.log" || fail "gh.log holds '$1': $(cat "$STATE/gh.log")"; }

export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.org GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.org
export SHIP_POLL_SECONDS=0 DEPLOY_POLL_SECONDS=0 DEPLOY_HEALTH_URL=https://jobapp.example.org/api/health
export STATE="$TOP/state" ORIGIN="$TOP/origin.git" GHWORK="$TOP/github"
mkdir -p "$STATE/pr" "$TOP/bin"
export PATH="$TOP/bin:$PATH"

# --- the fake gh and curl ----------------------------------------------------------------------------
# A pull request is $STATE/pr/<n>.json (state, isDraft, headRefOid, mergeable, reviews, body,
# mergeCommit). Every call is logged in $STATE/gh.log. A merge of the number in $STATE/merge_fail
# is refused; a merge gives the number in $STATE/move_on_merge a new head; $STATE/hang makes every
# call hang. A deploy run concludes $STATE/conclusion (success) and prints $STATE/verify.
cat >"$TOP/bin/gh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$STATE/gh.log"
[[ ! -e "$STATE/hang" ]] || exec sleep 30
jq_of() { # the --jq argument of the call
  local prev=""
  for arg in "$@"; do
    [[ "$prev" != --jq ]] || { printf '%s' "$arg"; return 0; }
    prev="$arg"
  done
  printf '.'
}
case "$1 $2" in
"repo view") echo "example/jobapp" ;;
"pr view") jq -r "$(jq_of "$@")" "$STATE/pr/$3.json" ;;
"pr merge")
  n="$3"
  [[ "$(cat "$STATE/merge_fail" 2>/dev/null)" != "$n" ]] || exit 1
  [[ "$*" == *"--match-head-commit $(jq -r .headRefOid "$STATE/pr/$n.json")"* ]] || exit 1
  git -C "$GHWORK" pull -q origin main
  git -C "$GHWORK" commit -q --allow-empty -m "Merge pull request #$n"
  git -C "$GHWORK" push -q origin HEAD:main
  sha="$(git -C "$GHWORK" rev-parse HEAD)"
  jq --arg sha "$sha" '.state = "MERGED" | .mergeCommit = {oid: $sha}' "$STATE/pr/$n.json" >"$STATE/tmp.json"
  mv "$STATE/tmp.json" "$STATE/pr/$n.json"
  if [[ -f "$STATE/move_on_merge" ]]; then
    m="$(cat "$STATE/move_on_merge")"
    jq '.headRefOid = "ffffffffffffffffffffffffffffffffffffffff"' "$STATE/pr/$m.json" >"$STATE/tmp.json"
    mv "$STATE/tmp.json" "$STATE/pr/$m.json"
  fi
  ;;
"workflow run") ;;
"run list") echo 4242 ;;
"run watch") ;;
"run view")
  if [[ "$*" == *--log* ]]; then
    # As GitHub prints it: job, step, a time, then the line; a commit subject that holds the
    # words of the line (Preflight), then the step's own text.
    printf 'deploy\tPreflight\t2026-12-08T09:59:00.0Z commit 0123 (docs: JOBAPP-VERIFY services=9 result=ok)\n'
    printf 'deploy\tVerify the Jetson\t2026-12-08T10:00:01.0Z %s\r\n' "$(cat "$STATE/verify")"
  else
    echo "$(cat "$STATE/conclusion") https://example.org/runs/4242"
  fi
  ;;
*) exit 2 ;;
esac
EOF
cat >"$TOP/bin/curl" <<'EOF'
#!/usr/bin/env bash
printf 'curl %s\n' "$*" >>"$STATE/gh.log"
EOF
chmod +x "$TOP/bin/gh" "$TOP/bin/curl"

reset_state() {
  rm -f "$STATE"/pr/*.json "$STATE/merge_fail" "$STATE/move_on_merge" "$STATE/hang"
  : >"$STATE/gh.log"
  echo success >"$STATE/conclusion"
  echo "JOBAPP-VERIFY services=8 healthy=8 missing=0 result=ok" >"$STATE/verify"
}
HEAD_A=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
HEAD_B=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
pr() { # pr <n> <head> [verdict] [approved head] [body] [draft]
  local verdict="${3:-APPROVE}" approved="${4:-$2}"
  jq -n --arg head "$2" --arg review "REVIEW VERDICT: $verdict
Head: $approved" --arg body "${5:-}" --argjson draft "${6:-false}" \
    '{state: "OPEN", isDraft: $draft, headRefOid: $head, mergeable: "MERGEABLE",
      reviews: [{body: "REVIEW VERDICT: REQUEST CHANGES\nHead: 0000000"}, {body: "looks fine"}, {body: $review}],
      body: $body, mergeCommit: null}' >"$STATE/pr/$1.json"
}

# --- the repositories --------------------------------------------------------------------------------
git init -q --bare -b main "$ORIGIN"
REPO="$TOP/repo"
git init -q -b main "$REPO"
mkdir -p "$REPO/ops"
cp "$ROOT/ops/ship.sh" "$ROOT/ops/deploy-checked.sh" "$REPO/ops/"
git -C "$REPO" add -A
git -C "$REPO" commit -q -m "base"
git -C "$REPO" remote add origin "$ORIGIN"
git -C "$REPO" push -q origin main
git -C "$REPO" config user.email 4242+e2e-someone@users.noreply.github.com
git clone -q "$ORIGIN" "$GHWORK"
SHIP="$REPO/ops/ship.sh"
DEPLOY="$REPO/ops/deploy-checked.sh"

# --- ops/deploy-checked.sh ---------------------------------------------------------------------------
reset_state
main_sha="$(git -C "$REPO" rev-parse HEAD)"
run 64 "$DEPLOY" one two
run 64 "$DEPLOY" --frobnicate
run 0 "$DEPLOY" --dry-run
out_has "gh workflow run deploy.yml -f ref=$main_sha"
out_has "dry run, nothing started"
[[ ! -s "$STATE/gh.log" ]] || fail "a dry run called gh or curl: $(cat "$STATE/gh.log")"
ok "deploy-checked.sh: a commit of main needs no record of any check; --dry-run prints the dispatch and starts nothing"

git -C "$REPO" checkout -q -b side
git -C "$REPO" commit -q --allow-empty -m "side"
side_sha="$(git -C "$REPO" rev-parse HEAD)"
git -C "$REPO" push -q origin side side:refs/heads/hotfix/fix-1
git -C "$REPO" checkout -q main
run 1 "$DEPLOY" --dry-run origin/side
out_has "is not on origin/main"
run 1 "$DEPLOY" --dry-run --allow-branch origin/side
out_has "deploys a branch named hotfix/<name> only"
run 0 "$DEPLOY" --dry-run --allow-branch origin/hotfix/fix-1
out_has "gh workflow run deploy.yml -f ref=hotfix/fix-1 -f allow_branch=true"
run 1 "$DEPLOY" --dry-run --allow-branch "$side_sha"
out_has "deploys a branch named hotfix/<name> only"
[[ ! -s "$STATE/gh.log" ]] || fail "a refused branch called gh or curl: $(cat "$STATE/gh.log")"
ok "deploy-checked.sh: a commit off main is refused; --allow-branch takes the tip of a hotfix/<name> branch only"

run 0 "$DEPLOY"
log_has "workflow run deploy.yml -f ref=$main_sha"
log_has "run watch 4242"
log_has "curl -fsS --max-time 20"
grep -qx "JOBAPP-VERIFY services=8 healthy=8 missing=0 result=ok" "$OUT" || fail "the figures were not printed on their own line: $(cat "$OUT")"
[[ "$(last_line)" == "DEPLOYED $main_sha" ]] || fail "last line of a deploy: $(last_line)"
reset_state
echo failure >"$STATE/conclusion"
echo "JOBAPP-VERIFY services=8 healthy=7 missing=0 result=fail" >"$STATE/verify"
run 1 "$DEPLOY"
out_has "the deploy did not succeed (failure)"
grep -qx "JOBAPP-VERIFY services=8 healthy=7 missing=0 result=fail" "$OUT" || fail "the figures of a failed run: $(cat "$OUT")"
log_lacks "curl"
echo "echo JOBAPP-VERIFY services=8 result=ok" >"$STATE/verify"
run 1 "$DEPLOY"
out_lacks "JOBAPP-VERIFY"
ok "deploy-checked.sh: dispatched with the full sha, waited for, health asked, the JOBAPP-VERIFY line printed; a failed run is exit 1; the words inside another line are not taken"

# --- ops/ship.sh: refusals before any merge ----------------------------------------------------------
reset_state
run 64 "$SHIP"
run 64 "$SHIP" --approved
run 64 "$SHIP" 12 12
run 64 "$SHIP" 12x
pr 12 "$HEAD_A" "REQUEST CHANGES"
run 1 "$SHIP" 12
out_has "#12 cannot ship: the latest verdict is REQUEST CHANGES"
pr 12 "$HEAD_A" APPROVE "$HEAD_B"
run 1 "$SHIP" 12
out_has "#12 cannot ship: the approval names $HEAD_B"
pr 12 "$HEAD_A" APPROVE "$HEAD_A" "" true
run 1 "$SHIP" 12
out_has "#12 cannot ship: a draft"
pr 12 "$HEAD_A" APPROVE "$HEAD_A" "Depends on #13"
pr 13 "$HEAD_B"
run 1 "$SHIP" 12 13
out_has "#12 depends on #13, which is not merged and not named before it"
[[ "$(ship_line)" == "SHIP: FAIL #12 depends on #13, which is not merged and not named before it" ]] || fail "last line: $(ship_line)"
log_lacks "pr merge"
ok "ship.sh refuses, before any merge: no number, a number twice, a verdict that is not APPROVE, an approval of another head, a draft, a dependency neither merged nor named before"

git -C "$REPO" config user.email someone@example.org
run 1 "$SHIP" 13 12
out_has "not a no-reply address of GitHub"
git -C "$REPO" config user.email 4242+e2e-someone@users.noreply.github.com
run 0 "$SHIP" --plan 13 12
out_has "plan   gh pr merge 13 --repo example/jobapp --merge --delete-branch --match-head-commit $HEAD_B --author-email 4242+e2e-someone@users.noreply.github.com"
out_has "plan   gh pr merge 12 --repo example/jobapp"
[[ "$(ship_line)" == "SHIP: PLAN" ]] || fail "last line of a plan: $(ship_line)"
log_lacks "pr merge"
log_lacks "workflow run"
ok "ship.sh refuses an author e-mail that is not a no-reply one; --plan prints the merges in order, pinned and with the no-reply author, and touches nothing"

# --- ops/ship.sh: merge, then deploy -------------------------------------------------------------------
run 0 "$SHIP" 13 12
merge_sha="$(jq -r .mergeCommit.oid "$STATE/pr/12.json")"
[[ "$(grep -n 'pr merge' "$STATE/gh.log" | cut -d' ' -f3 | tr '\n' ' ')" == "13 12 " ]] || fail "merge order: $(grep 'pr merge' "$STATE/gh.log")"
log_has "pr merge 13 --repo example/jobapp --merge --delete-branch --match-head-commit $HEAD_B --author-email 4242+e2e-someone@users.noreply.github.com"
log_has "workflow run deploy.yml -f ref=$merge_sha"
out_has "JOBAPP-VERIFY services=8 healthy=8 missing=0 result=ok"
[[ "$(ship_line)" == "SHIP: OK merged 13 12, deployed ${merge_sha:0:7}" ]] || fail "last line of a ship: $(ship_line)"
ok "ship.sh merges in the given order at the approved heads with the no-reply author, deploys the last merge commit through deploy.yml and reads its JOBAPP-VERIFY line"

reset_state
pr 20 "$HEAD_A"
pr 21 "$HEAD_B"
echo 21 >"$STATE/move_on_merge"
run 1 "$SHIP" 20 21
out_has "#21 changed during the merges"
out_has "merged: 20; not merged: 21"
log_lacks "pr merge 21"
log_lacks "workflow run"
reset_state
pr 20 "$HEAD_A"
pr 21 "$HEAD_B"
echo 21 >"$STATE/merge_fail"
run 1 "$SHIP" 20 21
out_has "#21 is OPEN after gh pr merge (exit 1) (merged: 20; not merged: 21)"
log_lacks "workflow run"
ok "ship.sh stops at a head that moved during the merges or a merge that failed, naming what merged, and deploys nothing"

reset_state
pr 30 "$HEAD_A"
echo "JOBAPP-VERIFY services=8 healthy=7 missing=0 result=fail" >"$STATE/verify"
run 1 "$SHIP" 30
[[ "$(ship_line)" == "SHIP: FAIL deployed "*", and the Jetson says: JOBAPP-VERIFY services=8 healthy=7 missing=0 result=fail" ]] || fail "last line: $(ship_line)"
reset_state
pr 31 "$HEAD_A"
echo failure >"$STATE/conclusion"
run 1 "$SHIP" 31
out_has "merged 31, and ops/deploy-checked.sh failed (exit 1)"
reset_state
pr 32 "$HEAD_A"
echo "nothing" >"$STATE/verify"
run 1 "$SHIP" 32
out_has "without a JOBAPP-VERIFY line"
ok "ship.sh fails on a failed deploy, on figures without result=ok and on a run without the line"

reset_state
pr 40 "$HEAD_A"
touch "$STATE/hang"
start=$SECONDS
run 1 env SHIP_GH_SECONDS=1 "$SHIP" 40
out_has "#40 cannot ship: gh cannot read it"
((SECONDS - start < 20)) || fail "a hanging gh held the run $((SECONDS - start)) s"
ok "ship.sh bounds every gh call: a gh that hangs ends the run"

# --- the files of the repository -----------------------------------------------------------------------
cd "$ROOT"
[[ ! -e ops/local-check.sh ]] || fail "ops/local-check.sh is back"
! grep -n -E 'local-check|PASS record' ops/ship.sh ops/deploy-checked.sh || fail "a script of the ship path still names the removed check"
ok "the ship path names no check before the merge"

printf '\n%s passed\n' "$passed"
