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
  holds, ranked by the combined score, the fit while unrated); the applications under way with
  their state; the next search, the other scheduled ones, and its schedule.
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

Issue #937. Depends on: UI1 (#932), merged. Branch `ui/UI6-profile`. Presentation only: no api
change, every button does what it did, no feature removed; no version of a document is approved
anywhere (owner, 2026-11-29, D33). No e2e selector changes: the headings, buttons and fields the
journeys find keep their names.

### `/profile` and its tabs

- Jobs: see what the search, the CVs and the forms still lack, and fix it; keep each part of the
  profile up to date.
- Key information: how complete the profile is, and for each use (scoring postings, writing CVs,
  filling forms) whether it is ready and what is missing, in words.
- Main action: the fix of the first use that is not ready (Add your skills, Add your experience,
  Add your contact details, ...), the primary button of the card that opens the page.
- Layout: the card "What your profile still needs" first, above the tabs and at every width (it
  was at the foot of the page on a phone): the share complete as a bar, then one row per use with
  its state as a pill, what it lacks and its fix. Once every use is ready it shrinks to "Your
  profile is ready" with the bar. The tabs (CVs, Experience, About you, Contact) under it.
- Secondary: the person at a glance (photo, name, headline) and the link to Settings, Search stay
  in the side rail; History, Export and Import stay under More actions.

### `/profile/cv/:id`, one base CV

- Jobs: read and change the CV every document for a posting starts from; make it the default.
- Key information: whether it is the default, where it comes from, the version shown.
- Main action: unchanged in place (Make default, or Rename for the default), the CV below.
- Layout: a line on what the CV is for; Default as a pill in the accent beside its source.

### `/profile/fill`

- Jobs: give the agent what to read, start a run, then accept or refuse what it proposes.
- Key information: the step the person is at, and their documents.
- Main action: the step's own (Choose files, Start, Accept).
- Kept as it was: the stepper already puts the step and its one action first, and the documents
  sit beside it; it takes the new look from UI1's tokens.

### `/documents/templates`

- Jobs: compare the looks a CV and its letter can take; choose one for a document.
- Key information: each template's preview, name and what helps choose (columns, photo, easy for
  hiring software to read).
- Main action: opened from a document, Use on a template; opened alone, Open my CVs in the
  header, since a look is chosen from a document.

### `/jobs/:id/documents/:kind`

- Jobs: read the CV or letter written for a posting; change it by hand or through the chat.
- Key information: the version shown and whether it is the latest, which is the one an
  application sends.
- Main action: Download PDF, first in the header.
- Layout: a line under the title says the latest version is the one an application sends.

### `/jobs/:id/interview`

- Jobs: get ready for an interview at this posting; practise answering.
- Key information: how many questions to expect, gaps, stories and questions to ask, at a glance.
- Main action: Start practice, which now opens the side rail and comes first on a phone (it was
  last, under the Debrief).
- Layout: a line on what the page is for; four key figures; then the questions, the gaps, the
  stories, the questions to ask and the Debrief as before.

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

## UI9: the app takes the whole window

Issue #948. Depends on: UI1 (#932), UI7 (#938), UI8 (#939), merged. Branch `ui/UI9-full-window`.
The owner's words, 2026-11-30, looking at the live app: "pourquoi le design ne prend pas toute la
place de l'écran ? corrige et déploie". Presentation only.

- The dark frame of the shell, of the onboarding wizard (`WizardFrame`) and of the pages before
  sign in (`PanelFrame`) fills the window at every width: no outer margin, no max width, no
  rounded outer corners, `min-h-dvh`. The sidebar (and the wizard's column) is sticky at the
  window's height less the frame's 12 px padding. The white panel, its rounded corners and the 12
  px gap are unchanged, and so is the phone layout.
- `Page` no longer caps its width (was 1,440 px): the pages use the panel's full width. Running
  text keeps its own cap where it already had one (`max-w-prose` on the page header's line, the
  posting's description and assessment, the notes, the settings frame's 3xl column); no page's
  text block needed a new cap.

## UI11: Search settings, Admin and Fill my profile in the new hierarchy

Issue #953. Depends on: UI1 (#932), UI7 (#938), UI9 (#948), merged. Branch
`ui/UI11-settings-admin-fill`. UI6 and UI7 gave these pages UI1's look and left their layout; this
task ranks what is on them. Presentation only: no api change, every button does what it did, no
feature removed, no new confirmation step. No e2e selector changes: the headings, regions,
tables and buttons the journeys find keep their names (Admin, Users keeps exactly two h2,
Accounts then Invites, which `users.spec.ts` and `users-section.test.tsx` hold).

### `/settings/search`

- Jobs: tell the search what to look for and where; see at once what it uses now.
- Key information, first: "Your search at a glance", four key figures read from the saved
  profile (never the unsaved typing): the job titles (how many, the first ones named), the places
  (how many, or Anywhere), the minimum fit, the automatic search (On or Off, and when).
- Main action: each form's Save, which floats at the foot of the window while there are unsaved
  changes (unchanged).
- Secondary: the history of the settings in the header; the sections stay in the order the form
  saves them.

### `/admin/users`

- Jobs: let someone in (an invite or a reset link); see who can sign in.
- Key information, first: three key figures, Accounts (how many, how many disabled when every
  account is listed), Admins (the active admins), Open links (the links still active, counted on
  the newest page of links, and said so when there are more).
- Main action: Invite someone, moved from the Invites section to the page header, first.
- Secondary: an account's actions stay in its menu; the accounts stay above the invites.

### `/admin/agents`

- Jobs: see how the agents run; open one to read or change it.
- Key information, first: four key figures (Agents, Categories, Running a saved version, Code
  changed since a save), then a row of links to each category with its count, so a category is
  one click away on a long page.
- Main action: open an agent (its name in its table).
- Secondary: each category's workflow stays drawn above its table.

### `/admin/agents/:name`

- Jobs: know how this agent runs; change its editable parts and save them as a version.
- Key information, first: what the code changed since a save (unchanged), then four key figures:
  the model, the version runs use, the last run (with its status) and the tools it may use.
- Main action: Save as a new version, right after the editable parts.
- Layout: the editable parts first (Identity with the description, System prompt, First message,
  Tools, Model and limits), then Save; then what is read only: Recent runs, Parameters it takes,
  How Claude Code is run for it, History of versions.

### `/profile/fill`

- Jobs: give the agent what to read, start a run, then accept or refuse what it proposes.
- Key information: which step this is, "Step N of 3" over the step's heading, and the steps as
  three cards with the open one in the accent; the documents beside the step.
- Main action: the step's own (Choose files, Start, Accept), unchanged.

## UI10: wide screens and the follow ups of the redesign

Issue #952. Depends on: UI1 to UI9, merged. Branch `ui/UI10-wide-and-follow-ups`. The owner's
words, 2026-11-30: "oui corrige tout maintenant". Presentation only, except the two reads below.

- Jobs: the List's two panes take the height the panel leaves (`Page`, `PageTabs`, `PageBody` and
  `JobsFrame` gain `fill`; the shell's `main` is a column), 24 rem at least, so the page fits the
  window at 1440, 1920 and 2560 px with each pane scrolling inside; was `100dvh - 6rem`.
- The wizard: the header and the step sit in a centred 80 rem block; from a 64 rem wide panel the
  step card (56 rem) has a side card, "Up next" (the next step and what it is for, the steps left;
  "Last step" says what Start does).
- The Overview: "What needs you" runs in two columns from a 56 rem wide card.
- The bar chart's tooltip rides in the margin above the bars (`position y`), clear of a neighbour.
- Discover on a phone: the card's height follows the window (`clamp(20rem, 100dvh - 32rem, 27rem)`),
  Pass and Like are 4 rem, and the "After a Like" strip is compact, so the card, Pass, Like and the
  strip share the first view of a 390 by 844 px phone. The card's Matches and Gap rows are clipped
  there (More and Why it fits hold them).
- Applications sent: the total is the postings whose newest application was sent (the Jobs
  list's count); its change counts postings too, by their newest application among the 200
  newest (`sentToday`), so the change never exceeds the figure. Two sends to one posting count once.
- Apply: `useApplyOffer` (features/apply/hooks) holds the conditions shared by the Jobs list's
  rows and the Overview's best matches: an application under way, LinkedIn allowed, the text of a
  posting seen only in a list, the apply settings and applications read.
- A test reads Discover's `GET /api/jobs/{id}` and counts one per card on top.

## UI12: the page scrolls inside the white panel

Issue #960. Depends on: UI9 (#948), UI10 (#952), merged. Branch `ui/UI12-scroll-inside-the-panel`.
The owner's words, 2026-12-01, on the live app: "on devrait voir la partie blanche de la page avec
un padding bottom et le fond noir comme au top mais là le scroll est en dehors de cette partie
blanche. mets le scroll à l'intérieur". Presentation only.

- From `sm` up, the dark frame of the shell, of the wizard (`WizardFrame`) and of the pages before
  sign in (`PanelFrame`) is the window's height exactly (`h-dvh`): the window never scrolls, the
  dark frame shows 12 px under the white panel as above it, the panel keeps its four rounded
  corners, and the sidebar (the wizard's column) stays in place, scrolling on its own when taller.
- The panel is `ScrollPanel` (components/blocks): it scrolls the page (`relative overflow-y-auto`,
  so absolute `sr-only` text stays inside it), opens a new path at its top, and on Back returns to
  where that path was left, as the router's `ScrollRestoration` does for the window; a change of
  the query keeps the position; the panel and the focus stay across pages. `useScrollPanel`
  (hooks) gives a page the panel, or `null` on a phone.
- Jobs: below 1024 px and from `sm`, the list alone follows the panel (`PanelList`); a phone keeps
  the window's list. Sticky bars (the bulk bar, the save bars, the wizard's bar), the skip link
  and `scrollIntoView` work inside the panel unchanged.
- A phone keeps the window's scroll, its sticky header and bottom tab bar, unchanged.
- Journeys: the full page evidence shots of `makeShots` put the panel back in the flow while they
  capture, and its sideways check reads the panel too.

## UI13: one Settings place for the account, the search and applying

Issue #1004. Depends on: none. Branch `ui/UI13-one-settings`. The owner's words, 2026-12-14: "je
ne comprend pas bien la différence en settings profile, account et settings, il faut peut être
regroupé". It changes the navigation defaults of UI1 and UI2 (docs/decisions.md, UI: the new
look). Navigation and placement only: no setting removed or changed in meaning, no restyle.

- Settings, one page with tabs, each at its own address (`SettingsFrame`,
  components/shared/profile): Search (`/settings/search`), Applying (`/settings/applications`),
  Account (`/settings/account`), and Admin for an admin (`/admin/users`, `/admin/agents`, its
  Users and Agents tabs under it; the tab is open on every admin page). Each tab says in one line
  what it is for, under the tabs; the open tab's own actions stay in the header (History on
  Search, the setup wizard on Account, Invite someone on Users).
- Former addresses: `/settings` opens Search; `/account` opens Account with its query and hash
  (`MovedTo`, app/), so the Gmail callback (`/account?gmail=`), `/account#adzuna-key`,
  `/account?profile_site=` and every in-app link to `/account` land on the tab. `/settings/search`
  and `/settings/applications` are the tabs' own addresses.
- The Profile stays what the person is (CVs, experience, about you with the skills, contact). Its
  former Matching tab already leads to About you's skills: the skills are who the person is, so
  nothing of it moves to Settings.
- Navigation: the sidebar's second group, You, holds Profile and Settings (current on every
  Settings tab, Admin included); the account menu holds Settings (Profile too on a phone), no
  longer Account or Admin; the phone's tab bar is unchanged.
- Words: the tab Applications is now Applying, as the sidebar named it, and the sentences that
  name it say "Settings, Applying" (api/app/apply/caps.py, features/apply/helpers/apply-state.ts).

## UI15: never two links that open the same thing

Issue #1011. Depends on: UI13 (#1009), merged. Branch `ui/UI15-no-duplicate-links`. The owner's
words, 2026-12-14: "jamais 2 liens qui ouvrent la même chose, garde en qu'un sur les deux". The
rule is in docs/decisions.md (UI: the new look) and web/ARCHITECTURE.md (How a page is built). What
is shown changes, not sizes.

- The frame: the account menu holds Profile and Settings on a phone only (the sidebar holds them
  from `sm`); the app's mark is no link in the signed in frame, Overview in the navigation is the
  way home (the pages before sign in keep their mark's link home).
- The breadcrumb is the way up: an empty state or a "no longer exists" state under it has no
  button to the same page (a run, an agent, a CV, a posting's document, the completion of a
  profile on a site, Insights).
- Cards: a queue card's title opens the posting, so it has no "Open the posting" button; while it
  offers "Check what the assistant filled and confirm", that button opens the posting and the
  title is text. A Jobs list row with an application under way says where it stands, as text: the
  row opens the posting. The posting open beside the list (from 1024 px) has its title as text:
  the pane's Open full page leads there. A best match under way says so in a pill beside Open.
- The Overview: the key figures lead to the Jobs list (open to apply) and to Applications; the
  cards under them have no See all to the same lists, a line says how many more there are. Find
  jobs is the empty Searches card's; the empty Best matches card has no second one.
- A run's page: with a reason, the reason's Open the posting leads to the posting and the
  summary's About is text. Settings, Applying names the Search tab instead of linking to it.
- A posting's wait links: while documents wait, each destination is linked once on the page. The
  application's status keeps "Open your account" when it shows, else the CV row does; the letter
  row never repeats a link the CV row shows (it keeps its sentence); the no experience line's
  "Open your CVs" wins over the rows', else the CV row shows it.

## UI14: a denser app, less scrolling

Issue #1005. Depends on: none. Branch `ui/UI14-denser`. The owner's words, 2026-12-14: "il y a
beaucoup trop de scroll dans l'appli, surement la typo qui est trop grand ou que les composants
prennent trop de place". Scale and space only: the colours, Outfit and the frame of #931 stay, and
nothing is cut or hidden.

- Type (`web/src/index.css`): body text 14 px from `sm` up, 15 px on a phone; a field keeps 16 px
  on a phone (Safari zooms into a smaller one). Tighter line heights for UI text: `text-sm` 14 / 18,
  `text-base` 16 / 22, `text-lg` 18 / 24, `text-xl` 20 / 26; running text with its own leading (a
  posting's description) is unchanged.
- Headings one step smaller: the page title 24 px (was 30), the h2 of a `Section` and of a
  `TitledCard` 16 px (was 18), a key figure 28 px (was 32), the header's line 14 px.
- Space one step smaller in the shared components: `Card` and `TitledCard` pad 16 px (was 20),
  `Page` and `PageBody` 16 to 20 px between parts (was 24 to 32), `Section`, `PageTabs`, `Tabs`,
  `FieldSet` and `FieldGroup` gaps, `Item` rows, the accordion's rows, `EmptyState` and `Empty`
  (32 px of padding, was 48), `LoadingCard`, `KeyFigure`, `Facts`; `BarChart` 208 px high (was
  256).
- Controls: buttons, icon buttons, fields, selects, input groups and toggles are 36 px high from
  `sm` up (was 40; `lg` 40, was 44); on a phone they keep 40 px (44 for `lg`), the touch target.
  Focus rings and contrast are unchanged.
- The shell: the panel's header 56 px (was 72), the phone's header 56 px (was 64), the page's
  padding and the footer smaller.
- Pages that set their own large sizes follow: the Overview's buttons take the default size (were
  44 px), its rows and lists are tighter; the gaps of a posting, the Profile's cards and forms,
  Account, the application settings, the queue's card, Insights, Fill my profile and the shared
  document views are one step smaller; Discover's stage pads less.
- Storybook, Foundations, Typography and Spacing state the new scale.
- Heights before and after at 1440 by 900 and 390 by 844, from the Pages stories, are in the pull
  request.

## UI16: a third less scrolling, page by page

Issue #1019. Depends on: none. Branch `ui/UI16-third-less-scroll`. The second slice of UI14
(#1005): the scale alone gave 10 to 25 % less height on a wide screen, the goal is about a third
on the long pages. Layout only: no behaviour, nothing hidden or cut, phone fields 16 px, touch
targets 40 px.

- Settings: a settings card holds its own name, purpose and actions at its top (was a column
  beside it), and the cards flow in two columns from `xl` up (`SettingsColumns`,
  components/shared/profile/settings-frame.tsx), each card whole, read down the first column then
  the second. Search: Titles and places spans the width with its four lists two a row; the
  shortlist's fit and age window side by side; the preferences' two selects side by side; the pay
  fields From, To and Currency on one row on a phone. Applying: its cards in the two columns, the
  fit thresholds two a row from 28rem. Account: its three groups flow through the two columns.
- A posting: the assessments, the dates and sources and Still open leave the rail for the main
  column, under the files, in two columns on a wide screen; the rail keeps the application, the
  documents, the status and fit and the interview.
- Key figures (Overview, Settings, Applying): 24 px value and tighter padding on a phone.
- Heights before and after at 1440 by 900 and 390 by 844, from the Pages stories, are in the pull
  request.

## UI17: notifications stay 3 seconds, with a close cross

Issue #1024. Depends on: none. Branch `ui/UI17-toasts-3s-close`. The owner, 2026-12-17: every
notification stays 3 seconds and has a cross that closes it.

- One duration for every toast: `TOAST_MS` (3000 ms), the Toaster's default
  (components/ui/sonner.tsx); no call passes its own (the like, pass, swipe, bulk status, silent
  close, ask and run end toasts lost theirs). Sonner's pause stays: while hovered, pressed or
  reached with Alt+T.
- `closeButton` on the Toaster, named "Close the notification", drawn with the tokens, 24 px with
  a 40 px touch target.
- What a toast offered stays reachable once it is gone: a swipe's undo in Undo last, a Pass, a
  bulk status or a silent close through the posting's Status, an ask on the posting's page and in
  Applications, a run's end on Activity. No confirmation step is added.

## UI22: no page scrolls, checked on every route

Issue #1043. The owner's rule of 2026-12-26 (docs/decisions.md, UI): `web/e2e/screen-fit-routes.spec.ts`
opens a story of every route of `routes.tsx` at 1280 by 720 and 1512 by 778 and fails when the
panel or the window could scroll, or a box runs under the shell's footer. The Applications tabs
show their counts.

## UI23: journeys red on main

Issue #1050. The jobs, map, opportunities, documents and apply A10 and A11 journeys made green
again on main.

## UI24: the Map fits at 1512 by 778

Issue #1052. The Map under the setup reminder and a search in progress takes the height left, its
pin legend at the foot of the places, without scrolling the panel.

## UI25: a fill page scrolls the panel instead of running under the footer

Issue #1054. A fill page never shrinks below the floors of its blocks; what stands above the Jobs
panes is one row on a window that fits the screen.

## UI26: Jobs and Applications, a compact top and the important parts at full height

Issue #1056. The owner, 2026-12-28 (docs/decisions.md, UI): the exception to UI22 for these two
pages.

- Jobs: the title, the count and the actions on one row; List and Map, the search, Filters and
  the active filter chips on one row; the status toggles on one row. At most 200 px from the
  panel's top to the list at 1280 by 720 and 1512 by 778, filters set or not.
- Applications: the title, its sentence and the settings on one row; the key figures and Full
  auto today (one line, its Details folded) on one row; then the tabs. At most 200 px to the tab
  panel, Full auto on or off.
- On a window that fits the screen, the list and the posting, and the tabs with the cards, are as
  tall as the panel down to its footer (`TALL`); the panel scrolls by the top and no more, and a
  wheel over them scrolls the panel first. The Map keeps fitting without a scroll.

## UI27: jobapp is an installable app (PWA)

Issue #1065. The owner, 2026-12-31 (docs/decisions.md, UI): a complete progressive web app.

- `web/pwa/service-worker.ts`, compiled to `/sw.js` by `web/pwa/precache-plugin.ts`: keeps the
  app's own files only, never an answer of /api nor an address a person opened. A page load goes
  to the network first and the kept page opens without it (offline, a 5xx, or no answer in 4
  seconds); hashed files come from the device; the files of the version that was active before stay
  (noted on the device, so a rollback does not lose them).
- `web/src/lib/pwa.ts` and `src/hooks/use-pwa.ts`: registration, the browser's offer to install,
  the newest version. `src/app/app-notices.tsx` says offline and offers to reload; it never
  reloads by itself.
- `src/app/page-failed.tsx`, the error page of the root route: a page whose own code is gone from
  the server reloads, once a minute at most and not offline; any other failure is said, with a
  Reload button. A lazy part of a page fails in its place (`LazyPart`) and never reloads the page.
- An action asked offline fails at once (`networkMode: "always"` for mutations): none waits to be
  sent later.
- Settings, Account, On this device: Install, or the steps where the browser makes no offer.
- The manifest, the icons, the launch images and the screenshots (`web/pwa/images.mjs` draws
  them, the screenshots from Storybook's invented data).
- The dark frame (`frame-inset`), the wizard's bar, sheets, drawers, toasts and the enlarged
  screenshot keep clear of notches and home indicators; a phone's status bar follows the theme.
- Tests: `web/e2e/pwa.spec.ts` (group `pwa`, no stack), `web/e2e/screen-fit-insets.spec.ts`,
  `web/src/app/test/pwa.test.tsx` and `web/src/components/test/lazy-parts.test.tsx`.

Not built: reading saved data offline (it would put postings and CVs on the device), receiving a
shared link (share target). Push notifications are UI28.

## UI28: notifications, even with the app closed

Issues #1070 and #1071 (the server half). The owner, 2027-01-01 (docs/decisions.md, UI): the whole notification system.

- `api/app/notifications/`: no code that applies, searches or writes knows of it. The worker's
  cron `cron:notifications` (every 10 seconds) reads what the app's own rows say (`watch.py`), marks
  what it tells (`push_told`, each event once per person), puts one message per device in the
  outbox (`push_messages`) and sends it (`tick.py`, `webpush.py`: Web Push, RFC 8291 and 8292, with
  the `cryptography` package the api already has, no new dependency and no paid service).
- What is told, each kind with its switch: an application that needs the person (urgent, worth an
  hour; more than two found at once are one notification), an application that ended, a job search
  that ended (a scheduled one without a new posting stays silent), something the person asked for
  that is ready, the follow ups due today (once, from 9:00 by the person's clock). What already
  waited when the person turned them on is not told.
- A message names a job title and a company, never an answer, a mail, a document or an error.
- The server's key pair is made by the worker and kept in the database, its private half encrypted
  with CREDENTIALS_KEY (`python -m app.agents.cli rotate` covers it): no setting to add.
- A device belongs to the session that turned it on: signing out, an expired session or a disabled
  account end its notifications. An address is accepted only on the push services of the browsers
  (Google, Mozilla, Apple, Microsoft), and never logged or sent back.
- The browser's side: `web/pwa/service-worker.ts`, `web/src/lib/push.ts`, the Notifications card of
  Settings, Account, On this device. See web/ARCHITECTURE.md, The installed app.
- Tests: `api/tests/notifications/`, `web/src/features/account/test/notifications-card.test.tsx`,
  `web/e2e/pwa.spec.ts`. None reaches a push service.

Not built: a notification for a new mail (the server has no Google sign in configured), hours of
silence (the device has its own), a count on the app's icon.

## UI29: the buttons of a tall confirmation are in view from the start

Issue #1074. `AlertDialogFooter` stays at the bottom of its panel (`sticky`), over the text, which
fades under it: on a phone held sideways the focus started on Cancel ("Not yet") out of view. A
confirmation that fits looks as before. Checked by `web/e2e/screen-fit-insets.spec.ts`.
