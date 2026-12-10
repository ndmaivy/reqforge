# Phase 1 — Manual E2E: verifiable documents and citations

Prepared 2026-12-08. **No Browser E2E result is claimed.** No account, Project,
Feedback, Need, Requirement or import batch was created in this Manual database.

## Environment (new, isolated)

| Component | Identity |
|---|---|
| Frontend | http://127.0.0.1:5183/login |
| Backend | http://127.0.0.1:18009 |
| Health/readiness | `/health`, `/ready` |
| Identity | http://127.0.0.1:18009/manual-identity |
| PostgreSQL | `127.0.0.1:55453`, role `sources_test` |
| Manual database | `reqforge_sources_manual_test` |
| PostgreSQL container | `reqforge-sources-20261208-pgtest` |
| New volume | `reqforge_sources_20261208_pgdata` |
| Revision | `20261208_0019`, parent `20261130_0018` |
| Backend container | `reqforge-sources-phase1-manual-api` |
| AI | `StubAIClient`; Hybrid external flags OFF |
| OCR | local Tesseract 5.5.0, `vie+eng`, no external service |

Backend uses a separate container with current backend source mounted read-only. Its
private env file is `/private/tmp/reqforge-sources-20261208/manual.env` (0600). Do not
print it. PostgreSQL API and integrity verification databases share only this NEW
PostgreSQL instance, with different names; the Manual name is not on the cleanup allowlist.
The frontend uses its own loopback port and `VITE_API_BASE_URL=http://127.0.0.1:18009`.

Health/readiness, CORS, effective Vite API binding and revision were checked without
business writes. New source-document routes are registered. This does not prove browser
workflows PASS. Existing demos 5180/5181 were not restarted or migrated; shared Vite
source may HMR. Use this new environment for Phase 1.

## Start and stop only this environment

Inspect identity/ports before starting. Never recreate a container/volume if it exists.

```sh
docker start reqforge-sources-20261208-pgtest
docker start reqforge-sources-phase1-manual-api
```

Frontend, only if 5183 is free:

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/frontend'
VITE_API_BASE_URL=http://127.0.0.1:18009 npm run dev -- --host 127.0.0.1 --port 5183 --strictPort
```

Initial managed frontend PID file: `/private/tmp/reqforge-sources-20261208/frontend-pid`
(npm supervisor; listening Node PID differs). Log: the same directory's `frontend.log`.
Verify that PID/children still belong to this Vite invocation before terminating its
process group. A manually started frontend can be stopped with Ctrl+C in its terminal.
Backend logs: `docker logs reqforge-sources-phase1-manual-api` (do not dump env/config).
Stop only the named backend with `docker stop reqforge-sources-phase1-manual-api`.
The new PostgreSQL instance can remain running; stopping it also pauses this new API
verification instance. Never use `docker compose down`, volume removal or reset commands.
No migration or seed belongs in a restart command.

## Preparation

Register a new TEST account at `/register`, with your own TEST password; do not use
production credentials. Create separate Projects `SOURCE:TEXT`, `SOURCE:SCAN`, and
`SOURCE:ACCESS` so grouping/detector state from one exercise does not affect another.
The fixtures are files only in `docs/manual_e2e_samples/source_documents_phase1/`:

| File | Purpose |
|---|---|
| `01_text_vi.pdf` | Embedded Vietnamese font; 3 candidates across 2 pages |
| `02_repeat_across_pages.pdf` | Same quote on two different pages |
| `03_ambiguous_same_page.pdf` | Same quote twice on one page; no guessed highlight |
| `04_scan_ocr.pdf` | Clean scan, no text layer; two requests, local OCR |
| `06_scan_vi.pdf` | Clean Vietnamese scan with diacritics |
| `05_non_pdf.txt` | Invalid-file example; make a separate `.pdf` copy to test rejection |

No legacy records were injected into Manual. Authentic legacy batch/old snapshot
behavior is covered by automated fixtures. A newly created manual Feedback without a
file can demonstrate “Chưa có tài liệu kiểm chứng”, but must not be described as a
historical imported record.

## PASS/FAIL checklist

For every row record status, Project/Feedback/run IDs, screenshot and observed result.
Start all rows as **NOT RUN**.

| # | Steps | Expected | Result |
|---|---|---|---|
| 1 | SOURCE:TEXT → Import `01_text_vi.pdf` → Preview | No Feedback/Import Batch until Confirm | NOT RUN |
| 2 | Edit candidate 1, deselect candidate 2, Confirm once | One batch; only selected Feedback saved | NOT RUN |
| 3 | Open edited Feedback → Xem bằng chứng nguồn | Original quote/file still differs from BA edit; correct page | NOT RUN |
| 4 | Open highlight; zoom 50–200%; rotate through 90/180/270 | Image and overlay stay aligned; no token in URL | NOT RUN |
| 5 | Tải file gốc | Original PDF downloads, not a reconstruction from Feedback | NOT RUN |
| 6 | Import `02_repeat_across_pages.pdf` in fresh Project | Each Feedback opens its own page; identical words do not redirect to page 1 | NOT RUN |
| 7 | Import `03_ambiguous_same_page.pdf` | Page can open; “Chưa thể highlight chính xác”; no guessed first occurrence | NOT RUN |
| 8 | SOURCE:SCAN → `04_scan_ocr.pdf` / `06_scan_vi.pdf`, enable OCR | Preview only; OCR candidates unchecked; inspect Vietnamese text | NOT RUN |
| 9 | Edit/select OCR candidate, Confirm, open evidence | Retained scan image and OCR region shown; original recognized quote retained | NOT RUN |
| 10 | Preview another PDF, Cancel | No Feedback/batch; staged file cancelled; do not confuse document staging with business data | NOT RUN |
| 11 | Preview, wait >15 min before Confirm | Expiry; no import; re-upload explicitly (no automatic replay/new token) | NOT RUN |
| 12 | Analyze imported Feedback with stub; inspect resulting Need or resolve Matching proposal as policy requires | Need opens the same source document; no matching threshold changes | NOT RUN |
| 13 | Confirm Need → Generate Requirement → open its source | Grouping trace reaches the same immutable imported quote | NOT RUN |
| 14 | Validate Requirement → open evidence source | Source binding from that validation run; snapshot content is not silently replaced | NOT RUN |
| 15 | Edit Requirement with current ETag; save/revalidate | Existing version history and CURRENT/OUTDATED behavior preserved | NOT RUN |
| 16 | Create independent Requirement, upload/select PDF instead of typing a code | Backend stores a real document citation; document-level source opens without claiming an exact quote | NOT RUN |
| 17 | Manual Feedback without source; inspect source panel | Explicit lack of verified document, no fabricated filename/highlight | NOT RUN |
| 18 | Import a fresh unused batch, record download, then Undo | Feedback Detail becomes 404; batch metadata and original file retained; no resurrection | NOT RUN |
| 19 | Add VIEWER using a separate TEST account | Can read available source, cannot upload/cancel; cannot see another user's staging | NOT RUN |
| 20 | Request document/citation via another Project; try random document UUID | 403/404, no cross-project data | NOT RUN |
| 21 | Confirm replay / two editors confirm or cancel same preview (API concurrency scenario) | One retained import or cancellation; no half state/duplicate batch | NOT RUN |
| 22 | Invalid file; page unavailable/network failure | Clear error; recoverable Preview drafts remain; never substitute a different source | NOT RUN |

Requirements with free legacy `source_reference` remain readable but the string alone
never suppresses REQUIREMENT_WITHOUT_EVIDENCE on a new Consistency Check. There is no
UI field for inventing a verified code. Test that contract via the automated regression;
do not edit SQL in Manual to fabricate historical records.

## Important limits

- Phase 1 proves file retention and geometric location, not truth of a requirement or
  correctness of OCR/AI. BA remains the reviewer.
- PDF viewer is an authenticated server raster + overlay, not a general PDF.js editor.
  Original file is available as a protected attachment download.
- Native PDF rotation/crop transforms not yet verified fall back to page-only viewing;
  user rotation/zoom of the viewer works for both image and overlay.
- Ambiguous same-page duplicates, extraction mismatch and low-confidence OCR do not
  highlight. Page-local unique matching never chooses the first duplicate arbitrarily.
- CSV/XLSX/DOCX original files are retained/downloadable; visual highlight is PDF-only.
- Requirement direct upload is document-level. It does not mean an AI read that entire
  PDF; precise Validation bindings in Phase 1 flow through imported Feedback snapshots.
- Legacy reattachment is deferred. Never backfill arbitrary files/coordinates or rewrite
  old snapshots. A historical filename/hash alone is not a retained document.
- TTL makes staging inaccessible at expiry. Physical removal is on the next upload for
  that uploader/Project or explicit scoped janitor invocation; production needs scheduled
  maintenance/monitoring and capacity/retention policy. Available documents are retained.
- PostgreSQL triggers protect ordinary UPDATE/DELETE. Runtime role/TRUNCATE/admin
  hardening is a separate deployment concern; no claim of absolute immutability.
