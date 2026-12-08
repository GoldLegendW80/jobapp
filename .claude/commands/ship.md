---
description: Ship approved pull requests to production with ops/ship.sh (plan first, then the run)
argument-hint: <pr numbers in order>
---

Ship $ARGUMENTS, as CONTRIBUTING.md (Merging) describes: merge, then the GitHub Actions deploy.

1. Each pull request has `REVIEW VERDICT: APPROVE` on its current head, and its dependencies are
   merged or named before it.
2. `ops/ship.sh --plan <prs>`: show the merges, their order, the pinned heads and the author.
3. `ops/ship.sh <prs>` from a clean checkout of `main`: it merges each one with
   `gh pr merge --merge --match-head-commit <head> --author-email <no-reply>`, then runs
   `ops/deploy-checked.sh <merge commit>`, which dispatches `deploy.yml` and prints its
   `JOBAPP-VERIFY` line. Run it once, in the foreground.
4. Report the last line (`SHIP: OK` or `SHIP: FAIL <reason>`) and the JOBAPP-VERIFY figures.
5. After `SHIP: OK`: remove the merged branches' worktrees (`git worktree remove
   .claude/worktrees/<name>`), and update `docs/STATUS.md` (in a small pull request of its own,
   or in the next one the orchestrator opens).
