import assert from "node:assert/strict";
import { after, afterEach, before, beforeEach, test } from "node:test";
import { JSDOM } from "jsdom";
import { createServer } from "vite";
import { matchingFixture, PROPOSAL, SOURCE_FEEDBACK, CREATED_NEED, SECOND_NEED } from "./matchingFixtures.ts";

import { versionFixture } from "./requirementVersionFixtures.ts";

const P1 = "11111111-1111-4111-8111-111111111111";
const P2 = "22222222-2222-4222-8222-222222222222";
const NEED = "33333333-3333-4333-8333-333333333333";
const REQ = "44444444-4444-4444-8444-444444444444";
const RUN = "55555555-5555-4555-8555-555555555555";
const user = { id: "66666666-6666-4666-8666-666666666666", full_name: "Routing Tester", email: "routing@example.test" };
const date = "2026-11-08T01:00:00Z";
let dom, server, React, ReactDOM, App, root, createDeferredRouteProbe;
let requests: { method: string; path: string; query?: string; body?: unknown; ifMatch?: string | null }[] = [];
let matchingRows, matchingFeedback, matchingNeeds, projectRole, matchingListFailure, matchingDetailFailure, resolveBehavior, createdNeed, feedbackAnalysisOutput, lastRunType;
let need, requirement, events, denyProject, denyDetail, sessionFailure, includeRequirement;
let feedbackFilterContract = "ingestion_v1";
let importRows, importFailure, importUndoBehavior, importMembers, importDetailFailure, importMembersFailure;
let matchingGate;
let eligibleNeedsFailure;
let contradictionRows, contradictionFailure;
let hybridEnabled = false, hybridExternal = false, hybridFailure = false;
let conflictState, conflictEvents, conflictFailure;
let conflictReason = "analysis_history";
let exclusionRows, exclusionFailure, exclusionDetailFailure;
let documentPreview, documentPreviewFailure, documentConfirmFailure, confirmedImports, confirmedPayload;
let metadataSaveFailure = false;
let versionRows, versionFailure, versionDetailFailure, versionCompareFailure, patchFailure, issueRows;
let consistencyRows, findingTransitionFailure;
let validationRuns, validationListFailure, validationDetailFailure;
let sourceDocumentRows, sourceDocumentUploadFailure;
const SOURCE_DOC = "88888888-8888-4888-8888-888888888881";
const originalFetch = globalThis.fetch;

function project(id: string) {
  return { id, name: id === P1 ? "Routing Project One" : "Routing Project Two", platform: "Web", description: "Routing test project", target_users: [], main_features: [], status: "ACTIVE", current_user_role: projectRole ?? "OWNER", created_at: date, updated_at: date };
}
function response(data, status = 200) { return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } }); }
function list(data) { return { data, meta: { page: 1, page_size: 100, total: data.length } }; }
function event(decision: string, previous: string, next: string) {
  return { id: crypto.randomUUID(), project_id: P1, subject_id: REQ, subject_type: "REQUIREMENT", decision, previous_status: previous, new_status: next, reviewer_id: user.id, decided_at: date, source_analysis_run_id: RUN, validation_analysis_run_id: RUN, validation_status_snapshot: "CURRENT", ai_confidence_snapshot: null, proposal_snapshot: { title: requirement.title }, review_note: null };
}

before(async () => {
  dom = new JSDOM("<div id='root'></div>", { url: "http://frontend.test/dashboard", pretendToBeVisual: true });
  for (const key of ["window", "document", "HTMLElement", "HTMLInputElement", "Event", "MouseEvent", "MutationObserver"]) {
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value: dom.window[key] });
  }
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: dom.window.navigator });
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  dom.window.HTMLElement.prototype.scrollIntoView = () => {};
  dom.window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
  React = await import("react");
  ReactDOM = await import("react-dom/client");
  server = await createServer({ configFile: false, envFile: false, root: process.cwd(), server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true }, esbuild: { jsx: "automatic" }, define: { "import.meta.env.VITE_API_BASE_URL": JSON.stringify("http://reqforge.test") } });
  ({ default: App, createDeferredRouteProbe } = await server.ssrLoadModule("/tests/routingHarness.tsx"));
});

beforeEach(() => {
  dom.window.localStorage.clear();
  dom.window.localStorage.setItem("reqforge.access_token", "routing-test-token");
  dom.window.localStorage.setItem("reqforge.language", "VI");
  matchingRows = []; matchingFeedback = []; matchingNeeds = []; createdNeed = null;
  metadataSaveFailure = false;
  projectRole = "OWNER"; matchingListFailure = 0; matchingDetailFailure = 0; resolveBehavior = "ok";
  feedbackAnalysisOutput = null; lastRunType = "validation"; matchingGate = null; eligibleNeedsFailure = 0;
  consistencyRows = []; findingTransitionFailure = 0;
  validationRuns = []; validationListFailure = 0; validationDetailFailure = 0;
  sourceDocumentRows = []; sourceDocumentUploadFailure = null;
  versionRows = []; versionFailure = 0; versionDetailFailure = 0; versionCompareFailure = 0; patchFailure = 0; issueRows = [];
  feedbackFilterContract = "ingestion_v1";
  contradictionRows = []; contradictionFailure = 0;
  hybridEnabled = false; hybridExternal = false; hybridFailure = false;
  conflictReason = "analysis_history";
  conflictState = null; conflictEvents = []; conflictFailure = 0;
  exclusionRows = []; exclusionFailure = 0; exclusionDetailFailure = 0;
  documentPreview = documentPreviewFixture(); documentPreviewFailure = null; documentConfirmFailure = null; confirmedImports = 0; confirmedPayload = null;
  importRows = []; importFailure = 0; importUndoBehavior = "ok"; importMembers = {}; importDetailFailure = 0; importMembersFailure = 0;
  requests = []; events = []; denyProject = false; denyDetail = false; sessionFailure = false; includeRequirement = false;
  need = { id: NEED, project_id: P1, title: "Need outside initial page", description: "Full source need description", status: "CANDIDATE", confidence: null, evidence_count: 0, new_evidence_count: 0, latest_evidence_at: null, requirement_count: 0, created_at: date, updated_at: date, supporting_feedback: [] };
  requirement = { id: REQ, project_id: P1, title: "Requirement outside initial page", description: "Full requirement description", type: "FUNCTIONAL", status: "NEEDS_REVIEW", generated_by: "AI", source_type: "AI_FROM_USER_NEED", confidence: null, needs: [], issues: [], validation_outdated: false, latest_validation_run_id: RUN, validation_evidence: [], content_etag: "\"requirement-v1-test-token\"", created_at: date, updated_at: date };
  globalThis.fetch = async (input, init = {}) => {
    const url = new URL(String(input));
    assert.equal(url.origin, "http://reqforge.test", "Tests must never contact a real API");
    const path = url.pathname;
    const method = init.method ?? "GET";
    requests.push({ method, path, query: url.search, body: typeof init.body === "string" ? JSON.parse(init.body) : undefined, ifMatch: new Headers(init.headers).get("If-Match") });
    if (matchingGate) await matchingGate({ path, method, url });
    if (path.includes("/documents")) {
      const projectId = path.match(/projects\/([^/]+)/)?.[1];
      const id = path.match(/documents\/([^/]+)/)?.[1];
      if (!id && method === "POST") {
        if (sourceDocumentUploadFailure) return response({ error: { message: "Private parser failure", details: { reason: sourceDocumentUploadFailure } } }, 422);
        const doc = { id: SOURCE_DOC, project_id: projectId, filename: "source.pdf", sha256: "a".repeat(64), mime_type: "application/pdf", byte_size: 512,
          status: "STAGED", expires_at: "2027-01-01T00:00:00Z" };
        sourceDocumentRows.push(doc); return response({ data: doc }, 201);
      }
      if (id) {
        const doc = sourceDocumentRows.find(row => row.id === id && row.project_id === projectId);
        if (!doc) return response({}, 404);
        if (path.endsWith("/content")) return new Response("%PDF-original", { headers: { "Content-Type": "application/octet-stream" } });
        if (path.includes("/pages/")) return new Response(new Uint8Array([137,80,78,71]), { headers: { "Content-Type": "image/png" } });
        return response({ data: doc });
      }
      return response(list(sourceDocumentRows.filter(row => row.project_id === projectId)));
    }
    if (path.endsWith("/feedback/import/preview")) {
      if (documentPreviewFailure) return response({ error: { message: "Private extraction error", details: { reason: documentPreviewFailure } } }, 422);
      return response({ data: documentPreview });
    }
    if (path.endsWith("/feedback/import/confirm")) {
      if (documentConfirmFailure === "network") throw new TypeError("Connection lost");
      if (documentConfirmFailure === "IMPORT_PREVIEW_INVALID") return response({ error: { code: "IMPORT_PREVIEW_INVALID", message: "Original preview rows were modified" } }, 422);
      if (documentConfirmFailure) return response({ error: { message: "Private SQL error" } }, documentConfirmFailure);
      const body = JSON.parse(init.body);
      if (confirmedPayload) assert.deepEqual(body, confirmedPayload, "Retry must reuse original token and payload");
      if (!confirmedPayload) { confirmedPayload = structuredClone(body); confirmedImports++; }
      matchingFeedback = body.edits.map((row, index) => ({ id: `document-feedback-${index}`, project_id: P1,
        content: row.content, status: "NEW", source: null, category: null, is_noise: false, created_at: date, updated_at: date }));
      return response({ data: { imported_count: body.edits.length, feedback_ids: matchingFeedback.map((row) => row.id), import_batch_id: "document-batch" } }, 201);
    }
    if (path.includes("/feedback/exclusions")) {
      assert.equal(method, "GET", "CON03 must never mutate exclusions");
      const id = path.match(/exclusions\/([^/]+)/)?.[1];
      const failure = id ? exclusionDetailFailure : exclusionFailure;
      if (failure === "network") throw new TypeError("Offline");
      if (failure) return response({ error: { message: "Private query failure" } }, failure);
      const rows = exclusionRows.filter((row) => path.includes(`/projects/${row.project_id}/`));
      if (id) return rows.some((row) => row.feedback_id === id) ? response({ data: rows.find((row) => row.feedback_id === id) }) : response({}, 404);
      const filtered = rows.filter((row) => (!url.searchParams.get("reviewer_id") || row.reviewer_id === url.searchParams.get("reviewer_id")) &&
        (!url.searchParams.get("decided_from") || new Date(row.decided_at) >= new Date(url.searchParams.get("decided_from"))) &&
        (!url.searchParams.get("decided_before") || new Date(row.decided_at) < new Date(url.searchParams.get("decided_before"))));
      const page = Number(url.searchParams.get("page") || 1);
      return response({ data: filtered.slice((page - 1) * 20, page * 20), meta: { page, page_size: 20, total: filtered.length } });
    }
    if (path.endsWith("/feedback/contradiction-detections")) {
      assert.equal(method, "POST", "Detection must be explicit");
      if (hybridFailure) throw new TypeError("Simulated network failure");
      return response({ data: { id: "hybrid-run", status: "COMPLETED", results: [
        { judgment: { relation: "UNCERTAIN" } }, { error_code: "DETECTION_TIMEOUT" },
      ] } });
    }
    if (path.includes("/feedback/contradiction-reviews")) {
      if (path.endsWith("/preview")) return conflictState ? response({ data: conflictState }) : response({}, 404);
      if (path.endsWith("/resolve")) {
        if (projectRole === "VIEWER") return response({}, 403);
        if (conflictFailure) {
          conflictState.token = "b".repeat(64);
          return response({ error: { message: "Private SQL error", details: { reason: conflictReason, feedback_id: conflictState.feedback[1].id, current: conflictState } } }, conflictFailure);
        }
        const payload = JSON.parse(init.body);
        if (payload.expected_token !== conflictState.token) return response({}, 409);
        const exclusion = payload.resolution === "NEEDS_CLARIFICATION" ? -1 : payload.resolution === "KEEP_A_EXCLUDE_B" ? 1 : 0;
        const event = { id: `conflict-event-${conflictEvents.length}`, sequence: conflictState.revision + 1,
          resolution: payload.resolution, reviewer_id: user.id, decided_at: date, review_note: payload.review_note,
          excluded_feedback_id: exclusion >= 0 ? conflictState.feedback[exclusion].id : null,
          snapshot: { feedback: structuredClone(conflictState.feedback), pair: structuredClone(contradictionRows[0]) } };
        conflictEvents.unshift(event);
        conflictState = { ...conflictState, revision: event.sequence, case_id: "conflict-case", latest_event: event,
          status: exclusion >= 0 ? "RESOLVED" : "CLARIFICATION_REQUIRED", token: String(event.sequence).repeat(64),
          feedback: conflictState.feedback.map((row, i) => ({ ...row, excluded: i === exclusion })) };
        contradictionRows[0].review = { case_id: conflictState.case_id, status: conflictState.status, revision: conflictState.revision };
        if (exclusion >= 0) {
          const feedback = matchingFeedback.find((row) => row.id === conflictState.feedback[exclusion].id);
          if (feedback) feedback.exclusion = { event_id: event.id, created_at: date };
        }
        return response({ data: conflictState });
      }
      const rows = path.endsWith("/contradiction-reviews") ? conflictState?.case_id ? [conflictState] : [] : conflictEvents;
      return response(list(rows));
    }
    if (path.endsWith("/feedback/potential-contradictions")) {
      if (contradictionFailure === "network") throw new TypeError("Private network error");
      if (contradictionFailure) return response({ error: { message: "Private SQL error must stay hidden" } }, contradictionFailure);
      const page = Number(url.searchParams.get("page") || 1), size = Number(url.searchParams.get("page_size") || 20);
      return response({ data: contradictionRows.slice((page - 1) * size, page * size),
        llm_detection_enabled: hybridEnabled, external_processing_required: hybridExternal,
        meta: { page, page_size: size, total: contradictionRows.length },
        algorithm_version: "feedback_opposition_vi_en_v1", scope: "NON_ARCHIVED_PROJECT_FEEDBACK",
        scanned_feedback_count: 2, recognized_feedback_count: 2, pending_pair_count: contradictionRows.filter((pair) => pair.review?.status !== "RESOLVED").length });
    }
    if (path.startsWith("/api/v1/public/feedback/")) return response({ data: {
      title: "Public routing form", project_name: "Public project", product_name: "Public product", description: "Feedback without authentication", allowed_metadata_options: [],
    } });
    if (path.includes("/feedback/import-batches")) {
      const batchId = path.match(/import-batches\/([^/]+)/)?.[1];
      if (batchId) {
        const row = importRows.find((item) => item.id === batchId);
        if (!row || !path.includes(`/projects/${row.project_id}/`)) return response({ error: { message: "Not found" } }, 404);
        if (method === "GET" && path.endsWith("/feedback")) {
          if (importMembersFailure) return response({ error: { message: "Private member query error" } }, importMembersFailure);
          const rows = importMembers[batchId] ?? [];
          const page = Number(url.searchParams.get("page") || 1);
          return response({ data: rows.slice((page - 1) * 20, page * 20), meta: { page, page_size: 20, total: rows.length } });
        }
        if (method === "GET" && importDetailFailure) return response({ error: { message: "Private detail query error" } }, importDetailFailure);
        if (method === "POST") {
          if (importUndoBehavior === "forbidden") return response({ error: {} }, 403);
          if (importUndoBehavior === "blocked") return response({ error: { code: "IMPORT_UNDO_BLOCKED", details: { reason: "analysis_history" } } }, 409);
          if (importUndoBehavior === "networkBefore") throw new TypeError("Network failed before save");
          row.status = "UNDONE"; row.undone_at = date; row.undone_by_id = user.id;
          matchingFeedback = [];
          (importMembers[batchId] ?? []).forEach((member) => { member.feedback = null; });
          if (importUndoBehavior === "networkAfter") throw new TypeError("Lost committed response");
        }
        return response({ data: { ...row, feedback_ids: (importMembers[batchId] ?? []).map((member) => member.feedback_id) } });
      }
      if (importFailure) return response({ error: { message: "SQL error must remain hidden" } }, importFailure);
      const page = Number(url.searchParams.get("page") || 1);
      const projectId = path.match(/projects\/([^/]+)/)?.[1];
      const scoped = importRows.filter((row) => row.project_id === projectId
        && (!url.searchParams.get("filename") || row.filename.toLowerCase().includes(url.searchParams.get("filename").toLowerCase()))
        && (!url.searchParams.get("status") || row.status === url.searchParams.get("status"))
        && (!url.searchParams.get("recorded_from") || new Date(row.created_at) >= new Date(url.searchParams.get("recorded_from")))
        && (!url.searchParams.get("recorded_before") || new Date(row.created_at) < new Date(url.searchParams.get("recorded_before"))));
      return response({ filter_version: "ingestion_v1", data: scoped.slice((page - 1) * 20, page * 20), meta: { page, page_size: 20, total: scoped.length } });
    }
    const matchingId = path.match(/\/matching-proposals\/([^/]+)/)?.[1];
    if (path.endsWith("/matching-proposals")) {
      if (matchingListFailure) return response({ error: { message: "SQL internal error must stay hidden" } }, matchingListFailure);
      const filtered = matchingRows.filter((row) => (!url.searchParams.get("status") || row.status === url.searchParams.get("status"))
        && (!url.searchParams.get("analysis_run_id") || row.analysis_run_id === url.searchParams.get("analysis_run_id"))
        && (!url.searchParams.get("feedback_id") || row.feedback_id === url.searchParams.get("feedback_id")));
      const page = Number(url.searchParams.get("page") ?? 1), pageSize = Number(url.searchParams.get("page_size") ?? 20);
      return response({ data: filtered.slice((page - 1) * pageSize, page * pageSize), meta: { page, page_size: pageSize, total: filtered.length } });
    }
    if (matchingId) {
      const row = matchingRows.find((row) => row.id === matchingId);
      if (!row) return response({ error: { message: "Not found" } }, 404);
      if (method === "POST") {
        if (projectRole === "VIEWER" || resolveBehavior === "forbidden") return response({ error: { message: "Forbidden" } }, 403);
        if (resolveBehavior === "networkBefore") throw new TypeError("Simulated network failure");
        if (resolveBehavior === "conflict") {
          row.status = "APPLIED"; row.resolution = "LINK_EXISTING"; row.final_need_id = NEED;
          row.reviewed_by_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"; row.resolved_at = date;
          row.resolution_snapshot = { need: { title: need.title } }; row.review_note = "Other BA reviewed";
          return response({ error: { message: "Already resolved" } }, 409);
        }
        if (row.status !== "PENDING_REVIEW") return response({ error: { message: "Already resolved" } }, 409);
        if (resolveBehavior === "veto") return response({ error: { message: "Unsafe backend exception must stay hidden", details: { vetoes: ["different_action"] } } }, 409);
        const payload = JSON.parse(init.body);
        row.resolution = payload.resolution; row.review_note = payload.review_note;
        row.reviewed_by_id = user.id; row.resolved_at = date;
        row.status = payload.resolution === "NO_NEED" ? "NO_NEED" : "APPLIED";
        if (payload.resolution === "CREATE_NEW") {
          createdNeed = { ...need, id: CREATED_NEED, title: payload.title, description: payload.description, status: "CANDIDATE", confidence: null, evidence_count: 1 };
          matchingNeeds.push(createdNeed); row.final_need_id = CREATED_NEED;
          row.resolution_snapshot = { need: { title: payload.title } };
        } else if (payload.resolution === "LINK_EXISTING") {
          const selectedNeed = matchingNeeds.find((item) => item.id === payload.need_id) ?? need;
          row.final_need_id = payload.need_id; selectedNeed.evidence_count += 1;
          row.resolution_snapshot = { need: { title: selectedNeed.title } };
        }
        const targetNeed = payload.resolution === "CREATE_NEW" ? createdNeed : matchingNeeds.find((item) => item.id === payload.need_id) ?? need;
        if (row.final_need_id) targetNeed.supporting_feedback = matchingFeedback.map((feedback) => ({
          id: feedback.id, content: feedback.content, source: feedback.source, feedback_date: feedback.feedback_date,
          status: feedback.status, linked_at: date, is_new: true, relevance_score: null,
        }));
        if (row.final_need_id) matchingFeedback.forEach((feedback) => { feedback.grouped_needs = [{ need_id: row.final_need_id, need_title: payload.title ?? need.title, linked_at: date }]; });
        if (resolveBehavior === "networkAfter") throw new TypeError("Response lost after server commit");
        return response({ data: row });
      }
      if (matchingDetailFailure) return response({ error: { message: "Technical error must stay hidden" } }, matchingDetailFailure);
      return response({ data: row });
    }
    if (path.endsWith("/analysis/feedback")) { lastRunType = "feedback"; return response({ data: { analysis_run_id: RUN, status: "PENDING" } }); }
    if (path.endsWith(`/needs/${CREATED_NEED}`)) return createdNeed ? response({ data: createdNeed }) : response({}, 404);
    if (method === "POST" && path.endsWith("/feedback")) {
      const body = JSON.parse(init.body);
      const created = { id: crypto.randomUUID(), project_id: path.match(/projects\/([^/]+)/)?.[1],
        ...body, status: "NEW", is_noise: false, category: null, created_at: date, updated_at: date,
        origin: { kind: "MANUAL", import_batch: null, batch_position: null } };
      if (body.source_document_id) {
        const doc = sourceDocumentRows.find(doc => doc.id === body.source_document_id && doc.project_id === created.project_id);
        if (!doc) return response({}, 404);
        doc.status = "AVAILABLE"; doc.expires_at = null;
        created.source_document = structuredClone(doc); created.source_document_attachable = false;
      }
      matchingFeedback.push(created);
      return response({ data: created }, 201);
    }
    const feedbackRoute = path.match(/\/projects\/([^/]+)\/feedback\/([^/]+)(?:\/(similar|archive))?$/);
    if (feedbackRoute) {
      const row = matchingFeedback.find((item) => item.id === feedbackRoute[2] && item.project_id === feedbackRoute[1]);
      if (!row) return response({ error: { message: "Feedback not found" } }, 404);
      if (feedbackRoute[3] === "similar") return response({ data: [] });
      if (method === "PATCH") {
        if (metadataSaveFailure) return response({ error: { message: "Metadata is read-only after AI use" } }, 409);
        const body = JSON.parse(init.body);
        if (body.source_document_id) {
          const doc = sourceDocumentRows.find(doc => doc.id === body.source_document_id && doc.project_id === row.project_id);
          if (!doc) return response({}, 404);
          doc.status = "AVAILABLE"; doc.expires_at = null;
          row.source_document = structuredClone(doc); row.source_document_attachable = false;
        }
        Object.assign(row, body);
      }
      if (method === "POST" && feedbackRoute[3] === "archive") row.status = "ARCHIVED";
      return response({ data: row });
    }
    if (path.endsWith("/feedback") && matchingFeedback.length) {
      const projectId = path.match(/projects\/([^/]+)/)?.[1];
      const params = url.searchParams;
      const normalized = (value) => (value ?? "").toUpperCase().replace(/[ -]/g, "_");
      const knownChannels = ["SURVEY", "INTERVIEW", "USABILITY_TEST", "APP_REVIEW", "SUPPORT", "EMAIL", "PUBLIC_FEEDBACK_FORM", "MANUAL_RECORD"];
      let rows = matchingFeedback.filter((item) => item.project_id === projectId).map((item) => {
        const batch = importRows.find((row) => row.id === item.import_batch_id);
        const kind = item.origin?.kind ?? (batch ? "FILE_IMPORT" : item.public_form_id ? "PUBLIC_FORM" : item.submitted_by_id ? "MANUAL" : "UNKNOWN");
        return { ...item, _kind: kind, recorded_at: item.recorded_at ?? (batch?.created_at ?? item.created_at) };
      });
      rows = rows.filter((row) => (!params.get("tab") || (params.get("tab") === "ACTIVE" ? row.status !== "ARCHIVED" : row.status === "ARCHIVED"))
        && (params.get("tab") !== "ACTIVE" || !row.exclusion)
        && (!params.get("status") || row.status === params.get("status"))
        && (!params.get("origin_kind") || row._kind === params.get("origin_kind"))
        && (!params.get("import_batch_id") || row.import_batch_id === params.get("import_batch_id"))
        && (!params.get("channel") || (params.get("channel") === "OTHER" ? !knownChannels.includes(normalized(row.source)) : normalized(row.source) === params.get("channel")))
        && (!params.get("category") || normalized(row.category || "UNCLASSIFIED") === params.get("category"))
        && (!params.get("search") || (row.content.toLowerCase().includes(params.get("search").toLowerCase()) || row.id.toLowerCase().includes(params.get("search").toLowerCase())))
        && (!params.get("recorded_from") || new Date(row.recorded_at) >= new Date(params.get("recorded_from")))
        && (!params.get("recorded_before") || new Date(row.recorded_at) < new Date(params.get("recorded_before"))));
      const order = { NEW: 0, ANALYZED: 1, ARCHIVED: 2 };
      rows.sort((a, b) => (params.get("tab") ? order[a.status] - order[b.status] : 0) || new Date(b.created_at).getTime() - new Date(a.created_at).getTime() || b.id.localeCompare(a.id));
      const page = Number(params.get("page") || 1), size = Number(params.get("page_size") || 100);
      return response({ filter_version: feedbackFilterContract, data: rows.slice((page - 1) * size, page * size), meta: { page, page_size: size, total: rows.length } });
    }
    if (path.endsWith("/needs") && url.searchParams.has("status") && eligibleNeedsFailure) return response({ error: { message: "Private SQL failure" } }, eligibleNeedsFailure);
    if (path.endsWith("/needs") && matchingNeeds.length) {
      const filtered = matchingNeeds.filter((item) => (!url.searchParams.get("status") || item.status === url.searchParams.get("status"))
        && (!url.searchParams.get("search") || item.title.includes(url.searchParams.get("search"))));
      const page = Number(url.searchParams.get("page") ?? 1), pageSize = Number(url.searchParams.get("page_size") ?? 100);
      return response({ data: filtered.slice((page - 1) * pageSize, page * pageSize), meta: { page, page_size: pageSize, total: filtered.length } });
    }
    const selectedMatchingNeed = matchingNeeds.find((item) => path.endsWith(`/needs/${item.id}`));
    if (selectedMatchingNeed && selectedMatchingNeed.id !== NEED) return response({ data: selectedMatchingNeed });
    if (path.endsWith("/analysis-runs") && url.searchParams.has("requirement_id")) {
      if (validationListFailure) return response({ error: { message: "Private history failure" } }, validationListFailure);
      assert.equal(url.searchParams.get("requirement_id"), REQ);
      const filtered = validationRuns.filter(run => run.project_id === path.match(/projects\/([^/]+)/)?.[1]);
      const page = Number(url.searchParams.get("page")), size = Number(url.searchParams.get("page_size"));
      return response({ data: filtered.slice((page-1)*size, page*size), meta: { page, page_size: size, total: filtered.length } });
    }
    const historyRun = validationRuns.find(run => path.endsWith(`/analysis-runs/${run.id}`));
    if (historyRun) return validationDetailFailure ? response({}, validationDetailFailure) : response({ data: historyRun });
    if (path.endsWith("/analysis-runs") && lastRunType === "feedback") return response(list([{ id: RUN, project_id: P1, analysis_type: "FEEDBACK_ANALYSIS", status: "COMPLETED", output_json: feedbackAnalysisOutput, created_at: date, model: "stub" }]));
    if (path.endsWith(`/requirements/${REQ}/versions`)) {
      if (versionFailure) return response({ error: { message: "Internal SQL secret must stay hidden" } }, versionFailure);
      const page = Number(url.searchParams.get("page")), size = Number(url.searchParams.get("page_size"));
      const ordered = [...versionRows].sort((a, b) => b.version_number - a.version_number);
      return response({ data: ordered.slice((page - 1) * size, page * size), meta: { page, page_size: size, total: ordered.length } });
    }
    if (path.endsWith(`/requirements/${REQ}/versions/compare`)) {
      if (versionCompareFailure) return response({ error: { message: "Internal compare error" } }, versionCompareFailure);
      const from = Number(url.searchParams.get("from_version")), to = Number(url.searchParams.get("to_version"));
      const a = versionRows.find((v) => v.version_number === from), b = versionRows.find((v) => v.version_number === to);
      if (!a || !b) return response({}, 404);
      return response({ data: { requirement_id: REQ, from_version: from, to_version: to,
        differences: ["title", "description", "type", "source_type", "source_reference", "additional_context", "source_need_ids"]
          .filter((field) => JSON.stringify(a.content_snapshot[field]) !== JSON.stringify(b.content_snapshot[field]))
          .map((field) => ({ field, before: a.content_snapshot[field], after: b.content_snapshot[field] })) } });
    }
    if (path.includes(`/requirements/${REQ}/versions/`)) {
      const row = versionRows.find((v) => v.version_number === Number(path.split("/").at(-1)));
      return versionDetailFailure ? response({}, versionDetailFailure) : row ? response({ data: row }) : response({}, 404);
    }
    if (path.endsWith("/members")) return response({ data: [] });
    if (path === "/api/v1/auth/me") return sessionFailure ? response({ error: { message: "Unavailable" } }, sessionFailure === "expired" ? 401 : 503) : response({ data: user });
    if (path === "/api/v1/auth/login" || path === "/api/v1/auth/register") return response({ data: { access_token: "routing-test-token", user, token_type: "bearer" } });
    if (path === "/api/v1/projects") return response(list([project(P1), project(P2)]));
    if (path === `/api/v1/projects/${P1}` || path === `/api/v1/projects/${P2}`) return denyProject ? response({ error: { message: "Not found" } }, 404) : response({ data: project(path.split("/").at(-1)!) });
    if (path.endsWith("/review-decisions")) return response(list(events));
    if (path.endsWith("/baselines")) return response({ data: [] });
    if (path.endsWith("/report")) return response({ data: {
      project: { ...project(P1), generated_at: date }, feedback: { total: 0 }, user_needs: { confirmed: 0 }, requirements: { approved: 0 }, validation: { open_issues: 0 }, key_user_needs: [], approved_requirement_set: [], traceability_matrix: [], outstanding_issues: [],
    } });
    if (path.endsWith("/review-decisions/statistics")) return response({ data: {
      confidence_thresholds: { low_below: 0.5, high_from: 0.8 },
      event_level: { total_events: 0, reopened_events: 0, confidence_null_events: 0, acceptance_rate: null, by_confidence: [] },
      proposal_level: { total_ai_proposals: 0, reviewed_proposals: 0, proposals_without_recorded_review: 0, accepted_proposals: 0, rejected_proposals: 0, awaiting_review_proposals: 0, review_coverage: null, acceptance_rate: null, non_ai_or_unattributed_current_entities: 0, by_first_review_confidence: [] }, limitations: [],
    } });
    if (path.endsWith("/need-trends")) return response({ data: { series: [] } });
    if (path.endsWith(`/needs/${NEED}/confirm`)) { need.status = "CONFIRMED"; events.unshift({ ...event("CONFIRMED", "CANDIDATE", "CONFIRMED"), subject_type: "USER_NEED", subject_id: NEED }); return response({ data: need }); }
    if (path.endsWith(`/needs/${NEED}`)) return denyDetail ? response({ error: { message: "Not found" } }, 404) : response({ data: need });
    if (path.endsWith(`/requirements/${REQ}/evidence`)) return response({ data: { requirement_id: REQ, needs: [], feedback: [] } });
    if (path.endsWith(`/requirements/${REQ}/issues`)) return response({ data: issueRows });
    if (path.endsWith(`/analysis/requirements/${REQ}/validate`)) { requirement.validation_outdated = false; return response({ data: { analysis_run_id: RUN, status: "PENDING" } }); }
    if (path.endsWith(`/analysis-runs/${RUN}`) && lastRunType === "feedback") {
      matchingFeedback.forEach((item) => { item.status = "ANALYZED"; });
      return response({ data: { id: RUN, project_id: P1, analysis_type: "FEEDBACK_ANALYSIS", status: "COMPLETED", output_json: feedbackAnalysisOutput } });
    }
    if (path.endsWith(`/analysis-runs/${RUN}`)) return response({ data: { id: RUN, project_id: P1, subject_requirement_id: REQ, input_snapshot: { requirement_id: REQ }, created_at: date, analysis_type: "REQUIREMENT_VALIDATION", status: "COMPLETED", output_json: { issues: [] } } });
    if (path.endsWith(`/requirements/${REQ}/approve`)) { requirement.status = "APPROVED"; events.unshift(event("APPROVED", "NEEDS_REVIEW", "APPROVED")); return response({ data: requirement }); }
    if (path.endsWith(`/requirements/${REQ}/reject`)) { requirement.status = "REJECTED"; events.unshift(event("REJECTED", "NEEDS_REVIEW", "REJECTED")); return response({ data: requirement }); }
    if (path.endsWith(`/requirements/${REQ}/reopen`)) { requirement.status = "NEEDS_REVIEW"; requirement.validation_outdated = true; events.unshift(event("REOPENED", "APPROVED", "NEEDS_REVIEW")); return response({ data: requirement }); }
    if (path.endsWith(`/requirements/${REQ}`) && method === "PATCH") {
      if (patchFailure) return response({ error: { code: "PRECONDITION", message: "Internal error" } }, patchFailure);
      const token = new Headers(init.headers).get("If-Match");
      if (token !== requirement.content_etag) return response({ error: { code: "REQUIREMENT_VERSION_CONFLICT", message: "Technical conflict" } }, 412);
      const patch = JSON.parse(init.body);
      const changed = Object.entries(patch).some(([key, value]) => requirement[key] !== value);
      Object.assign(requirement, patch);
      if (changed && versionRows.length) {
        const next = versionRows.length + 1;
        const row = versionFixture(next, REQ, P1);
        row.content_snapshot = { ...versionRows.at(-1).content_snapshot, ...patch };
        versionRows.push(row); requirement.current_version_number = next;
      }
      if (changed) { requirement.content_etag = '"requirement-v2-test-token"'; requirement.validation_outdated = true; }
      return response({ data: requirement });
    }
    if (path.endsWith(`/requirements/${REQ}`)) return denyDetail ? response({ error: { message: "Not found" } }, 404) : response({ data: requirement });
    if (path.endsWith("/consistency-findings")) return response({ data: consistencyRows });
    if (path.includes("/consistency-findings/") && path.endsWith("/dismiss")) {
      if (findingTransitionFailure) return response({ error: { message: "Unable to save finding decision" } }, findingTransitionFailure);
      const body = JSON.parse(init.body);
      assert.ok(body.reason.trim());
      const row = consistencyRows.find(row => path.includes(row.id));
      Object.assign(row, { status: "DISMISSED", resolution_note: body.reason, resolved_at: date, resolved_by_id: user.id });
      return response({ data: row });
    }
    if (path.endsWith("/requirements") && method === "POST") {
      const body = JSON.parse(init.body);
      Object.assign(requirement, body, { source_reference: body.source_document_id ? `DOC:${body.source_document_id}` : null });
      includeRequirement = true;
      return response({ data: requirement }, 201);
    }
    if (path.endsWith("/requirements") && includeRequirement) return response(list([requirement]));
    if (["feedback", "needs", "requirements", "analysis-runs"].some((suffix) => path.endsWith(`/${suffix}`))) return response({ ...list([]), filter_version: "ingestion_v1" });
    throw new Error(`Unmocked request ${method} ${path}`);
  };
});

async function mount(path: string) {
  dom.window.history.replaceState(null, "", path);
  root = ReactDOM.createRoot(dom.window.document.getElementById("root"));
  await React.act(async () => { root.render(React.createElement(App)); });
}
async function until(check: () => unknown) {
  for (let index = 0; index < 80; index++) {
    if (check()) return;
    await React.act(async () => { await new Promise((resolve) => setTimeout(resolve, 15)); });
  }
  assert.ok(check(), dom.window.document.body.textContent);
}
function text() { return dom.window.document.body.textContent ?? ""; }
function button(label: string) { return [...document.querySelectorAll("button, a[role=tab]")].find((item) => !item.closest('[aria-hidden="true"], [hidden]') && (item.getAttribute("role") === "tab" ? item.getAttribute("aria-label") : item.textContent?.trim()) === label); }
async function click(element) {
  assert.ok(element, "Expected clickable element");
  await React.act(async () => { element.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true, button: 0 })); });
}
afterEach(async () => {
  if (root) await React.act(async () => root.unmount());
  root = null;
});
after(async () => { globalThis.fetch = originalFetch; await server?.close(); dom?.window.close(); });

test("unauthenticated deep link returns to login then resumes exact requirement", async () => {
  dom.window.localStorage.removeItem("reqforge.access_token");
  const target = `/projects/${P1}/requirements/${REQ}`;
  await mount(target);
  await until(() => dom.window.location.pathname === "/login");
  assert.equal(requests.length, 0);
  const inputs = document.querySelectorAll("input");
  await React.act(async () => {
    const setter = Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, "value")!.set!;
    setter.call(inputs[0], user.email); inputs[0].dispatchEvent(new dom.window.Event("input", { bubbles: true }));
    setter.call(inputs[1], "test-password-only"); inputs[1].dispatchEvent(new dom.window.Event("input", { bubbles: true }));
    document.querySelector("form")!.dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true }));
  });
  await until(() => dom.window.location.pathname === target && text().includes(requirement.title));
  assert.equal(dom.window.localStorage.getItem("reqforge.access_token"), "routing-test-token");
});

test("direct requirement URL survives remount and preserves confidence/history/review actions", async () => {
  const target = `/projects/${P1}/requirements/${REQ}`;
  await mount(target);
  await until(() => text().includes(requirement.title));
  assert.ok(text().includes("N/A"));
  await until(() => text().includes("Chưa có lịch sử kiểm duyệt được ghi nhận"));
  await click(button("Duyệt"));
  await until(() => requests.some((request) => request.path.endsWith("/approve")) && events.length === 1);
  await until(() => document.querySelectorAll("details").length > 0 || text().includes("APPROVED") || text().includes("Đã duyệt"));
  assert.equal(dom.window.location.pathname, target);
  await React.act(async () => root.unmount()); root = null;
  await mount(target);
  await until(() => text().includes(requirement.title));
  assert.ok(button("Mở lại để chỉnh sửa"));
  const historyRequests = requests.filter((request) => request.path.endsWith("/review-decisions")).length;
  await click(button("Mở lại để chỉnh sửa"));
  await until(() => events.length === 2 && requests.filter((request) => request.path.endsWith("/review-decisions")).length > historyRequests);
  assert.equal(requirement.validation_outdated, true);
});

test("validation evidence renders snapshots for both origins instead of live feedback", async () => {
  const snapshotContent = "Nội dung phản hồi tại thời điểm kiểm tra";
  const feedbackId = "77777777-7777-4777-8777-777777777777";
  requirement.needs = [{ id: NEED, title: need.title, description: need.description, status: "CONFIRMED" }];
  requirement.validation_evidence = ["GROUPING_EVIDENCE", "VALIDATION_EVIDENCE"].map((origin) => ({
    feedback_id: feedbackId, evidence_origin: origin, retrieval_rank: 1, retrieval_score: "0.3012",
    validation_relation: "SUPPORTS", validation_rationale: "Lý do dựa trên nội dung gốc",
    feedback_status: "NEW", feedback_content: snapshotContent, snapshot_available: true,
  }));
  const mockFetch = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    if (new URL(String(input)).pathname.endsWith("/feedback")) return response(list([{
      id: feedbackId, project_id: P1, content: "LIVE CONTENT MUST NOT REPLACE SNAPSHOT",
      status: "ARCHIVED", source: "SUPPORT", created_at: date, updated_at: date,
    }]));
    return mockFetch(input, init);
  };
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => text().includes(snapshotContent));
  assert.equal(text().split(snapshotContent).length - 1, 2);
  assert.ok(text().includes("Bản chụp phản hồi được sử dụng trong lần kiểm tra này"));
  assert.ok(text().includes("Trạng thái phản hồi khi kiểm tra: Mới"));
  assert.ok(text().includes("0.3012"));
  assert.ok(!text().includes("LIVE CONTENT MUST NOT REPLACE SNAPSHOT"));
});

test("legacy evidence without snapshot shows unavailable content rather than live fallback", async () => {
  requirement.validation_outdated = true;
  requirement.validation_evidence = [{
    feedback_id: "77777777-7777-4777-8777-777777777777", evidence_origin: "VALIDATION_EVIDENCE",
    retrieval_rank: 1, retrieval_score: "0.1", validation_relation: "CONTRADICTS",
    validation_rationale: "Historical assessment", feedback_status: null,
    feedback_content: null, snapshot_available: false,
  }];
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => text().includes("Không có bản chụp nội dung phản hồi cho lần kiểm tra này."));
  assert.ok(text().includes("Trạng thái phản hồi khi kiểm tra: —"));
  assert.ok(button("Kiểm tra lại yêu cầu"));
  assert.ok(!button("Duyệt"));
});

test("unverifiable historical validation preserves approval without claiming a current result", async () => {
  requirement.status = "APPROVED";
  requirement.validation_outdated = true;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => text().includes("Không thể xác minh kết quả kiểm tra lịch sử với nội dung hiện tại."));
  assert.ok(button("Mở lại để chỉnh sửa"));
  assert.ok(!button("Duyệt"));
  assert.equal(requests.filter((request) => request.path.endsWith("/reopen") || request.path.endsWith("/approve")).length, 0);
});

test("direct need URL loads item outside the list and Confirm refreshes review history", async () => {
  await mount(`/projects/${P1}/user-needs/${NEED}`);
  await until(() => text().includes(need.description));
  assert.ok(text().includes("N/A"));
  const historyRequests = requests.filter((request) => request.path.endsWith("/review-decisions")).length;
  await click(button("Xác nhận"));
  await until(() => need.status === "CONFIRMED" && requests.filter((request) => request.path.endsWith("/review-decisions")).length > historyRequests);
});

test("sidebar anchors, browser Back/Forward and project switching update the URL", async () => {
  await mount(`/projects/${P1}/feedback`);
  await until(() => !!document.querySelector(`a[href='/projects/${P1}/user-needs']`));
  await click(document.querySelector(`a[href='/projects/${P1}/user-needs']`));
  await until(() => dom.window.location.pathname.endsWith("/user-needs"));
  await React.act(async () => dom.window.history.back());
  await until(() => dom.window.location.pathname.endsWith("/feedback"));
  await React.act(async () => dom.window.history.forward());
  await until(() => dom.window.location.pathname.endsWith("/user-needs"));
  await click([...document.querySelectorAll("button")].find((item) => item.querySelector("p")?.textContent?.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/user-needs']`));
  await until(() => dom.window.location.pathname === `/projects/${P2}/user-needs` && text().includes("Routing Project Two"));
  assert.ok(requests.some((request) => request.path === `/api/v1/projects/${P2}`));
});

test("unknown routes and inaccessible projects/details show bounded errors", async () => {
  await mount("/not-a-page");
  await until(() => text().includes("Trang này không tồn tại"));
  assert.equal(requests.filter((request) => request.path.startsWith("/api/v1/projects")).length, 0);
  await React.act(async () => root.unmount()); root = null;
  denyProject = true;
  await mount(`/projects/${P1}/feedback`);
  await until(() => text().includes("không có quyền truy cập"));
  assert.equal(requests.filter((request) => request.path.endsWith("/feedback")).length, 0);
  await React.act(async () => root.unmount()); root = null;
  denyProject = false; denyDetail = true;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => text().includes("không có quyền truy cập"));
  assert.ok(!text().includes(requirement.description));
});

test("transient session failure preserves token and retry restores the current route", async () => {
  sessionFailure = true;
  await mount(`/projects/${P1}/feedback`);
  await until(() => text().includes("Không thể xác minh phiên"));
  assert.equal(dom.window.localStorage.getItem("reqforge.access_token"), "routing-test-token");
  sessionFailure = false;
  await click(button("Thử lại"));
  await until(() => text().includes("Routing Project One"));
});

test("registration has its own URL and logout clears session and returns to login", async () => {
  dom.window.localStorage.removeItem("reqforge.access_token");
  await mount("/register");
  await until(() => text().includes("Create your account"));
  assert.ok(document.querySelector("a[href='/login']"));
  await React.act(async () => root.unmount()); root = null;
  dom.window.localStorage.setItem("reqforge.access_token", "routing-test-token");
  await mount("/dashboard");
  await until(() => text().includes(user.full_name));
  const avatar = [...document.querySelectorAll("button")].find((item) => item.textContent?.trim() === "RT");
  await click(avatar);
  await click(button("Đăng xuất"));
  await until(() => dom.window.location.pathname === "/login");
  assert.equal(dom.window.localStorage.getItem("reqforge.access_token"), null);
});

test("requirement detail Back/Forward restores selection from URL", async () => {
  const target = `/projects/${P1}/requirements/${REQ}`;
  await mount(target);
  await until(() => text().includes(requirement.description));
  await click(document.querySelector(`a[href='/projects/${P1}/requirements']`));
  await until(() => dom.window.location.pathname.endsWith("/requirements") && !text().includes("Chi tiết yêu cầu"));
  await React.act(async () => dom.window.history.back());
  await until(() => dom.window.location.pathname === target && text().includes(requirement.description));
  await React.act(async () => dom.window.history.forward());
  await until(() => dom.window.location.pathname.endsWith("/requirements") && !text().includes("Chi tiết yêu cầu"));
});

test("expired authentication redirects deep link without rendering project data", async () => {
  sessionFailure = "expired";
  await mount(`/projects/${P1}/user-needs/${NEED}`);
  await until(() => dom.window.location.pathname === "/login");
  assert.equal(dom.window.localStorage.getItem("reqforge.access_token"), null);
  assert.equal(requests.filter((request) => request.path.includes("/projects")).length, 0);
});

test("dashboard quick action changes URL and opens the existing feedback modal", async () => {
  await mount(`/projects/${P1}/overview`);
  await until(() => !!button("Thêm phản hồi"));
  await click(button("Thêm phản hồi"));
  await until(() => dom.window.location.pathname.endsWith("/feedback") && text().includes("Ghi nhận phản hồi"));
  assert.ok(document.querySelector("textarea"));
  await click(document.querySelector(`a[href='/projects/${P1}/user-needs']`));
  await click(document.querySelector(`a[href='/projects/${P1}/feedback']`));
  await until(() => dom.window.location.pathname.endsWith("/feedback"));
  assert.ok(!text().includes("Ghi nhận phản hồi"), "Ordinary navigation must not reopen a dashboard modal");
});

test("existing requirement Revalidate flow remains on the detail URL", async () => {
  requirement.validation_outdated = true;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => !!button("Kiểm tra lại yêu cầu"));
  await click(button("Kiểm tra lại yêu cầu"));
  await until(() => requests.some((request) => request.method === "POST" && request.path.endsWith("/validate")) && requirement.validation_outdated === false);
  await until(() => !!button("Duyệt"));
  assert.equal(dom.window.location.pathname, `/projects/${P1}/requirements/${REQ}`);
});

test("reports route still loads project report and Gap 5 statistics", async () => {
  await mount(`/projects/${P1}/reports`);
  await until(() => text().includes("Độ tin cậy AI và quyết định kiểm duyệt"));
  assert.ok(requests.some((request) => request.path.endsWith("/report")));
  await until(() => requests.some((request) => request.path.endsWith("/review-decisions/statistics")));
});

test("quick validation from the list navigates to the validated item without duplicate AI calls", async () => {
  includeRequirement = true;
  requirement.validation_outdated = true;
  await mount(`/projects/${P1}/requirements`);
  await until(() => !!button("Kiểm tra lại yêu cầu"));
  await click(button("Kiểm tra lại yêu cầu"));
  await until(() => dom.window.location.pathname === `/projects/${P1}/requirements/${REQ}` && text().includes("Chi tiết yêu cầu"));
  assert.equal(requests.filter((request) => request.method === "POST" && request.path.endsWith("/validate")).length, 1);
});

test("reject keeps the existing confirmation flow and returns to requirement list URL", async () => {
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => !!button("Từ chối"));
  await click(button("Từ chối"));
  await click(document.querySelector("label.cursor-pointer"));
  await click(button("Từ chối yêu cầu"));
  await until(() => requirement.status === "REJECTED" && dom.window.location.pathname === `/projects/${P1}/requirements`);
  assert.equal(events[0].decision, "REJECTED");
});

test("lazy loading keeps navigation mounted and a resolved page is cached", async () => {
  const probe = createDeferredRouteProbe();
  root = ReactDOM.createRoot(document.getElementById("root"));
  await React.act(async () => root.render(React.createElement(probe.Probe)));
  const shell = document.querySelector("[data-testid='persistent-shell']");
  assert.ok(shell);
  assert.ok(document.querySelector("[role='status']"));
  assert.ok(text().includes("Đang tải"));
  assert.ok(!text().includes("Loaded page"));
  await React.act(async () => probe.resolve());
  await until(() => text().includes("Loaded page"));
  assert.equal(document.querySelector("[data-testid='persistent-shell']"), shell);
  assert.equal(document.querySelector("[role='status']"), null);
  await React.act(async () => root.render(React.createElement(probe.Probe, { routeKey: "another-route" })));
  assert.equal(probe.imports, 1);
  assert.equal(document.querySelector("[role='status']"), null);
});

test("failed lazy import shows retry and navigation can recover without a blank screen", async () => {
  const probe = createDeferredRouteProbe();
  root = ReactDOM.createRoot(document.getElementById("root"));
  await React.act(async () => root.render(React.createElement(probe.Probe)));
  const originalConsoleError = console.error;
  try {
    console.error = () => {}; // React logs the deliberately rejected import during this test.
    await React.act(async () => probe.reject());
  } finally { console.error = originalConsoleError; }
  await until(() => text().includes("Không thể tải trang"));
  assert.ok(button("Thử lại"));
  assert.ok(document.querySelector("a[href='/dashboard']"));
  assert.ok(document.querySelector("[data-testid='persistent-shell']"));
  await React.act(async () => root.render(React.createElement(probe.Probe, { routeKey: "recovery", recovered: true })));
  await until(() => text().includes("Recovered page"));
  assert.ok(!text().includes("Không thể tải trang"));
});

test("a late chunk resolution cannot replace a newer route", async () => {
  const probe = createDeferredRouteProbe();
  root = ReactDOM.createRoot(document.getElementById("root"));
  await React.act(async () => root.render(React.createElement(probe.Probe)));
  assert.ok(document.querySelector("[role='status']"));
  await React.act(async () => root.render(React.createElement(probe.Probe, { routeKey: "new-route", recovered: true })));
  assert.ok(text().includes("Recovered page"));
  await React.act(async () => probe.resolve());
  assert.ok(text().includes("Recovered page"));
  assert.ok(!text().includes("Loaded page"));
});

test("public feedback deep link remains independent of authentication after lazy loading", async () => {
  dom.window.localStorage.removeItem("reqforge.access_token");
  await mount("/feedback/public-routing-test-token");
  await until(() => text().includes("Public routing form"));
  assert.equal(dom.window.location.pathname, "/feedback/public-routing-test-token");
  assert.ok(document.querySelector("textarea"));
  assert.ok(requests.some((request) => request.path === "/api/v1/public/feedback/public-routing-test-token"));
  assert.ok(!requests.some((request) => request.path.includes("/auth/") || request.path.includes("/projects/")));
});

test("every workspace page remains reachable directly after code splitting", async () => {
  for (const screen of ["overview", "feedback", "user-needs", "requirements", "analysis", "matching-review", "reports", "settings"]) {
    const path = `/projects/${P1}/${screen}`;
    await mount(path);
    await until(() => !!document.querySelector(`a[aria-current='page'][href='${path}']`) && !document.querySelector("[role='status']"));
    assert.equal(dom.window.location.pathname, path);
    assert.ok(!text().includes("Không thể tải trang"), screen);
    await React.act(async () => root.unmount()); root = null;
  }
});

// Gap 2C: real React/router/API-client integration, with isolated in-memory HTTP fixtures.
function setupMatching() {
  matchingRows = [matchingFixture(P1, NEED, RUN)];
  matchingFeedback = [{ id: SOURCE_FEEDBACK, project_id: P1, content: "Tôi muốn đăng nhập bằng Google.",
    source: "SURVEY", category: "FUNCTIONAL", status: "ANALYZED", is_noise: false,
    feedback_date: date, created_at: date, updated_at: date, grouped_needs: [] }];
  matchingNeeds = [need];
}
function inputWithLabel(label: string) {
  return [...document.querySelectorAll("label")].find((item) => item.firstChild?.textContent === label)?.querySelector("input,textarea,select");
}
async function change(element, value: string) {
  assert.ok(element, "Expected a form field");
  await React.act(async () => {
    const prototype = element.tagName === "SELECT" ? dom.window.HTMLSelectElement.prototype : element.tagName === "TEXTAREA" ? dom.window.HTMLTextAreaElement.prototype : dom.window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value")!.set!.call(element, value);
    element.dispatchEvent(new dom.window.Event(element.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
}
async function selectResolution(action: string) {
  await click(document.querySelector(`[data-testid="matching-resolution"] input[name^="resolution-"][value="${action}"]`));
}
async function prepareResolution(action = "LINK_EXISTING") {
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution(action);
  if (action === "LINK_EXISTING") await until(() => !button("Áp dụng quyết định ghép")?.disabled);
  await change(matchingNote(), "BA đã đối chiếu phản hồi và nhu cầu.");
  await click(button("Áp dụng quyết định ghép"));
  await until(() => document.querySelector("[data-matching-confirmation]"));
}
function matchingNote() { return document.querySelector("[data-testid=matching-review-note]"); }
function confirmationButton() {
  return [...document.querySelectorAll("[data-matching-confirmation] button")].find((item) => item.textContent === "Áp dụng quyết định ghép");
}
function resolutionPosts() { return requests.filter((request) => request.method === "POST" && request.path.endsWith("/resolve")); }

test("matching queue loads pending proposals, details and independent backend score/AI confidence", async () => {
  setupMatching();
  matchingFeedback[0].content = "LIVE TEXT MUST NOT REPLACE MATCHING SNAPSHOT";
  await mount(`/projects/${P1}/matching-review`);
  await until(() => text().includes("Tôi muốn đăng nhập bằng Google."));
  assert.ok(requests.some((request) => request.path.endsWith("/matching-proposals") && request.query?.includes("status=PENDING_REVIEW")));
  await click([...document.querySelectorAll("a")].find((item) => item.textContent === "Xem đề xuất"));
  await until(() => document.querySelector("[data-testid='matching-explanation']"));
  assert.equal(dom.window.location.pathname, `/projects/${P1}/matching-review/${PROPOSAL}`);
  assert.match(document.querySelector("[data-testid='backend-matching-score']")!.textContent!, /78,6/);
  assert.match(document.querySelector("[data-testid='matching-ai-confidence']")!.textContent!, /10%.*Thấp/);
  assert.ok(text().includes("Hành vi mong muốn") && text().includes("Tương đồng câu chữ"));
  assert.ok(text().includes("LLM và backend đề xuất kết quả khác nhau"));
  assert.ok(text().includes("0.7625000") && text().includes("structured_dice_vi_v1"));
  assert.ok(text().includes("Khảo sát"));
  assert.ok(!text().includes("LIVE TEXT MUST NOT REPLACE MATCHING SNAPSHOT"));
});

test("matching detail localizes veto, unknown and near-tie without recalculating decisions", async () => {
  setupMatching();
  const row = matchingRows[0];
  row.reason = "top_candidates_too_close";
  row.matching_snapshot.candidate_scores[0].exclusions = ["different_action"];
  row.matching_snapshot.candidate_scores[0].review_reasons = ["unknown_action", "missing_context:timing"];
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => text().includes("Điều kiện loại trừ"));
  assert.ok(text().includes("Các ứng viên đầu có điểm bằng nhau hoặc gần nhau"));
  assert.ok(text().includes("Hành động khác nhau") && text().includes("Chưa xác định hành động"));
  assert.ok(text().includes("Một phía thiếu ngữ cảnh: Thời điểm"));
  assert.ok(!text().includes("different_action") && !text().includes("NEEDS_REVIEW"));
});

test("matching details also render English labels and preserve separate scores", async () => {
  setupMatching(); dom.window.localStorage.setItem("reqforge.language", "EN");
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-explanation']"));
  assert.ok(text().includes("Matching proposal details"));
  assert.match(document.querySelector("[data-testid='backend-matching-score']")!.textContent!, /78.6%/);
  assert.match(document.querySelector("[data-testid='matching-ai-confidence']")!.textContent!, /10%.*Low/);
  assert.ok(text().includes("Experimental thresholds"));
  assert.ok(!text().includes("NEEDS_REVIEW"));
});

test("LINK_EXISTING requires confirmation, preserves a supplied note, refreshes sources and never confirms a Need", async () => {
  setupMatching();
  const snapshot = structuredClone(matchingRows[0].matching_snapshot);
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution();
  assert.equal(resolutionPosts().length, 0);
  const needsReads = requests.filter((request) => request.path.endsWith("/needs")).length;
  const feedbackReads = requests.filter((request) => request.path.endsWith("/feedback")).length;
  await click(confirmationButton());
  await until(() => text().includes("Đề xuất đã kết thúc và không thể xử lý lần nữa."));
  assert.deepEqual(resolutionPosts()[0].body, { resolution: "LINK_EXISTING", need_id: NEED, review_note: "BA đã đối chiếu phản hồi và nhu cầu." });
  assert.equal(resolutionPosts().length, 1);
  assert.equal(need.status, "CANDIDATE"); assert.equal(events.length, 0);
  assert.deepEqual(matchingRows[0].matching_snapshot, snapshot);
  assert.ok(requests.filter((request) => request.path.endsWith("/needs")).length > needsReads);
  assert.ok(requests.filter((request) => request.path.endsWith("/feedback")).length > feedbackReads);
  assert.ok(!requests.some((request) => /\/(confirm|reject|approve)$/.test(request.path)));
});

test("CREATE_NEW saves BA-edited Candidate and it is reachable through User Needs routing", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution("CREATE_NEW");
  await change(inputWithLabel("Tiêu đề"), "Nhu cầu BA vừa tạo");
  await change(inputWithLabel("Mô tả"), "Nội dung được BA chỉnh lại trước khi lưu.");
  await prepareResolution("CREATE_NEW");
  await click(confirmationButton());
  await until(() => createdNeed && text().includes("Đề xuất đã kết thúc"));
  assert.deepEqual(resolutionPosts()[0].body, { resolution: "CREATE_NEW", title: "Nhu cầu BA vừa tạo", description: "Nội dung được BA chỉnh lại trước khi lưu.", review_note: "BA đã đối chiếu phản hồi và nhu cầu." });
  assert.equal(createdNeed.status, "CANDIDATE"); assert.equal(events.length, 0);
  await click([...document.querySelectorAll("a")].find((item) => item.getAttribute("href") === `/projects/${P1}/user-needs/${CREATED_NEED}`));
  await until(() => dom.window.location.pathname.endsWith(CREATED_NEED) && text().includes("Nhu cầu BA vừa tạo"));
  assert.ok(!requests.some((request) => request.path.endsWith("/confirm")));
});

test("NO_NEED closes only the matching proposal and refresh does not resubmit", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution("NO_NEED"); await click(confirmationButton());
  await until(() => matchingRows[0].status === "NO_NEED" && text().includes("Đề xuất đã kết thúc"));
  assert.deepEqual(resolutionPosts()[0].body, { resolution: "NO_NEED", review_note: "BA đã đối chiếu phản hồi và nhu cầu." });
  assert.equal(matchingFeedback[0].status, "ANALYZED");
  assert.equal(events.length, 0);
  await click(button("Làm mới"));
  await until(() => !text().includes("Đang tải..."));
  assert.equal(resolutionPosts().length, 1);
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
});

test("VIEWER reads matching details but cannot open a resolution form", async () => {
  setupMatching(); projectRole = "VIEWER";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => text().includes("Chỉ xem. Thành viên"));
  assert.ok(text().includes("Tôi muốn đăng nhập bằng Google."));
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
  assert.equal(resolutionPosts().length, 0);
});

test("409 from another reviewer reloads final state and prevents a second resolution", async () => {
  setupMatching(); resolveBehavior = "conflict";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution(); await click(confirmationButton());
  await until(() => text().includes("Đề xuất đã thay đổi") && text().includes("Đề xuất đã kết thúc"));
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
  assert.equal(resolutionPosts().length, 1);
  assert.ok(requests.filter((request) => request.path.endsWith(`/matching-proposals/${PROPOSAL}`)).length >= 2);
});

test("a backend veto leaves the proposal pending without an automatic fallback resolution", async () => {
  setupMatching(); resolveBehavior = "veto";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution(); await click(confirmationButton());
  await until(() => text().includes("Đã tải lại trạng thái đề xuất") && !document.querySelector("[data-matching-confirmation]"));
  assert.equal(matchingRows[0].status, "PENDING_REVIEW");
  assert.equal(matchingFeedback[0].grouped_needs.length, 0);
  assert.equal(matchingNeeds.length, 1); assert.equal(events.length, 0);
  assert.equal(resolutionPosts().length, 1);
  assert.ok(!text().includes("Unsafe backend exception"));
});

test("uncertain network response after commit is reconciled without a duplicate write", async () => {
  setupMatching(); resolveBehavior = "networkAfter";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution(); await click(confirmationButton());
  await until(() => text().includes("Chưa xác nhận được kết quả") && text().includes("Đề xuất đã kết thúc"));
  assert.equal(resolutionPosts().length, 1);
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
});

test("403 resolves to localized permission error even if cached project role was editor", async () => {
  setupMatching(); resolveBehavior = "forbidden";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution(); await click(confirmationButton());
  await until(() => text().includes("Bạn không có quyền xử lý đề xuất này."));
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
  assert.ok(!text().includes("Forbidden"));
});

test("queue filter and pagination use API metadata and survive direct URL/remount", async () => {
  setupMatching();
  matchingRows = Array.from({ length: 21 }, (_, index) => ({ ...structuredClone(matchingRows[0]), id: `77777777-7777-4777-8777-${String(index + 1).padStart(12, "0")}` }));
  await mount(`/projects/${P1}/matching-review`);
  await until(() => document.querySelectorAll("a").length > 20 && text().includes("Trang 1 / 2"));
  await click(document.querySelector(`[aria-label='Đề xuất ghép cần xem xét: Sau']`));
  await until(() => text().includes("Trang 2 / 2"));
  assert.ok(dom.window.location.search.includes("page=2"));
  const url = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(url); await until(() => text().includes("Trang 2 / 2"));
  await change(inputWithLabel("Trạng thái"), "APPLIED");
  await until(() => text().includes("Không có đề xuất ghép trong danh sách này."));
  assert.ok(requests.some((request) => request.path.endsWith("/matching-proposals") && request.query?.includes("status=APPLIED")));
});

test("legacy matching data has no fabricated score and a direct proposal URL survives refresh", async () => {
  setupMatching(); matchingRows[0].matching_score = null; matchingRows[0].matching_snapshot = {};
  const path = `/projects/${P1}/matching-review/${PROPOSAL}`;
  await mount(path); await until(() => text().includes("Chưa có điểm matching lịch sử"));
  assert.equal(document.querySelector("[data-testid='backend-matching-score'] strong")?.textContent, undefined);
  assert.ok(document.querySelector("[data-testid='backend-matching-score']")!.textContent!.includes("N/A"));
  assert.ok(document.querySelector("[data-testid='matching-ai-confidence']")!.textContent!.includes("N/A"));
  await React.act(async () => root.unmount()); root = null;
  await mount(path); await until(() => document.querySelector("[data-testid='matching-explanation']"));
  assert.equal(dom.window.location.pathname, path);
});

test("matching loading, error/retry and unavailable detail states hide technical errors", async () => {
  setupMatching(); matchingListFailure = 503;
  await mount(`/projects/${P1}/matching-review`);
  await until(() => text().includes("Không thể tải danh sách đề xuất ghép."));
  assert.ok(!text().includes("SQL internal error"));
  matchingListFailure = 0; await click(button("Thử lại"));
  await until(() => text().includes("Tôi muốn đăng nhập bằng Google."));
  matchingDetailFailure = 404;
  await click([...document.querySelectorAll("a")].find((item) => item.textContent === "Xem đề xuất"));
  await until(() => text().includes("Đề xuất không tồn tại hoặc bạn không còn quyền truy cập."));
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
});

test("Feedback Analysis uses persisted matching summary and links to the exact pending proposal", async () => {
  setupMatching(); matchingFeedback[0].status = "NEW";
  feedbackAnalysisOutput = { feedback_results: [{ feedback_id: SOURCE_FEEDBACK }], candidate_needs: Array(99).fill({}),
    feedback_mappings: [], matching_summary: { processed_feedback_count: 1, created_need_count: 0,
      linked_existing_feedback_count: 0, no_need_feedback_count: 0, pending_feedback_count: 1, pending_proposal_count: 1 },
    matching_proposals: [{ id: PROPOSAL, feedback_id: SOURCE_FEEDBACK, status: "PENDING_REVIEW" }] };
  await mount(`/projects/${P1}/feedback`);
  await until(() => text().includes("Tôi muốn đăng nhập bằng Google."));
  await click(document.querySelector("table button[role='switch']"));
  await click(button("Phân tích mục đã chọn (1)"));
  await until(() => document.querySelector("input[type=checkbox]"));
  await click([...document.querySelectorAll("button")].filter((item) => item.textContent?.trim() === "Phân tích mục đã chọn (1)").at(-1));
  await until(() => text().includes("1 phản hồi vẫn cần BA xem xét"));
  assert.ok(text().includes("Nhu cầu ứng viên đã tạo"));
  assert.ok(!document.querySelector("[data-testid='analysis-matching-summary']")!.textContent!.includes("99"));
  assert.equal(matchingFeedback[0].status, "ANALYZED");
  await click(button("Xem đề xuất"));
  await until(() => dom.window.location.pathname.endsWith(PROPOSAL) && text().includes("Chi tiết đề xuất ghép"));
  assert.ok(dom.window.location.search.includes(`analysis_run_id=${RUN}`));
});

test("Analysis history links to proposals for the matching source run", async () => {
  setupMatching(); lastRunType = "feedback";
  await mount(`/projects/${P1}/analysis`);
  await until(() => button("Xem xét đề xuất ghép"));
  await click(button("Xem xét đề xuất ghép"));
  await until(() => dom.window.location.pathname.endsWith("/matching-review"));
  assert.ok(dom.window.location.search.includes(`analysis_run_id=${RUN}`));
});

test("matching queue displays loading until its read completes", async () => {
  setupMatching();
  let release;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  matchingGate = ({ path }) => path.endsWith("/matching-proposals") ? gate : undefined;
  try {
    await mount(`/projects/${P1}/matching-review`);
    await until(() => requests.some((request) => request.path.endsWith("/matching-proposals")));
    assert.ok(document.querySelector("[aria-label='Đề xuất ghép cần xem xét'] [role='status']"));
    assert.ok(!text().includes("Không có đề xuất ghép trong danh sách này."));
    await React.act(async () => release());
    await until(() => text().includes("Tôi muốn đăng nhập bằng Google."));
  } finally { release(); }
});

test("pending resolve disables confirmation and prevents duplicate submissions", async () => {
  setupMatching();
  let release;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  matchingGate = ({ method, path }) => method === "POST" && path.endsWith("/resolve") ? gate : undefined;
  try {
    await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
    await prepareResolution(); await click(confirmationButton());
    await until(() => resolutionPosts().length === 1);
    assert.ok([...document.querySelectorAll("[data-matching-confirmation] button")].every((item) => item.disabled));
    await click(document.querySelector("[data-matching-confirmation] button:last-child"));
    assert.equal(resolutionPosts().length, 1);
    await React.act(async () => release());
    await until(() => text().includes("Đề xuất đã kết thúc"));
    assert.equal(resolutionPosts().length, 1);
  } finally { release(); }
});

test("network failure blocks resubmission until latest state can be reloaded", async () => {
  setupMatching(); resolveBehavior = "networkBefore";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution(); matchingDetailFailure = 503;
  await click(confirmationButton());
  await until(() => text().includes("Chưa xác nhận được kết quả") && !document.querySelector("[data-matching-confirmation]"));
  assert.ok(button("Áp dụng quyết định ghép")?.disabled);
  assert.equal(resolutionPosts().length, 1);
  matchingDetailFailure = 0; resolveBehavior = "ok";
  await click(button("Làm mới"));
  await until(() => !button("Áp dụng quyết định ghép")?.disabled);
  await prepareResolution(); await click(confirmationButton());
  await until(() => text().includes("Đề xuất đã kết thúc"));
  assert.equal(resolutionPosts().length, 2);
});

test("whitespace-only review note cannot open confirmation or save", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution("NO_NEED");
  await change(matchingNote(), "   ");
  await click(button("Áp dụng quyết định ghép"));
  await until(() => document.querySelector("[data-testid='matching-resolution'] [role='alert']"));
  assert.ok(!document.querySelector("[data-matching-confirmation]"));
  assert.equal(resolutionPosts().length, 0);
});

test("eligible Need selector uses server pagination/search and excludes rejected Needs", async () => {
  setupMatching();
  matchingNeeds = [need, ...Array.from({ length: 20 }, (_, index) => ({ ...need,
    id: index === 19 ? SECOND_NEED : `bbbbbbbb-bbbb-4bbb-8bbb-${String(index + 1).padStart(12, "0")}`,
    title: index === 19 ? "Nhu cầu ngoài trang đầu" : `Candidate ${index}` })),
    { ...need, id: CREATED_NEED, title: "Rejected must be excluded", status: "REJECTED" }];
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => text().includes("Trang 1 / 2") && document.querySelector("[data-testid='matching-resolution']"));
  assert.ok(!document.querySelector("[data-testid=matching-need-picker]").textContent.includes("Rejected must be excluded"));
  await click(document.querySelector("[aria-label='Chọn nhu cầu hợp lệ: Sau']"));
  await until(() => document.querySelector("[data-testid=matching-need-picker]").textContent.includes("Nhu cầu ngoài trang đầu"));
  await click(document.querySelector(`[data-testid="matching-need-picker"] input[value="${SECOND_NEED}"]`));
  await until(() => !button("Áp dụng quyết định ghép")?.disabled);
  await change(inputWithLabel("Tìm nhu cầu hợp lệ"), "ngoài trang đầu");
  await until(() => requests.some((request) => request.path.endsWith("/needs") && new URLSearchParams(request.query).get("search") === "ngoài trang đầu"));
  assert.ok(document.querySelector("[data-testid=matching-selected-target]").textContent.includes("Nhu cầu ngoài trang đầu"));
  assert.ok(!resolutionPosts().length);
});

test("late proposal response cannot replace a newer deep link detail", async () => {
  setupMatching();
  matchingRows.push({ ...structuredClone(matchingRows[0]), id: SECOND_NEED,
    matching_snapshot: { ...structuredClone(matchingRows[0].matching_snapshot), feedback: { content: "Phản hồi ở đề xuất mới hơn" } } });
  let release;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  matchingGate = ({ method, path }) => method === "GET" && path.endsWith(`/matching-proposals/${PROPOSAL}`) ? gate : undefined;
  try {
    await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
    await until(() => [...document.querySelectorAll("a")].filter((item) => item.textContent === "Xem đề xuất").length === 2);
    await click(document.querySelector(`a[href='/projects/${P1}/matching-review/${SECOND_NEED}']`));
    await until(() => document.querySelector("[data-testid='matching-explanation']")?.textContent?.includes("Phản hồi ở đề xuất mới hơn"));
    await React.act(async () => release());
    assert.ok(dom.window.location.pathname.endsWith(SECOND_NEED));
    assert.ok(document.querySelector("[data-testid='matching-explanation']")!.textContent!.includes("Phản hồi ở đề xuất mới hơn"));
  } finally { release(); }
});


test("requirement editor sends the token of the content it actually opened", async () => {
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Chỉnh sửa"));
  const originalToken = requirement.content_etag;
  await click(button("Chỉnh sửa"));
  await until(() => document.querySelector("textarea"));
  await change(document.querySelector("textarea"), "Requirement edited safely by the BA.");
  await click(button("Lưu"));
  await until(() => requests.some((request) => request.method === "PATCH"));
  const request = requests.find((request) => request.method === "PATCH")!;
  assert.equal(request.ifMatch, originalToken);
  await until(() => text().includes("Requirement edited safely by the BA.") && !button("Lưu"));
});

test("requirement stale save keeps its draft and does not fetch a newer token to overwrite", async () => {
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Chỉnh sửa"));
  const originalToken = requirement.content_etag;
  await click(button("Chỉnh sửa"));
  await until(() => document.querySelector("textarea"));
  await change(document.querySelector("textarea"), "My unsaved draft");
  requirement.content_etag = '"another-reviewer-version"';
  requirement.description = "Other editor committed this content";
  await click(button("Lưu"));
  await until(() => text().includes("Bản nháp được giữ lại"));
  assert.equal(document.querySelector("textarea")!.value, "My unsaved draft");
  assert.equal(requirement.description, "Other editor committed this content");
  assert.equal(requests.filter((request) => request.method === "PATCH").length, 1);
  assert.equal(requests.find((request) => request.method === "PATCH")!.ifMatch, originalToken);
});


test("a no-op Requirement Save keeps server validation current", async () => {
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Chỉnh sửa"));
  const token = requirement.content_etag;
  await click(button("Chỉnh sửa"));
  await until(() => button("Lưu"));
  await click(button("Lưu"));
  await until(() => requests.some((request) => request.method === "PATCH") && !button("Lưu"));
  assert.equal(requirement.content_etag, token);
  assert.equal(requirement.validation_outdated, false);
  assert.ok(!text().includes("Kết quả kiểm tra đã lỗi thời"));
});

function setupVersions(count = 3) {
  versionRows = Array.from({ length: count }, (_, index) => versionFixture(index + 1, REQ, P1));
  requirement.current_version_number = count;
  requirement.version_history_status = "RECORDED";
  requirement.recorded_edit_count = count - 1;
}
const history = () => document.querySelector("[data-testid='version-history']");
const historyText = () => history()?.textContent ?? "";
async function openVersion(n: number) { await click(document.querySelector(`[aria-label='Xem nội dung phiên bản: Phiên bản ${n}']`)); }

test("versions list is newest first, current only, with honest actor and distinct run provenance", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  const rows = [...history()!.querySelectorAll("li")];
  assert.ok(rows[0].textContent!.includes("Phiên bản 3"));
  assert.ok(rows[0].textContent!.includes("Phiên bản nội dung hiện tại"));
  assert.ok(!rows[1].textContent!.includes("Phiên bản nội dung hiện tại"));
  assert.ok(rows[0].textContent!.includes("Mã người thực hiện: " + user.id));
  assert.ok(rows[0].textContent!.includes("Người dùng lưu nội dung"));
  assert.ok(rows[2].textContent!.includes("AI tạo yêu cầu"));
  assert.ok(rows[2].textContent!.includes("AnalysisRun tạo thay đổi: " + RUN));
  assert.ok(rows[0].textContent!.includes("AnalysisRun tạo đề xuất gốc: " + RUN));
  assert.ok(!rows[0].textContent!.includes(user.full_name), "API has user IDs, not names");
});

test("version detail fetches full snapshot, escapes text and keeps original confidence separate", async () => {
  setupVersions();
  versionRows[0].content_snapshot.description = '<script>danger()</script>\nNguyên văn đầy đủ';
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  await openVersion(1);
  await until(() => document.querySelector("[data-testid='version-content']"));
  assert.ok(document.querySelector("[data-testid='version-content']")!.textContent!.includes('<script>danger()</script>'));
  assert.equal(document.querySelector("[data-testid='version-content'] script"), null);
  assert.ok(historyText().includes("Độ tin cậy AI của đề xuất gốc: 85%"));
  assert.ok(historyText().includes("Chức năng"));
  assert.ok(!historyText().includes("FUNCTIONAL"));
  assert.ok(requests.some((request) => request.path.endsWith("/versions/1")));
  assert.equal(requirement.description, "Full requirement description");
  assert.equal(requests.filter((request) => request.method !== "GET").length, 0);
});

test("legacy capture is not presented as original authorship and null confidence stays N/A", async () => {
  setupVersions(1);
  Object.assign(versionRows[0], { actor_type: "SYSTEM", change_kind: "LEGACY_CAPTURE", actor_user_id: null,
    change_analysis_run_id: null, proposal_source_analysis_run_id: null });
  versionRows[0].content_snapshot.confidence = null;
  await mount(`/projects/${P1}/requirements/${REQ}?version=1`);
  await until(() => document.querySelector("[data-testid='version-content']"));
  assert.ok(historyText().includes("Không khẳng định là phiên bản gốc"));
  assert.ok(historyText().includes("Hệ thống"));
  assert.ok(historyText().includes("Độ tin cậy AI của đề xuất gốc: N/A"));
  assert.ok(!historyText().includes("AnalysisRun tạo thay đổi:"));
});

test("unrecorded legacy empty state does not claim absence of past edits", async () => {
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => historyText().includes("Chưa có phiên bản nội dung được ghi nhận"));
  assert.ok(historyText().includes("Có thể đã có chỉnh sửa trước đây"));
  assert.ok(text().includes("Chưa có lịch sử kiểm duyệt được ghi nhận"));
});

test("compare uses scoped API differences, preserves Unicode and highlights only changed fields", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  await change(inputWithLabel("Phiên bản trước"), "1");
  await change(inputWithLabel("Phiên bản sau"), "3");
  await click(button("So sánh phiên bản"));
  await until(() => document.querySelector("[data-testid='version-comparison']"));
  const comparison = document.querySelector("[data-testid='version-comparison']")!;
  assert.ok(comparison.textContent!.includes("Mô tả đầy đủ V1"));
  assert.ok(comparison.textContent!.includes("Mô tả đầy đủ V3"));
  assert.equal(comparison.querySelectorAll("h5").length, 2);
  assert.ok(!comparison.textContent!.includes("Ngữ cảnh bổ sung"));
  const request = requests.find((request) => request.path.endsWith("/versions/compare"))!;
  assert.equal(new URLSearchParams(request.query).get("from_version"), "1");
  assert.equal(new URLSearchParams(request.query).get("to_version"), "3");
});

test("comparing identical content displays no differences without inventing edits", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}?from_version=1&to_version=1`);
  await until(() => historyText().includes("Không có khác biệt ở các trường nội dung"));
  assert.equal(versionRows.length, 3);
});

test("versions are paginated server-side; a version outside the first page opens by number", async () => {
  setupVersions(21);
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => historyText().includes("Trang 1 / 2"));
  assert.equal(history()!.querySelectorAll("li").length, 20);
  await click(document.querySelector("[aria-label='Trang phiên bản sau']"));
  await until(() => historyText().includes("Trang 2 / 2"));
  assert.equal(history()!.querySelectorAll("li").length, 1);
  await openVersion(1);
  await until(() => document.querySelector("[data-testid='version-content']"));
  assert.ok(dom.window.location.search.includes("versions_page=2"));
  assert.ok(dom.window.location.search.includes("version=1"));
});

for (const status of [403, 404, 503]) {
  test(`version list ${status} is localized, hides internal errors and supports retry`, async () => {
    setupVersions(); versionFailure = status;
    await mount(`/projects/${P1}/requirements/${REQ}`);
    await until(() => history()?.querySelector("[role='alert']"));
    assert.ok(historyText().includes(status === 403 ? "Bạn không có quyền" : status === 404 ? "không tồn tại" : "Không thể tải lịch sử"));
    assert.ok(!historyText().includes("Internal SQL"));
    versionFailure = 0;
    await click([...history()!.querySelectorAll("button")].find((item) => item.textContent === "Thử lại"));
    await until(() => history()?.querySelectorAll("li").length === 3);
  });
}

test("version detail and compare not found are separate localized failures", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}?version=99&from_version=1&to_version=99`);
  await until(() => document.querySelector("[data-testid='version-detail'] [role='alert']") && history()?.querySelectorAll("[role='alert']").length === 2);
  assert.ok(historyText().includes("Yêu cầu hoặc phiên bản không tồn tại"));
  assert.equal(requirement.description, "Full requirement description");
});

test("history loading is visible and a late detail response cannot overwrite a newer selection", async () => {
  setupVersions();
  let releaseList, releaseDetail;
  const listGate = new Promise<void>((resolve) => { releaseList = resolve; });
  const detailGate = new Promise<void>((resolve) => { releaseDetail = resolve; });
  matchingGate = ({ path }) => path.endsWith("/versions") ? listGate : path.endsWith("/versions/1") ? detailGate : undefined;
  try {
    await mount(`/projects/${P1}/requirements/${REQ}`);
    await until(() => history()?.querySelector("[role='status']"));
    await React.act(async () => releaseList());
    await until(() => history()?.querySelectorAll("li").length === 3);
    await openVersion(1);
    await until(() => requests.some((request) => request.path.endsWith("/versions/1")));
    await openVersion(2);
    await until(() => document.querySelector("[data-testid='version-content']")?.textContent?.includes("Mô tả đầy đủ V2"));
    await React.act(async () => releaseDetail());
    assert.ok(document.querySelector("[data-testid='version-content']")!.textContent!.includes("Mô tả đầy đủ V2"));
  } finally { releaseList(); releaseDetail(); }
});

test("version deep link and compare survive refresh; browser Back/Forward restores selected snapshots", async () => {
  setupVersions();
  const url = `/projects/${P1}/requirements/${REQ}?version=1&from_version=1&to_version=3`;
  await mount(url);
  await until(() => document.querySelector("[data-testid='version-content']") && document.querySelector("[data-testid='version-comparison']"));
  await openVersion(2);
  await until(() => document.querySelector("[data-testid='version-content']")?.textContent?.includes("Mô tả đầy đủ V2"));
  await React.act(async () => dom.window.history.back());
  await until(() => document.querySelector("[data-testid='version-content']")?.textContent?.includes("Mô tả đầy đủ V1"));
  await React.act(async () => dom.window.history.forward());
  await until(() => document.querySelector("[data-testid='version-content']")?.textContent?.includes("Mô tả đầy đủ V2"));
  const refreshed = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(refreshed);
  await until(() => document.querySelector("[data-testid='version-content']")?.textContent?.includes("Mô tả đầy đủ V2") && document.querySelector("[data-testid='version-comparison']"));
});

test("successful content save refetches versions while no-op save creates no additional content history", async () => {
  setupVersions(1);
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 1);
  const fetches = requests.filter((request) => request.path.endsWith("/versions")).length;
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("textarea"), "A newly saved Requirement description");
  await click(button("Lưu"));
  await until(() => history()?.querySelectorAll("li").length === 2 && !button("Lưu"));
  assert.ok(requests.filter((request) => request.path.endsWith("/versions")).length > fetches);
  await click(button("Chỉnh sửa"));
  await click(button("Lưu"));
  await until(() => !button("Lưu"));
  assert.equal(versionRows.length, 2);
});

test("Approve and Reopen refresh history without presenting decisions as content versions", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  await click(button("Duyệt"));
  await until(() => button("Mở lại để chỉnh sửa"));
  await click(button("Mở lại để chỉnh sửa"));
  await until(() => events.length === 2 && text().includes("Đã mở lại"));
  assert.equal(versionRows.length, 3);
  assert.equal(requirement.current_version_number, 3);
  assert.ok(historyText().includes("Quyết định kiểm duyệt"));
  assert.ok(historyText().includes("Phiên bản nội dung hiện tại"));
});

test("412 can fetch the latest saved content read-only while preserving draft and original If-Match", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Chỉnh sửa"));
  const original = requirement.content_etag;
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("textarea"), "Keep this unsaved draft");
  requirement.content_etag = '"other-editor-token"';
  requirement.description = "New server content";
  await click(button("Lưu"));
  await until(() => document.querySelector("[data-testid='save-conflict']"));
  await click(button("Xem nội dung mới nhất"));
  await until(() => document.querySelector("[data-testid='latest-saved-content']"));
  assert.ok(document.querySelector("[data-testid='latest-saved-content']")!.textContent!.includes("New server content"));
  assert.equal(document.querySelector("textarea")!.value, "Keep this unsaved draft");
  await click(button("Lưu"));
  await until(() => requests.filter((request) => request.method === "PATCH").length === 2);
  assert.ok(requests.filter((request) => request.method === "PATCH").every((request) => request.ifMatch === original));
  assert.equal(requirement.description, "New server content");
});

test("server 428 has distinct guidance and retains the editable draft", async () => {
  patchFailure = 428;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Chỉnh sửa"));
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("textarea"), "Draft on 428");
  await click(button("Lưu"));
  await until(() => text().includes("thiếu điều kiện phiên bản nội dung (428)"));
  assert.equal(document.querySelector("textarea")!.value, "Draft on 428");
  assert.equal(requirement.description, "Full requirement description");
});

test("missing client token fails closed without sending a PATCH or discarding the draft", async () => {
  requirement.content_etag = undefined;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Chỉnh sửa"));
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("textarea"), "Unsaved without a token");
  await click(button("Lưu"));
  await until(() => text().includes("thiếu điều kiện phiên bản nội dung (428)"));
  assert.equal(requests.filter((request) => request.method === "PATCH").length, 0);
  assert.equal(document.querySelector("textarea")!.value, "Unsaved without a token");
});

test("AI suggestion preview keeps its draft and captured token when a stale Save fails", async () => {
  issueRows = [{ id: NEED, requirement_id: REQ, issue_type: "AMBIGUITY", severity: "MEDIUM", description: "Issue requiring a human edit", evidence: "excerpt", suggestion: null, suggested_change: "Clarify the behavior", suggested_requirement: "AI suggestion requiring human review", confidence: null, status: "OPEN", source_analysis_run_id: RUN, resolved_at: null, resolved_by_id: null, created_at: date, updated_at: date }];
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Xem thêm"));
  await click(button("Xem thêm"));
  await until(() => button("Áp dụng gợi ý"));
  const original = requirement.content_etag;
  await click(button("Áp dụng gợi ý"));
  await until(() => document.querySelector("textarea")?.value === "AI suggestion requiring human review");
  await change(document.querySelector("textarea"), "BA changed the AI suggestion before saving");
  requirement.content_etag = '"concurrent-save-token"';
  await click(button("Lưu bản chỉnh sửa"));
  await until(() => document.querySelector("[data-testid='save-conflict']"));
  assert.equal(document.querySelector("textarea")!.value, "BA changed the AI suggestion before saving");
  assert.equal(requests.find((request) => request.method === "PATCH")!.ifMatch, original);
  assert.equal(events.length, 0);
  assert.equal(issueRows[0].status, "OPEN");
  assert.equal(requirement.description, "Full requirement description");
});

test("Viewer can read versions and compare, with no edit or snapshot mutation controls", async () => {
  setupVersions(); projectRole = "VIEWER";
  await mount(`/projects/${P1}/requirements/${REQ}?version=1&from_version=1&to_version=3`);
  await until(() => document.querySelector("[data-testid='version-comparison']") && document.querySelector("[data-testid='version-content']"));
  assert.ok(!button("Chỉnh sửa"));
  assert.ok(!button("Lưu"));
  assert.equal(requests.filter((request) => request.method !== "GET").length, 0);
});

test("English version UI is localized without translating snapshot text", async () => {
  setupVersions(); dom.window.localStorage.setItem("reqforge.language", "EN");
  await mount(`/projects/${P1}/requirements/${REQ}?version=2`);
  await until(() => document.querySelector("[data-testid='version-content']"));
  assert.ok(historyText().includes("Version history"));
  assert.ok(historyText().includes("Human save"));
  assert.ok(historyText().includes("Nội dung tiêu đề V2"));
  assert.ok(!historyText().includes("Người dùng lưu nội dung"));
});

test("content edit marks validation outdated; Revalidate keeps the saved content version unchanged", async () => {
  setupVersions(1);
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 1);
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("textarea"), "Changed content requires validation again");
  await click(button("Lưu"));
  await until(() => !button("Lưu") && requirement.validation_outdated && history()?.querySelectorAll("li").length === 2);
  assert.ok(!button("Duyệt"));
  await click(button("Kiểm tra lại yêu cầu"));
  await until(() => !requirement.validation_outdated && button("Duyệt"));
  assert.equal(versionRows.length, 2);
  assert.equal(requirement.current_version_number, 2);
});

test("INCONSISTENT history has a warning and cannot label any row as current", async () => {
  setupVersions(); requirement.version_history_status = "INCONSISTENT";
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  assert.ok(historyText().includes("Nội dung hiện tại và lịch sử không nhất quán"));
  assert.ok(!historyText().includes("Phiên bản nội dung hiện tại"));
});

test("invalid version query cannot send invalid numeric API paths or compare requests", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}?version=-1&versions_page=0&from_version=NaN&to_version=3`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  assert.ok(!requests.some((request) => request.path.endsWith("/versions/-1") || request.path.endsWith("/versions/compare")));
  assert.ok(requests.some((request) => request.path.endsWith("/versions") && new URLSearchParams(request.query).get("page") === "1"));
});

test("Review History displays its saved version binding rather than inferring from the current head", async () => {
  setupVersions();
  events = [event("APPROVED", "NEEDS_REVIEW", "APPROVED")];
  events[0].proposal_snapshot.requirement_version = { id: versionRows[0].id, version_number: 1, content_hash: versionRows[0].content_hash, binding: "EXACT_SNAPSHOT" };
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => text().includes("Phiên bản nội dung lúc quyết định kiểm duyệt"));
  const row = [...document.querySelectorAll("dt")].find((node) => node.textContent === "Phiên bản nội dung lúc quyết định kiểm duyệt")!;
  assert.equal(row.nextElementSibling!.textContent, "Phiên bản 1");
  assert.equal(requirement.current_version_number, 3);
  assert.ok(!text().includes("EXACT_SNAPSHOT"));
});

test("refreshing history sees a new head without replacing an open editor draft or its token", async () => {
  setupVersions();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => history()?.querySelectorAll("li").length === 3);
  const original = requirement.content_etag;
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("textarea"), "Draft stays while refreshing versions");
  versionRows.push(versionFixture(4, REQ, P1));
  requirement.current_version_number = 4; requirement.content_etag = '"external-v4-token"';
  await click(button("Làm mới phiên bản"));
  await until(() => history()?.querySelectorAll("li").length === 4);
  assert.equal(document.querySelector("textarea")!.value, "Draft stays while refreshing versions");
  await click(button("Lưu"));
  await until(() => document.querySelector("[data-testid='save-conflict']"));
  assert.equal(requests.find((request) => request.method === "PATCH")!.ifMatch, original);
});

test("a saved unversioned review binding remains explicitly unrecorded despite new content versions", async () => {
  setupVersions();
  events = [event("REJECTED", "NEEDS_REVIEW", "REJECTED")];
  events[0].proposal_snapshot.requirement_version = { id: null, version_number: null, content_hash: null, binding: "UNVERSIONED_AT_CAPTURE" };
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => text().includes("Chưa ghi nhận phiên bản nội dung tại thời điểm chụp"));
  assert.ok(!text().includes("UNVERSIONED_AT_CAPTURE"));
});

const matchingPanel = () => document.querySelector("[data-testid='matching-review-panel']");
const targetRadio = (id: string) => document.querySelector(`[data-testid="matching-need-picker"] input[name^="target-"][value="${id}"]`);
const confirmation = () => document.querySelector("[data-matching-confirmation]");
function noSuggestedTarget() {
  matchingRows[0].proposed_need_id = null;
  matchingRows[0].llm_proposed_need_id = null;
}
async function keyboard(key: string, shiftKey = false) {
  await React.act(async () => document.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key, shiftKey, bubbles: true, cancelable: true })));
}

test("proposal opens in a viewport drawer with BA decisions before collapsed technical analysis", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review`);
  await until(() => [...document.querySelectorAll("a")].some((node) => node.textContent === "Xem đề xuất"));
  await click([...document.querySelectorAll("a")].find((node) => node.textContent === "Xem đề xuất"));
  await until(() => matchingPanel()?.querySelector("[data-testid='matching-resolution']"));
  const panel = matchingPanel()!;
  const form = panel.querySelector("[data-testid='matching-resolution']")!;
  const details = panel.querySelector("[data-testid='matching-analysis-details']")!;
  assert.equal(panel.getAttribute("role"), "dialog");
  assert.equal(panel.getAttribute("aria-modal"), "true");
  assert.ok(panel.className.includes("right-0") && panel.className.includes("100dvh") && panel.className.includes("md:w-"));
  assert.ok(document.querySelector("[data-testid='matching-panel-body']")!.className.includes("overflow-y-auto"));
  assert.ok(form.compareDocumentPosition(details) & 4, "BA decisions must precede technical analysis");
  assert.ok(!details.contains(form));
  assert.equal(details.open, false);
  assert.ok(details.textContent!.includes("Phiên bản thuật toán"));
  assert.ok(!panel.querySelector("[data-testid='backend-matching-score']")!.closest("details"));
  assert.ok(!panel.querySelector("[data-testid='matching-ai-confidence']")!.closest("details"));
  assert.ok(panel.textContent!.includes("Quyết định ghép của BA"));
  assert.ok(panel.textContent!.includes("Tìm và chọn nhu cầu người dùng đích"));
  assert.ok([...panel.querySelectorAll('input[type="radio"]')].length >= 3);
  assert.equal(document.body.style.overflow, "hidden");
  assert.ok(document.getElementById("root")!.hasAttribute("inert"));
});

test("drawer close returns to the queue filters and restores trigger focus and background scrolling", async () => {
  setupMatching();
  const queue = `/projects/${P1}/matching-review?status=PENDING_REVIEW&page=1`;
  await mount(queue);
  await until(() => [...document.querySelectorAll("a")].some((node) => node.textContent === "Xem đề xuất"));
  const trigger = [...document.querySelectorAll("a")].find((node) => node.textContent === "Xem đề xuất")!;
  trigger.focus();
  await click(trigger);
  await until(() => matchingPanel());
  await click(document.querySelector("[aria-label='Đóng đề xuất']"));
  await until(() => !matchingPanel());
  assert.equal(dom.window.location.pathname + dom.window.location.search, queue);
  assert.equal(document.body.style.overflow, "");
  assert.equal(document.getElementById("root")!.hasAttribute("inert"), false);
  assert.ok(document.activeElement === trigger || document.activeElement?.hasAttribute("data-matching-queue-heading"), "Focus should return to the trigger or refreshed queue heading");
});

test("drawer preserves Back/Forward, refresh and direct-link close without depending on list membership", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review?status=ALL`);
  await until(() => [...document.querySelectorAll("a")].some((node) => node.textContent === "Xem đề xuất"));
  await click([...document.querySelectorAll("a")].find((node) => node.textContent === "Xem đề xuất"));
  await until(() => matchingPanel()?.querySelector("[data-testid='matching-explanation']"));
  await React.act(async () => dom.window.history.back());
  await until(() => !matchingPanel());
  await React.act(async () => dom.window.history.forward());
  await until(() => matchingPanel()?.querySelector("[data-testid='matching-explanation']"));
  const copied = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(copied);
  await until(() => matchingPanel()?.querySelector("[data-testid='matching-explanation']"));
  await click(document.querySelector("[aria-label='Đóng đề xuất']"));
  await until(() => !matchingPanel());
  assert.equal(dom.window.location.pathname, `/projects/${P1}/matching-review`);
  assert.equal(dom.window.location.search, "?status=ALL");
});

test("Escape closes only the confirmation first; drawer traps focus and closes on the next Escape", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => matchingPanel()?.querySelector("[data-testid='matching-resolution']"));
  const detailsSummary = matchingPanel()!.querySelector("[data-testid='matching-analysis-details'] > summary")!;
  detailsSummary.focus();
  await keyboard("Tab");
  assert.ok(document.activeElement === matchingPanel()!.querySelector("button"), "Tab should wrap to the panel header");
  await keyboard("Tab", true);
  assert.ok(document.activeElement === detailsSummary, "Shift Tab should wrap to the final visible control");
  await prepareResolution();
  assert.ok(confirmation());
  await keyboard("Escape");
  await until(() => !confirmation());
  assert.ok(matchingPanel());
  assert.equal(resolutionPosts().length, 0);
  await keyboard("Escape");
  await until(() => !matchingPanel());
});

test("a newly created live Need outside the analysis snapshot is selectable and resolves LINK_EXISTING", async () => {
  setupMatching(); noSuggestedTarget();
  matchingRows[0].matching_snapshot.candidate_scores = [];
  createdNeed = { ...need, id: CREATED_NEED, title: "Nhu cầu vừa được tạo trong lần phân tích", evidence_count: 1 };
  matchingNeeds = [createdNeed];
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution("LINK_EXISTING");
  await until(() => targetRadio(CREATED_NEED));
  assert.ok(button("Áp dụng quyết định ghép")!.disabled);
  assert.ok(matchingPanel()!.textContent!.includes("Chưa có ứng viên được chấm điểm tại thời điểm phân tích"));
  await click(targetRadio(CREATED_NEED));
  await until(() => !button("Áp dụng quyết định ghép")!.disabled);
  await change(matchingNote(), "Chọn đích hiện có, không sửa snapshot cũ.");
  await click(button("Áp dụng quyết định ghép"));
  await until(() => confirmation());
  assert.ok(confirmation()!.textContent!.includes(createdNeed.title));
  await click(confirmationButton());
  await until(() => matchingRows[0].status === "APPLIED");
  assert.equal(resolutionPosts()[0].body.need_id, CREATED_NEED);
  assert.equal(events.length, 0);
  assert.equal(createdNeed.status, "CANDIDATE");
  assert.equal(matchingRows[0].matching_snapshot.candidate_scores.length, 0);
});

test("empty current eligible Needs is distinct from no historical candidates and blocks LINK_EXISTING", async () => {
  setupMatching(); noSuggestedTarget(); matchingNeeds = [];
  matchingRows[0].matching_snapshot.candidate_scores = [];
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution("LINK_EXISTING");
  await until(() => document.querySelector("[data-testid='matching-empty-needs']"));
  assert.ok(matchingPanel()!.textContent!.includes("Hiện chưa có nhu cầu Ứng viên hoặc Đã xác nhận"));
  assert.ok(matchingPanel()!.textContent!.includes("Chưa có ứng viên được chấm điểm tại thời điểm phân tích"));
  assert.ok(button("Áp dụng quyết định ghép")!.disabled);
  await selectResolution("CREATE_NEW");
  assert.ok(inputWithLabel("Tiêu đề") && inputWithLabel("Mô tả") && matchingNote());
  assert.equal(resolutionPosts().length, 0);
});

test("an empty Candidate group reveals Confirmed results and allows an explicit destination choice", async () => {
  setupMatching(); noSuggestedTarget();
  need.status = "CONFIRMED";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution("LINK_EXISTING");
  await until(() => button("Xem Đã xác nhận (1)"));
  assert.ok(button("Đã xác nhận (1)"));
  assert.ok(!matchingPanel()!.textContent!.includes("Hiện chưa có nhu cầu Ứng viên hoặc Đã xác nhận"));
  await click(button("Xem Đã xác nhận (1)"));
  await until(() => targetRadio(NEED));
  assert.equal(targetRadio(NEED).checked, false);
  await click(targetRadio(NEED));
  await until(() => !button("Áp dụng quyết định ghép")!.disabled);
  assert.ok(document.querySelector("[data-testid='matching-selected-target']")!.textContent!.includes("Đã xác nhận"));
});

test("a suggested Confirmed target opens its group automatically and can be cleared", async () => {
  setupMatching(); need.status = "CONFIRMED";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => targetRadio(NEED) && document.querySelector("[data-testid='matching-selected-target']"));
  assert.equal(button("Đã xác nhận (1)")!.getAttribute("aria-pressed"), "true");
  assert.equal(targetRadio(NEED).checked, true);
  await click(button("Bỏ chọn đích"));
  assert.ok(button("Áp dụng quyết định ghép")!.disabled);
  assert.ok(matchingPanel()!.textContent!.includes("Hãy chọn nhu cầu đích trước khi áp dụng"));
});

test("no search results offers clear search instead of claiming there are no eligible Needs", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => targetRadio(NEED));
  await change(inputWithLabel("Tìm nhu cầu hợp lệ"), "Không tìm thấy tên này");
  await until(() => document.querySelector("[data-testid='matching-empty-needs']"));
  assert.ok(matchingPanel()!.textContent!.includes("Không tìm thấy nhu cầu hợp lệ theo từ khóa"));
  assert.ok(!matchingPanel()!.textContent!.includes("Hiện chưa có nhu cầu Ứng viên hoặc Đã xác nhận"));
  assert.ok(document.querySelector("[data-testid='matching-selected-target']"));
  await click(button("Xóa tìm kiếm"));
  await until(() => targetRadio(NEED));
  assert.equal(targetRadio(NEED).checked, true);
});

test("refresh destinations fetches Needs created after opening without altering the analysis snapshot", async () => {
  setupMatching(); noSuggestedTarget(); matchingNeeds = [];
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution']"));
  await selectResolution("LINK_EXISTING");
  await until(() => document.querySelector("[data-testid='matching-empty-needs']"));
  const frozen = structuredClone(matchingRows[0].matching_snapshot);
  createdNeed = { ...need, id: CREATED_NEED, title: "Nhu cầu mới sau khi mở panel" };
  matchingNeeds.push(createdNeed);
  await click(button("Làm mới nhu cầu đích"));
  await until(() => targetRadio(CREATED_NEED));
  assert.deepEqual(matchingRows[0].matching_snapshot, frozen);
  assert.equal(resolutionPosts().length, 0);
});

for (const status of [403, 404, 503]) {
  test(`eligible Need lookup ${status} shows a retryable error instead of an empty selector`, async () => {
    setupMatching();
    await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
    await until(() => targetRadio(NEED));
    eligibleNeedsFailure = status;
    await click(button("Làm mới nhu cầu đích"));
    await until(() => document.querySelector("[data-testid='matching-need-picker'] [role='alert']"));
    assert.ok(matchingPanel()!.textContent!.includes("Không thể tải nhu cầu người dùng hợp lệ"));
    assert.ok(!matchingPanel()!.textContent!.includes("Private SQL"));
    assert.ok(!document.querySelector("[data-testid='matching-empty-needs']"));
    eligibleNeedsFailure = 0;
    await click([...document.querySelectorAll("[data-testid='matching-need-picker'] button")].find((item) => item.textContent === "Thử lại"));
    await until(() => targetRadio(NEED));
  });
}

test("a newly selected destination cannot submit using the previously verified Need", async () => {
  setupMatching(); matchingNeeds.push({ ...need, id: SECOND_NEED, title: "Đích thứ hai" });
  let release;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  try {
    await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
    await until(() => targetRadio(SECOND_NEED) && !button("Áp dụng quyết định ghép")!.disabled);
    matchingGate = ({ path }) => path.endsWith(`/needs/${SECOND_NEED}`) ? gate : undefined;
    await click(targetRadio(SECOND_NEED));
    await until(() => requests.some((request) => request.path.endsWith(`/needs/${SECOND_NEED}`)));
    assert.ok(button("Áp dụng quyết định ghép")!.disabled);
    assert.equal(resolutionPosts().length, 0);
    await React.act(async () => release());
    await until(() => !button("Áp dụng quyết định ghép")!.disabled);
    assert.ok(document.querySelector("[data-testid='matching-selected-target']")!.textContent!.includes("Đích thứ hai"));
  } finally { release(); }
});

test("Editor can decide in the drawer; Viewer remains read-only with technical details available", async () => {
  setupMatching(); projectRole = "EDITOR";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await prepareResolution("NO_NEED");
  assert.ok(confirmation()!.textContent!.includes("Xác nhận phản hồi không hình thành nhu cầu"));
  await click(confirmationButton());
  await until(() => matchingRows[0].status === "NO_NEED");
  assert.equal(events.length, 0);
  await React.act(async () => root.unmount()); root = null;
  projectRole = "VIEWER";
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => matchingPanel()?.querySelector("[data-testid='matching-explanation']"));
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
  assert.ok(document.querySelector("[data-testid='matching-analysis-details']"));
});

for (const action of ["LINK_EXISTING", "CREATE_NEW"]) {
  for (const note of ["", "  \n\t "]) {
    test(`${action} accepts an optional ${note ? "whitespace" : "empty"} note and sends null only after confirmation`, async () => {
      setupMatching();
      const snapshot = structuredClone(matchingRows[0].matching_snapshot);
      await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
      await until(() => document.querySelector("[data-testid='matching-resolution']"));
      await selectResolution(action);
      if (action === "LINK_EXISTING") await until(() => !button("Áp dụng quyết định ghép")?.disabled);
      assert.ok(inputWithLabel("Ghi chú (không bắt buộc)"));
      assert.equal(matchingNote().required, false);
      await change(matchingNote(), note);
      await click(button("Áp dụng quyết định ghép"));
      await until(() => confirmation());
      assert.ok(confirmation()!.textContent!.includes("Không có ghi chú"));
      assert.equal(resolutionPosts().length, 0);
      await click(confirmationButton());
      await until(() => document.querySelector("[data-testid='matching-resolution-result']"));
      assert.equal(resolutionPosts()[0].body.review_note, null);
      assert.equal(resolutionPosts()[0].body.resolution, action);
      assert.ok(document.querySelector("[data-testid='matching-resolution-result']")!.textContent!.includes("Không có ghi chú"));
      assert.deepEqual(matchingRows[0].matching_snapshot, snapshot);
      assert.equal(events.length, 0);
    });
  }
}

for (const note of ["", " \n\t"]) {
  test(`NO_NEED requires a meaningful ${note ? "whitespace" : "empty"} note with a localized inline error`, async () => {
    setupMatching();
    await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
    await until(() => document.querySelector("[data-testid='matching-resolution']"));
    await selectResolution("NO_NEED");
    assert.ok(inputWithLabel("Ghi chú (bắt buộc)"));
    assert.equal(matchingNote().required, true);
    assert.equal(matchingNote().getAttribute("aria-required"), "true");
    await change(matchingNote(), note);
    await click(button("Áp dụng quyết định ghép"));
    await until(() => matchingPanel()!.textContent!.includes("Hãy nhập lý do xác nhận phản hồi không hình thành nhu cầu"));
    assert.equal(matchingNote().getAttribute("aria-invalid"), "true");
    assert.ok(!confirmation());
    assert.equal(resolutionPosts().length, 0);
    assert.equal(matchingRows[0].status, "PENDING_REVIEW");
  });
}

test("changing resolution updates required labels without discarding a supplied note", async () => {
  setupMatching();
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => matchingNote());
  await change(matchingNote(), "BA supplied an optional explanation");
  await selectResolution("NO_NEED");
  assert.ok(inputWithLabel("Ghi chú (bắt buộc)"));
  assert.equal(matchingNote().value, "BA supplied an optional explanation");
  await selectResolution("CREATE_NEW");
  assert.ok(inputWithLabel("Ghi chú (không bắt buộc)"));
  assert.equal(matchingNote().value, "BA supplied an optional explanation");
});

test("a resolved legacy proposal with no note or an existing note renders without rewriting it", async () => {
  setupMatching();
  Object.assign(matchingRows[0], { status: "APPLIED", resolution: "LINK_EXISTING", final_need_id: NEED,
    reviewed_by_id: user.id, resolved_at: date, review_note: null });
  await mount(`/projects/${P1}/matching-review/${PROPOSAL}`);
  await until(() => document.querySelector("[data-testid='matching-resolution-result']"));
  assert.ok(document.querySelector("[data-testid='matching-resolution-result']")!.textContent!.includes("Không có ghi chú"));
  matchingRows[0].review_note = "Ghi chú lịch sử vẫn được giữ nguyên";
  await click(button("Làm mới"));
  await until(() => document.querySelector("[data-testid='matching-resolution-result']")!.textContent!.includes("Ghi chú lịch sử vẫn được giữ nguyên"));
  assert.equal(resolutionPosts().length, 0);
  assert.ok(!document.querySelector("[data-testid='matching-resolution']"));
});

function importFixture(index = 0) {
  return { id: `batch-${index}`, project_id: P1, filename: `survey_${index}.xlsx`, imported_count: 15, imported_by_id: user.id, created_at: date, status: "ACTIVE", undone_at: null, undone_by_id: null };
}
async function openImportHistory() {
  await mount(`/projects/${P1}/feedback`);
  await until(() => button("Lịch sử nhập"));
  await click(button("Lịch sử nhập"));
  await until(() => document.querySelector("[data-import-history]"));
}
function undoConfirmation() { return document.querySelector("[data-import-undo-confirmation]"); }

test("import history confirms exact file/count, prevents double submit and refreshes feedback", async () => {
  importRows = [importFixture()];
  await openImportHistory();
  await until(() => button("Hoàn tác nhập"));
  assert.equal(requests.filter((r) => r.method === "POST").length, 0);
  await click(button("Hoàn tác nhập"));
  assert.match(undoConfirmation().textContent, /survey_0.xlsx/);
  assert.match(undoConfirmation().textContent, /15 phản hồi/);
  await click([...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hủy"));
  assert.equal(requests.filter((r) => r.method === "POST").length, 0);
  await click(button("Hoàn tác nhập"));
  const apply = [...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hoàn tác nhập");
  await React.act(async () => { apply.click(); apply.click(); });
  await until(() => text().includes("Đã hoàn tác nhập"));
  assert.equal(requests.filter((r) => r.method === "POST" && r.path.endsWith("/undo")).length, 1);
  assert.ok(requests.filter((r) => r.path.endsWith("/feedback")).length >= 2);
  assert.equal(button("Hoàn tác nhập"), undefined);
});

test("import history viewer reads without undo; pagination, empty and backend unavailable are explicit", async () => {
  projectRole = "VIEWER"; importRows = Array.from({ length: 21 }, (_, i) => importFixture(i));
  await openImportHistory(); await until(() => text().includes("survey_0.xlsx"));
  assert.equal(button("Hoàn tác nhập"), undefined);
  await click([...document.querySelectorAll("[data-import-history] nav button")][1]);
  await until(() => text().includes("survey_20.xlsx"));
  assert.ok(!document.querySelector("[data-import-history]").textContent.includes("survey_0.xlsx"));
  importRows = []; await click(button("Làm mới lịch sử"));
  await until(() => text().includes("Chưa có lần nhập được ghi nhận"));
  importFailure = 404; await click(button("Làm mới lịch sử"));
  await until(() => text().includes("Chưa truy cập được lịch sử nhập"));
  assert.ok(!text().includes("SQL error"));
  importFailure = 0; await click(button("Làm mới lịch sử"));
  await until(() => text().includes("Chưa có lần nhập được ghi nhận"));
});

test("import dependency conflict preserves batch and displays safe localized explanation", async () => {
  importRows = [importFixture()]; importUndoBehavior = "blocked";
  await openImportHistory(); await until(() => button("Hoàn tác nhập"));
  await click(button("Hoàn tác nhập"));
  await click([...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hoàn tác nhập"));
  await until(() => text().includes("đã được tham chiếu trong lịch sử AI"));
  assert.equal(importRows[0].status, "ACTIVE");
  assert.ok(button("Hoàn tác nhập"));
});

test("lost undo response refetches committed status without a duplicate POST", async () => {
  importRows = [importFixture()]; importUndoBehavior = "networkAfter";
  await openImportHistory(); await until(() => button("Hoàn tác nhập"));
  await click(button("Hoàn tác nhập"));
  await click([...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hoàn tác nhập"));
  await until(() => text().includes("Đã hoàn tác nhập"));
  assert.equal(button("Hoàn tác nhập"), undefined);
  assert.equal(requests.filter((r) => r.method === "POST" && r.path.endsWith("/undo")).length, 1);
});

test("import history has loading and retry without exposing backend errors", async () => {
  let release; const gate = new Promise<void>((resolve) => { release = resolve; });
  matchingGate = async ({ path }) => { if (path.endsWith("/import-batches")) await gate; };
  await openImportHistory();
  assert.match(document.querySelector("[data-import-history]").textContent, /Đang tải/);
  importFailure = 500;
  await React.act(async () => release());
  await until(() => text().includes("Không thể tải lịch sử nhập"));
  assert.ok(!text().includes("SQL error"));
  importFailure = 0; await click(button("Làm mới lịch sử"));
  await until(() => text().includes("Chưa có lần nhập được ghi nhận"));
});

test("undo forbidden response is localized and leaves imported feedback untouched", async () => {
  importRows = [importFixture()]; importUndoBehavior = "forbidden";
  await openImportHistory(); await until(() => button("Hoàn tác nhập"));
  await click(button("Hoàn tác nhập"));
  await click([...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hoàn tác nhập"));
  await until(() => text().includes("Bạn không có quyền hoàn tác"));
  assert.equal(importRows[0].status, "ACTIVE");
});

function setImportMembers(batch, count = 2) {
  importMembers[batch.id] = Array.from({ length: count }, (_, index) => ({
    feedback_id: `${batch.id}-feedback-${index}`,
    feedback: { id: `${batch.id}-feedback-${index}`, project_id: batch.project_id, import_batch_id: batch.id,
      content: `${batch.filename} feedback row ${index + 1}`, status: "NEW", source: "SURVEY", feedback_date: date,
      created_at: date, updated_at: date, user_segment: null, context: null, notes: null, category: null,
      is_noise: false, public_form_id: null, submitted_by_id: user.id, archived_at: null },
  }));
}
async function openImportDetail(batchId) {
  await until(() => document.querySelector(`[data-import-batch="${batchId}"]`));
  await click([...document.querySelectorAll(`[data-import-batch="${batchId}"] button`)].find((item) => item.textContent === "Xem chi tiết lần nhập"));
  await until(() => document.querySelector(`[data-import-detail="${batchId}"]`));
}

test("IMP02 opens correct batch details with original metadata and current feedback only", async () => {
  const first = { ...importFixture(0), imported_count: 2 }, second = { ...importFixture(1), imported_count: 2 };
  importRows = [second, first]; setImportMembers(first); setImportMembers(second);
  await openImportHistory(); await openImportDetail(first.id);
  await until(() => text().includes("survey_0.xlsx feedback row 1"));
  const detail = document.querySelector("[data-import-detail]");
  assert.ok(detail.textContent.includes(user.id));
  assert.ok(detail.textContent.includes("2 phản hồi"));
  assert.ok(detail.textContent.includes("Đang có hiệu lực"));
  assert.ok(detail.textContent.includes("không phải snapshot nội dung lúc nhập"));
  assert.ok(detail.textContent.includes("Khảo sát"));
  assert.ok(!detail.textContent.includes("survey_1.xlsx feedback"));
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
  await click(button("Quay lại lịch sử nhập"));
  await openImportDetail(second.id);
  await until(() => text().includes("survey_1.xlsx feedback row 1"));
  assert.ok(!text().includes("survey_0.xlsx feedback row"));
});

test("IMP02 undo refreshes open details, preserves metadata/IDs, and leaves other batch available", async () => {
  importRows = [{ ...importFixture(0), imported_count: 2 }, { ...importFixture(1), imported_count: 2 }];
  importRows.forEach((batch) => setImportMembers(batch));
  await openImportHistory(); await openImportDetail("batch-0");
  await until(() => text().includes("survey_0.xlsx feedback row 1"));
  await click(button("Hoàn tác nhập"));
  await click([...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hoàn tác nhập"));
  await until(() => text().includes("không còn nội dung Feedback đã xóa"));
  assert.ok(!text().includes("survey_0.xlsx feedback row"));
  assert.equal(document.querySelectorAll("[data-import-member]").length, 2);
  assert.ok(document.querySelector('[data-import-member="batch-0-feedback-0"]'));
  assert.equal(button("Hoàn tác nhập"), undefined);
  await click(button("Quay lại lịch sử nhập"));
  await openImportDetail("batch-1");
  await until(() => text().includes("survey_1.xlsx feedback row 1"));
});

test("IMP02 viewers can inspect paginated member lists and missing rows without undo", async () => {
  projectRole = "VIEWER"; importRows = [{ ...importFixture(), imported_count: 21 }];
  setImportMembers(importRows[0], 21);
  importMembers["batch-0"][0].feedback = null;
  await openImportHistory(); await openImportDetail("batch-0");
  await until(() => document.querySelectorAll("[data-import-member]").length === 20);
  assert.ok(text().includes("Phản hồi không còn trong lần nhập này"));
  assert.equal(button("Hoàn tác nhập"), undefined);
  await click([...document.querySelectorAll("[data-import-detail] nav button")][1]);
  await until(() => text().includes("survey_0.xlsx feedback row 21"));
  assert.ok(!text().includes("survey_0.xlsx feedback row 2" + "0"));
  assert.ok(requests.some((r) => r.path.endsWith("/batch-0/feedback") && r.query?.includes("page=2")));
});

for (const status of [403, 404, 500]) {
  test(`IMP02 detail ${status} clears content, is localized and can retry`, async () => {
    importRows = [importFixture()]; setImportMembers(importRows[0]); importMembersFailure = status;
    await openImportHistory(); await openImportDetail("batch-0");
    await until(() => text().includes(status === 500 ? "Không thể tải chi tiết lần nhập" : "Không tìm thấy lần nhập"));
    assert.ok(!text().includes("Private member query error"));
    assert.ok(!document.querySelector("[data-import-member]"));
    importMembersFailure = 0; await click(button("Tải lại chi tiết lần nhập"));
    await until(() => text().includes("survey_0.xlsx feedback row 1"));
  });
}

test("IMP02 loading/back navigation cannot publish a delayed previous batch response", async () => {
  importRows = [importFixture(0), importFixture(1)]; importRows.forEach((batch) => setImportMembers(batch));
  let release; const gate = new Promise<void>((resolve) => { release = resolve; });
  matchingGate = async ({ path }) => { if (path.endsWith("/import-batches/batch-0/feedback")) await gate; };
  await openImportHistory(); await openImportDetail("batch-0");
  assert.ok(document.querySelector("[data-import-detail]").textContent.includes("Đang tải"));
  await click(button("Quay lại lịch sử nhập"));
  await openImportDetail("batch-1");
  await until(() => text().includes("survey_1.xlsx feedback row 1"));
  await React.act(async () => release());
  assert.ok(!text().includes("survey_0.xlsx feedback row"));
});

test("IMP02 empty member list is explicit and never invents feedback content", async () => {
  importRows = [importFixture()];
  await openImportHistory(); await openImportDetail("batch-0");
  await until(() => text().includes("Không có ID phản hồi được ghi nhận"));
  assert.equal(document.querySelectorAll("[data-import-member]").length, 0);
});

test("IMP02 switching project cannot retain another project's import detail or feedback", async () => {
  importRows = [importFixture(0), { ...importFixture(1), project_id: P2 }];
  importRows.forEach((batch) => setImportMembers(batch));
  await openImportHistory(); await openImportDetail("batch-0");
  await until(() => text().includes("survey_0.xlsx feedback row 1"));
  await click([...document.querySelectorAll("button")].find((item) => item.querySelector("p")?.textContent?.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/feedback']`));
  await until(() => dom.window.location.pathname === `/projects/${P2}/feedback` && text().includes("Routing Project Two"));
  assert.ok(!text().includes("survey_0.xlsx feedback row"));
  if (!document.querySelector("[data-import-history]")) await click(button("Lịch sử nhập"));
  await until(() => document.querySelector('[data-import-batch="batch-1"]'));
  assert.ok(!document.querySelector('[data-import-batch="batch-0"]'));
  await openImportDetail("batch-1");
  await until(() => text().includes("survey_1.xlsx feedback row 1"));
  assert.ok(requests.some((r) => r.path === `/api/v1/projects/${P2}/feedback/import-batches/batch-1/feedback`));
});

test("IMP02 losing history access clears cached metadata rather than displaying it behind an error", async () => {
  importRows = [importFixture()];
  await openImportHistory(); await until(() => text().includes("survey_0.xlsx"));
  importFailure = 403; await click(button("Làm mới lịch sử"));
  await until(() => text().includes("Chưa truy cập được lịch sử nhập"));
  assert.ok(!document.querySelector("[data-import-batch]"));
  assert.equal(button("Hoàn tác nhập"), undefined);
});

function setupFileOrigins() {
  importRows = [importFixture(0), importFixture(1)];
  importRows.forEach((batch) => setImportMembers(batch, 2));
  matchingFeedback = importRows.map((batch) => ({ ...importMembers[batch.id][0].feedback,
    created_at: "2000-01-01T00:00:00Z", feedback_date: "2000-01-01T00:00:00Z",
    origin: { kind: "FILE_IMPORT", import_batch: { ...batch }, batch_position: 1 },
  }));
}
async function openFeedbackRow(content) {
  await until(() => [...document.querySelectorAll("table tbody tr")].some((row) => row.textContent?.includes(content)));
  await click([...document.querySelectorAll("table tbody tr")].find((row) => row.textContent?.includes(content)));
  await until(() => document.querySelector("[data-feedback-origin]"));
}
function originSection() { return document.querySelector("[data-feedback-origin]"); }

test("IMP03 A/B provenance uses the correct batch and actual import time, not feedback creation time", async () => {
  setupFileOrigins();
  await mount(`/projects/${P1}/feedback`);
  await openFeedbackRow(matchingFeedback[0].content);
  assert.ok(originSection().textContent.includes("survey_0.xlsx"));
  assert.ok(originSection().textContent.includes(user.id));
  assert.ok(originSection().textContent.includes(new Date(date).toLocaleString("vi-VN")));
  assert.ok(!originSection().textContent.includes("2000"));
  assert.ok(originSection().textContent.includes("Thứ tự trong lần nhập"));
  assert.ok(originSection().textContent.includes("chưa ghi số dòng trong file gốc"));
  assert.ok(originSection().textContent.includes("không phải snapshot ban đầu lúc nhập"));
  await openFeedbackRow(matchingFeedback[1].content);
  await until(() => originSection()?.textContent?.includes("survey_1.xlsx"));
  assert.ok(!originSection().textContent.includes("survey_0.xlsx"));
});

for (const scenario of [
  { origin: { kind: "MANUAL" }, label: "Nhập thủ công" },
  { origin: { kind: "UNKNOWN" }, label: "Không có thông tin nguồn" },
  { origin: undefined, label: "Không có thông tin nguồn" },
  { origin: { kind: "PUBLIC_FORM" }, label: "Biểu mẫu phản hồi công khai" },
]) {
  test(`IMP03 displays ${scenario.origin?.kind ?? "legacy DTO"} without inventing file metadata`, async () => {
    setupFileOrigins();
    matchingFeedback = [{ ...matchingFeedback[0], import_batch_id: null,
      source: "MANUAL_RECORD", origin: scenario.origin }];
    await mount(`/projects/${P1}/feedback`);
    await openFeedbackRow(matchingFeedback[0].content);
    assert.ok(originSection().textContent.includes(scenario.label));
    assert.ok(!originSection().textContent.includes("survey_0.xlsx"));
    assert.equal(button("Xem lần nhập này"), undefined);
  });
}

test("IMP03 viewer opens the exact import batch in the existing detail UI without write actions", async () => {
  setupFileOrigins(); projectRole = "VIEWER";
  await mount(`/projects/${P1}/feedback`);
  await openFeedbackRow(matchingFeedback[1].content);
  await click(button("Xem lần nhập này"));
  await until(() => document.querySelector('[data-import-detail="batch-1"]')?.textContent?.includes("survey_1.xlsx feedback row 1"));
  assert.equal(button("Hoàn tác nhập"), undefined);
  assert.ok(requests.some((r) => r.path.endsWith("/import-batches/batch-1/feedback")));
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
});

test("IMP03 origin survives a manual feedback edit without replacing import metadata", async () => {
  setupFileOrigins();
  await mount(`/projects/${P1}/feedback`);
  await openFeedbackRow(matchingFeedback[0].content);
  const before = originSection().textContent;
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("[data-feedback-detail] textarea"), "Updated live Feedback content");
  await click(button("Lưu"));
  await until(() => requests.some((r) => r.method === "PATCH"));
  await until(() => !document.querySelector("[data-feedback-detail] textarea"));
  assert.equal(originSection().textContent, before);
});

test("IMP03 Undo through origin's batch link clears the deleted feedback detail", async () => {
  setupFileOrigins();
  await mount(`/projects/${P1}/feedback`);
  await openFeedbackRow(matchingFeedback[0].content);
  await click(button("Xem lần nhập này"));
  await until(() => document.querySelector('[data-import-detail="batch-0"]')?.textContent?.includes("survey_0.xlsx feedback row 1"));
  await click(button("Hoàn tác nhập"));
  await click([...undoConfirmation().querySelectorAll("button")].find((b) => b.textContent === "Hoàn tác nhập"));
  await until(() => !document.querySelector("[data-feedback-detail]"));
  await until(() => text().includes("không còn nội dung Feedback đã xóa"));
  assert.ok(!document.querySelector("[data-feedback-origin]"));
});

test("IMP03 project navigation hides cached feedback origin from the previous project", async () => {
  setupFileOrigins();
  await mount(`/projects/${P1}/feedback`);
  await openFeedbackRow(matchingFeedback[0].content);
  await click([...document.querySelectorAll("button")].find((item) => item.querySelector("p")?.textContent?.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/feedback']`));
  await until(() => text().includes("Routing Project Two") && dom.window.location.pathname.includes(P2));
  assert.equal(document.querySelector("[data-feedback-origin]"), null);
  assert.equal(document.querySelector("[data-feedback-detail]"), null);
});

test("IMP03 never labels an undone batch from a stale/incomplete DTO as a live file origin", async () => {
  setupFileOrigins();
  matchingFeedback[0].origin.import_batch.status = "UNDONE";
  await mount(`/projects/${P1}/feedback`);
  await openFeedbackRow(matchingFeedback[0].content);
  assert.ok(originSection().textContent.includes("Không có thông tin nguồn"));
  assert.ok(!originSection().textContent.includes("survey_0.xlsx"));
  assert.equal(button("Xem lần nhập này"), undefined);
});

function setupFilterRows(count = 125) {
  setupFileOrigins();
  const base = matchingFeedback[0]; importRows = [];
  matchingFeedback = Array.from({ length: count }, (_, index) => ({ ...base,
    id: `filter-row-${index}`, content: `Unique filter feedback ${index}`, import_batch_id: null,
    origin: { kind: "MANUAL" }, created_at: new Date(Date.UTC(2026, 10, 17, 0, index)).toISOString(),
  }));
}
function feedbackTableRows() { return [...document.querySelectorAll("table tbody tr")]; }
function listPageRequests() { return requests.filter((r) => r.path === `/api/v1/projects/${P1}/feedback` && r.query?.includes("tab=")); }
function filterField(label) { return document.querySelector(`[data-feedback-filters] [aria-label="${label}"]`); }

test("IMP04 searches beyond the initial 100 records and filters at server before pagination", async () => {
  setupFilterRows();
  await mount(`/projects/${P1}/feedback`);
  await until(() => feedbackTableRows().length === 20);
  assert.ok(text().includes("125 kết quả"));
  await click(document.querySelector('[aria-label="Tổng kết quả"] button:last-child'));
  await until(() => dom.window.location.search.includes("fb_page=2") && feedbackTableRows().length === 20);
  await change(document.querySelector('input[placeholder="Tìm kiếm phản hồi..."]') ?? document.querySelector('input[type="text"]'), "Unique filter feedback 124");
  await until(() => feedbackTableRows().length === 1);
  assert.ok(!dom.window.location.search.includes("fb_page=2"));
  assert.ok(feedbackTableRows()[0].textContent.includes("feedback 124"));
  assert.ok(listPageRequests().some((r) => r.query?.includes("search=Unique+filter+feedback+124") && r.query.includes("page_size=20")));
});

test("IMP04 date+batch filters persist across remount and reset clears all parameters", async () => {
  setupFileOrigins();
  importRows[0].created_at = "2026-11-17T10:00:00Z";
  importRows[1].created_at = "2026-11-20T10:00:00Z";
  await mount(`/projects/${P1}/feedback`); await until(() => feedbackTableRows().length === 2);
  await change(filterField("Từ ngày"), "2026-11-17");
  await change(filterField("Đến ngày"), "2026-11-17");
  await until(() => feedbackTableRows().length === 1);
  await change(filterField("File nguồn / lần nhập"), "batch-0");
  await until(() => dom.window.location.search.includes("fb_batch=batch-0") && feedbackTableRows().length === 1);
  assert.ok(listPageRequests().at(-1).query.includes("origin_kind=FILE_IMPORT"));
  const target = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(target); await until(() => feedbackTableRows().length === 1);
  assert.equal(filterField("Từ ngày").value, "2026-11-17");
  assert.equal(filterField("File nguồn / lần nhập").value, "batch-0");
  await click([...document.querySelectorAll("[data-feedback-filters] button")].find((item) => item.textContent === "Xóa bộ lọc"));
  await until(() => feedbackTableRows().length === 2);
  assert.ok(!dom.window.location.search.includes("fb_"));
});

test("IMP04 invalid date ranges do not query or display stale results", async () => {
  setupFilterRows(2); await mount(`/projects/${P1}/feedback`); await until(() => feedbackTableRows().length === 2);
  await change(filterField("Từ ngày"), "2026-11-18");
  const previous = listPageRequests().length;
  await change(filterField("Đến ngày"), "2026-11-17");
  await until(() => text().includes("Từ ngày không được sau Đến ngày"));
  assert.equal(listPageRequests().length, previous);
  assert.equal(feedbackTableRows().length, 0);
});

test("IMP04 late responses cannot replace a newer origin filter and refresh retains filters", async () => {
  setupFilterRows(2); matchingFeedback[0].origin.kind = "UNKNOWN";
  let release; const gate = new Promise<void>((resolve) => { release = resolve; });
  matchingGate = async ({ path, url }) => { if (path.endsWith("/feedback") && url.searchParams.get("origin_kind") === "MANUAL") await gate; };
  await mount(`/projects/${P1}/feedback`); await until(() => feedbackTableRows().length === 2);
  await change(filterField("Nguồn ghi nhận"), "MANUAL");
  await change(filterField("Nguồn ghi nhận"), "UNKNOWN");
  await until(() => feedbackTableRows().length === 1 && feedbackTableRows()[0].textContent.includes("feedback 0"));
  await React.act(async () => release());
  assert.ok(feedbackTableRows()[0].textContent.includes("feedback 0"));
  await click(button("Làm mới kết quả"));
  await until(() => feedbackTableRows().length === 1);
  assert.equal(filterField("Nguồn ghi nhận").value, "UNKNOWN");
});

test("IMP04 batch picker loads later pages and history applies filename/state/date before paging", async () => {
  setupFilterRows(1); importRows = Array.from({ length: 21 }, (_, index) => importFixture(index));
  await mount(`/projects/${P1}/feedback`); await until(() => button("Tải thêm lần nhập"));
  await click(button("Tải thêm lần nhập"));
  await until(() => [...filterField("File nguồn / lần nhập").options].some((option) => option.value === "batch-20"));
  await click(button("Lịch sử nhập"));
  await until(() => document.querySelector("[data-import-history-filters]"));
  const historyField = (label) => document.querySelector(`[data-import-history-filters] [aria-label="${label}"]`);
  await change(historyField("Tìm tên file"), "survey_20");
  await until(() => document.querySelectorAll("[data-import-batch]").length === 1);
  assert.ok(document.querySelector('[data-import-batch="batch-20"]'));
  await change(historyField("Tất cả trạng thái nhập"), "UNDONE");
  await until(() => !document.querySelector("[data-import-batch]"));
  assert.ok(requests.some((r) => r.path.endsWith("/import-batches") && r.query?.includes("filename=survey_20") && r.query.includes("status=UNDONE") && r.query.includes("page=1")));
});

test("IMP04 does not pretend an older backend applied unsupported ingestion filters", async () => {
  setupFilterRows(1); feedbackFilterContract = undefined;
  await mount(`/projects/${P1}/feedback`);
  await until(() => text().includes("Không thể tải phản hồi"));
  assert.equal(feedbackTableRows().length, 0);
});

function contradictionFixture(index = 0) {
  const evidence = { normalized_content: "cho phep dang nhap google", object_concepts: ["google_account"],
    action_family: "authenticate", action_quote: "dang nhap", polarity: "REQUESTED", directive_quote: "cho phep",
    context_concepts: [], goal_concepts: [], feedback_context: "", user_segment: "" };
  return { feedback_a: { id: SOURCE_FEEDBACK, content: `Cho phép đăng nhập Google ${index}`, status: "NEW" },
    feedback_b: { id: SECOND_NEED, content: `Không cho phép đăng nhập Google ${index}`, status: "ANALYZED" },
    reason_code: "OPPOSITE_REQUEST", assessment: "HEURISTIC_NEEDS_BA_REVIEW",
    evidence_a: evidence, evidence_b: { ...evidence, normalized_content: "khong cho phep dang nhap google", polarity: "OPPOSED", directive_quote: "khong cho phep" } };
}
function contradictionPanel() { return document.querySelector('#feedback-panel-contradictions:not([hidden]) [data-contradictions]'); }
async function openContradictions() {
  await mount(`/projects/${P1}/feedback`);
  await until(() => button("Mâu thuẫn"));
  await click(button("Mâu thuẫn"));
}

test("CON01 viewer reads heuristic pairs and opens authorized live Feedback Detail without writes", async () => {
  projectRole = "VIEWER"; contradictionRows = [contradictionFixture()];
  matchingFeedback = [contradictionRows[0].feedback_a, contradictionRows[0].feedback_b].map((row) => ({ ...row,
    project_id: P1, category: null, source: "SURVEY", is_noise: false, created_at: date, updated_at: date,
    origin: { kind: "UNKNOWN", import_batch: null, batch_position: null },
  }));
  await openContradictions();
  await until(() => contradictionPanel()?.querySelector("article"));
  const panel = contradictionPanel();
  assert.ok(panel.textContent.includes("Cần BA xem xét"));
  assert.ok(panel.textContent.includes("chưa phải mâu thuẫn đã được xác nhận"));
  assert.ok(panel.textContent.includes("có yêu cầu trái ngược"));
  assert.equal([...panel.querySelectorAll("article button")].filter((item) => item.textContent === "Mở chi tiết phản hồi").length, 2);
  assert.ok(panel.textContent.includes("Mới") && panel.textContent.includes("Đã phân tích"));
  await click(panel.querySelector("article button"));
  await until(() => document.querySelector(`[data-feedback-detail='${SOURCE_FEEDBACK}']`));
  assert.ok(contradictionPanel(), "Workspace list stays behind the detail drawer");
  assert.ok(requests.some((r) => r.path === `/api/v1/projects/${P1}/feedback/${SOURCE_FEEDBACK}`));
  assert.ok(requests.every((r) => r.method === "GET"));
  assert.equal(button("Lưu"), undefined);
});

test("CON01 empty result explicitly avoids asserting absence of contradictions", async () => {
  await openContradictions();
  await until(() => contradictionPanel()?.textContent.includes("Chưa phát hiện cặp nghi ngờ"));
  assert.ok(contradictionPanel().textContent.includes("không chứng minh rằng không có mâu thuẫn"));
  assert.equal(contradictionPanel().querySelectorAll("article").length, 0);
});

test("CON01 loading then retry refreshes warnings and hides raw server errors", async () => {
  let release;
  const waiting = new Promise((resolve) => { release = resolve; });
  matchingGate = async ({ path }) => { if (path.endsWith("/potential-contradictions")) await waiting; };
  contradictionFailure = 500;
  await openContradictions();
  await until(() => contradictionPanel()?.textContent.includes("Đang kiểm tra phản hồi"));
  assert.equal(button("Kiểm tra lại").disabled, true);
  await React.act(async () => release());
  await until(() => contradictionPanel()?.querySelector('[role="alert"]'));
  assert.ok(!text().includes("Private SQL error"));
  contradictionFailure = 0; contradictionRows = [contradictionFixture()];
  await click(button("Thử lại"));
  await until(() => contradictionPanel()?.querySelectorAll("article").length === 1);
});

for (const failure of [403, 404, "network"]) test(`CON01 ${failure} error is clear and contains no cached pairs`, async () => {
  contradictionRows = [contradictionFixture()];
  await openContradictions(); await until(() => contradictionPanel()?.querySelector("article"));
  contradictionFailure = failure;
  await click(button("Kiểm tra lại"));
  await until(() => contradictionPanel()?.querySelector('[role="alert"]'));
  assert.equal(contradictionPanel().querySelectorAll("article").length, 0);
  assert.ok(contradictionPanel().textContent.includes(failure === "network" ? "Không thể tải cảnh báo" : "bạn không có quyền xem"));
});

test("CON01 pagination is server-driven and refresh returns to page one", async () => {
  contradictionRows = Array.from({ length: 21 }, (_, index) => {
    const pair = contradictionFixture(index);
    return { ...pair, feedback_a: { ...pair.feedback_a, id: `feedback-${index}` } };
  });
  await openContradictions();
  await until(() => contradictionPanel()?.querySelectorAll("article").length === 20);
  await click([...contradictionPanel().querySelectorAll("button")].find((item) => item.textContent === "Sau"));
  await until(() => contradictionPanel()?.querySelectorAll("article").length === 1);
  assert.ok(contradictionPanel().textContent.includes("Cho phép đăng nhập Google 20"));
  assert.ok(requests.some((r) => r.path.endsWith("/potential-contradictions") && r.query?.includes("page=2")));
  await click(button("Kiểm tra lại"));
  await until(() => contradictionPanel()?.querySelectorAll("article").length === 20);
});

test("CON01 project switch discards a pending warning response from previous project", async () => {
  let release;
  const waiting = new Promise((resolve) => { release = resolve; });
  contradictionRows = [contradictionFixture()];
  matchingGate = async ({ path }) => { if (path.includes(`/projects/${P1}/feedback/potential-contradictions`)) await waiting; };
  await openContradictions();
  await until(() => contradictionPanel()?.textContent.includes("Đang kiểm tra phản hồi"));
  await click(button("Phản hồi"));
  await click([...document.querySelectorAll("button")].find((item) => item.querySelector("p")?.textContent?.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/feedback']`));
  await until(() => dom.window.location.pathname.includes(P2));
  await React.act(async () => release());
  assert.equal(contradictionPanel(), null);
  assert.ok(!text().includes("Không cho phép đăng nhập Google 0"));
});

test("CON01 concurrent removal of pairs clamps the page without claiming no contradictions", async () => {
  contradictionRows = Array.from({ length: 21 }, (_, index) => {
    const pair = contradictionFixture(index);
    return { ...pair, feedback_a: { ...pair.feedback_a, id: `feedback-${index}` } };
  });
  await openContradictions();
  await until(() => contradictionPanel()?.querySelectorAll("article").length === 20);
  contradictionRows = [contradictionRows[0]];
  await click([...contradictionPanel().querySelectorAll("button")].find((item) => item.textContent === "Sau"));
  await until(() => contradictionPanel()?.textContent.includes("Trang 1 / 1 · 1 kết quả"));
  assert.equal(contradictionPanel().querySelectorAll("article").length, 1);
  assert.ok(!contradictionPanel().textContent.includes("Chưa phát hiện cặp nghi ngờ"));
});

test("CON01 English uses the existing localization layer for warnings and empty state", async () => {
  dom.window.localStorage.setItem("reqforge.language", "EN");
  await mount(`/projects/${P1}/feedback`);
  await until(() => button("Contradictions"));
  await click(button("Contradictions"));
  await until(() => text().includes("No suspected pairs were found by the current rules"));
  assert.ok(text().includes("not confirmed contradictions"));
});

function setupConflictReview() {
  const pair = contradictionFixture();
  contradictionRows = [pair];
  conflictState = { case_id: null, revision: 0, status: "UNREVIEWED", token: "a".repeat(64), latest_event: null,
    pair, pair_available: true, feedback: [{ ...pair.feedback_a, excluded: false }, { ...pair.feedback_b, status: "NEW", excluded: false }] };
}
async function openConflictReview() {
  await openContradictions();
  await until(() => button("Xem xét mâu thuẫn"));
  await click(button("Xem xét mâu thuẫn"));
  await until(() => document.querySelector("[data-conflict-review] textarea"));
}
for (const choice of ["KEEP_A_EXCLUDE_B", "KEEP_B_EXCLUDE_A", "NEEDS_CLARIFICATION"]) test(`CON02 ${choice} requires confirmation and refreshes real decision history`, async () => {
  setupConflictReview(); await openConflictReview();
  await click(document.querySelector(`input[value='${choice}']`));
  if (choice !== "NEEDS_CLARIFICATION") {
    assert.equal(button("Áp dụng quyết định").disabled, true);
    await change(document.querySelector("[data-conflict-review] textarea"), "BA đã đối chiếu chính sách");
  }
  await click(button("Áp dụng quyết định"));
  assert.equal(requests.filter((r) => r.path.endsWith("/contradiction-reviews/resolve")).length, 0);
  await click(button("Xác nhận quyết định"));
  await until(() => document.querySelector("[data-conflict-review]")?.textContent.includes("Mã người quyết định"));
  const posted = requests.filter((r) => r.path.endsWith("/contradiction-reviews/resolve"));
  assert.equal(posted.length, 1); assert.equal(posted[0].body.resolution, choice);
  assert.equal(posted[0].body.expected_token, "a".repeat(64));
  assert.equal(conflictState.feedback.filter((row) => row.excluded).length, choice === "NEEDS_CLARIFICATION" ? 0 : 1);
  assert.equal(events.length, 0, "CON02 never writes Gap 5 decisions");
});

test("CON02 viewer can open read-only review without decision controls", async () => {
  setupConflictReview(); projectRole = "VIEWER";
  await openContradictions(); await until(() => button("Xem xét mâu thuẫn"));
  await click(button("Xem xét mâu thuẫn"));
  await until(() => document.querySelector("[data-conflict-review]")?.textContent.includes("Chưa xem xét"));
  assert.equal(button("Áp dụng quyết định"), undefined);
  assert.equal(document.querySelector("[data-conflict-review] textarea"), null);
  assert.ok(requests.every((request) => request.method === "GET"));
});

test("CON02 whitespace reason is blocked and cancel confirmation performs no POST", async () => {
  setupConflictReview(); await openConflictReview();
  await click(document.querySelector("input[value='KEEP_A_EXCLUDE_B']"));
  await change(document.querySelector("[data-conflict-review] textarea"), "   ");
  assert.equal(button("Áp dụng quyết định").disabled, true);
  await change(document.querySelector("[data-conflict-review] textarea"), "Lý do BA");
  await click(button("Áp dụng quyết định")); await click(button("Hủy"));
  assert.equal(document.querySelector('[role="alertdialog"]'), null);
  assert.ok(requests.every((request) => request.method === "GET"));
});

for (const status of [409, 403, 404, 500]) test(`CON02 ${status} shows localized error without retrying the decision`, async () => {
  setupConflictReview(); conflictFailure = status;
  await openConflictReview(); await click(button("Áp dụng quyết định")); await click(button("Xác nhận quyết định"));
  await until(() => document.querySelector("[data-conflict-review] [role='alert']"));
  assert.ok(!text().includes("Private SQL error"));
  assert.equal(requests.filter((r) => r.path.endsWith("/contradiction-reviews/resolve")).length, 1);
  if (status === 409) {
    await until(() => requests.filter((r) => r.path.endsWith("/contradiction-reviews/preview")).length === 2);
    assert.ok(text().includes("Phản hồi đã xuất hiện trong lịch sử phân tích AI"));
  }
});

test("CON02 resolve refetches active feedback and retained history remains available without a detected pair", async () => {
  setupConflictReview();
  matchingFeedback = conflictState.feedback.map((row) => ({ ...row, project_id: P1, category: null,
    source: "SURVEY", is_noise: false, created_at: date, updated_at: date, exclusion: null }));
  await openConflictReview();
  await click(document.querySelector("input[value='KEEP_A_EXCLUDE_B']"));
  await change(document.querySelector("[data-conflict-review] textarea"), "Lý do đối chiếu BA");
  await click(button("Áp dụng quyết định")); await click(button("Xác nhận quyết định"));
  await until(() => document.querySelector("[data-conflict-review]")?.textContent.includes("Đã xử lý") && feedbackTableRows().length === 1);
  assert.ok(feedbackTableRows()[0].textContent.includes("Cho phép đăng nhập Google 0"));
  contradictionRows = [];
  await click(button("Quay lại"));
  await until(() => button("Lịch sử xem xét mâu thuẫn"));
  await click(button("Lịch sử xem xét mâu thuẫn"));
  await until(() => text().includes("Lý do đối chiếu BA"));
  assert.ok(text().includes("Mã người quyết định"));
  assert.ok(requests.some((request) => request.path.endsWith("/contradiction-reviews") && request.method === "GET"));
});


function exclusionFixture(index = 0) {
  const fb = { id: `excluded-${index}`, project_id: P1, content: `Live excluded ${index}`, status: "NEW", exclusion: { event_id: `ex-event-${index}`, created_at: date } };
  const kept = { ...fb, id: `kept-${index}`, content: `Live retained ${index}`, exclusion: null };
  return { project_id: P1, feedback_id: fb.id, case_id: "conflict-case", event_id: `ex-event-${index}`,
    resolution: "KEEP_A_EXCLUDE_B", reviewer_id: user.id, reviewer_name: user.full_name, decided_at: date,
    review_note: `BA reason ${index}`, feedback: fb, kept_feedback: kept,
    feedback_snapshot: { ...fb, content: `Snapshot excluded ${index}`, origin: { kind: "UNKNOWN" } },
    kept_feedback_snapshot: { ...kept, content: `Snapshot retained ${index}`, origin: { kind: "MANUAL" } } };
}
const excludedPanel = () => document.querySelector("#feedback-panel-excluded:not([hidden]) [data-excluded-feedback]");
async function openExclusions() {
  await mount(`/projects/${P1}/feedback`);
  await until(() => button("Đã loại trừ"));
  await click(button("Đã loại trừ"));
  await until(() => excludedPanel());
}

test("CON03 viewer reads effective exclusions and decision snapshots without mutation controls", async () => {
  projectRole = "VIEWER"; exclusionRows = [exclusionFixture()];
  await openExclusions(); await until(() => excludedPanel()?.querySelector("article"));
  assert.ok(excludedPanel().textContent.includes("Đã loại khỏi xử lý"));
  assert.ok(excludedPanel().textContent.includes("BA reason 0"));
  assert.ok(excludedPanel().textContent.includes(user.id));
  assert.ok(excludedPanel().textContent.includes("Snapshot retained 0"));
  assert.ok(!excludedPanel().textContent.includes("Live retained 0"));
  await click([...excludedPanel().querySelectorAll("button")].find((b) => b.textContent === "Xem chi tiết"));
  await until(() => excludedPanel()?.querySelector("[data-exclusion-detail]"));
  assert.ok(text().includes("Không có thông tin nguồn"));
  assert.ok(text().includes("Nhập thủ công"));
  assert.ok(text().includes("conflict-case"));
  assert.ok(text().includes("Nội dung tại thời điểm quyết định"));
  assert.equal(button("Áp dụng quyết định"), undefined);
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
});

test("CON03 detail deep link refreshes and opens the exact import batch", async () => {
  const row = exclusionFixture(); importRows = [importFixture(7)]; importMembers["batch-7"] = [];
  row.feedback_snapshot.origin = { kind: "FILE_IMPORT", batch_position: 2, import_batch: importRows[0] };
  exclusionRows = [row];
  await mount(`/projects/${P1}/feedback?fb_exclusions=1&fb_exclusion_id=${row.feedback_id}`);
  await until(() => excludedPanel()?.querySelector("[data-exclusion-detail]"));
  assert.ok(text().includes("survey_7.xlsx"));
  await click(button("Làm mới"));
  await until(() => requests.filter((r) => r.path.endsWith(`/exclusions/${row.feedback_id}`)).length === 2);
  await until(() => excludedPanel()?.querySelector("[data-exclusion-detail]"));
  await click([...excludedPanel().querySelectorAll("button")].find((b) => b.textContent.includes("Xem lần nhập")));
  await until(() => document.querySelector("[data-import-detail]"));
  assert.ok(text().includes("survey_7.xlsx"));
  assert.ok(requests.some((r) => r.path.endsWith("/import-batches/batch-7")));
  assert.equal(excludedPanel(), null);
});

test("CON03 retained pair opens existing BA history read-only even for Owner", async () => {
  setupConflictReview(); const row = exclusionFixture(); exclusionRows = [row];
  conflictState.case_id = row.case_id; conflictState.status = "RESOLVED"; conflictState.revision = 1;
  conflictEvents = [{ id: row.event_id, sequence: 1, resolution: row.resolution, reviewer_id: user.id,
    decided_at: date, review_note: row.review_note, excluded_feedback_id: row.feedback_id,
    snapshot: { feedback: conflictState.feedback, pair: contradictionRows[0] } }];
  await mount(`/projects/${P1}/feedback?fb_exclusions=1&fb_exclusion_id=${row.feedback_id}`);
  await until(() => button("Xem cặp mâu thuẫn và lịch sử BA"));
  await click(button("Xem cặp mâu thuẫn và lịch sử BA"));
  await until(() => document.querySelector("[data-conflict-review]")?.textContent.includes(row.review_note));
  assert.equal(button("Áp dụng quyết định"), undefined);
  assert.ok(requests.some((r) => r.path.endsWith("/contradiction-reviews/conflict-case")));
});

test("CON03 empty, pagination, reviewer filtering and reset preserve server-side totals", async () => {
  exclusionRows = Array.from({ length: 21 }, (_, i) => exclusionFixture(i));
  await openExclusions(); await until(() => excludedPanel()?.querySelectorAll("article").length === 20);
  await click([...excludedPanel().querySelectorAll("button")].find((b) => b.textContent === "Sau"));
  await until(() => excludedPanel()?.querySelectorAll("article").length === 1);
  assert.ok(excludedPanel().textContent.includes("Snapshot excluded 20"));
  await change([...excludedPanel().querySelectorAll("input")].find((i) => i.type !== "date"), P2);
  await React.act(async () => { excludedPanel().querySelector("form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true })); });
  await until(() => excludedPanel()?.textContent.includes("Không có Feedback bị loại trừ"));
  assert.ok(requests.some((r) => r.query?.includes(`reviewer_id=${P2}`) && r.query?.includes("page=1")));
  await click([...excludedPanel().querySelectorAll("button")].find((b) => b.textContent === "Xóa bộ lọc"));
  await until(() => excludedPanel()?.querySelectorAll("article").length === 20);
});

for (const status of [403, 404, 409, "network"]) test(`CON03 ${status} clears rows and retries without exposing private errors`, async () => {
  exclusionRows = [exclusionFixture()]; await openExclusions();
  await until(() => excludedPanel()?.querySelector("article"));
  exclusionFailure = status; await click(button("Làm mới"));
  await until(() => excludedPanel()?.querySelector('[role="alert"]'));
  assert.equal(excludedPanel().querySelectorAll("article").length, 0);
  assert.ok(!excludedPanel().textContent.includes("Private"));
  if (status === 409) assert.ok(excludedPanel().textContent.includes("không nhất quán"));
  exclusionFailure = 0; await click(button("Thử lại"));
  await until(() => excludedPanel()?.querySelector("article"));
});

test("CON03 loading and project switch never display the previous project's exclusion", async () => {
  exclusionRows = [exclusionFixture()]; let release; const waiting = new Promise((resolve) => { release = resolve; });
  matchingGate = async ({ path }) => { if (path.endsWith("/feedback/exclusions")) await waiting; };
  await openExclusions(); assert.ok(excludedPanel().textContent.includes("Đang tải"));
  matchingGate = null;
  await React.act(async () => document.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
  await click([...document.querySelectorAll("button")].find((item) => item.querySelector("p")?.textContent?.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/feedback']`));
  await React.act(async () => { release(); });
  await until(() => dom.window.location.pathname.includes(P2));
  await until(() => !excludedPanel()?.textContent.includes("Snapshot excluded 0"));
  assert.ok(!text().includes("Snapshot excluded 0"));
});

test("CON03 calendar-day filter sends an inclusive/exclusive local-day window and invalid UUID stays local", async () => {
  exclusionRows = [exclusionFixture()]; await openExclusions();
  await until(() => excludedPanel()?.querySelector("article"));
  const dates = excludedPanel().querySelectorAll('input[type="date"]');
  await change(dates[0], "2026-11-08"); await change(dates[1], "2026-11-08");
  await React.act(async () => excludedPanel().querySelector("form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true })));
  await until(() => requests.some((r) => r.path.endsWith("/exclusions") && r.query?.includes("decided_from=")));
  const last = requests.filter((r) => r.path.endsWith("/exclusions")).at(-1);
  const query = new URLSearchParams(last.query);
  assert.equal(query.get("decided_from"), new Date(2026, 10, 8).toISOString());
  assert.equal(query.get("decided_before"), new Date(2026, 10, 9).toISOString());
  const count = requests.filter((r) => r.path.endsWith("/exclusions")).length;
  await change([...excludedPanel().querySelectorAll("input")].find((i) => i.type !== "date"), "not-a-uuid");
  await React.act(async () => excludedPanel().querySelector("form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true })));
  assert.ok(excludedPanel().querySelector('[role="alert"]').textContent.includes("UUID"));
  assert.equal(requests.filter((r) => r.path.endsWith("/exclusions")).length, count);
});

for (const status of [403, 404]) test(`CON03 detail ${status} is localized and has no mutation controls`, async () => {
  exclusionRows = [exclusionFixture()]; exclusionDetailFailure = status;
  await mount(`/projects/${P1}/feedback?fb_exclusions=1&fb_exclusion_id=excluded-0`);
  await until(() => excludedPanel()?.querySelector('[role="alert"]'));
  assert.ok(excludedPanel().textContent.includes("không có quyền truy cập"));
  assert.equal(document.querySelector("[data-exclusion-detail]"), null);
  assert.equal(button("Áp dụng quyết định"), undefined);
});

test("CON03 browser Back and Forward preserve list/detail selection", async () => {
  exclusionRows = [exclusionFixture()]; await openExclusions();
  await until(() => excludedPanel()?.querySelector("article"));
  await click([...excludedPanel().querySelectorAll("button")].find((b) => b.textContent === "Xem chi tiết"));
  await until(() => document.querySelector("[data-exclusion-detail]"));
  await React.act(async () => dom.window.history.back());
  await until(() => excludedPanel()?.querySelector("article"));
  await React.act(async () => dom.window.history.forward());
  await until(() => document.querySelector("[data-exclusion-detail]"));
  assert.ok(dom.window.location.search.includes("fb_exclusion_id=excluded-0"));
});

test("CON03 opens preserved Feedback detail without edit or analysis controls", async () => {
  const row = exclusionFixture(); exclusionRows = [row];
  matchingFeedback = [{ ...row.feedback, source: null, category: null, is_noise: false, created_at: date, updated_at: date }];
  await mount(`/projects/${P1}/feedback?fb_exclusions=1&fb_exclusion_id=${row.feedback_id}`);
  await until(() => document.querySelector("[data-exclusion-detail]"));
  await click([...excludedPanel().querySelectorAll("button")].find((b) => b.textContent === "Mở chi tiết Feedback hiện tại"));
  await until(() => document.querySelector(`[data-feedback-detail='${row.feedback_id}']`));
  assert.ok(excludedPanel(), "Exclusion context stays behind the Feedback drawer");
  assert.ok(text().includes("Live excluded 0"));
  assert.equal(document.querySelector("[data-feedback-detail] textarea"), null);
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
});


function documentPreviewFixture() {
  return { preview_token: "signed-preview-bound-to-user-and-project", filename: "feedback.docx", format: "DOCX", expires_at: "2099-01-01T00:00:00Z",
    extraction_version: "feedback_document_v1", warnings: ["DOCX_BOUNDARIES_REVIEW"], rows: [1,2].map((id) => ({ id: String(id),
      fields: { content: `Extracted feedback ${id}.`, source: null, user_segment: null, context: null, notes: null, feedback_date: null },
      location: { format: "DOCX", paragraph: id }, warnings: id === 2 ? ["TABLE_CELLS_REVIEW"] : [], selected: true })) };
}
async function openDocumentImport(filename = "feedback.docx") {
  await mount(`/projects/${P1}/feedback`); await until(() => button("Import")); await click(button("Import"));
  const input = document.querySelector('[data-import-preview] input[type="file"]');
  const file = new File(["mock content sent only to mocked HTTP"], filename);
  Object.defineProperty(input, "files", { configurable: true, value: [file] });
  await React.act(async () => input.dispatchEvent(new dom.window.Event("change", { bubbles: true })));
}
async function extractDocument() {
  await click(button("Trích xuất và xem trước")); await until(() => document.querySelector('[data-import-preview-row="1"]'));
}
for (const suffix of ["csv","xlsx","docx","pdf"]) test(`FILE ${suffix} requires preview and explicit confirmation; editing/removing preserve signed originals`, async () => {
  documentPreview.format = suffix.toUpperCase(); documentPreview.filename = `file.${suffix}`;
  await openDocumentImport(`file.${suffix}`); await extractDocument();
  assert.equal(confirmedImports, 0);
  assert.ok(text().includes("Rà soát Feedback")); assert.ok(text().includes("Bảng chưa rõ cấu trúc"));
  await change(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]'), "BA reviewed edited content.");
  await click(document.querySelector('[data-import-preview-row="2"] input[type="checkbox"]'));
  assert.ok(text().includes("Đã chọn 1 Feedback"));
  await click(button("Xác nhận Import")); await until(() => document.querySelector("[data-import-confirmed]"));
  assert.equal(confirmedImports, 1);
  assert.deepEqual(confirmedPayload.edits, [{ row_id: "1", content: "BA reviewed edited content." }]);
  assert.equal(confirmedPayload.original_rows[0].fields.content, "Extracted feedback 1.");
  assert.equal(confirmedPayload.preview_token, documentPreview.preview_token);
});

test("FILE cancel after preview creates no batch and all deselected/blank drafts cannot confirm", async () => {
  await openDocumentImport(); await extractDocument();
  await change(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]'), "  ");
  assert.equal(button("Xác nhận Import").disabled, true);
  await click(document.querySelector('[data-import-preview-row="1"] input[type="checkbox"]'));
  await click(document.querySelector('[data-import-preview-row="2"] input[type="checkbox"]'));
  assert.ok(text().includes("Chưa chọn Feedback nào"));
  assert.equal(button("Xác nhận Import").disabled, true);
  await click(button("Hủy"));
  assert.equal(document.querySelector("[data-import-preview]"), null);
  assert.equal(confirmedImports, 0);
  assert.equal(requests.filter((r) => r.path.endsWith("/import/confirm")).length, 0);
});

test("FILE scanned PDF opts into local OCR and requires explicit row selection", async () => {
  documentPreview.format = "PDF";
  documentPreview.rows = [{
    ...documentPreview.rows[0], selected: false,
    location: { format: "PDF", page: 2 },
    warnings: ["PDF_OCR_REVIEW", "PDF_OCR_LOW_QUALITY"],
  }];
  await openDocumentImport("scan.pdf");
  await click(document.querySelector('[data-import-preview] input[type="checkbox"]'));
  await extractDocument();
  assert.equal(requests.find((r) => r.path.endsWith("/import/preview")).query, "?pdf_ocr=true");
  assert.ok(text().includes("độ tin cậy thấp"));
  assert.equal(button("Xác nhận Import").disabled, true);
  assert.equal(confirmedImports, 0);
  await click(document.querySelector('[data-import-preview-row="1"] input[type="checkbox"]'));
  await change(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]'), "Phản hồi đã sửa.");
  await click(button("Xác nhận Import"));
  await until(() => document.querySelector("[data-import-confirmed]"));
  assert.deepEqual(confirmedPayload.edits, [{ row_id: "1", content: "Phản hồi đã sửa." }]);
  assert.equal(confirmedPayload.original_rows[0].location.page, 2);
});

for (const status of [403,404,409,410,413,"network"]) test(`FILE confirm ${status} retains draft and never autosaves or re-previews`, async () => {
  await openDocumentImport(); await extractDocument();
  await change(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]'), "Keep this BA draft.");
  documentConfirmFailure = status; await click(button("Xác nhận Import"));
  await until(() => document.querySelector('[data-import-preview] [role="alert"]'));
  assert.equal(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]').value, "Keep this BA draft.");
  assert.ok(!document.querySelector('[data-import-preview]').textContent.includes("Private"));
  assert.equal(confirmedImports, 0);
  assert.equal(requests.filter((r) => r.path.endsWith("/import/preview")).length, 1);
  assert.equal(requests.filter((r) => r.path.endsWith("/import/confirm")).length, 1);
});

for (const reason of ["PDF_OCR_REQUIRED","PDF_ENCRYPTED","ACTIVE_CONTENT","NO_FEEDBACK","INVALID_FILE"]) test(`FILE extraction ${reason} is localized and never confirms`, async () => {
  documentPreviewFailure = reason; await openDocumentImport("file.pdf"); await click(button("Trích xuất và xem trước"));
  await until(() => document.querySelector('[data-import-preview] [role="alert"]'));
  assert.ok(!text().includes("Private extraction"));
  if (reason === "PDF_OCR_REQUIRED") assert.ok(text().includes("PDF scan cần OCR"));
  assert.equal(confirmedImports, 0); assert.equal(button("Xác nhận Import"), undefined);
});

test("FILE double confirm is blocked while saving and retry uses the same draft", async () => {
  await openDocumentImport(); await extractDocument();
  let release; const waiting = new Promise((resolve) => { release = resolve; });
  matchingGate = async ({ path }) => { if (path.endsWith("/import/confirm")) await waiting; };
  const save = button("Xác nhận Import");
  await React.act(async () => { save.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true })); save.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true })); });
  await until(() => text().includes("Đang lưu các phản hồi"));
  assert.equal(requests.filter((r) => r.path.endsWith("/import/confirm")).length, 1);
  await React.act(async () => release()); await until(() => document.querySelector("[data-import-confirmed]"));
  assert.equal(confirmedImports, 1);
});

test("FILE Viewer has no Import action and unsupported extensions never upload", async () => {
  projectRole = "VIEWER"; await mount(`/projects/${P1}/feedback`); await until(() => button("Đã loại trừ"));
  assert.equal(button("Import"), undefined);
});

test("FILE empty preview has no save, unsupported file never uploads, and loading never creates a batch", async () => {
  await openDocumentImport("unsafe.docm");
  assert.ok(text().includes("File không được hỗ trợ"));
  assert.equal(button("Trích xuất và xem trước").disabled, true);
  assert.equal(requests.filter((r) => r.path.endsWith("/import/preview")).length, 0);
  const input = document.querySelector('[data-import-preview] input[type="file"]');
  Object.defineProperty(input, "files", { configurable: true, value: [new File(["mock"], "empty.pdf")] });
  await React.act(async () => input.dispatchEvent(new dom.window.Event("change", { bubbles: true })));
  documentPreview.rows = [];
  let release; const waiting = new Promise((resolve) => { release = resolve; });
  matchingGate = async ({ path }) => { if (path.endsWith("/import/preview")) await waiting; };
  await click(button("Trích xuất và xem trước"));
  assert.ok(text().includes("chưa lưu Feedback nào")); assert.equal(confirmedImports, 0);
  await React.act(async () => release());
  await until(() => text().includes("Chưa chọn Feedback nào"));
  assert.equal(button("Xác nhận Import").disabled, true);
});

test("FILE draft and document text are discarded on Project switch before confirmation", async () => {
  await openDocumentImport(); await extractDocument();
  await change(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]'), "Private draft for first project.");
  await click(button("Hủy"));
  await click([...document.querySelectorAll("button")].find((item) => item.querySelector("p")?.textContent?.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/feedback']`));
  await until(() => dom.window.location.pathname.includes(P2));
  await click(button("Import"));
  assert.equal(document.querySelectorAll('[data-import-preview-row]').length, 0);
  assert.ok(!text().includes("Private draft for first project.")); assert.equal(confirmedImports, 0);
});

test("FILE source provenance shows extracted text and original PDF page separately from live content", async () => {
  const fb = { id: SOURCE_FEEDBACK, project_id: P1, content: "Edited current text.", source: "SURVEY", status: "NEW", category: null, is_noise: false, created_at: date, updated_at: date,
    origin: { kind: "FILE_IMPORT", import_batch: importFixture(11), batch_position: 1,
      location: { format: "PDF", page: 3 }, extracted_content: "Original extracted paragraph.", was_edited: true } };
  matchingFeedback = [fb];
  await mount(`/projects/${P1}/feedback`); await until(() => feedbackTableRows().length === 1);
  await click(feedbackTableRows()[0]); await until(() => document.querySelector("[data-feedback-detail]"));
  const detail = document.querySelector("[data-feedback-detail]");
  assert.ok(detail.textContent.includes("Trang 3"));
  assert.ok(detail.textContent.includes("Original extracted paragraph."));
  assert.ok(detail.textContent.includes("Đã chỉnh sửa trước Import"));
  assert.ok(detail.textContent.includes("Edited current text."));
});

const workspaceTab = (view) => document.querySelector(`#feedback-tab-${view}`);
const workspacePanel = (view) => document.querySelector(`#feedback-panel-${view}`);

test("Feedback workspace has four URL tabs, one active panel and primary Import without duplicate management links", async () => {
  await mount(`/projects/${P1}/feedback`);
  await until(() => workspaceTab("inbox"));
  assert.equal(document.querySelectorAll('[data-feedback-workspace] [role="tab"]').length, 4);
  assert.equal(workspaceTab("inbox").getAttribute("aria-selected"), "true");
  assert.ok(button("Thêm phản hồi"));
  assert.ok(button("Import").classList.contains("bg-blue-900"));
  assert.equal(button("Lịch sử nhập phản hồi"), undefined);
  for (const view of ["imports", "contradictions", "excluded", "inbox"]) {
    const anchor = workspaceTab(view);
    assert.ok(anchor.getAttribute("href").includes(`fb_view=${view}`), "copyable/tab-openable link");
    await click(anchor);
    await until(() => workspacePanel(view) && !workspacePanel(view).hidden);
    assert.equal(new URLSearchParams(dom.window.location.search).get("fb_view"), view);
    assert.equal(anchor.getAttribute("aria-selected"), "true");
    assert.equal([...document.querySelectorAll('[id^="feedback-panel-"]')].filter((panel) => !panel.hidden).length, 1);
    assert.equal(workspacePanel(view).closest('[role="dialog"]'), null);
  }
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
});

test("Feedback tabs support browser Back/Forward, fresh direct URL and legacy exclusions", async () => {
  await mount(`/projects/${P1}/feedback?fb_tab=archived&fb_search=Google`);
  await click(workspaceTab("imports"));
  await click(workspaceTab("contradictions"));
  await React.act(async () => dom.window.history.back());
  await until(() => workspaceTab("imports").getAttribute("aria-selected") === "true");
  await React.act(async () => dom.window.history.forward());
  await until(() => workspaceTab("contradictions").getAttribute("aria-selected") === "true");
  assert.equal(new URLSearchParams(dom.window.location.search).get("fb_tab"), "archived");
  const deepLink = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(deepLink);
  await until(() => contradictionPanel());
  assert.equal(workspaceTab("contradictions").getAttribute("aria-selected"), "true");
  await React.act(async () => root.unmount()); root = null;
  exclusionRows = [exclusionFixture()];
  await mount(`/projects/${P1}/feedback?fb_exclusions=1&fb_exclusion_id=excluded-0`);
  await until(() => document.querySelector('[data-exclusion-detail="excluded-0"]'));
  assert.equal(workspaceTab("excluded").getAttribute("aria-selected"), "true");
  assert.ok(!workspacePanel("excluded").hidden);
});

test("Import batch details have a refreshable tab URL and Back returns to the list", async () => {
  importRows = [importFixture()]; setImportMembers(importRows[0]);
  await openImportHistory(); await openImportDetail("batch-0");
  assert.equal(new URLSearchParams(dom.window.location.search).get("fb_import_id"), "batch-0");
  const url = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(url);
  await until(() => document.querySelector("[data-import-detail]"));
  assert.equal(workspaceTab("imports").getAttribute("aria-selected"), "true");
  await React.act(async () => dom.window.history.back());
  await until(() => !new URLSearchParams(dom.window.location.search).has("fb_import_id"));
  await until(() => !document.querySelector("[data-import-detail]"));
});

test("BA review note and choice survive tab switching; pair detail supports direct URL", async () => {
  setupConflictReview(); await openConflictReview();
  await click(document.querySelector("input[value='KEEP_B_EXCLUDE_A']"));
  await change(document.querySelector("[data-conflict-review] textarea"), "Giữ bản nháp BA qua tab");
  const a = new URLSearchParams(dom.window.location.search).get("con_a");
  assert.equal(a, SOURCE_FEEDBACK);
  await click(workspaceTab("imports"));
  assert.equal(workspacePanel("contradictions").hidden, true);
  await click(workspaceTab("contradictions"));
  assert.equal(document.querySelector("[data-conflict-review] textarea").value, "Giữ bản nháp BA qua tab");
  assert.equal(document.querySelector("input[value='KEEP_B_EXCLUDE_A']").checked, true);
  assert.equal(requests.filter((r) => r.method === "POST").length, 0);
  const direct = dom.window.location.pathname + dom.window.location.search;
  await React.act(async () => root.unmount()); root = null;
  await mount(direct);
  await until(() => document.querySelector("[data-conflict-review] textarea"));
  assert.equal(document.querySelector("[data-conflict-review]").closest('[role="dialog"]'), null);
});

test("Exclusion filter draft survives tab switching and only its own filters are visible", async () => {
  await mount(`/projects/${P1}/feedback?fb_view=excluded`);
  await until(() => excludedPanel()?.querySelector("input"));
  const reviewer = excludedPanel().querySelector('input:not([type="date"])');
  await change(reviewer, "Unsaved reviewer filter");
  await click(workspaceTab("inbox"));
  assert.equal(workspacePanel("excluded").hidden, true);
  assert.ok(!workspacePanel("inbox").hidden);
  await click(workspaceTab("excluded"));
  assert.equal(excludedPanel().querySelector('input:not([type="date"])').value, "Unsaved reviewer filter");
});

test("Import preview keeps footer outside the independent scroll area and preserves draft after recoverable error", async () => {
  await openDocumentImport(); await extractDocument();
  const scroll = document.querySelector("[data-import-preview-scroll]");
  const footer = document.querySelector("[data-import-preview-footer]");
  assert.ok(scroll.classList.contains("overflow-y-auto"));
  assert.equal(scroll.contains(footer), false);
  assert.ok(footer.classList.contains("shrink-0"));
  const labels = [...footer.querySelectorAll("button")].map((b) => b.textContent.trim());
  assert.deepEqual(labels, ["Hủy", "Xác nhận Import"]);
  assert.ok(footer.textContent.includes("Đã chọn 2 Feedback"));
  await change(document.querySelector('[data-import-preview-row="1"] textarea'), "Draft survives a recoverable failure");
  documentConfirmFailure = 500;
  await click(button("Xác nhận Import"));
  await until(() => document.querySelector('[data-import-preview] [role="alert"]'));
  assert.equal(document.querySelector('[data-import-preview-row="1"] textarea').value, "Draft survives a recoverable failure");
  assert.ok(!button("Xác nhận Import").disabled);
});

test("Workspace keyboard navigation selects tabs without reloading the page", async () => {
  await mount(`/projects/${P1}/feedback`);
  workspaceTab("inbox").focus();
  await React.act(async () => workspaceTab("inbox").dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })));
  await until(() => workspaceTab("imports").getAttribute("aria-selected") === "true");
  assert.equal(document.activeElement.id, "feedback-tab-imports");
});

test("BA confirmation traps focus, Escape cancels without discarding the note or posting", async () => {
  setupConflictReview(); await openConflictReview();
  await click(document.querySelector("input[value='KEEP_A_EXCLUDE_B']"));
  await change(document.querySelector("[data-conflict-review] textarea"), "Bản nháp không bị mất khi hủy xác nhận");
  const trigger = button("Áp dụng quyết định"); trigger.focus();
  await click(trigger);
  const dialog = document.querySelector('[role="alertdialog"]');
  assert.ok(dialog && dialog.getAttribute("aria-modal") === "true");
  const controls = dialog.querySelectorAll("button");
  assert.ok(document.activeElement === controls[0]);
  await React.act(async () => controls[0].dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true })));
  assert.ok(document.activeElement === controls[1]);
  await React.act(async () => controls[1].dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
  assert.ok(!document.querySelector('[role="alertdialog"]'));
  assert.ok(document.activeElement === trigger);
  assert.equal(document.querySelector("[data-conflict-review] textarea").value, "Bản nháp không bị mất khi hủy xác nhận");
  assert.equal(requests.filter((r) => r.method === "POST").length, 0);
});

test("Feedback layout retains responsive tabs, wrapping actions and a contained table scroller", async () => {
  setupFileOrigins();
  await mount(`/projects/${P1}/feedback`);
  await until(() => feedbackTableRows().length > 0);
  const tabs = document.querySelector("[data-feedback-workspace]");
  assert.ok(tabs.classList.contains("overflow-x-auto"));
  for (const view of ["inbox", "imports", "contradictions", "excluded"]) assert.ok(workspacePanel(view), "every aria-controls ID exists");
  assert.ok(button("Import").parentElement.classList.contains("flex-wrap"));
  const table = workspacePanel("inbox").querySelector("table");
  assert.ok(table.classList.contains("min-w-[700px]"));
  assert.ok(table.parentElement.classList.contains("overflow-x-auto"));
});

test("CON03 returning to a retained empty tab refetches active exclusions after KEEP", async () => {
  setupConflictReview();
  await mount(`/projects/${P1}/feedback?fb_view=excluded`);
  await until(() => excludedPanel()?.textContent.includes("Không có Feedback bị loại trừ phù hợp"));
  const before = requests.filter((r) => r.path.endsWith("/feedback/exclusions")).length;
  await click(workspaceTab("contradictions"));
  await until(() => button("Xem xét mâu thuẫn"));
  await click(button("Xem xét mâu thuẫn"));
  await until(() => document.querySelector("[data-conflict-review] textarea"));
  await click(document.querySelector("input[value='KEEP_A_EXCLUDE_B']"));
  await change(document.querySelector("[data-conflict-review] textarea"), "Lý do loại B đã được lưu");
  await click(button("Áp dụng quyết định")); await click(button("Xác nhận quyết định"));
  await until(() => conflictState.status === "RESOLVED");
  exclusionRows = [exclusionFixture()];
  await click(workspaceTab("excluded"));
  await until(() => excludedPanel()?.querySelector('[data-exclusion="excluded-0"]'));
  assert.ok(requests.filter((r) => r.path.endsWith("/feedback/exclusions")).length > before);
  assert.equal(excludedPanel().querySelectorAll("[data-exclusion]").length, 1);
});

test("CON03 tab activation picks up another reviewer's exclusion and refresh/reset keeps it", async () => {
  await mount(`/projects/${P1}/feedback?fb_view=excluded`);
  await until(() => excludedPanel()?.textContent.includes("Không có Feedback bị loại trừ phù hợp"));
  await click(workspaceTab("inbox"));
  exclusionRows = [exclusionFixture()];
  await click(workspaceTab("excluded"));
  await until(() => excludedPanel()?.querySelector("[data-exclusion]"));
  await click(button("Làm mới"));
  await until(() => excludedPanel()?.querySelector("[data-exclusion]"));
  await click(button("Xóa bộ lọc"));
  await until(() => excludedPanel()?.querySelector("[data-exclusion]"));
  assert.equal(excludedPanel().querySelectorAll("[data-exclusion]").length, 1);
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
});

const warningBadge = () => document.querySelector("[data-contradiction-badge]");
const warningBox = () => document.querySelector("[data-contradiction-warning]");

test("Tests12 inbox warns about suspected pairs and offers a direct BA queue action without polling", async () => {
  contradictionRows = [contradictionFixture()];
  await mount(`/projects/${P1}/feedback`);
  await until(() => warningBox());
  assert.ok(warningBox().textContent.includes("1 cặp nghi ngờ cần BA"));
  assert.equal(warningBadge().textContent, "1");
  const reads = requests.filter((r) => r.path.endsWith("/potential-contradictions")).length;
  await React.act(async () => new Promise((resolve) => setTimeout(resolve, 220)));
  assert.equal(requests.filter((r) => r.path.endsWith("/potential-contradictions")).length, reads);
  await click(button("Xem mâu thuẫn"));
  await until(() => contradictionPanel()?.querySelector("article"));
  assert.equal(workspaceTab("contradictions").getAttribute("aria-selected"), "true");
  assert.equal(requests.filter((r) => r.method !== "GET").length, 0);
});

test("Tests12 import confirmation refreshes contradiction warning without a browser reload", async () => {
  await openDocumentImport("file.csv"); await extractDocument();
  await until(() => requests.some((r) => r.path.endsWith("/potential-contradictions")));
  assert.equal(warningBadge(), null);
  contradictionRows = [contradictionFixture()];
  await click(button("Xác nhận Import"));
  await until(() => document.querySelector("[data-import-confirmed]"));
  await until(() => warningBadge()?.textContent === "1");
  assert.equal(confirmedImports, 1);
});

test("Tests12 saving a feedback edit refreshes the warning independently of inbox filters", async () => {
  setupFileOrigins(); contradictionRows = [contradictionFixture()];
  await mount(`/projects/${P1}/feedback`); await until(() => warningBadge());
  await openFeedbackRow(matchingFeedback[0].content);
  await click(button("Chỉnh sửa"));
  await change(document.querySelector("[data-feedback-detail] textarea"), "Nội dung mới không mâu thuẫn");
  contradictionRows = [];
  await click(button("Lưu"));
  await until(() => !document.querySelector("[data-feedback-detail] textarea"));
  await until(() => !warningBadge());
  await until(() => requests.filter((r) => r.path.endsWith("/potential-contradictions")).length >= 2);
});

for (const resolution of ["KEEP_A_EXCLUDE_B", "NEEDS_CLARIFICATION"]) test(`Tests12 ${resolution} updates pending badge while clarification remains actionable`, async () => {
  setupConflictReview(); await openConflictReview(); await until(() => warningBadge());
  await click(document.querySelector(`input[value='${resolution}']`));
  await change(document.querySelector("[data-conflict-review] textarea"), "BA xác nhận lý do");
  await click(button("Áp dụng quyết định")); await click(button("Xác nhận quyết định"));
  await until(() => conflictEvents.length === 1);
  if (resolution === "NEEDS_CLARIFICATION") await until(() => warningBadge()?.textContent === "1");
  else await until(() => !warningBadge());
});

for (const reason of ["analysis_history", "stale"]) test(`Tests12 409 ${reason} has a distinct explanation and dependency identifies blocked feedback`, async () => {
  setupConflictReview(); await openConflictReview();
  conflictReason = reason; conflictFailure = 409;
  await click(document.querySelector("input[value='KEEP_A_EXCLUDE_B']"));
  await change(document.querySelector("[data-conflict-review] textarea"), "Bản nháp còn nguyên");
  await click(button("Áp dụng quyết định")); await click(button("Xác nhận quyết định"));
  await until(() => document.querySelector("[data-conflict-review] [role=alert]"));
  const alert = document.querySelector("[data-conflict-review] [role=alert]").textContent;
  if (reason === "analysis_history") {
    assert.ok(alert.includes("Feedback không thể bị loại"));
    assert.ok(alert.includes(SECOND_NEED) && alert.includes("Không cho phép đăng nhập Google"));
    assert.ok(alert.includes("Chọn Cần làm rõ"));
    assert.ok(!alert.includes("Dữ liệu hoặc quyết định đã thay đổi"));
  } else {
    assert.ok(alert.includes("Dữ liệu hoặc quyết định đã thay đổi"));
    assert.ok(!alert.includes("Feedback không thể bị loại"));
  }
  assert.equal(document.querySelector("[data-conflict-review] textarea").value, "Bản nháp còn nguyên");
  assert.equal(requests.filter((r) => r.path.endsWith("/contradiction-reviews/resolve")).length, 1);
});

test("Tests12 KEEP is disabled for a pair with an existing exclusion; clarification stays available", async () => {
  setupConflictReview(); conflictState.feedback[0].excluded = true;
  await openConflictReview();
  assert.equal(document.querySelector("input[value='KEEP_A_EXCLUDE_B']").disabled, true);
  assert.equal(document.querySelector("input[value='KEEP_B_EXCLUDE_A']").disabled, true);
  assert.equal(document.querySelector("input[value='NEEDS_CLARIFICATION']").disabled, false);
  assert.ok(text().includes("Cần làm rõ không khôi phục exclusion"));
});

test("Tests12 resolved cards are neutral while clarification stays highlighted; decisions align Cancel then Confirm", async () => {
  contradictionRows = ["UNREVIEWED", "CLARIFICATION_REQUIRED", "RESOLVED"].map((status, index) => {
    const pair = contradictionFixture(index); pair.feedback_a.id = `a-${index}`; pair.feedback_b.id = `b-${index}`;
    pair.review = { status }; return pair;
  });
  await mount(`/projects/${P1}/feedback?fb_view=contradictions`);
  await until(() => contradictionPanel()?.querySelectorAll("article").length >= 3);
  assert.ok(document.querySelector('[data-conflict-status="RESOLVED"]').classList.contains("bg-slate-50"));
  assert.ok(document.querySelector('[data-conflict-status="CLARIFICATION_REQUIRED"]').classList.contains("bg-amber-50"));
});

test("Tests12 PDF general warnings appear once while candidate-specific warnings stay local", async () => {
  documentPreview.warnings = ["PDF_READING_ORDER_REVIEW", "PDF_COLUMNS_PAGE_1"];
  documentPreview.rows.forEach((row) => row.warnings = ["PDF_BOUNDARIES_REVIEW"]);
  documentPreview.rows[0].warnings.push("POSSIBLE_HEADING");
  await openDocumentImport("ambiguous.pdf"); await extractDocument();
  const content = document.querySelector("[data-import-preview]").textContent;
  const boundary = "Các dòng vật lý được nhóm thành ứng viên";
  assert.equal(content.split(boundary).length - 1, 1);
  assert.ok(content.includes("Trang 1 có bố cục cột chưa rõ"));
  assert.ok(document.querySelector('[data-import-preview-row="1"]').textContent.includes("Đây có thể là tiêu đề"));
  assert.ok(!document.querySelector('[data-import-preview-row="2"]').textContent.includes(boundary));
});

test("Tests12 collection channel stays separate from imported file provenance", async () => {
  setupFileOrigins(); matchingFeedback.forEach((row) => row.source = "unrecognized-file-source");
  await mount(`/projects/${P1}/feedback`); await until(() => feedbackTableRows().length > 0);
  assert.ok(feedbackTableRows()[0].textContent.includes("Nhập từ file"));
  assert.ok(feedbackTableRows()[0].textContent.includes("Khác"));
  assert.ok(workspacePanel("inbox").querySelector("thead").textContent.includes("Kênh thu thập"));
});

test("Tests12 adding manual feedback updates the suspected-pair warning without reloading", async () => {
  await mount(`/projects/${P1}/feedback`);
  await until(() => requests.some((r) => r.path.endsWith("/potential-contradictions")));
  assert.equal(warningBadge(), null);
  await click(button("Thêm phản hồi"));
  await change(document.querySelector("textarea"), "Cho phép đăng nhập bằng Google.");
  contradictionRows = [contradictionFixture()];
  await click(button("Ghi nhận phản hồi"));
  await until(() => requests.some((r) => r.method === "POST" && r.path.endsWith("/feedback")));
  await until(() => warningBadge()?.textContent === "1");
  assert.equal(matchingFeedback.length, 1);
});


function setupConsistencyFinding() {
  consistencyRows = [{ id: "finding-new", project_id: P1, analysis_run_id: RUN, need_id: NEED, requirement_id: null,
    finding_type: "UNCOVERED_NEED", severity: "MEDIUM", description: "Confirmed Need has no coverage", evidence: null, suggestion: "Create requirement",
    confidence: null, status: "OPEN", resolved_by_id: null, resolution_note: null, resolved_at: null, created_at: date, updated_at: date, related_dismissals: [] }];
}

test("Consistency dismiss requires a reason, sends trimmed text and displays immutable decision history", async () => {
  setupConsistencyFinding();
  await mount(`/projects/${P1}/analysis`);
  await until(() => button("Bỏ qua"));
  await click(button("Bỏ qua"));
  const confirm = button("Xác nhận bỏ qua");
  assert.ok(confirm.disabled);
  await change(document.querySelector('[aria-label="Lý do dismiss"]'), "   ");
  assert.ok(confirm.disabled);
  await change(document.querySelector('[aria-label="Lý do dismiss"]'), "  Accepted external backlog  ");
  await click(confirm);
  await until(() => consistencyRows[0].status === "DISMISSED" && !document.querySelector('[aria-label="Lý do dismiss"]'));
  assert.deepEqual(requests.find(row => row.path.endsWith('/finding-new/dismiss')).body, { reason: "Accepted external backlog" });
  await click(button("Chi tiết / lịch sử"));
  assert.ok(text().includes("Accepted external backlog") && text().includes(user.id));
});

test("Consistency dismiss keeps its draft after error and VIEWER can read history without a decision control", async () => {
  setupConsistencyFinding(); findingTransitionFailure = 409;
  await mount(`/projects/${P1}/analysis`);
  await until(() => button("Bỏ qua")); await click(button("Bỏ qua"));
  await change(document.querySelector('[aria-label="Lý do dismiss"]'), "My saved draft");
  await click(button("Xác nhận bỏ qua"));
  await until(() => document.querySelector('[role=alert]'));
  assert.equal(document.querySelector('textarea').value, "My saved draft");
  assert.equal(consistencyRows[0].status, "OPEN");
  await React.act(async () => root.unmount()); root = null;
  projectRole = "VIEWER";
  await mount(`/projects/${P1}/analysis`);
  await until(() => button("Chi tiết / lịch sử"));
  assert.equal(button("Bỏ qua"), undefined);
});

test("High issue approval requires a non-blank note and never submits an outdated override", async () => {
  issueRows = [{ id: NEED, requirement_id: REQ, issue_type: "MISSING_INFORMATION", severity: "HIGH", description: "Known high risk", status: "OPEN", source_analysis_run_id: RUN }];
  requirement.issues = issueRows;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Duyệt")); await click(button("Duyệt"));
  await until(() => button("Phê duyệt dù sao"));
  assert.ok(button("Phê duyệt dù sao").disabled);
  const field = document.querySelector('[aria-label="Lý do phê duyệt khi còn vấn đề High (bắt buộc)"]');
  await change(field, "  "); assert.ok(button("Phê duyệt dù sao").disabled);
  await change(field, "  Accepted known risk  "); await click(button("Phê duyệt dù sao"));
  await until(() => requests.some(row => row.path.endsWith('/approve')));
  const payload = requests.find(row => row.path.endsWith('/approve')).body;
  assert.equal(payload.review_note, "Accepted known risk");
  assert.equal(payload.acknowledge_open_high_issues, true);
  assert.equal(payload.acknowledge_outdated_validation, false);
});

test("Structured source metadata displays separately from file provenance without inventing legacy fields", async () => {
  setupFileOrigins();
  matchingFeedback[0].source_metadata = { schema_version: 1, survey_name: "Graduation Survey", question_code: "Q-21", rating: 4 };
  await mount(`/projects/${P1}/feedback`);
  await until(() => text().includes(matchingFeedback[0].content));
  await openFeedbackRow(matchingFeedback[0].content);
  assert.ok(text().includes("Graduation Survey") && text().includes("Q-21"));
  assert.ok(originSection(), "Original file provenance still has its own section");
});

test("Equivalent prior dismissals are visible but a new Finding remains open for BA review", async () => {
  setupConsistencyFinding();
  consistencyRows[0].related_dismissals = [{ id: "old-finding", analysis_run_id: RUN, resolution_note: "Previous explicit reason", resolved_by_id: user.id, resolved_at: date }];
  await mount(`/projects/${P1}/analysis`);
  await until(() => button("Chi tiết / lịch sử")); await click(button("Chi tiết / lịch sử"));
  assert.ok(text().includes("Previous explicit reason") && text().includes("old-finding"));
  assert.equal(consistencyRows[0].status, "OPEN");
  assert.equal(requests.filter(row => row.method === "POST").length, 0);
});

test("Recording feedback stores structured source fields separately from notes and original source", async () => {
  await mount(`/projects/${P1}/feedback`);
  await until(() => button("Thêm phản hồi")); await click(button("Thêm phản hồi"));
  await until(() => document.querySelector('textarea[placeholder="Nhập nội dung phản hồi đã thu thập…"]'));
  assert.ok(document.querySelector('[data-source-metadata-editor]').open, "Source fields are discoverable without expanding a hidden section");
  await change(document.querySelector('textarea[placeholder="Nhập nội dung phản hồi đã thu thập…"]'), "New source metadata feedback");
  await change(document.querySelector('[aria-label="Tên khảo sát"]'), "Survey May");
  await change(document.querySelector('[aria-label="Mã câu hỏi"]'), "Q-3");
  await click(button("Ghi nhận phản hồi"));
  await until(() => requests.some(row => row.method === "POST" && row.path.endsWith('/feedback')));
  const body = requests.find(row => row.method === "POST" && row.path.endsWith('/feedback')).body;
  assert.equal(body.source_metadata.survey_name, "Survey May");
  assert.equal(body.source_metadata.question_code, "Q-3");
  assert.equal(body.notes, null);
  assert.equal(body.source, "Interview", "Metadata does not silently rewrite the source channel");
});

test("Gap4 NEW detail edits and clears source metadata through PATCH, preserving file origin", async () => {
  setupFileOrigins();
  const row = matchingFeedback[0]; row.status = "NEW";
  row.source_metadata_editable = true;
  row.source_metadata = { schema_version: 1, survey_name: "Original survey", question_code: "Q-1", reference_code: "REF-1" };
  const originalOrigin = structuredClone(row.origin);
  await mount(`/projects/${P1}/feedback`); await until(() => text().includes(row.content));
  await openFeedbackRow(row.content); await click(button("Chỉnh sửa"));
  assert.ok(document.querySelector('[data-feedback-detail] [data-source-metadata-editor]').open);
  await change(document.querySelector('[aria-label="Tên khảo sát"]'), "Edited survey");
  assert.equal(document.querySelector('[aria-label="Mã tham chiếu nguồn"]'), null);
  await click(button("Lưu")); await until(() => !document.querySelector('[data-feedback-detail] textarea'));
  assert.equal(row.source_metadata.survey_name, "Edited survey");
  assert.equal(row.source_metadata.reference_code, "REF-1");
  assert.deepEqual(row.origin, originalOrigin);
  assert.ok(text().includes("Edited survey"));
  await click(button("Chỉnh sửa"));
  for (const label of ["Tên khảo sát", "Mã câu hỏi"]) await change(document.querySelector(`[aria-label="${label}"]`), "");
  await click(button("Lưu")); await until(() => !document.querySelector('[data-feedback-detail] textarea'));
  assert.equal(row.source_metadata.reference_code, "REF-1");
  assert.equal(row.source_metadata.survey_name, undefined);
  assert.equal(requests.filter(r => r.method === "PATCH" && r.path.endsWith(`/feedback/${row.id}`)).at(-1).body.source_metadata.reference_code, "REF-1");
});

test("Gap4 metadata draft survives rejection, Cancel restores source and consumed NEW stays read-only", async () => {
  setupFileOrigins(); const row = matchingFeedback[0]; row.status = "NEW";
  row.source_metadata_editable = true;
  row.source_metadata = { schema_version: 1, question_code: "Q-ORIGINAL" };
  await mount(`/projects/${P1}/feedback`); await until(() => text().includes(row.content));
  await openFeedbackRow(row.content); await click(button("Chỉnh sửa"));
  await change(document.querySelector('[aria-label="Mã câu hỏi"]'), "Q-DRAFT");
  metadataSaveFailure = true;
  await click(button("Lưu")); await until(() => text().includes("Metadata is read-only"));
  assert.equal(document.querySelector('[aria-label="Mã câu hỏi"]').value, "Q-DRAFT");
  assert.equal(row.source_metadata.question_code, "Q-ORIGINAL");
  await click(button("Hủy")); await click(button("Chỉnh sửa"));
  assert.equal(document.querySelector('[aria-label="Mã câu hỏi"]').value, "Q-ORIGINAL");
  await React.act(async () => root.unmount()); root = null;
  row.source_metadata_editable = false; metadataSaveFailure = false;
  await mount(`/projects/${P1}/feedback`); await until(() => text().includes(row.content));
  await openFeedbackRow(row.content); await click(button("Chỉnh sửa"));
  assert.equal(document.querySelector('[data-feedback-detail] [data-source-metadata-editor]'), null);
  assert.ok(text().includes("Metadata nguồn chỉ đọc"));
});

test("Gap3 Analysis separates Consistency findings from Validation issues", async () => {
  includeRequirement = true;
  setupConsistencyFinding();
  issueRows = [{ id: "validation-only", requirement_id: REQ, issue_type: "MISSING_INFORMATION", severity: "HIGH", description: "Validation-only risk", status: "OPEN", source_analysis_run_id: RUN }];
  requirement.issues = issueRows;
  await mount(`/projects/${P1}/analysis`);
  await until(() => text().includes("Confirmed Need has no coverage") && text().includes("Validation-only risk"));
  await click(button("All")); await click(button("Consistency Check"));
  assert.ok(text().includes("Confirmed Need has no coverage"));
  assert.ok(!text().includes("Validation-only risk"));
  await click(button("Consistency Check")); await click(button("Requirement Validation"));
  assert.ok(text().includes("Validation-only risk"));
  assert.ok(!text().includes("Confirmed Need has no coverage"));
});

test("An older backend without dismiss-reason support cannot silently accept an unaudited dismiss", async () => {
  setupConsistencyFinding(); delete consistencyRows[0].resolution_note;
  await mount(`/projects/${P1}/analysis`);
  await until(() => button("Bỏ qua"));
  assert.ok(button("Bỏ qua").disabled);
  assert.ok(button("Bỏ qua").title.includes("Backend chưa hỗ trợ"));
  assert.equal(requests.filter(row => row.path.endsWith('/dismiss')).length, 0);
});

test("Hybrid opens and refreshes without provider calls; explicit action requires external consent", async () => {
  hybridEnabled = true; hybridExternal = true;
  await openContradictions();
  await until(() => button("Phát hiện thêm bằng AI"));
  assert.ok(button("Phát hiện thêm bằng AI").disabled);
  await click(button("Kiểm tra lại"));
  await until(() => button("Phát hiện thêm bằng AI"));
  assert.equal(requests.filter(r => r.path.endsWith("/contradiction-detections")).length, 0);
  await click(document.querySelector("section[aria-label='Phát hiện bằng AI'] input[type='checkbox']"));
  await click(button("Phát hiện thêm bằng AI"));
  await until(() => text().includes("UNCERTAIN: 1"));
  const posted = requests.filter(r => r.path.endsWith("/contradiction-detections"));
  assert.equal(posted.length, 1);
  assert.equal(posted[0].body.allow_external_processing, true);
  assert.equal(typeof posted[0].body.idempotency_key, "string");
  assert.ok(text().includes("Lỗi/chưa đánh giá: 1"));
  assert.equal(requests.filter(r => r.path.endsWith("/contradiction-reviews/resolve")).length, 0);
});

test("Hybrid network retry reuses idempotency key and never auto retries", async () => {
  hybridEnabled = true; hybridFailure = true;
  await openContradictions(); await until(() => button("Phát hiện thêm bằng AI"));
  await click(button("Phát hiện thêm bằng AI"));
  await until(() => text().includes("Chưa xác nhận được kết quả"));
  const first = requests.filter(r => r.path.endsWith("/contradiction-detections"));
  assert.equal(first.length, 1);
  hybridFailure = false;
  await click(button("Phát hiện thêm bằng AI"));
  await until(() => text().includes("UNCERTAIN: 1"));
  const posts = requests.filter(r => r.path.endsWith("/contradiction-detections"));
  assert.equal(posts.length, 2);
  assert.equal(posts[0].body.idempotency_key, posts[1].body.idempotency_key);
});

test("Hybrid viewer cannot start detection and LLM evidence renders without fake rule evidence", async () => {
  hybridEnabled = true; projectRole = "VIEWER";
  const pair = contradictionFixture();
  Object.assign(pair, { reason_code: "SEMANTIC_OPPOSITION", detection_source: "LLM",
    assessment: "LLM_SUGGESTION_NEEDS_BA_REVIEW", evidence_a: null, evidence_b: null,
    llm_result: { model: "fake-test-only", prompt_version: "prompt-v1", detection_version: "v1", run_id: "run",
      judgment: { explanation: "OTP gián tiếp cần BA xác minh", opposition: "Có/không OTP",
        evidence_a: [pair.feedback_a.content], evidence_b: [pair.feedback_b.content], assumptions: [] } } });
  contradictionRows = [pair];
  await openContradictions(); await until(() => contradictionPanel()?.querySelector("article"));
  assert.ok(text().includes("OTP gián tiếp cần BA xác minh"));
  assert.ok(text().includes("fake-test-only"));
  assert.equal(button("Phát hiện thêm bằng AI"), undefined);
  assert.equal(requests.filter(r => r.path.endsWith("/contradiction-detections")).length, 0);
});


for (const failure of ["IMPORT_PREVIEW_INVALID", 422]) test(`FILE confirm ${failure} distinguishes preview/selection errors from a damaged PDF and retains edits`, async () => {
  documentPreview.format = "PDF";
  documentPreview.rows[0].geometry = { trusted: true, width: 595, height: 842, rects: [[0.1, 0.2, 0.3, 0.4]] };
  await openDocumentImport("01_text_vi.pdf"); await extractDocument();
  await change(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]'), "Keep reviewed text after 422.");
  documentConfirmFailure = failure;
  await click(button("Xác nhận Import"));
  await until(() => document.querySelector('[data-import-preview] [role="alert"]'));
  const alert = document.querySelector('[data-import-preview] [role="alert"]').textContent;
  assert.ok(alert.includes("Bản nháp vẫn được giữ") || alert.includes("bản nháp vẫn được giữ"));
  assert.ok(!alert.includes("Tài liệu bị lỗi, rỗng"));
  if (failure === "IMPORT_PREVIEW_INVALID") assert.ok(alert.includes("Không thể xác minh dữ liệu Preview"));
  assert.equal(document.querySelector('textarea[aria-label="Nội dung Feedback 1"]').value, "Keep reviewed text after 422.");
  assert.equal(requests.filter(r => r.path.endsWith("/import/preview")).length, 1);
  assert.equal(confirmedImports, 0);
  documentConfirmFailure = null;
  await click(button("Xác nhận Import"));
  await until(() => document.querySelector("[data-import-confirmed]"));
  assert.equal(confirmedImports, 1);
  assert.deepEqual(confirmedPayload.original_rows[0].geometry, documentPreview.rows[0].geometry);
  assert.equal(confirmedPayload.edits[0].content, "Keep reviewed text after 422.");
});


const HISTORY_OLD = "99999999-9999-4999-8999-999999999991";
const VALIDATION_ISSUE = "99999999-9999-4999-8999-999999999992";
function validationRunFixture(id = RUN, version = 2) {
  return { id, project_id: P1, subject_requirement_id: REQ, analysis_type: "REQUIREMENT_VALIDATION", status: "COMPLETED", model: "controlled-test-only", created_at: date, completed_at: date,
    input_snapshot: { requirement_id: REQ, requirement_version: { id: "version-"+version, version_number: version }, context: { requirement: { id: REQ, title: `SNAPSHOT V${version}`, description: `Content actually evaluated V${version}`, type: "FUNCTIONAL" } } },
    output_json: { intent_preservation: "TEST_ONLY", evidence_strength: "TEST_ONLY", review_priority: "HIGH", issues: [{ type: "MISSING_INFORMATION", problematic_text: `Bad text V${version}`, reason: `Saved reason V${version}`, severity: "HIGH", suggestion: `Saved direction V${version}`, suggested_change: null, suggested_requirement: `Proposed only V${version}`, confidence: null }] } };
}
function setupValidationGuidance() {
  includeRequirement = true;
  issueRows = [{ id: VALIDATION_ISSUE, requirement_id: REQ, issue_type: "MISSING_INFORMATION", severity: "HIGH", status: "OPEN", evidence: "Problematic current text", description: "Current reason supplied by AI", suggestion: "Clarify the actor with BA", suggested_change: "Check source evidence", suggested_requirement: "Proposed current content", confidence: null, source_analysis_run_id: RUN }];
  requirement.issues = issueRows;
  validationRuns = [validationRunFixture(RUN, 2), validationRunFixture(HISTORY_OLD, 1)];
}

test("Phase2 guidance displays problematic text, reason and actual AI direction without auto edits", async () => {
  setupValidationGuidance(); await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-validation-guidance]"));
  const card = document.querySelector(`[data-validation-issue='${VALIDATION_ISSUE}']`);
  for (const value of ["Problematic current text", "Current reason supplied by AI", "Clarify the actor with BA", "Check source evidence", "lưu", "Validation lại"]) assert.ok(card.textContent.includes(value));
  assert.equal(requests.filter(r => r.method !== "GET").length, 0);
  assert.ok(document.querySelector("[data-validation-next-steps]"));
});
test("Phase2 missing suggestion is explicit and does not reuse problematic text as a suggestion", async () => {
  setupValidationGuidance(); Object.assign(issueRows[0], { suggestion: null, suggested_change: null, suggested_requirement: null });
  await mount(`/projects/${P1}/requirements/${REQ}`); await until(() => document.querySelector("[data-validation-guidance]"));
  assert.ok(document.querySelector(`[data-validation-issue='${VALIDATION_ISSUE}']`).textContent.includes("Chưa có gợi ý chỉnh sửa cụ thể từ AI"));
});
test("Phase2 Analysis handles whitespace-only suggestions as missing without inventing guidance", async () => {
  setupValidationGuidance();
  Object.assign(issueRows[0], { suggestion: "   ", suggested_change: " \n ", suggested_requirement: "  " });
  await mount(`/projects/${P1}/analysis`);
  await until(() => document.querySelector(`a[href*='validation_issue=${VALIDATION_ISSUE}']`));
  assert.ok(text().includes("Chưa có gợi ý chỉnh sửa cụ thể từ AI."));
  const link = [...document.querySelectorAll("a")].find(a => a.textContent === "Mở Requirement để chỉnh sửa");
  await click(link);
  await until(() => document.querySelector(`[data-validation-issue='${VALIDATION_ISSUE}']`));
  assert.ok(document.querySelector(`[data-validation-issue='${VALIDATION_ISSUE}']`).textContent.includes("Chưa có gợi ý chỉnh sửa cụ thể từ AI"));
  assert.equal(requests.filter(request => request.method !== "GET").length, 0);
});
test("Phase2 Analysis links preserve Project/Requirement/Issue/run and focus the correct issue", async () => {
  setupValidationGuidance(); await mount(`/projects/${P1}/analysis`);
  await until(() => document.querySelector(`a[href*='validation_issue=${VALIDATION_ISSUE}']`));
  const link = [...document.querySelectorAll("a")].find(a => a.textContent === "Mở Requirement để chỉnh sửa");
  assert.ok(link.href.includes(`/projects/${P1}/requirements/${REQ}`));
  assert.ok(link.href.includes(`validation_run=${RUN}`));
  await click(link);
  await until(() => document.querySelector(`[data-validation-issue='${VALIDATION_ISSUE}']`));
  assert.equal(dom.window.location.pathname, `/projects/${P1}/requirements/${REQ}`);
  assert.equal(dom.window.document.activeElement.id, `validation-issue-${VALIDATION_ISSUE}`);
  assert.ok(!requests.some(r => r.method !== "GET"));
});
test("Phase2 Unsupported Review opens detail and never changes BA review status", async () => {
  setupValidationGuidance(); await mount(`/projects/${P1}/analysis`);
  await until(() => button("Khoảng trống phủ sóng"));
  await click(button("Khoảng trống phủ sóng"));
  await until(() => [...document.querySelectorAll("a")].some(a => a.textContent?.trim() === "Review"));
  const link = [...document.querySelectorAll("a")].find(a => a.textContent?.trim() === "Review");
  await click(link); await until(() => dom.window.location.pathname.endsWith(`/requirements/${REQ}`));
  assert.ok(!requests.some(r => r.method !== "GET"));
  assert.equal(requirement.status, "NEEDS_REVIEW");
});
test("Phase2 history reads saved run issues, supports comparison and URL Back/Forward", async () => {
  setupValidationGuidance();
  await mount(`/projects/${P1}/requirements/${REQ}?validation_run=${HISTORY_OLD}`);
  await until(() => document.querySelector(`[data-validation-run-snapshot='${HISTORY_OLD}']`));
  const old = document.querySelector(`[data-validation-run-snapshot='${HISTORY_OLD}']`);
  assert.ok(old.textContent.includes("Saved reason V1")); assert.ok(!old.textContent.includes("Current reason supplied by AI"));
  await click(button("Giữ lần này để đối chiếu"));
  const link = [...document.querySelectorAll("[data-validation-history] li button")].find(b => b.textContent.includes(RUN));
  await click(link); await until(() => document.querySelector(`[data-validation-run-snapshot='${RUN}']`));
  assert.ok(document.querySelector(`[data-validation-run-snapshot='${HISTORY_OLD}']`));
  assert.ok(document.querySelector(`[data-validation-run-snapshot='${RUN}']`).textContent.includes("Content actually evaluated V2"));
  await React.act(async () => { dom.window.history.back(); await new Promise(r => setTimeout(r, 25)); });
  await until(() => dom.window.location.search.includes(HISTORY_OLD));
  await React.act(async () => { dom.window.history.forward(); await new Promise(r => setTimeout(r, 25)); });
  await until(() => dom.window.location.search.includes(RUN));
  assert.ok(!requests.some(r => r.method !== "GET"));
});
test("Phase2 legacy missing snapshot does not show the current issue as history", async () => {
  setupValidationGuidance(); Object.assign(validationRuns[1], { input_snapshot: { requirement_id: REQ }, subject_requirement_id: null, output_json: null });
  await mount(`/projects/${P1}/requirements/${REQ}?validation_run=${HISTORY_OLD}`);
  await until(() => document.querySelector(`[data-validation-run-snapshot='${HISTORY_OLD}']`));
  const card = document.querySelector(`[data-validation-run-snapshot='${HISTORY_OLD}']`);
  assert.ok(card.textContent.includes("Không có snapshot Issue")); assert.ok(card.textContent.includes("Chưa có liên kết phiên bản"));
  assert.ok(!card.textContent.includes("Current reason supplied by AI"));
});
test("Phase2 rejects a same-Project historical run bound to another Requirement", async () => {
  setupValidationGuidance(); validationRuns[1].subject_requirement_id = NEED;
  await mount(`/projects/${P1}/requirements/${REQ}?validation_run=${HISTORY_OLD}`);
  await until(() => document.querySelector("[data-validation-history] [role=alert]"));
  assert.ok(!document.querySelector(`[data-validation-run-snapshot='${HISTORY_OLD}']`));
});
for (const code of [403,404]) test(`Phase2 history ${code} is clear and does not display a snapshot behind the error`, async () => {
  setupValidationGuidance(); validationListFailure = code;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-validation-history] [role=alert]"));
  assert.ok(!document.querySelector("[data-validation-run-snapshot]"));
});
test("Phase2 history pagination and refresh use Requirement-scoped server queries", async () => {
  setupValidationGuidance(); validationRuns = Array.from({ length: 12 }, (_, i) => validationRunFixture(`${String(i+1).padStart(8, "0")}-9999-4999-8999-999999999999`, i+1));
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelectorAll("[data-validation-history] li").length === 10);
  await click(button("Trang sau")); await until(() => document.querySelectorAll("[data-validation-history] li").length === 2);
  await click(button("Làm mới lịch sử Validation"));
  assert.ok(requests.some(r => r.path.endsWith("/analysis-runs") && new URLSearchParams(r.query).get("requirement_id") === REQ && new URLSearchParams(r.query).get("page") === "2"));
});
test("Phase2 Viewer reads guidance/history without edit or validation controls", async () => {
  setupValidationGuidance(); projectRole = "VIEWER";
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector(`[data-validation-run-snapshot='${RUN}']`));
  assert.equal(button("Chỉnh sửa Requirement"), undefined); assert.equal(button("Chạy Validation lại"), undefined);
  assert.ok(document.querySelector("[data-validation-next-steps]").textContent.includes("chỉ có quyền đọc"));
});

const SENDING_INPUT = "Hệ thống phải gửi thông báo nhanh chóng cho người dùng.";
const SENDING_PROPOSAL = "Khi [sự kiện kích hoạt], hệ thống phải gửi thông báo đến [đối tượng nhận] trong tối đa [X giây theo nguồn].";
function setupSendingGuidance() {
  setupValidationGuidance();
  Object.assign(requirement, { title: "[PHASE2:GUIDANCE] Thông báo", description: SENDING_INPUT });
  Object.assign(issueRows[0], {
    evidence: "nhanh chóng",
    description: "TEST FIXTURE: chưa có tiêu chí đo lường thời gian gửi và điều kiện kích hoạt.",
    suggestion: "BA đối chiếu nguồn để xác nhận sự kiện kích hoạt, đối tượng nhận và thời gian tối đa.",
    suggested_change: "TEST FIXTURE: giữ nguyên chức năng GỬI thông báo; BA cần thay placeholder theo nguồn.",
    suggested_requirement: SENDING_PROPOSAL,
  });
}
test("Phase2 sending fixture displays each direction/proposal once even with actions expanded", async () => {
  setupSendingGuidance();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Xem thêm")); await click(button("Xem thêm"));
  const card = document.querySelector(`[data-validation-issue='${VALIDATION_ISSUE}']`);
  for (const value of [SENDING_PROPOSAL, issueRows[0].suggestion, issueRows[0].suggested_change]) {
    assert.equal(card.textContent.split(value).length - 1, 1);
  }
  assert.ok(card.textContent.includes("không phải bằng chứng AI thật"));
  assert.ok(button("Sao chép đề xuất"));
  assert.ok(button("Áp dụng gợi ý"));
});
test("Phase2 apply sending suggestion allows editing then only saves content without decisions or validation", async () => {
  setupSendingGuidance();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Xem thêm")); await click(button("Xem thêm"));
  const etag = requirement.content_etag;
  await click(button("Áp dụng gợi ý"));
  await until(() => document.querySelector("textarea")?.value === SENDING_PROPOSAL);
  assert.equal(requirement.description, SENDING_INPUT);
  assert.equal(requests.filter(request => request.method !== "GET").length, 0);
  const draft = SENDING_PROPOSAL + " BA đang đối chiếu tài liệu nguồn.";
  await change(document.querySelector("textarea"), draft);
  await click(button("Lưu bản chỉnh sửa"));
  await until(() => requirement.description === draft && !button("Lưu bản chỉnh sửa"));
  const mutations = requests.filter(request => request.method !== "GET");
  assert.equal(mutations.length, 1);
  assert.equal(mutations[0].method, "PATCH");
  assert.equal(mutations[0].ifMatch, etag);
  assert.equal(requirement.status, "NEEDS_REVIEW");
  assert.equal(issueRows[0].status, "OPEN");
  assert.equal(events.length, 0);
  assert.equal(requirement.validation_outdated, true);
});
test("Phase2 cancel sending suggestion discards only the preview draft and sends no mutation", async () => {
  setupSendingGuidance();
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => button("Xem thêm")); await click(button("Xem thêm"));
  await click(button("Áp dụng gợi ý"));
  await until(() => document.querySelector("textarea")?.value === SENDING_PROPOSAL);
  await change(document.querySelector("textarea"), "Draft not saved");
  await click(button("Hủy"));
  await until(() => !button("Lưu bản chỉnh sửa"));
  assert.equal(requirement.description, SENDING_INPUT);
  assert.equal(issueRows[0].status, "OPEN");
  assert.equal(requests.filter(request => request.method !== "GET").length, 0);
});

const OLD_VALIDATION_ISSUE = "99999999-9999-4999-8999-999999999993";
const OLD_PROPOSAL = "Người dùng đã đăng nhập có thể xem danh sách thông báo của mình.";
function setupMixedValidationIssues(status = "RESOLVED", source: string | null = HISTORY_OLD) {
  setupSendingGuidance();
  issueRows.unshift({ ...issueRows[0], id: OLD_VALIDATION_ISSUE, status, source_analysis_run_id: source,
    description: "TEST FIXTURE: lý do cũ của v1.", suggestion: "Hướng sửa cũ của v1.",
    suggested_change: null, suggested_requirement: OLD_PROPOSAL });
}
test("Validation Detail prioritizes latest-run issues and collapses resolved older fixture proposals", async () => {
  setupMixedValidationIssues(); const original = structuredClone(issueRows);
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-current-validation-issues] [data-validation-issue]"));
  const current = document.querySelector("[data-current-validation-issues]");
  assert.equal(current.querySelectorAll("[data-validation-issue]").length, 1);
  assert.ok(current.textContent.includes(SENDING_PROPOSAL));
  assert.ok(!current.textContent.includes(OLD_PROPOSAL));
  assert.ok(!document.querySelector(`[data-validation-issue='${OLD_VALIDATION_ISSUE}']`));
  assert.ok(document.querySelector("[data-validation-summary]").textContent.includes("1"));
  const toggle = document.querySelector("[data-historical-validation-issues] button");
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  await click(toggle);
  const old = document.querySelector(`[data-validation-issue='${OLD_VALIDATION_ISSUE}']`);
  assert.ok(old.closest("[data-historical-validation-issues]"));
  assert.ok(old.textContent.includes("Đã giải quyết"));
  assert.ok(old.textContent.includes("không phải kết quả CURRENT"));
  assert.ok(old.textContent.includes(OLD_PROPOSAL));
  assert.ok(old.textContent.includes("không coi là đề xuất đang có hiệu lực"));
  assert.ok(old.querySelector(`a[href*='validation_run=${HISTORY_OLD}']`));
  assert.deepEqual(issueRows, original);
  assert.ok(!requests.some(request => request.method !== "GET"));
});
test("Older OPEN issues are historical and cannot select, apply or resolve from the historical group", async () => {
  setupMixedValidationIssues("OPEN");
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-historical-validation-issues] button"));
  await click(document.querySelector("[data-historical-validation-issues] button"));
  const old = document.querySelector(`[data-validation-issue='${OLD_VALIDATION_ISSUE}']`);
  await click([...old.querySelectorAll("button")].find(b => b.textContent === "Xem thêm"));
  assert.equal(old.querySelector("input[type='checkbox']"), null);
  assert.ok(![...old.querySelectorAll("button")].some(b => ["Áp dụng gợi ý", "Giải quyết", "Bỏ qua"].includes(b.textContent)));
  assert.equal(issueRows[0].status, "OPEN");
  assert.equal(events.length, 0);
  assert.ok(!requests.some(request => request.method !== "GET"));
});
test("Missing issue/run provenance is not presented as CURRENT, including a null latest-run ID", async () => {
  setupMixedValidationIssues("RESOLVED", null);
  requirement.latest_validation_run_id = null;
  issueRows = [issueRows[0]]; requirement.issues = issueRows;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-historical-validation-issues] button"));
  assert.equal(document.querySelectorAll("[data-current-validation-issues] [data-validation-issue]").length, 0);
  assert.ok(document.querySelector("[data-current-validation-issues]").textContent.includes("Không đủ provenance"));
  await click(document.querySelector("[data-historical-validation-issues] button"));
  const old = document.querySelector(`[data-validation-issue='${OLD_VALIDATION_ISSUE}']`);
  assert.ok(old.textContent.includes("AnalysisRun: chưa có thông tin nguồn"));
  assert.equal(old.querySelector("a[href*='validation_run']"), null);
});
test("OUTDATED latest-run issues are labelled outdated rather than CURRENT", async () => {
  setupMixedValidationIssues(); requirement.validation_outdated = true;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-current-validation-issues] [data-validation-issue]"));
  const current = document.querySelector("[data-current-validation-issues]");
  assert.ok(current.textContent.includes("OUTDATED"));
  assert.ok(!current.textContent.includes("— CURRENT"));
  assert.equal(current.querySelector("input[type='checkbox']"), null);
  assert.equal(button("Duyệt"), undefined);
});
test("Historical issue deep links expand and focus history without promoting it to current", async () => {
  setupMixedValidationIssues();
  await mount(`/projects/${P1}/requirements/${REQ}?validation_issue=${OLD_VALIDATION_ISSUE}&validation_run=${HISTORY_OLD}`);
  await until(() => document.activeElement.id === `validation-issue-${OLD_VALIDATION_ISSUE}`);
  assert.ok(document.activeElement.closest("[data-historical-validation-issues]"));
  assert.equal(document.querySelectorAll("[data-current-validation-issues] [data-validation-issue]").length, 1);
  const toggle = document.querySelector("[data-historical-validation-issues] button");
  await click(toggle);
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.ok(!requests.some(request => request.method !== "GET"));
});
test("Only historical issues do not inflate latest validation summary and Viewer can read their provenance", async () => {
  setupMixedValidationIssues(); projectRole = "VIEWER";
  issueRows = [issueRows[0]]; requirement.issues = issueRows;
  await mount(`/projects/${P1}/requirements/${REQ}`);
  await until(() => document.querySelector("[data-current-validation-issues]"));
  assert.ok(document.querySelector("[data-current-validation-issues]").textContent.includes("Không có Issue gắn với lần Validation mới nhất"));
  assert.ok(!document.querySelector("[data-validation-summary]").textContent.includes("1 vấn đề"));
  await click(document.querySelector("[data-historical-validation-issues] button"));
  assert.ok(document.querySelector(`[data-validation-issue='${OLD_VALIDATION_ISSUE}'] a`));
  assert.equal(button("Áp dụng gợi ý"), undefined);
  assert.equal(button("Chỉnh sửa Requirement"), undefined);
});

async function openSourceFeedbackForm() {
  await mount(`/projects/${P1}/feedback`);
  await until(() => button("Thêm phản hồi")); await click(button("Thêm phản hồi"));
  await until(() => document.querySelector("[data-source-document-picker] input[type=file]") && !document.querySelector("[data-source-document-picker]").disabled);
  await change(document.querySelector('textarea[placeholder="Nhập nội dung phản hồi đã thu thập…"]'), "Feedback with verifiable source.");
}
async function uploadFeedbackSource() {
  const input = document.querySelector("[data-source-document-picker] input[type=file]");
  Object.defineProperty(input, "files", { value: [new File(["%PDF-test"], "source.pdf", { type: "application/pdf" })], configurable: true });
  await React.act(async () => input.dispatchEvent(new dom.window.Event("change", { bubbles: true })));
}
function availableSource(project = P1) {
  return { id: SOURCE_DOC, project_id: project, filename: "interview-source.pdf", mime_type: "application/pdf", sha256: "b".repeat(64), byte_size: 1024, status: "AVAILABLE", expires_at: null };
}
test("Feedback Create replaces free reference with real upload; only explicit Save binds its document ID", async () => {
  await openSourceFeedbackForm();
  assert.equal(document.querySelector('input[placeholder="e.g. Interview-21"]'), null);
  assert.equal(document.querySelector('[aria-label="Mã tham chiếu nguồn"]'), null);
  await uploadFeedbackSource();
  await until(() => document.querySelector("[data-selected-source-document]"));
  const summary = document.querySelector("[data-selected-source-document]");
  assert.ok(summary.textContent.includes("source.pdf"));
  assert.ok(summary.textContent.includes("PDF"));
  assert.ok(summary.textContent.includes("chờ lưu biểu mẫu"));
  assert.equal(requests.filter(row => row.method === "POST" && row.path.endsWith("/feedback")).length, 0);
  await click(button("Ghi nhận phản hồi"));
  await until(() => matchingFeedback.length === 1);
  const saved = requests.find(row => row.method === "POST" && row.path.endsWith("/feedback")).body;
  assert.equal(saved.source_document_id, SOURCE_DOC);
  assert.equal(saved.source_metadata?.reference_code, undefined);
  await openFeedbackRow(matchingFeedback[0].content);
  assert.ok(requests.some(row => row.path.endsWith(`/feedback/${matchingFeedback[0].id}`)));
  assert.equal(matchingFeedback[0].source_document.id, SOURCE_DOC);
});
test("Feedback attachment view is document-only and clear/cancel never creates Feedback or deletes retained sources", async () => {
  sourceDocumentRows = [availableSource()];
  await openSourceFeedbackForm();
  await change(document.querySelector('[aria-label="Chọn tài liệu nguồn"]'), SOURCE_DOC);
  await until(() => button("Xem tài liệu"));
  await click(button("Xem tài liệu"));
  await until(() => document.querySelector("[data-source-page]"));
  assert.equal(document.querySelectorAll("[data-source-highlight]").length, 0);
  assert.ok(text().includes("Chưa xác định trang trích dẫn"));
  assert.ok(requests.some(row => row.path.endsWith(`/documents/${SOURCE_DOC}/pages/1`)));
  assert.ok(!requests.some(row => row.method === "DELETE"));
  assert.equal(matchingFeedback.length, 0);
});
test("Feedback upload error preserves draft and blocks Save until explicit clear; no file remains allowed", async () => {
  await openSourceFeedbackForm(); sourceDocumentUploadFailure = "ATTACHMENT_UNAVAILABLE";
  await uploadFeedbackSource();
  await until(() => text().includes("Bộ kiểm tra PDF chưa sẵn sàng"));
  assert.ok(button("Ghi nhận phản hồi").disabled);
  assert.equal(document.querySelector("textarea").value, "Feedback with verifiable source.");
  assert.equal(matchingFeedback.length, 0);
  await click(button("Bỏ lựa chọn và tiếp tục không có file"));
  assert.ok(!button("Ghi nhận phản hồi").disabled);
  await click(button("Ghi nhận phản hồi"));
  await until(() => matchingFeedback.length === 1);
  assert.equal(requests.find(row => row.method === "POST" && row.path.endsWith("/feedback")).body.source_document_id, undefined);
});
test("Feedback upload in progress disables Save and Cancel does not create feedback or a batch", async () => {
  let release; const waiting = new Promise(resolve => { release = resolve; });
  matchingGate = async ({ path, method }) => { if (path.endsWith("/documents") && method === "POST") await waiting; };
  await openSourceFeedbackForm(); await uploadFeedbackSource();
  assert.ok(button("Ghi nhận phản hồi").disabled);
  await click(button("Hủy"));
  await React.act(async () => { release(); await waiting; });
  assert.equal(matchingFeedback.length, 0);
  assert.ok(!requests.some(row => row.path.endsWith("/feedback") && row.method === "POST"));
  assert.ok(!requests.some(row => row.path.includes("/import/confirm")));
});
test("Feedback Edit can first attach a permitted document while retaining legacy descriptive reference", async () => {
  setupFileOrigins(); const row = matchingFeedback[0];
  row.status = "NEW"; row.source_metadata_editable = true; row.source_document_attachable = true;
  row.source_metadata = { schema_version: 1, reference_code: "Interview-21" };
  sourceDocumentRows = [availableSource()];
  await mount(`/projects/${P1}/feedback`); await until(() => text().includes(row.content));
  await openFeedbackRow(row.content); await click(button("Chỉnh sửa"));
  await until(() => document.querySelector('[aria-label="Chọn tài liệu nguồn"] option[value="'+SOURCE_DOC+'"]'));
  await change(document.querySelector('[aria-label="Chọn tài liệu nguồn"]'), SOURCE_DOC);
  await click(button("Lưu"));
  await until(() => row.source_document?.id === SOURCE_DOC);
  assert.equal(row.source_metadata.reference_code, "Interview-21");
  assert.equal(requests.find(row => row.method === "PATCH").body.source_document_id, SOURCE_DOC);
});
test("Saved Feedback source stays read-only during content Edit; no replacement or reference mutation is sent", async () => {
  setupFileOrigins(); const row = matchingFeedback[0]; row.status = "NEW";
  row.source_document = availableSource(); row.source_document_attachable = false;
  row.source_metadata = { schema_version: 1, reference_code: "legacy-code" };
  sourceDocumentRows = [availableSource()];
  await mount(`/projects/${P1}/feedback`); await until(() => text().includes(row.content));
  await openFeedbackRow(row.content); await click(button("Chỉnh sửa"));
  await until(() => document.querySelector("[data-selected-source-document]"));
  assert.equal(document.querySelector("[data-source-document-picker] input[type=file]"), null);
  assert.equal(button("Bỏ lựa chọn"), undefined);
  await change(document.querySelector("[data-feedback-detail] textarea"), "Edited live content, same file.");
  await click(button("Lưu")); await until(() => row.content === "Edited live content, same file.");
  const saved = requests.find(row => row.method === "PATCH").body;
  assert.equal(saved.source_document_id, undefined);
  assert.equal(row.source_document.id, SOURCE_DOC);
  assert.equal(row.source_metadata.reference_code, "legacy-code");
});
test("Feedback file choice lists only the current Project and removing a selection saves no false source", async () => {
  sourceDocumentRows = [availableSource(P2)];
  await openSourceFeedbackForm();
  assert.equal(document.querySelector('[aria-label="Chọn tài liệu nguồn"] option[value="'+SOURCE_DOC+'"]'), null);
  await uploadFeedbackSource(); await until(() => button("Bỏ lựa chọn"));
  await click(button("Bỏ lựa chọn")); await click(button("Ghi nhận phản hồi"));
  await until(() => matchingFeedback.length === 1);
  assert.equal(matchingFeedback[0].source_document, undefined);
});
test("Requirement Create uses one Vietnamese source picker and accepts a selected real document", async () => {
  sourceDocumentRows = [availableSource()];
  await mount(`/projects/${P1}/requirements`);
  await until(() => button("Tạo yêu cầu")); await click(button("Tạo yêu cầu"));
  await until(() => document.querySelector('[aria-label="Chọn tài liệu nguồn"] option[value="'+SOURCE_DOC+'"]'));
  assert.equal(document.querySelectorAll("[data-source-document-picker]").length, 1);
  assert.ok(text().includes("Nguồn xác định yêu cầu"));
  assert.ok(!text().includes("Upload PDF bằng chứng"));
  await change(document.querySelector('[aria-label="Chọn tài liệu nguồn"]'), SOURCE_DOC);
  await until(() => document.querySelector("[data-selected-source-document]")?.textContent.includes("interview-source.pdf"));
  assert.equal(requests.filter(row => row.method === "POST" && row.path.endsWith("/requirements")).length, 0);
  await change(document.querySelector('input[placeholder="Ví dụ: Gửi thông báo theo sự kiện"]'), "Document-backed requirement");
  await change(document.querySelector('textarea[placeholder="Mô tả chức năng, hành vi hoặc ràng buộc của hệ thống…"]'), "The system shall send a notification according to source evidence.");
  const label = [...document.querySelectorAll("label")].find(label => label.textContent.startsWith("Nguồn xác định yêu cầu"));
  await change(label.parentElement.querySelector("select"), "MANUAL");
  await click([...document.querySelectorAll("button")].filter(button => button.textContent.trim() === "Tạo yêu cầu").at(-1));
  await until(() => requests.some(row => row.method === "POST" && row.path.endsWith("/requirements")));
  const saved = requests.find(row => row.method === "POST" && row.path.endsWith("/requirements")).body;
  assert.equal(saved.source_document_id, SOURCE_DOC);
  assert.equal(saved.source_reference, undefined);
});
test("Pending Feedback upload cannot bind an old Project file after switching Project", async () => {
  let release; const waiting = new Promise(resolve => { release = resolve; });
  matchingGate = async ({ path, method }) => { if (path === `/api/v1/projects/${P1}/documents` && method === "POST") await waiting; };
  await openSourceFeedbackForm(); await uploadFeedbackSource();
  await click([...document.querySelectorAll("button")].find(item => item.querySelector("p")?.textContent.trim() === "Routing Project One"));
  await click(document.querySelector(`a[href='/projects/${P2}/feedback']`));
  await until(() => dom.window.location.pathname.includes(P2));
  await React.act(async () => { release(); await waiting; });
  if (!button("Ghi nhận phản hồi")) await click(button("Thêm phản hồi"));
  await until(() => button("Ghi nhận phản hồi"));
  assert.equal(document.querySelector('[aria-label="Chọn tài liệu nguồn"]').value, "");
  assert.ok(!button("Ghi nhận phản hồi").disabled);
  assert.ok(!document.querySelector("[data-selected-source-document]"));
  assert.equal(matchingFeedback.length, 0);
});
