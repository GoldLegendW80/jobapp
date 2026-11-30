# Tasks: ui, the new look

Umbrella issue: #931 (the owner's words, the look, the rule for every page). Task ids use the
prefix `UI`. Branches are `ui/UI<n>-<slug>`. The look comes from the mockup the owner approved on
2026-11-30; its figures are the owner's own and never enter the repository: stories and fixtures
use invented data.

## Decisions

The owner's words and the planner defaults are in [docs/decisions.md](../../docs/decisions.md),
"UI: the new look (2026-11-30, #931)". Each page task follows the rule of #931, "Every page": the
one or two jobs of the page first and largest, the rest grouped under it in cards, what is rare
behind a menu or a disclosure, a line on what the page is for, no new confirmation step, no dashes
as separators.

## UI1: the foundation (tokens, font, shell, shared blocks)

Issue #932. Depends on: none. Done on branch `ui/UI1-foundation`.

- Tokens in `web/src/index.css`, light and dark: the ground `#ECEEF2` (`--canvas`), the dark frame
  and sidebar `#151515` (`--frame`, `--sidebar*`), the white panel (`--background`), cards with a
  `#E6E7EB` hairline, secondary text `#5F636B`, the accent `#FFD60A` (`--brand`) always with dark
  text; radii 6, 10, 14, 18, 22 px from `--radius: 0.875rem`, the frame 28 px. The pairs are
  measured by `web/src/design-system/test/color-pairs.test.ts` (4.5:1 for text, 3:1 for a field's
  border and the focus rings), and shown live in Storybook, Foundations, Color.
- The font Outfit (400 to 700) from `@fontsource/outfit`, served by the app; Instrument Sans is
  removed.
- The shell (`web/src/app/layouts/`): the frame, the sidebar (the mark, the search of postings
  with Ctrl K or Command K, the groups Search and Settings, the yellow pill of the current page,
  the counts of Applications and Activity, Admin for an admin, the next search at its foot), the
  panel's header (the theme switch, the account menu), the footer; on a phone the header and the
  bottom tab bar, restyled. One tree at every width, so crossing `sm` keeps the page mounted.
- `/overview`: a placeholder page until UI2 builds it; `/jobs` stays the home after sign in.
- Blocks (`web/src/components/blocks/`): `TitledCard`, `KeyFigure`, `StatusPill`, `ProgressBar`,
  `BarChart`; `PageHeader`, `Card`, `Progress` and `CountBadge` restyled. Stories in Components,
  Blocks.
- Left to the page tasks: every page's own content and hierarchy (UI2 to UI8); the bottom tab
  bar's tabs once the Overview exists (UI2).

## UI2: the Overview page

The signed in home: what needs you, the key figures, the searches, the best matches, the
applications under way, the next search, each with its action.

## UI3: Jobs, a posting's page, the map, Insights

## UI4: Discover

## UI5: Applications and the application settings

Issue #936. Depends on: UI1 (#932), Apply A32 (#930), both merged. Branch `ui/UI5-applications`.
Presentation only: no api change, no gate change, every button does what it did; no e2e selector
changes (the region names "Waiting for you (n)", "Under way (n)", "Full auto today", "Turn on
Full auto", "Full auto is on" and each card's article name stay).

### `/applications`, the queue

- Jobs: act on what needs the person; follow what the app does for them.
- Key information: what waits for the person, in one sentence per card (what happened) with the
  one action that fits; what is under way, with its place in line; what ended (sent, cancelled,
  closed, failed); a count for each group.
- Main action: each waiting card's own primary button, first in its footer (Approve and submit,
  Confirm, It was sent, Try again, Does this look right).
- Layout: the header with a link to the application settings; three key figures (Waiting for you,
  Under way, Ended); the group Waiting for you, then Under way; Full auto today and Follow ups
  after them; then Ended, the newest ended applications (from `GET /api/applications`, the names
  from each posting), ten at a time. Each card shows its stage as a pill beside its title (Ready
  to approve, Needs your answer, May have been sent, Next in line, Sending, ...).
- Secondary: Full auto's day, the follow ups and the ended applications move below the two live
  groups. A `submit_unknown` item stays under Waiting for you: it waits for the person's word
  (It was sent, It was not sent), and ends under Ended once said.

### `/settings/applications`

- Jobs: choose what Apply and a Like do; set the guards.
- Key information: what Full auto does today, in plain words (it sends from the first Like, as
  soon as a form is filled and checked; a form the app does not know is filled by the assistant;
  the person can cancel until it is sent), and what waits for the person instead.
- Main action: the choice after a Like (Review first or Full auto), with Turn on Full auto.
- Layout: a summary card first (what Apply does, what a Like does, paused or not, the threshold),
  then When you click Apply, After a Like, Pause, Fit thresholds, then the guards a person sets
  (company caps, saved answers).
- Secondary: the safety ceiling stays in Advanced.

### `/site-profiles/:id`

- Jobs: review each section the assistant filled on a site and approve or skip it; know where the
  run stands.
- Key information: the run's state as a pill and how many sections are reviewed, in the rail with
  the screenshots.
- Main action: Approve on the next section to review; Stop in the header.
- Secondary: the screenshots, in the rail.

## UI6: Profile, the CV pages, Fill, Templates, a posting's documents, Interview prep

## UI7: Activity, a workflow run, Account, Search settings, Admin, the pages before sign in

Issue #938. Depends on: UI1 (#932), merged. Branch `ui/UI7-activity-admin-public`. Presentation
only: no api change, every button does what it did. The e2e spec whose selector changes:
`web/e2e/agents-runs.spec.ts` (group apps, and the CI job that runs it), the runs now sit in a
region named "Workflow runs" that holds one list per group. The sidebar's foot card stays UI2's:
the schedule of a search lives on the Jobs page (each search's menu, Schedule), and UI2 opens it in
place.

### `/activity` and `/activity/:workflow`

- Jobs: see what went wrong and open it; follow what runs now.
- Key information: the runs that failed or ended with a problem, first; then the runs under way;
  then the runs that ended (succeeded, skipped, cancelled); a count of each, of the runs loaded.
- Main action: open a run that needs a look, to read why it stopped and what it was about.
- Layout: the header (the workflow chosen and its sentence in its line), three key figures (Needs
  a look, Under way, Ended), then one card per group that has runs: Needs a look, Under way,
  Ended, each a list of its runs, newest first.
- Secondary: the workflows (a filter) and the note on what a run's amount means, in the side
  rail; the test run, outside production, after them.

### `/activity/runs/:id`

- Jobs: understand what a run did and, when it went wrong, why and what to do next.
- Key information: its status as a pill by the title; why it failed, ended with a problem or had
  nothing to do, first and in its own card, with the posting it was about; then its summary.
- Main action: open the posting the run was about, when there is one.
- Secondary: the graph, the steps and the log of each step stay under the summary, as before.

### `/account`

- Jobs: keep the model key the assistants run on working; manage how you sign in and what the
  app reads for you.
- Key information: whether a model key is set, then the name, the password, Gmail, the browser's
  websites, the other keys.
- Main action: set or check the model key (its card is first).
- Layout: grouped under three headings: Your assistants (the model key), Signing in (name,
  password), Connected services (Gmail, the browser, the job feed keys).
- Secondary: the setup wizard stays in the header as an outline button.

### `/settings/search`

- Jobs: tell the search what to look for and where.
- Key information: the word lists, the place, the contracts, the minimum fit; the automatic
  search, read only, with its link to Jobs where it is scheduled.
- Main action: each section's Save.
- Secondary: the history of the settings, in the header. Unchanged beyond UI1's look: the
  sections are UI6's folder (`features/profile/components/`) and the frame
  (`components/shared/profile/settings-frame.tsx`) is shared with UI5's application settings.

### `/admin/users`, `/admin/agents`, `/admin/agents/:name`

- Jobs: let someone in (an invite or a reset link), and see who can sign in; see how the agents
  run.
- Key information: the accounts and the links still open; each agent's category, model and last
  run.
- Main action: Invite someone, in the header of Invites.
- Layout: unchanged beyond UI1's look: the accounts stay above the invites (an order its tests
  hold), the agents by category with their workflow drawn above.
- Secondary: an account's actions stay in its menu; an agent's editable parts stay on its page.

### `/`, `/privacy`, `/terms`, `/login`, `/invite/:token`, `/reset/:token`, the not found page

- Jobs: the home says what the app is and leads to sign in; privacy and terms are read; the sign
  in pages sign in or set a password; the not found page leads home.
- Key information and main action: the home's Sign in; each sign in page's one form and button.
- Layout: the new look without the signed in shell: the grey ground, the dark frame, the white
  panel with the app's mark; on a phone the panel alone. The not found page keeps the shell
  (it shows inside it) and leads home.

## UI8: the onboarding wizard in the new look, and no way to leave it before it is done

Issue #939. Depends on: UI1 and Apply A32 (both merged). Branch `ui/UI8-onboarding`. The owner's
answer on the two skippable steps is in docs/decisions.md, "the wizard cannot be skipped"
(2026-11-30), under Opportunities and Full auto.

- The wizard's page, `/welcome`:
  - main jobs: finish the open step and move on, until Start ends the setup;
  - key information: which step this is (Step N of 10, in the card's heading and the bar, and the
    ten names in the dark column on a wide screen) and what it is for, in one line under its name;
  - main action: Next (Start on the summary), first and largest in the bar under the step;
  - secondary: Skip this step (where a step is optional), Back, the steps already passed (the
    dark column), Sign out (the column's foot, the header on a phone); the long explanations of
    Model access and Your profile move under their controls.
- No way out: a route guard beside RequireAuth (`RequireSetup`, features/onboarding) sends a member
  whose wizard is not done to `/welcome` from every app page, the page asked for kept in `?next=`
  for the end; the wizard has its own frame without the shell's navigation, search, account menu
  or footer; "Skip for now" is gone; the steps' links to other pages are plain names.
- Model access: no Skip; Next waits for a saved credential (one saved before the wizard opened
  counts); while none is saved every `?step=` opens Model access. Analyze your computer stays
  optional (under Advanced in Your profile, which keeps its Skip).
- Journeys: `e2e/stack.ts` finishes the wizard through its route for every account it creates
  (`finishWelcome`, was `skipWelcome`); `opportunities-o5` and `opportunities-o10` follow the new
  flow.
