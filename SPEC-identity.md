# Spec: identity

Module of [CAPABILITY-MAP.md](CAPABILITY-MAP.md). Depends on `platform`. Every later module relies on its `current_user` dependency and on the rule that every user-owned row carries a `user_id`.

## Objective

Let Harald and a few invited friends sign in to the app, and keep each person's data private to them. Nobody can sign up alone: Harald (admin) creates an invite, sends the link himself (WhatsApp, SMS, anything), the friend opens it and chooses a password. No email is sent by the app (everything stays free, no SMTP).

User stories:
- As the admin, I create an invite for an email address and get a one-time link valid 7 days.
- As an invited friend, I open the link, set my name and password, and land signed in.
- As a user, I sign in with email and password, stay signed in for 30 days on that browser, and sign out.
- As a user, I change my password.
- As the admin, I list users, disable or re-enable one (their sessions end at once), revoke an unused invite, and generate a password reset link for someone who forgot theirs (same one-time link mechanism).
- As anyone not signed in, I can only see the sign-in page, the invite page and the reset page; every API route except health and auth returns 401.

The very first admin is created from the command line on the Jetson: `./deploy.sh admin create <email>` prints a one-time setup link.

## Tech stack

Builds on platform. Additions:
- Passwords: `argon2-cffi` (argon2id, library defaults).
- Sessions: server-side, table `sessions` in Postgres. The cookie holds an opaque random token (32 bytes, URL-safe); the database stores only its SHA-256.
- Frontend: React Router 7 (library mode) for routes, react-hook-form with zod for forms, shadcn Form, Input, Label, Alert, Table, Dialog, DropdownMenu, Sonner toasts.

## Data model

```
users(id uuid pk, email citext unique, name text, password_hash text, role enum(admin, member),
      is_active bool default true, created_at, updated_at, last_login_at,
      browsers_at_once smallint null: 1 up to BROWSER_SLOTS, null the server's BROWSER_SLOTS)
sessions(id uuid pk, user_id fk users on delete cascade, token_hash bytea unique,
         created_at, last_seen_at, expires_at, user_agent text, ip inet)
invites(id uuid pk, email citext, kind enum(invite, reset), token_hash bytea unique,
        created_by fk users, created_at, expires_at, used_at null, revoked_at null)
login_attempts(id bigserial, email citext, ip inet, at timestamptz, success bool)
```

## API

All under `/api/auth` and `/api/admin`; JSON; errors are `{"detail": "..."}` with no dashes as separators in messages.

| Method and path | Who | Does |
|---|---|---|
| POST /api/auth/login | anyone | email, password → sets cookie, returns the user |
| POST /api/auth/logout | signed in | deletes the session, clears the cookie |
| GET /api/auth/me | signed in | current user |
| POST /api/auth/password | signed in | current and new password; ends the user's other sessions |
| GET /api/auth/invites/{token} | anyone | checks a link: returns email and kind, or 404 if invalid, used, revoked or expired |
| POST /api/auth/invites/{token}/accept | anyone | name (invite only) and password → creates or updates the user, signs in |
| GET/POST /api/admin/users | admin | list users, each with its `browsers` (browsers at once), and `browsers_max` (the server's BROWSER_SLOTS); (no POST: users come from invites) |
| PATCH /api/admin/users/{id} | admin | `is_active`, `role`, `browsers` (1 up to BROWSER_SLOTS, else 422; owner, 2026-11-07); disabling ends their sessions; the last active admin cannot be disabled or demoted |
| GET/POST /api/admin/invites | admin | list; create `{email, kind}` → returns the link once |
| DELETE /api/admin/invites/{id} | admin | revoke an unused invite |

Rules:
- Cookie `jobapp_session`: HttpOnly, Secure when served over https (Tailscale Funnel), SameSite=Lax, Path=/, Max-Age 30 days, sliding (refreshed at most once a day).
- CSRF: every non-GET request must carry header `X-Requested-With: jobapp` (set by the frontend client); together with SameSite=Lax and JSON-only bodies this blocks cross-site forms.
- Rate limit: 5 failed logins per email per 15 minutes and 20 per IP per 15 minutes → 429 with `Retry-After`. "Per IP" is the whole address for IPv4 and the /64 for IPv6 (its first 64 bits, what one subscriber is given, so rotating addresses inside it buys nothing); an IPv4 mapped address (`::ffff:a.b.c.d`) counts as that IPv4 address; the attempt row still keeps the full address (`throttle.client_address`, pull request #147, 2026-10-13). In front of the api (issue #152, owner decision 2026-10-21), Caddy's `rate_limit` on the Funnel listener (`caddy/Caddyfile`, the free module github.com/mholt/caddy-ratelimit built in by `web/Dockerfile`) limits the three password routes (POST sign in, password change, link acceptance): 2 per 90 seconds per address, counted like the api (IPv6 by its /64), for every request rather than only the tested ones, then 15 per 3 seconds for all addresses together, what the 2 slots empty in the 3 second wait; beyond either, 429 with `Retry-After` and `{"detail": ...}` before the api. A request refused for its address never counts for the door. What remains, stated plainly: a distributed flood, from many IPv4 addresses or many /64s (about 225 at once), can still keep the sign in door shut while it lasts, now answering 429 at Caddy instead of 503 at the api, and the api keeps its slots, threads and database connections for people already signed in. The door's figure assumes a check of 375 ms with two running; the Jetson's measured figure sets it (issue #152). Same message for unknown email and wrong password, and comparable timing (hash a dummy password for unknown emails).
- Password checks at once (issue #108, 2026-10-13): every argon2 computation of the api process runs in one of **2 slots** (`api/app/identity/hash_slots.py`, sized in `security.py`), whoever asks. The arithmetic: 512 MiB (the api's `mem_limit` in `compose.yml`, one uvicorn process) minus 173 MiB (the api under ordinary load, measured) leaves 339 MiB; 2 x 64 MiB = 128 MiB go to hashes, so a flood of sign ins peaks near 301 MiB and about 210 MiB stay for request bodies. Up to 16 callers wait for a slot, at most 3 seconds each; beyond either bound the answer is **503 with `Retry-After: 2`** and "The server is busy. Try again in a moment.", never a place in an unbounded queue. Order on sign in: body size and shape (413, 422), the rate limit (429), then the slot, then the account lookup, then the check. So a malformed or throttled request never takes a slot, and an unknown email waits and is refused exactly like a wrong password: the 503 says nothing about the account. A sign in refused for lack of a slot tested no password and is not recorded as an attempt. The password change takes one slot for its verification and its new hash; accepting a link takes one after the link was found valid (a made up token is a 404 with no slot). A client that goes away does not interrupt a check already running; its slot is freed when that check ends. A caller waiting for a slot holds a threadpool thread and no database connection (the pool has 10 against 16 waiters), which `test_callers_waiting_for_a_slot_hold_no_database_connection` proves for the four kinds of waiters. The slots are per process, so the api stays one uvicorn process: `test_the_api_stays_one_uvicorn_process` refuses `--workers` and `WEB_CONCURRENCY` in `api/Dockerfile` and the compose files. Before this, the only thing that bounded the checks was the database pool (10 connections, so about 10 checks, 640 MiB). Assumed, not measured on the Jetson: a check of up to 375 ms with two running, at which a full queue empties in 3 seconds; ten sign ins in the same instant are five rounds. Measured on the development Mac only: `tasks/evidence/identity-108/`.
- Passwords: 10 to 128 characters, not equal to the email, checked against a small bundled list of the most common passwords.
- Invite and reset links: one use, 7 days for invites and 1 hour for resets, a new link for the same email revokes the previous unused one.
- Every later module gets its user from `Depends(current_user)` and filters by `user_id`; `Depends(require_admin)` for admin routes. A test helper asserts that a user never reads another user's rows.

## Frontend

Routes: `/login`, `/invite/:token`, `/reset/:token`, `/` (protected shell with a header: app name, user menu with Settings and Sign out; since 2026-12-14 Settings holds Search, Applying, Account and, for admins, Admin as tabs), `/settings/account` (change password; `/account` leads there, query and hash kept), `/admin/users` (the Admin tab of Settings: users table with a "Browsers at once" column, a toggle 1 or 2 per account, the admin's own row too, saved at once with a toast; invites table, "Invite someone" dialog that shows and copies the link). Unauthenticated access to a protected route redirects to `/login?next=<path>`, and back after sign in. A 401 from any API call sends the user to `/login`. Mobile friendly at 375px.

## Commands

As platform, plus:
```bash
./deploy.sh admin create <email>      # on the Jetson: prints a one-time setup link for the first admin
docker compose exec api python -m app.identity.cli create-admin <email>   # what the above runs
```

## Project structure

```
api/app/identity/  models.py schemas.py router.py admin_router.py service.py security.py deps.py cli.py common_passwords.txt
api/alembic/versions/0002_identity.py
api/tests/identity/
web/src/features/auth/      login, invite, reset pages, auth provider, protected route
web/src/features/account/
web/src/features/admin/
web/e2e/identity.spec.ts
```

## Testing strategy

- Unit: password rules, token hashing, cookie flags, rate limiter windows.
- Integration (real Postgres): every endpoint, every rule above, including the edge cases: expired, used, revoked and malformed tokens; case-insensitive email; unicode names; concurrent accept of the same invite (only one wins); disabling a user kills an open session on its next request; last admin protection; 429 and recovery after the window; session expiry and sliding refresh; logout of one session leaves the other browsers signed in; password change ends the other sessions; CSRF header missing → 403; SQL-looking and very long inputs.
- Isolation: a fixture with two users proves cross-user access returns 404, not 403, on admin and user routes.
- End to end (Playwright, through Caddy, locally and on the Jetson through the public URL): first admin from the CLI link, invite a friend, friend accepts in a second browser context, both sign in, friend cannot open `/admin/users`, admin disables friend and the friend's next click lands on `/login`, password reset link, sign out. Screenshots of every page in light and dark, desktop and 375px.

## Boundaries

- **Always:** hash every token and password; constant-time comparisons; generic auth error messages; `user_id` filter in every user-owned query.
- **Ask first:** adding email sending, OAuth or social login, changing session lifetime or password rules.
- **Never:** log a password, a token or a full cookie; return whether an email exists; store a plain token.

## Success criteria

1. Harald creates himself as admin from the CLI on the Jetson and signs in through the public URL.
2. A friend invited by link signs in from another browser and sees only their own space; `/admin/users` is refused to them.
3. Every API route except health and the public auth routes returns 401 without a session (an automated test enumerates the routes).
4. Brute force on login is throttled with 429; disabled users are signed out on their next request.
5. All identity tests and the Playwright journey pass locally and against the Jetson.

## Open questions

None blocking; defaults above are proposed for approval.
