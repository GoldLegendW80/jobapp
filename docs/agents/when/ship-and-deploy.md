# Ship and deploy

Read this when a trigger line sent you here: you are the orchestrator or the owner and you ship,
deploy or operate the Jetson; or your diff touches `ops/ship.sh`, `ops/deploy-checked.sh`,
`ops/remote.sh`, the board or setup scripts, `deploy.sh`, `.github/workflows/` or
`.github/scripts/`. A reviewer reads it for the same diffs (reviewer.md rule 7). The cases are in
[lessons/gate-and-ops-tools.md](../lessons/gate-and-ops-tools.md). The mechanics are in
[orchestration.md](../orchestration.md) (Task lifecycle, Deploy from any machine) and
CONTRIBUTING.md, steps 6 and 7. To set up a laptop: `ops/dev-setup.sh` and the runbook
`docs/runbooks/develop-new-machine.md`. Journey stacks and Docker address pools are in
[journeys.md](journeys.md).

## The ship path (owner, 2026-12-08)

Shipping is the merge, then the GitHub Actions deploy; nothing runs between the review verdict
and the merge.

1. `REVIEW VERDICT: APPROVE` with `Head: <sha>` of the pull request's current head, by an
   account with write access (OWNER, MEMBER or COLLABORATOR): the repository is public, and a
   verdict by anyone else counts for nothing.
2. `gh pr merge <n> --merge --match-head-commit <sha> --author-email <the no-reply address>`,
   in the order of the dependencies.
3. `gh workflow run deploy.yml -f ref=<merge sha>`, on the Jetson's own runner.
4. Read the run's `JOBAPP-VERIFY` line: `result=ok` is a ship.

`ops/ship.sh <pr> ...` does the four for the pull requests it is given, in that order, and stops
at the first that is not approved on its head. Every gh and git call of `ops/ship.sh` and
`ops/deploy-checked.sh` has a time limit, and so has the deploy as a whole: a call that hangs
ends in `SHIP: FAIL` with its reason.

## Commands

```bash
ops/dev-setup.sh                 # a new laptop: what is missing and how to fix it (read only)
ops/ship.sh --plan <pr> <pr>     # the merges it would make, in order, changes nothing
ops/ship.sh <pr> <pr>            # merge, deploy the last merge commit, read JOBAPP-VERIFY: SHIP: OK
ops/deploy-checked.sh [<ref>]    # deploy a commit of main only (default origin/main)
ops/remote.sh status             # the Jetson's figures through GitHub Actions (ops.yml), no ssh; --list for the actions
ops/board-sync.py                # every column from GitHub facts, dry run
```

Deploy from any machine, no ssh (docs/runbooks/deploy-from-any-machine.md):
`ops/deploy-checked.sh` dispatches `.github/workflows/deploy.yml` on the Jetson's runner for a
commit of main and reads the run's `JOBAPP-VERIFY` figures; `ops/remote.sh <action>` dispatches
`.github/workflows/ops.yml` (status, backup, apply pause and resume, ...). Dispatching needs
write access and the gh scope `workflow`. `./deploy.sh` stays for the owner: the first deploy,
a new `.env`, sudo steps.

## Checklist item 5, the check

Ops tools: bound every external call, widen when unsure, survive a kill. (OPS: 13 rounds, 9 PRs.)

Check: a bound on every `gh`, `git` and `docker` call that can hang, and a watchdog test with a
real minimum; a script killed without its trap leaves no stack, slot or lock; `shellcheck` and
the script's `tests/*_test.sh`.
