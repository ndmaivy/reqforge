# Gap 2 Manual E2E — preserved PostgreSQL TEST

> Cập nhật 10/11/2026: PostgreSQL TEST đã xác thực và môi trường tích hợp Gap 2 + Gap 6 mới đã provision tại revision 0013, với 194 PostgreSQL regression tests PASS. Xem [hướng dẫn tích hợp hiện tại](gap2_gap6_manual_e2e_environment.md). Các trạng thái BLOCKED/Paused bên dưới là kết quả tại thời điểm milestone cũ; database/runner Gap 2 cũ không bị thay đổi.


## Current preparation status

On 2026-11-09 Docker reported **Docker Desktop is manually paused**. Container
inspection could not succeed. No database connection, database creation or migration
was performed. Database existence, revision and table count remain **unverified**.
Resume Docker Desktop through its Dashboard before retrying the guarded commands.
Do not interpret a prepared script or offline test PASS as a provisioned environment.

The tools below are opt-in and are never imported by normal startup or test fixtures.
No seed runs at startup. Data setup is performed by a human through normal UI/API
actions, preserving backend authorization, validation, locks, leases and provenance.

## Safety and provisioning

Only `reqforge-gap5a-pgtest`, official PostgreSQL 16, bound exclusively at
`127.0.0.1:55432 -> 5432/tcp`, with no persistent/bind mounts (tmpfs allowed).
Only database `reqforge_gap2c_manual_test`. Never use API disposable databases,
production, port 5432 or the old Manual TEST on 55433 for these steps.

`manual_e2e.database provision-new` verifies Docker/container before any SQL,
checks the TEST maintenance connection and `pg_database`, and creates the target
only if absent. Only a target created by that invocation and still empty may be
migrated to `20261109_0012`. If it already exists, only read-only verification is
attempted; no migration, overwrite or reset. A failed migration leaves the database
in place and stops; do not retry with a reset. Inspect the error separately.

The runner requires `postgresql+psycopg`, exact loopback host/port/database and no
libpq URL query overrides. It rejects any `REQFORGE_ALLOW_TEST_DB_CLEANUP` variable,
even an empty value. The manual database is not in the API cleanup allowlist.

Terminal 1, after resuming Docker Desktop (start the **named TEST container only**
if it is stopped; do not use production Docker Compose):

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
unset TEST_DATABASE_URL REQFORGE_ALLOW_TEST_DB_CLEANUP
python3 -m manual_e2e.database inspect
```

If the TEST container is stopped, first inspect its safe metadata, verify its
image/ports/mounts, then use `docker start reqforge-gap5a-pgtest` and rerun `inspect`.
If Docker is paused/unreachable or metadata is wrong, STOP. Do not run SQL commands.

After successful inspection, get the TEST role using a local socket **read** inside
that verified container; this does not request or print any password:

```sh
TEST_DB_USER="$(docker exec reqforge-gap5a-pgtest sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d postgres -Atqc "SELECT current_user"')"
export PGUSER="$TEST_DB_USER"
export DATABASE_URL="$(python3 -c 'import os, urllib.parse; print("postgresql+psycopg://" + urllib.parse.quote(os.environ["PGUSER"], safe="") + "@127.0.0.1:55432/reqforge_gap2c_manual_test")')"
python3 -m manual_e2e.database provision-new
python3 -m manual_e2e.database verify
```

If host authentication needs a password, supply the **TEST** password privately in
that terminal, never in source, chat or shell history. In zsh:

```sh
read -s 'PGPASSWORD?PostgreSQL TEST password: '
export PGPASSWORD
```

Do not read production `.env` credentials or assume TEST and production passwords
are equal. Authentication failure must stop setup. The tools do not read `.env`,
print connection strings/passwords, drop databases, truncate tables or run pytest.

Successful verification prints actual `current_database()`, TEST role, PostgreSQL
major version, Alembic revision and table count. It checks all ORM tables exist.
There is no claim of passing `alembic check`; existing unrelated drift is untouched.

## Backend and frontend terminals

Terminal 2: use the **same verified DATABASE_URL/PGUSER and optional PGPASSWORD** as
Terminal 1, entered locally without displaying passwords. Do not source production
`.env`. Then:

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
unset TEST_DATABASE_URL REQFORGE_ALLOW_TEST_DB_CLEANUP
python3 -m manual_e2e.database verify
python3 -m manual_e2e.server
```

The dedicated server verifies the actual database/schema/revision before starting
the real FastAPI lifespan/analysis worker; listens only on **127.0.0.1:18000**; uses
stub configuration and the controlled AI fixture; forces current default matching
policy values unchanged. Existing `.env` is not loaded. Normal `app.main`, AI
provider selection and business code files are not modified. The fixture is injected
only in this TEST process; no real provider can be selected here.

Startup prints the verified database identity. Read-only readiness:
`curl --fail http://127.0.0.1:18000/ready`; docs: `http://127.0.0.1:18000/docs`.
Readiness alone does not prove database identity; keep the preflight/startup evidence.
JWT signing secret is ephemeral and never printed: after restarting this TEST
backend, sign in again. Existing users/data remain in PostgreSQL.

Terminal 3:

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/frontend'
VITE_API_BASE_URL='http://127.0.0.1:18000' npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

- Register: `http://127.0.0.1:5174/register`.
- Login: `http://127.0.0.1:5174/login`.
- In DevTools Network, API requests must go to **127.0.0.1:18000**.
- Use browser profiles/private windows so TEST login does not replace another
  session. Register e.g. `gap2.owner@example.test`, `gap2.editor@example.test`,
  `gap2.viewer@example.test` with passwords chosen privately by the tester.
- As project owner, add registered editor/viewer through Project Settings/Members
  using the real membership API. No account is fabricated/seeded by this preparation.

## Built-in stub versus controlled fixture

`StubAIClient.analyze_feedback()` always proposes `matched_existing_need_id=null`,
confidence 0.7, and creates English wrapper descriptions. It has no semantic
matching intelligence. With a backend MATCH it therefore produces disagreement,
not a guaranteed auto-link. It can exercise NEW → ANALYZED, uncertain review,
no-existing-Need creation and normal BA resolution.

The opt-in `ManualMatchingAI` only scripts AI output for the exact project names
below. It chooses an existing login Need by **snapshot title**, ordered by UUID,
and deliberately selects/omits it according to the scenario. It never computes or
changes matching scores, thresholds, rankings, vetoes or final decisions. The real
pipeline verifies all outputs and persists all proposals/links. Runs are tagged
`model=gap2c-controlled-fixture-v1`; confidence 0.6/null is **synthetic fixture data**,
not observed/calibrated AI confidence. Other project names fall back to the ordinary
stub. Keep project names unchanged until their analyses complete.

## Data setup entirely through normal workflow

Create one fresh project per scenario; no SQL inserts/updates. For each project,
first add Feedback **`Đăng nhập Google.`** and analyze it alone. With no existing
Need this bootstraps one Candidate through the real pipeline. Its title is
`Đăng nhập Google.` and description `Người dùng cần đăng nhập Google.`. Do not
Confirm it until testing requires that; Candidate is already matching eligible.

Then add/analyze the second Feedback as follows:

| Exact project name | Second Feedback | Expected backend/pipeline outcome |
| --- | --- | --- |
| `[GAP2C:MATCH]` | `Tôi muốn đăng nhập Google.` | Backend MATCH and scripted LLM agreement → APPLIED/LINK_EXISTING |
| `[GAP2C:UNKNOWN]` | `Google` | UNKNOWN action → NEEDS_REVIEW/PENDING_REVIEW; AI confidence null |
| `[GAP2C:VETO]` | `Tôi muốn xóa liên kết Google.` | Different action veto; scripted LLM match rejected → PENDING_REVIEW |
| `[GAP2C:DISAGREE]` | `Tôi muốn đăng nhập Google.` | Backend MATCH but scripted LLM proposes no existing ID → PENDING_REVIEW |
| `[GAP2C:NO_MATCH]` | `Xuất lịch sử uống thuốc.` | Different object/action; LLM proposes new Need → NO_MATCH/APPLIED/CREATE_NEW |

For **near-tie**, create `[GAP2C:NEAR_TIE]`, bootstrap as above, then:

1. Add/analyze `Cho phép đăng nhập Google.`. Fixture deliberately omits existing ID;
   backend MATCH disagrees → pending proposal.
2. BA explicitly chooses CREATE_NEW with exactly the same login title/description,
   and records a note that this is a controlled duplicate for near-tie testing.
   This is an allowed, auditable BA action, not a direct DB insertion or disabled guard.
3. Add/analyze `Tôi muốn đăng nhập Google.`. Two distinct Needs now have equal score;
   expect `top_candidates_too_close` and PENDING_REVIEW. Do not use this deliberate
   duplicate setup as a recommended production workflow.

For **pagination**, create `[GAP2C:PAGINATION]`, bootstrap, then add 21 separate
Feedback records with content `Google` (different notes/sources if useful). Analyze
in batches of at most 10 through normal UI. Every item is unresolved UNKNOWN;
expect at least two queue pages. Keep the default analysis rate limit; wait if 429
occurs, do not disable guards. Repeated text records are explicit test inputs.

### Legacy / missing matching score

A new database cannot contain authentic pre-Gap-2 history. No tool fabricates
historical runs or removes immutable score/snapshot fields. An initial analysis
with **no existing Need** legitimately has a null matching score, because no pair
was scored; inspect it under Applied/All to verify N/A. It is **not legacy data**.
The historical-empty-snapshot rendering case remains covered by isolated frontend
mock tests (`legacy matching data...`). Real historical E2E needs a separately
approved, anonymized historical fixture/import; it is not prepared by bypassing
backend constraints.

## Browser E2E checklist and observable assertions

1. Analyze the scenario Feedback; compare completion `matching_summary` with queue
   and actual proposal detail. ANALYZED can still have PENDING_REVIEW.
2. Open Matching Review via exact proposal link, sidebar and source run history.
   Inspect backend score, component scores, ranking, veto/uncertainty, policy and
   version; AI confidence is separately labelled. Thresholds remain experimental.
3. On `[GAP2C:DISAGREE]`, choose LINK_EXISTING to the login Candidate with a note,
   inspect confirmation and save. Exactly one link; Need lifecycle unchanged.
4. On `[GAP2C:UNKNOWN]`, choose CREATE_NEW, edit title/description, add a note and
   save. Candidate appears in User Needs; no automatic Confirm/Reject/history event.
5. On `[GAP2C:VETO]`, attempt linking the contradictory login Need: server must 409.
   After readback, explicitly choose NO_NEED if appropriate for this test. No auto
   fallback, silent link or status change. All decisions are synthetic test judgments.
6. Refresh Feedback/Need detail: actual links/source counts/new evidence must agree.
   Original matching snapshot and run remain unchanged after BA resolution.
7. Viewer sees list/detail but no resolve form; direct write with viewer token must
   403. Never copy real tokens into a report or command history.
8. With a fresh pending proposal open in owner/editor profiles, both attempt resolve.
   Only one saves; loser gets 409, refetches final state, cannot resolve again.
9. Test query filters, paging, copied deep links, refresh, Back/Forward, project switch
   and a proposal outside the visible queue page. Repeated refresh must not POST.
10. Confirm a created Candidate separately, inspect Gap 5 Review History, generate a
    Requirement, Validate, Approve → Reopen → Revalidate → Approve. Check confidence
    snapshots, generation/validation provenance and statistics; grouping resolution
    itself is not a lifecycle review event.
11. Gap 1 regression: create a separate NEW feedback before Requirement Validation;
    inspect validation candidate/evidence API snapshots and feedback status. The
    inherited stub validation labels **all evidence IRRELEVANT**, so the independent
    SUPPORTS/CONTRADICTS UI section can legitimately be empty. This fixture does not
    prove semantic evidence classification. Do not equate empty UI with no retrieval.
12. Test long text, keyboard confirmation, VI/EN, narrow/desktop widths, loading,
    failed reads and uncertain resolve response/retry. Capture screenshots and API
    response IDs without secrets.

## Offline checks already available

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
python3 -m unittest manual_e2e.test_fixture -v
ruff check manual_e2e
git diff --check
```

These use pure matching functions, fake connections/mocked Docker and do not invoke
pytest fixtures, AI providers or any database. All semantic-quality conclusions,
provider variability and paid-provider E2E remain separate, explicitly approved work.
