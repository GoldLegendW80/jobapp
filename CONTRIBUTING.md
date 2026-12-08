# Contributing

How a change reaches the Jetson. The work is done by agents, coordinated by an orchestrator
session; Harald decides what gets built. The intent behind this flow is `docs/intent/agent-features.md`
in the job folder that holds this repository (it is not part of the repository).

## One task, one branch, one pull request

1. A task of `tasks/todo.md` or of a module's `tasks/<module>/todo.md` gets its own branch from `main`, named `<module>/<task-id>-<slug>`,
   for example `jobs/j4-rescore`, `platform/7-ci` or `profile/p5-import-preview`.
   The agent that starts the task puts its card in Building with
   `ops/card.sh <issue url> doing <module> now`. Every other move on the board (one column per
   step: Needs you, Paused, Blocked (kept in the field, no card is put there), Spec, Ready, Building, In review, Fix & re-check, Approved,
   Gating, Merged, Live, Dropped, Epic) is made by `ops/board-sync.py` from GitHub facts, never
   by hand (docs/agents/orchestration.md, The board).
2. Commits follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat(jobs): ...`,
   `fix(identity): ...`, `ci: ...`, `docs: ...`) and end with the agent's attribution line:

   ```
   Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
   ```

3. The branch is pushed and a pull request is opened with `gh pr create`; the template
   (`.github/pull_request_template.md`) asks for what, why, the spec and task, tests, evidence and
   risks.
4. No CI run per pull request (the owner's decision of 2026-10-13, issue #116: a run took about
   ten minutes on the Mac's runners and runs queued behind each other), and no check between the
   approval and the merge (the owner's decision of 2026-12-08). The author runs what the change
   touches before pushing (Locally before pushing, below), the reviewer runs what the review
   needs, and the pull request says what was run. `.github/workflows/ci.yml` stays the definition
   of the checks and starts by hand only (`gh workflow run ci.yml --ref <branch>`, with a runner
   started: docs/runbooks/ci-runners-mac.md): `api` (ruff, the whole pytest suite against Postgres
   and Redis, the coverage floor of 95 percent, the docker marked tests, the scoring timing
   test), `checks` (pre-commit, the secret scan, shellcheck, the `tests/*_test.sh` scripts and the
   guards, the e2e groups apps and ingestion) and `journeys` (eslint, tsc, build, Vitest, the e2e
   group identity; every e2e group against its own scratch Compose stack). A new
   `tests/*_test.sh` gets a step in `ci.yml`, and a new shell script joins the Shellcheck step. A
   new `web/e2e/*.spec.ts` joins one of the e2e groups in the workflow, a group config, or the
   exclusion list of `.github/scripts/e2e_groups.py` with its reason; that check fails otherwise.
   A spec of the ingestion module is named `ingestion-<task>.spec.ts` and joins its group by that
   name alone (`web/e2e/ingestion-all.config.ts` runs them all). A module adds a journey group of
   its own by adding `web/e2e/<group>-all.config.ts` (a `SPEC_PREFIX` or a `SPECS` array) whose
   header says how to start the group's stack, with no list to edit (issue #279); the group runs
   with `ops/agent-test.sh --playwright -c e2e/<group>-all.config.ts`. `ci_plan.py journeys`
   names the groups a change touches (issue #552; its rules are in the comments of
   `.github/scripts/ci_plan.py`).

   Every step of `ci.yml`
   has an `id` and is listed in `.github/scripts/ci_plan.py`: a new check under its unit in
   `LANES`, with a condition on that unit's plan output, anything else in `SUPPORT`.
   `ci_plan_test.py` fails on a step that is in no list, on a check that does not follow its
   unit and on a test command filed under `SUPPORT`.
5. A separate Claude review subagent, run by the orchestrator with fresh context, reviews the diff
   and posts its verdict as a review comment, `gh pr review <n> --comment --body-file <review>`,
   whose first line is `REVIEW VERDICT: APPROVE` or `REVIEW VERDICT: REQUEST CHANGES`, followed
   by the findings. (`--approve` and `--request-changes` are not used: every agent acts as the
   repository owner, and GitHub does not let the author of a pull request approve it.) Findings
   are fixed on the same branch and the subagent reviews the new head. A diff that touches
   `.github/scripts/ci_plan.py`, `ci_plan_test.py` or a step condition of `ci.yml` changes
   the definition of the checks; one that touches `ops/ship.sh`, `ops/deploy-checked.sh` or
   `.github/workflows/deploy.yml` changes the way to production. The reviewer reads such a diff
   as such. The same goes for what the secret scan goes by, which a
   pull request also brings itself: `.gitleaks.toml`, `.gitleaksignore`, any added
   `gitleaks:allow` comment, `.github/scripts/secret_scan.sh` and the gitleaks block of
   `.pre-commit-config.yaml`. The scan's log names them when a pull request touches one
   (`secret_scan: NOTE: ...`).
6. The orchestrator merges with a **merge commit** (`gh pr merge --merge --delete-branch`): the
   branch's commits, one per step of the agent's work, stay readable in the history, and the
   merge commit names the pull request. Squash is not used. **A pull request is mergeable
   when** the latest review verdict on its CURRENT head commit is APPROVE, posted by an account
   with write access (association OWNER, MEMBER or COLLABORATOR: the repository is public, and
   anyone signed in can post a review). After any push, a reviewer confirms the new head: a
   verdict about an older commit does not count. To read the two facts:

   ```bash
   gh pr view <n> --json headRefOid                                                  # the head commit
   gh api repos/GoldLegendW80/jobapp/pulls/<n>/reviews --jq '[.[] | select(.author_association | IN("OWNER", "MEMBER", "COLLABORATOR"))] | .[-1] | .commit_id, (.body | split("\n")[0])'   # the latest verdict by an account with write access, and the commit it is about
   ```

   **The ship is the merge, then the GitHub Actions deploy** (the owner's decision of
   2026-12-08). No run in between:

   ```bash
   gh pr merge <n1> --merge --delete-branch --match-head-commit <sha1> --author-email <no-reply>   # in the order of the dependencies
   gh pr merge <n2> --merge --delete-branch --match-head-commit <sha2> --author-email <no-reply>
   gh workflow run deploy.yml -f ref=<merge sha of the last one>                                   # step 7, then read its JOBAPP-VERIFY line
   ```

   The author e-mail is the repository's no-reply address (`git config user.email`, ending in
   `@users.noreply.github.com`): the repository is public, and without it the merge commit
   carries the account's own address.

   **One command for steps 6 and 7: `ops/ship.sh`.**

   ```bash
   ops/ship.sh --plan 281 279   # the merges it would make, in this order: reads GitHub only, changes nothing
   ops/ship.sh 281 279          # these, in this order
   ```

   Each pull request must be open, not a draft, MERGEABLE and approved on its current head (the
   latest `REVIEW VERDICT:` review by an account with write access reads APPROVE on line 1 and
   `Head: <that sha>` on line 2; it names the verdicts of other accounts it ignores), and
   each `Depends on #N` of its body merged already or named before it; one that is not stops the
   run before any merge. It merges them one by one, pinned to the approved heads, with the
   no-reply author, and reads each again before its merge (a head that moved stops the run and
   names what merged). Then it runs `ops/deploy-checked.sh` on the last merge commit and fails
   unless the run's `JOBAPP-VERIFY` line says `result=ok`. Every gh and git call has a time
   limit, and so has the deploy with all it starts (`SHIP_DEPLOY_SECONDS`, an hour): nothing
   holds a ship forever. The last line is `SHIP: OK`, `SHIP: PLAN` or `SHIP: FAIL <reason>`
   (exit 1).
7. A commit of `main` is deployed through `ops/deploy-checked.sh`. It refuses a commit that is not
   on `origin/main` (`--allow-branch` takes the tip of a `hotfix/<name>` branch). Then it starts
   `.github/workflows/deploy.yml` on the Jetson's own runner for the full sha
   (`gh workflow run deploy.yml -f ref=<sha>`), waits for that run, prints its conclusion and its
   `JOBAPP-VERIFY` line (its last step, `ops/jetson-verify.sh`: every service running and healthy,
   `alembic current` at head, memory, no error line in the last 10 minutes, a running browser
   healthy; docs/runbooks/deploy-from-any-machine.md) and asks the public health URL
   (docs/runbooks/continuous-delivery.md). Nothing deploys by itself: the deploy workflow has no
   trigger but the dispatch. `--dry-run` says what it would start.

`main` is always deployable: nothing is pushed to it directly, and a `main` whose deploy fails is fixed first.

The Mac's CI runners (`ops/ci-runners.sh`, docs/runbooks/ci-runners-mac.md) are optional and
stopped by default since issue #116. They serve a run of `ci.yml` started by hand, and nothing
else: `ops/ci-runners.sh status` on the Mac, then `ops/ci-runners.sh start`, then
`gh workflow run ci.yml --ref <branch>`. A job that never starts ("Waiting for a runner") means
they are stopped or the Mac is asleep. `ops/ci-rerun.sh` gave a pull request a fresh run by
closing and reopening it; `ci.yml` has no pull request trigger any more, so it starts nothing
today. A new workflow
file cannot use the Mac's runners until `ops/ci-runner/job-started.sh` allows it, and no job may
target `self-hosted` alone: that label is also the Jetson's. Test jobs name their worker count
(`PYTEST_WORKERS`, `VITEST_WORKERS`) and never ask for every core: the Mac is shared.

## Migrations: expand first, contract in a later release

A deploy applies the migrations of the new release while the previous release is still serving,
then starts the new code (`ops/migrate.sh`, issue #81). If the new code does not come up, the
previous images are started again on the migrated schema, and nothing ever downgrades it. So for
a few seconds on every deploy, and for as long as it takes after a rollback, **the previous
release runs on the new schema**. A migration must leave it able to.

- **Expand** in the release that needs the change: new tables, new nullable columns or columns
  with a `server_default`, new indexes, new enum values. The previous release ignores them.
- **Contract** in a later release, once no deployed code reads or writes the thing: drop a column
  or a table, rename, change a type, add `NOT NULL`. A rename is three steps over releases: add
  the new column and write both, move the readers, drop the old one.
- Never in one release: drop or rename something the previous release uses, add a `NOT NULL`
  column without a `server_default` (the previous release inserts rows without it), tighten a
  constraint its writes would break.
- A migration is one transaction and must be quick: a statement waits at most `LOCK_TIMEOUT`
  (5 seconds, `api/alembic/env.py`) for a lock the running release holds. Past that the migration
  fails, is rolled back whole and stops the deploy before the new code starts (`ops/migrate.sh`):
  run the deploy again. `ops/migrate.sh` runs it again by itself on such a lock timeout
  (SQLSTATE 55P03), three attempts in all, then says "lock timeout: run the deploy again"; any
  other failure is never retried. The whole migration is stopped after
  `MIGRATE_TIMEOUT_S` (300 seconds), rolled back.
- `downgrade()` is still written and tested, for a human who decides to go back; no deploy runs it.

What the code stores in JSONB follows the same rule. The sections of a profile are validated on
every read, so a release that starts storing a form the previous release refuses cannot be taken
back once a user has saved one: the previous release answers 500 on that user's profile. Ship the
reader one release before the writer, or say in the pull request that the release is a one way
door, with the read only query that names who would break before a rollback by hand (P7, a year
alone as a date, was merged that way: its query is in the description of pull request #105).

`api/tests/test_migration_rules.py` reads every revision and fails on a drop, a rename, a type
change, a new `NOT NULL` in `upgrade()`. When the previous release really no longer uses the
thing, say so on the statement and the guard lets it through:

```python
# contract-ok: jobs.legacy_fit is not read or written since release 0011
op.drop_column("jobs", "legacy_fit")
```

The guard is a net for the obvious cases, not a proof. The rule is what holds.

## Enforcement

The repository is private on GitHub's free plan, where protected branches and rulesets are a paid
feature for private repositories. Checked on 2026-10-09: `gh api repos/GoldLegendW80/jobapp/rulesets`
answers an empty list and `.../branches/main/protection` answers 404 "Branch not protected"; no
ruleset or protection was created (that write was not attempted). The rules above are therefore
kept by convention and by the orchestrator, which merges only what step 6 above calls mergeable and deploys only through `ops/deploy-checked.sh`. Moving to a paid plan or a public repository would let a ruleset require one approval on `main`.

## Locally before pushing

```bash
pre-commit run --all-files
pre-commit run gitleaks-commits --hook-stage manual      # the secret scan of CI: the whole history of the branch (at a commit the hook reads the staged changes only)
(cd api && uv run --native-tls pytest -m "not docker")    # with TEST_DATABASE_URL, or Docker for a throwaway database
pnpm --dir web lint && pnpm --dir web typecheck && pnpm --dir web test && pnpm --dir web build
# a new or changed journey: run the web type check above, it covers web/e2e (Playwright runs a journey without type checking it)
tests/deploy_test.sh                                     # when deploy.sh, ops/ or tests/*.sh change
tests/migrate_test.sh                                    # by hand, not in CI: when ops/migrate.sh or api/alembic/env.py change (real Docker, four api builds, no other scratch stack up)
tests/ci_runners_test.sh                                 # when ops/ci-runners.sh, ops/ci-rerun.sh, ops/ci-runner/ or the workflows change
python3 .github/scripts/ci_plan_test.py                  # when ci.yml, .pre-commit-config.yaml or the path rules of ci_plan.py change
tests/secret_scan_test.sh                                # when .github/scripts/secret_scan.sh or the gitleaks hooks change
tests/ship_test.sh                                       # when ops/ship.sh or ops/deploy-checked.sh changes
tests/remote_ops_test.sh                                 # when ops/jetson-verify.sh, ops/jetson-ops.sh, ops/remote.sh or ops.yml change
```
