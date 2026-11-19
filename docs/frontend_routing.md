# Frontend URL routing

ReqForge uses the existing React Router 7 dependency with `BrowserRouter` at the
React entry point. URL parameters determine the active project, screen and detail
selection. API endpoints and business transitions are unchanged.

## Routes

| URL | Screen |
| --- | --- |
| `/login`, `/register` | Authentication |
| `/dashboard` | Project list |
| `/projects/:projectId/overview` | Project overview |
| `/projects/:projectId/feedback` | Feedback inbox |
| `/projects/:projectId/user-needs` | Need list |
| `/projects/:projectId/user-needs/:needId` | Need list with detail panel |
| `/projects/:projectId/requirements` | Requirement list |
| `/projects/:projectId/requirements/:requirementId` | Requirement detail |
| `/projects/:projectId/analysis` | Analysis |
| `/projects/:projectId/matching-review` | Matching review queue, server filters/pagination |
| `/projects/:projectId/matching-review/:proposalId` | Matching proposal snapshot and BA resolution |
| `/projects/:projectId/reports` | Reports, baselines and review statistics |
| `/projects/:projectId/settings` | Project settings |
| `/feedback/:token` | Existing public feedback form |

`/` and `/projects` redirect to `/dashboard`. `/projects/:projectId` redirects to
that project's overview. Unknown paths and malformed UUIDs show a localized error.
The public-form token route is preserved; private auth tokens/passwords are never
added to URLs.

## Sessions and authorization

The existing localStorage access token is verified through `/auth/me` on startup.
A protected destination is retained in router history state during login; only
known local pathnames are accepted. Network/server errors allow retry without
clearing the token. An expired session redirects to login. Logout clears the token
and replaces the current URL with `/login`.

Direct project URLs load project details through the authenticated API before
rendering workspace data. Detail URLs fetch the item independently of the initial
list page. API responses remain authoritative for membership and write permissions.
Project switches reset workspace component state, preventing stale detail/modal
state from crossing projects. Dashboard quick actions use per-entry navigation
state; ordinary sidebar links do not inherit modal actions.

## Hosting

Vite development serves SPA paths automatically. Static hosting must rewrite
unmatched paths to `/index.html` with HTTP 200 while serving existing assets
normally. `render.yaml` includes this rewrite for the frontend static service.
This configuration has not been deployed by this change. Other hosts need an
equivalent fallback; without it, refresh/deep links can return server 404.

The existing frontend rule `/* -> /index.html` has been checked against
[Render's rewrite documentation](https://render.com/docs/redirects-rewrites).
Render serves existing assets before applying rewrite rules. Keep the catch-all
after any more specific rules. Blueprint sync preserves extra existing rules, so
check the deployed service's Dashboard settings as well as the YAML. No hosting
configuration or production endpoint was changed/queried for this audit.

## Screen loading and bundle audit

Nine screens use `React.lazy`: project overview, feedback, needs, requirements,
analysis, matching review, reports, project settings, and the public feedback form. Login,
registration, project list and navigation stay eager so the initial shell is
interactive immediately. The shared chart code loads only when a chart screen is
visited. Icons are grouped into one shared chunk instead of several tiny chunks.
There is no automatic prefetch of all screens or splitting of individual widgets.

A content-level Suspense boundary leaves the sidebar and breadcrumb mounted while
a screen loads. Resolved modules are cached by React. The error boundary handles
failed chunks with a localized message and a reload action; switching to another
route clears its error. Reload retrieves fresh HTML if a tab still references
chunks from a previous deployment. This does not replace an atomic asset deployment.

Measured from production builds using the same installed dependencies and gzip:

| Measurement | Before | After |
| --- | ---: | ---: |
| Initial static JS graph (entry and static imports) | 938.51 KB | 355.71 KB |
| Initial JS gzip (sum by file) | 254.83 KB | 106.27 KB |
| Largest individual JS chunk | 938.51 KB | 375.63 KB |
| All JS across every route | 938.51 KB | 942.90 KB |

The initial JS graph is about 62.1% smaller (58.3% gzip). The total across all routes
is slightly larger due to chunk boundaries and the loading/error handling. These
numbers exclude CSS/images and are bundle sizes, not measured browser load times.
These measurements predate Gap 2C; they are not a measurement of the matching UI build.
Chart routes fetch their chart chunk in addition to the initial graph. No warning
threshold was increased, and the build has no JS chunk above Vite's 500 KB warning.

Use `npm run build -- --manifest` to inspect `dist/.vite/manifest.json`. To measure
initial JavaScript, start at the `isEntry` record and follow `imports` recursively;
do not include `dynamicImports`. Include all referenced files when publishing.

## Verification

Run from `frontend/`:

```sh
npm test
npm run typecheck
npm run build
```

Tests use Node's built-in test runner; the DOM suite uses jsdom with Vite transforms
and mocked HTTP responses. No backend, database or AI provider is contacted.
Use Node 22.13+ or a current Node 24+ release for these tests. There is currently no
frontend lint script. DOM tests are not full browser/backend E2E tests.

Matching review retains `status`, `page`, `analysis_run_id` and `feedback_id` in
search parameters. Selecting a proposal retains those filters. A copied detail URL
loads its proposal independently of the current list page. Sidebar project switches
use the destination project's list route; the previous proposal ID is not carried
across projects. See [Gap 2C](gap2c_matching_review.md) for the API and E2E checklist.

Before release, check on the target static host: refresh a copied detail URL,
Ctrl/Cmd-click links into a new tab, Back/Forward through detail/list/project routes,
login return navigation, logout/expired sessions, unavailable projects/items, and
the existing Generate/Validate/Confirm/Reject/Approve/Reopen/report-export flows.

## Final release checklist

- Run `npm ci`, tests, typecheck and the production build with the approved API origin.
- Use a frontend preview/staging service connected to an isolated backend TEST;
  frontend mock tests do not establish backend or production permissions.
- Check direct/refresh navigation for every workspace path, both detail paths and
  `/feedback/:token`; existing static assets must return JavaScript/CSS, not HTML.
- Test cold cache/slow network: only the content area shows loading, navigation
  remains usable, and returning to a loaded route needs no new module download.
- Simulate a chunk-load error in DevTools: the localized error and reload action
  should recover after networking is restored; a late chunk must not change routes.
- Check login return navigation, restored/expired sessions, logout, inaccessible
  project/item errors, project switching, breadcrumbs, Back/Forward and new tabs.
- Exercise Feedback analysis, Need review/evidence, Requirement generation,
  Validate/Revalidate/Approve/Reject/Reopen, Review History and report exports.
- Confirm the Render static service uses `frontend`, publishes `dist`, and has
  the intended rewrite rules. Review before deployment; these changes do not deploy.

## Gap 6C content version selectors

Requirement detail now supports `version`, `versions_page`, `from_version` and
`to_version` positive-integer query selectors. They retain read-only snapshot,
comparison and pagination selection through refresh and Back/Forward while the
session is authenticated. No new pathname route or auth redirect whitelist was
added; login return still preserves only the safe pathname. History refresh does
not rebase an open editor's captured If-Match token. See
[Gap 6C](gap6c_requirement_versioning_frontend.md) for contracts, offline evidence
and the integrated Gap 2 + Gap 6 Manual E2E checklist.


## Matching Review drawer

The existing proposal-detail pathname now opens a viewport drawer (full-screen
dialog on mobile). The URL and filter queries remain authoritative; direct URLs,
refresh and Back/Forward work without transient route state. Opening from the queue
records a safe queue origin for Close; a direct-link Close replaces the detail with
the same project's queue/query. Focus/background scroll are restored on close. See
[Matching Review UX](gap2_matching_review_ux.md) for tests and manual checks.
