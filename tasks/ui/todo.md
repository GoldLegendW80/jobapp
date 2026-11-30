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

Issue #933. Depends on: UI1 (merged). Branch `ui/UI2-overview`.

- Its jobs for the person: (1) see at once what waits for them and act on it; (2) see how the
  search goes (postings, open to apply, sent) and what to apply to next.
- Key information, first and largest: "What needs you" (the applications waiting for an
  answer, a review or a sign in, and the workflow runs that failed in the last two days, unless a
  later run of the same work succeeded), then four key figures with today's change: Postings
  (found today), Open to apply (postings with no application, not applied to, closed, rejected
  or skipped; found today), Applications sent (sent today), Waiting for you (started today).
- Then, in cards: postings found per search (the last six searches that ended, found and new);
  best matches by blend (the open postings with the best fit, the hundred the list's first page
  holds, ranked by blend); the applications under way with their state; the next search, the
  other scheduled ones, and its schedule.
- Main action: each row of What needs you leads to its place (the posting's Apply section, the
  run's page). Every card has the one action that fits: a key figure opens the list it counts;
  the searches open the newest one's postings; a match opens the posting or applies through the
  Jobs list's own confirmation (`BulkApplyDialog`, no new step); the applications open
  Applications; the next search opens its schedule (`ScheduleDialog`) in place.
- What moves to a secondary place: nothing is removed. The sweep history stays in Jobs (More
  actions, Past searches); each card names the page that holds the rest.
- Home: `/`, sign in, an invitation, a reset and the brand lead to `/overview`; the phone's tab
  bar is Overview, Jobs, Discover, Applications, Activity, and Profile moves to the account menu
  on a phone. The sidebar's foot card opens the schedule of the next search (or of the main
  search when none is scheduled) in place, instead of leading to `/jobs`.
- Shared words: the pill of an application is the Applications page's own stage (`stageOf`,
  UI5), a sign in named "Sign in"; Finish setting up shows on the Overview while the wizard is put
  off.
- Left to UI8: the wizard's "Skip for now" still ends on `/jobs` (UI8 removes the skip).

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
