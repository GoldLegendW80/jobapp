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

Issue #935. Depends on: UI1 (#932), merged. Branch `ui/UI4-discover`. Presentation only: no api
change (the reading of career and culture is the posting's own `GET /api/jobs/{id}`, which More
already read), every gesture, key and button does what it did.

### `/discover`, the deck

- Jobs: judge one posting at a time, Like or Pass; know what a Like does before giving one.
- Key information: the posting on top (title, company, place, contract, pay, its fit) and why it
  fits: the fit, the blend, the career and culture scores of the assistant's reading with their
  strengths and gaps, and what to know before applying (visa, language, a closing date, an
  application already made); the postings left; the mode a Like runs in.
- Main action: Pass and Like, large and round under the card, named under them; right under
  them, what a Like does in the mode in force in words ("A Like applies" in Full auto, "A Like
  prepares the application" in Review first), with Change the mode. No confirmation step.
- Layout: the page header (Discover, a line on what the page is for, the postings left, the
  mode badge), the deck on a stage in the white panel (no longer bleeding under the header), the
  controls and what a Like does under it; beside it on a wide screen, under it on a phone, Why it
  fits, then Your deck.
- Secondary: the keys and the filters (Your deck, the filters under Advanced), the whole posting
  under More, the reason of a Pass under the controls after a Pass.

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
