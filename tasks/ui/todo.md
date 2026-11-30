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
- Left to UI8: the wizard's "Skip for now" still ends on `/jobs` (UI8 removes the skip).

## UI3: Jobs, a posting's page, the map, Insights

## UI4: Discover

## UI5: Applications and the application settings

After Apply A32 (#930).

## UI6: Profile, the CV pages, Fill, Templates, a posting's documents, Interview prep

## UI7: Activity, a workflow run, Account, Search settings, Admin, the pages before sign in

## UI8: the onboarding wizard in the new look, and no way to leave it before it is done

After Apply A32, which touches one of its steps.
