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

Issue #934. Depends on: UI1 (merged). Branch `ui/UI3-jobs`.

- **Jobs, the list (`/jobs`).** Jobs: tell at a glance which postings are worth the person's time,
  and act on them without leaving the list. Key information, on each row and first: the fit and
  the blend (fit with career and culture) as figures, New for a posting found in the last two days
  and still untouched, the title and company, then the place and pay, and the badges that change
  the decision: outside the criteria (a language the profile lacks among them), may be closed,
  seen only in a list. Main action: Apply on the row, with Like and Pass beside it as round icon
  buttons, and the title that opens the posting. Secondary: the filters stay in the toolbar and its
  sheet, the bulk bar appears only with a selection, the automatic search, past searches and
  rescoring stay in the header's menu. The header says in one line what the page is for.
- **A posting (`/jobs/:id`).** Jobs: decide whether to apply, then apply and follow the
  application. Key information, in this order: what it is (title, company, place, pay, may be
  closed, outside the criteria), why it fits or not (a "Why it fits" card with the fit, the blend,
  career and culture as figures, and the notices such as a visa or a language under the header),
  the application and its documents (first in the rail), then the posting's text. Main action: the
  application panel's Apply (features/apply, unchanged), with Like and Pass in the header beside
  Chat and Edit details. Secondary: the history and the imported fields behind one disclosure,
  "History and imported fields"; assessing, interview preparation, status and fit, the facts and
  the liveness check stay in the rail under the documents.
- **The map (`/jobs/map`).** Job: see where the postings are and narrow the list to a place. Key
  information: the map and the places with their counts. Main action: pick a place. Secondary: the
  region buttons and zoom stay on the map; the unplaced postings stay under the places. The map
  and the places sit in cards of the new look.
- **Insights (`/jobs/insights`).** Job: know where the search stands and what to change. Key
  information: four key figures first (found, applied, answer rate, interview rate), then the
  funnel. Main action: close the silent applications (its section keeps its button). Secondary:
  the tables by fit, site and source, the time to an answer, the reasons to pass and what the app
  closed stay below, in cards.
- Left open: nothing hides a feature; the e2e specs whose selectors change are listed in the pull
  request.
## UI4: Discover

## UI5: Applications and the application settings

After Apply A32 (#930).

## UI6: Profile, the CV pages, Fill, Templates, a posting's documents, Interview prep

## UI7: Activity, a workflow run, Account, Search settings, Admin, the pages before sign in

## UI8: the onboarding wizard in the new look, and no way to leave it before it is done

After Apply A32, which touches one of its steps.
