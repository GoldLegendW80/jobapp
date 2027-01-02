# web/ architecture

The web app of jobapp: React 18, TypeScript, Vite, Tailwind v4, shadcn (Radix), TanStack Query,
React Router 7. This page is the map: where a file goes, what it may import, and why.

## Three rules

1. **A page is a composition of components, with its data fetched through the api.** A page file
   lays out components; the data comes from hooks of a feature's `api/` folder.
2. **A component used by two pages or more lives in `src/components/shared/`**, in the folder of
   the feature whose data it shows. A component used by one page lives in that page's feature.
3. **All fetching lives in `api/`.** Requests, query keys, response schemas, every `useQuery` or
   `useMutation` hook and every read or write of the query cache sit in a feature's `api/` folder,
   and nowhere else. A component calls a hook, never a request.

## The folders

```
src/
  app/                    the application
    main.tsx              entry point (index.html loads it), the query client
    app.tsx               the router
    routes.tsx            every route; each page is loaded on demand (React.lazy)
    root-layout.tsx       what every page shares: session, tooltips, toasts, scroll
    layouts/              the signed in frame: dark frame, sidebar, header, theme, user menu, phone tab bar;
                          on a wide screen the frame fills the window and its white panel (ScrollPanel,
                          components/blocks) holds the page, which fits it (A page fits the screen);
                          on a phone the window scrolls
    test/                 the tests of app/
  components/
    ui/                   shadcn primitives, restyled by the design system
    blocks/               generic compositions: PageHeader, PillNav, Brand, LoadingCard, ...
    shared/<feature>/     components used by two pages or more, by the feature that owns their
                          data: shared/jobs/ (fit badge, the posting), shared/apply/ (Apply), ...
    stories/              the stories of ui/, blocks/ and shared/
    test/                 the tests of ui/, blocks/ and shared/
  features/<feature>/     one folder per product area: jobs, apply, profile, documents, ...
    api/                  requests, query keys, schemas (zod) and the hooks that fetch:
                          use-jobs.ts, use-application.ts, ...
    assets/               files a page imports: Discover's built Rive scenes (discover.riv)
    components/           the components of this feature's pages, each used by one page
    helpers/              pure functions, no React: labels, formatting, parsing, rules
    hooks/                React hooks that fetch nothing: UI state, keyboard, media
    pages/                route components: compositions of components and api hooks
    stories/              Storybook: a page's stories are its user stories
    test/                 Vitest: the tests of this feature's files
  hooks/                  hooks shared by many features (media queries, the page title)
  lib/                    shared, React free: the HTTP client, cn(), formats, the app's words
  design-system/          Storybook only: foundations, patterns, fixtures, story helpers
  test/                   test support: the fake api (MSW), fixtures, render helpers, setup
  index.css               the design tokens (Storybook, Foundations)
pwa/                      the installed app: the service worker, the plugin that writes it to /sw.js, and
                          images.mjs, which draws the icons, launch images and screenshots of public/
rive/<scene>/             Rive sources (RML), built with the Rive CLI into a feature's assets/:
                          `rive rive/discover --once` (no Luau scripts: web runtimes refuse them unsigned)
```

A feature may have no `pages/` (mail, browser): its data is shown by other features' pages
through its `api/` and its shared components.

## What may import what

`eslint.config.js` enforces this table (`no-restricted-imports`); tests and stories are exempt.

| Folder                                  | May import                                               | Never                                           |
| --------------------------------------- | -------------------------------------------------------- | ----------------------------------------------- |
| `lib/`, `hooks/`                        | each other, packages                                     | components, features, app                       |
| `components/ui/`, `components/blocks/`  | `lib/`, `hooks/`                                         | shared components, features, app                |
| `features/*/api/`, `helpers/`, `hooks/` | `lib/`, `hooks/`, other features' api, helpers and hooks | any component, any page, app                    |
| `components/shared/`                    | the above, and other shared components                   | a feature's own components, pages, app          |
| `features/<f>/components/`              | the above, and `<f>`'s own components                    | another feature's components, pages, app        |
| `features/<f>/pages/`                   | the above, and `<f>`'s own components                    | another feature's components, another page, app |
| `app/`                                  | everything                                               |                                                 |

Outside `api/`, importing `useQuery`, `useMutation`, `useQueryClient` and their siblings from
TanStack Query is an error too: a component that needs data calls a hook of `api/`.

There is no `index.ts` per feature on purpose: a barrel file makes every import load the whole
module (Vercel's `bundle-barrel-imports`).

## Where a new file goes

1. A request, a query key or a hook that fetches: `features/<owner>/api/`.
2. A pure function: `features/<f>/helpers/` (used by one feature) or `lib/` (used by many).
3. A component used by one page: `features/<that page's feature>/components/`.
4. A component used by two pages or more: `components/shared/<owner feature>/`. When a second
   page starts using a feature component, move it there.
5. A new page: `features/<f>/pages/`, a line in `app/routes.tsx` with `lazy()`, and a story file
   in `features/<f>/stories/` whose stories are the page's user stories.
6. Its test in the `test/` folder of the same area, named after the file (`x.tsx`,
   `test/x.test.tsx`); its story in the `stories/` folder beside it.

## How a page is built

Every signed-in page has one structure (Storybook: Patterns, Page structure):

```tsx
<Page>
  <PageHeader trail={[...]} title="..." description="..." actions={...} />
  <PageTabs label="..." tabs={[...]}>          {/* only when the area has several views */}
    <PageBody aside={...}>                      {/* aside: the side rail, when there is one */}
      <Section title="..." description="..." actions={...}>
        <Card>...</Card>                         {/* one surface per section, never nested */}
      </Section>
    </PageBody>
  </PageTabs>
</Page>
```

- **Width:** the page spans the shell (1440 px at most). Text keeps short lines; the width goes to
  columns: a workspace uses it whole, an item puts what accompanies it in the side rail, settings
  use `Section layout="side"` (the group's name on the left, its controls on the right).
- **Views:** List and Map, Search and Applications, Users and Agents are `PageTabs` (shadcn Tabs),
  each at its own address. A page below others has their breadcrumb instead, `trail` in its
  header: the pages above from the top, named as they name themselves ("Jobs", "Profile"), then
  the page itself; a phone shows only the last page above, with an arrow.
- **Actions:** one primary per header and per section, first; two others at most beside it, the
  rest in a menu. Secondary actions are `outline` buttons; `ghost` is for icon buttons and dense
  rows, `link` for a link inside a sentence.
- **One link per destination** (owner, 2026-12-14): two links, buttons or menu entries on screen
  at the same time never open the same page or do the same thing. Keep the one easiest to find: a
  sidebar entry before a menu entry, a whole clickable card or row (or its title) before an inner
  Open button, the header's breadcrumb before an empty state's way back, a tab before a link to
  it. A link and an action that do different things are not two. The account menu holds what the
  sidebar holds only below `sm`, where the sidebar is hidden. The main navigation (sidebar, phone
  tab bar) is the frame: a page may still lead to another area from a sentence or an empty state.
  Awaiting the owner's confirmation: a page's breadcrumb and key figures may also name an area
  that has a sidebar entry (an item page's trail up to its list, the Overview's key figures to
  Jobs and Applications).
- **Item pages:** `PageBody lead` holds what the person must reach first (Your application on a
  posting): it opens the rail on a wide screen and comes before the main column on a phone. Facts
  about the item (dates, figures) are `Facts` of `Fact`s.
- **States:** `LoadError` for what could not be loaded (with Retry, and `reason` when the server's
  own words must not show), `EmptyState` for a view with nothing in it (with the action that fills
  it), skeletons or `LoadingCard` while loading.

## A page fits the screen

Owner, 2026-12-26: on a window of 1280 by 640 or more (the `fit:` variant of `index.css`, and
`useFitsScreen`, kept equal) the white panel of the frame does not scroll, nor the window. The
page takes the height the panel leaves (`Page fill`, `PageTabs fill`), its header, tabs and
actions stay in view, and only its long parts scroll, each in its own block. The panel keeps
`overflow-y-auto` only as a fallback for data longer than the stories, so nothing is cut:
a fill page never shrinks below the floors of its blocks, so what does not fit makes the panel
scroll instead of running under the shell's footer. `e2e/screen-fit-routes.spec.ts` keeps it
unused. What stands above a page's panes (the reminder to finish setting up, a search in
progress) is one row on that size. Below that size the page flows and the panel scrolls it; a phone scrolls the window. Every block
switches at that one size, and every named scrolling region is a tab stop only while it
overflows (`useOverflows`); a `FitPanel` with no name is never one. `e2e/screen-fit-routes.spec.ts` opens a story of every route of `routes.tsx` at
1280 by 720 and 1512 by 778 and fails when the panel or the window could scroll, or when a box
of the page ends below the top of the shell's footer; a new route
needs its story there. Storybook: Foundations, Page layout.

The exception (owner, 2026-12-28, docs/decisions.md): Jobs (its List view) and Applications have a
compact top (`Page compact`, `PageHeader compact`, `PageTabs beside` holding the Jobs search, Filters
and the active filter chips, `KeyFigure compact` and Full auto today on one line saying On or Off, its
sentence and reasons behind Details), and on that size their important part is tall (`TALL` of `fit-area.tsx`: the list and the posting,
`FitTabs tall` in a `FitArea tall`): as tall as the panel down to its footer (`--panel-room`, set
by the shell), so the panel scrolls by the top's height and no more, and a wheel turned down over
it scrolls the panel first (`usePanelScrollsFirst`). `e2e/screen-fit-routes.spec.ts` allows that
scroll on these two routes only, and checks the tall part fills the panel once scrolled.

| Block                | Use it for                                                                                                                                |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `FitPanel`           | the one scrolling block: takes the height its column leaves and scrolls what it holds, out of the flow; Section headings stick at its top |
| `Section fill`       | a Section whose content is a `FitPanel` under its heading and actions (`scrolls={false}` leaves the scrolling to the content)             |
| `PageBody fill`      | a main column and a side rail that each scroll on their own                                                                               |
| `FitArea`, `FitTabs` | the room under the header for figures above panels, and views without an address whose open panel scrolls (`tall`: Applications)          |
| `Parts`              | a long page as a list of parts and the open part, in a `FitPanel`                                                                         |

## How data flows

page or component → hook of `features/<f>/api/` (`useJobs(filters)`) → request function of the
same folder → `lib/api.ts` (the HTTP client: credentials, errors as readable sentences) → the API.
TanStack Query caches every answer by the keys each `api/` file exports; a mutation hook updates
or invalidates the keys it changes. A mutation hook takes the call site's own reactions (a toast,
closing a dialog, a navigation) as `onSuccess`/`onError` and calls them after its cache work, so
they still run when the component that started it has unmounted. No global store: server state lives in the query cache, page
state in the address (filters, the selected posting) or in the component.

## Performance

- Every page is its own chunk (`app/routes.tsx`, `React.lazy`): the first visit downloads the page
  it opens, not the others. Libraries are long cached chunks of their own (`vite.config.ts`).
- No barrel files, no component defined inside another component, long lists virtualized.

## The installed app

The service worker (`pwa/service-worker.ts`) exists in the production build only. It keeps the
app's own files, never an answer of `/api`: do not add one, a device may be shared. A page load asks
the network first, so a deploy shows at once; without an answer the kept page opens, the same for
every address. A page left open is told of a new version (`src/app/app-notices.tsx`) and the person
reloads. The files of the version that was active before stay on the device (the worker notes both
names in the `jobapp-versions` cache), so that page still opens pages it had not opened yet. A page
that cannot be drawn is replaced by `src/app/page-failed.tsx`: it reloads by itself only when the
page's own code is gone from the server, once a minute at most and not offline. A lazy part of a
page goes in a `LazyPart` (`src/components/blocks/lazy-part.tsx`), or its missing code takes the
whole page away. Mutations use `networkMode: "always"`: an action asked offline fails at once instead of
being sent later. The journeys block service workers (their fakes would not be seen through one);
`e2e/pwa.spec.ts` tests it: `ops/agent-test.sh --name <task> --playwright -c e2e/pwa-all.config.ts`.

Notifications (`api/app/notifications/`): the same worker shows what the server sends, even with the
app closed, and a click opens the page in a window already open, without a reload
(`onOpenPage`, `src/lib/pwa.ts`). `src/lib/push.ts` is the browser's side, and
`features/account/api/use-notifications.ts` tells the server again at a visit when the session, the
browser's address or the server's key changed (`useKeepNotificationsOn`). A test never subscribes
at a real push service: `src/test/push.ts` is the browser in the unit tests, and the journeys hand
the worker its message through Chromium's developer tools.

The page covers the whole screen (`viewport-fit=cover`), so what touches an edge of the window
keeps clear of `env(safe-area-inset-*)`: the frame (`frame-inset`), the phone's bars, `Sheet`,
`Drawer` and the toasts do. Something new pinned to an edge does it too, with a line in
`e2e/screen-fit-insets.spec.ts`, which gives Chromium a notch and a home indicator.

## Tests and stories

- Vitest runs `src/**/*.test.{ts,tsx}` against the fake api of `src/test/`.
- `pnpm storybook`: page stories render the real routes with the same fake api
  (`src/design-system/app-at.tsx`), so a page in Storybook is the page of the app. A shared
  component's story wraps it in `withApp` (`src/design-system/with-app.tsx`: a query client and
  a router) and fakes its requests with `server.use`; stories live in
  `src/components/stories/shared/<feature>/`, under Shared in Storybook.
- Agentation (`src/app/dev-feedback.tsx`, development only, also in Storybook): click an element,
  write a note, and it reaches Claude Code through the agentation MCP server on port 4747
  (`claude mcp add --scope local agentation -- npx -y agentation-mcp@1.3.2 server`).
- Playwright journeys in `web/e2e/` run against the real stack.
