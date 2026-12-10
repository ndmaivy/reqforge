# Phase 2 — validation guidance and immutable run history

Additive API change, no schema migration:
`GET /api/v1/projects/{project_id}/analysis-runs?analysis_type=REQUIREMENT_VALIDATION&requirement_id=<uuid>&page=1&page_size=10`.

VIEWER can read. Validate Project access and Requirement ownership before querying.
Filtering occurs before pagination/count. Match `subject_requirement_id`, or root
`input_snapshot.requirement_id` only when subject FK is null (legacy). Never match
another nonnull subject via JSON fallback. Only validation runs are returned; an
explicit incompatible analysis_type with requirement_id is 422. Stable newest-first
ordering by created_at DESC,id DESC. Existing callers without the parameter keep their
response envelope and all run fields. No snapshot/backfill/write occurs in GET.

Details reuse existing GET analysis-runs/{id}; UI verifies run type/Project/Requirement
binding before displaying. History uses input_snapshot.context.requirement,
input_snapshot.requirement_version and output_json.issues. Missing legacy fields are
labelled unavailable; never substitute live Requirement/Issue data. Historical issues
are read-only, not the current OPEN/RESOLVED decisions. Failed/pending runs are distinct
from completed runs with an explicitly empty issues array.

Analysis links carry only UUID context (`validation_issue`, `validation_run`) to the
same Project's Requirement detail. Review opens detail; it does not resolve/approve.
Editor is an explicit BA action; unsupported Approved/Rejected states require the
existing lifecycle first. ETag and draft behavior stay intact. Save never automatically
validates or approves. Authoritative CURRENT/OUTDATED comes from backend Requirement
detail. UI guidance is advisory, not an invented acceptance criterion.
