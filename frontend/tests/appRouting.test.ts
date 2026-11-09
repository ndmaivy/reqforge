import assert from "node:assert/strict";
import { after, afterEach, before, beforeEach, test } from "node:test";
import { JSDOM } from "jsdom";
import { createServer } from "vite";

const P1 = "11111111-1111-4111-8111-111111111111";
const P2 = "22222222-2222-4222-8222-222222222222";
const NEED = "33333333-3333-4333-8333-333333333333";
const REQ = "44444444-4444-4444-8444-444444444444";
const RUN = "55555555-5555-4555-8555-555555555555";
const user = { id: "66666666-6666-4666-8666-666666666666", full_name: "Routing Tester", email: "routing@example.test" };
const date = "2026-11-08T01:00:00Z";
let dom, server, React, ReactDOM, App, root, createDeferredRouteProbe;
let requests: { method: string; path: string }[] = [];
let need, requirement, events, denyProject, denyDetail, sessionFailure, includeRequirement;
const originalFetch = globalThis.fetch;

function project(id: string) {
  return { id, name: id === P1 ? "Routing Project One" : "Routing Project Two", platform: "Web", description: "Routing test project", target_users: [], main_features: [], status: "ACTIVE", current_user_role: "OWNER", created_at: date, updated_at: date };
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
  requests = []; events = []; denyProject = false; denyDetail = false; sessionFailure = false; includeRequirement = false;
  need = { id: NEED, project_id: P1, title: "Need outside initial page", description: "Full source need description", status: "CANDIDATE", confidence: null, evidence_count: 0, new_evidence_count: 0, latest_evidence_at: null, requirement_count: 0, created_at: date, updated_at: date, supporting_feedback: [] };
  requirement = { id: REQ, project_id: P1, title: "Requirement outside initial page", description: "Full requirement description", type: "FUNCTIONAL", status: "NEEDS_REVIEW", generated_by: "AI", source_type: "AI_FROM_USER_NEED", confidence: null, needs: [], issues: [], validation_outdated: false, latest_validation_run_id: RUN, validation_evidence: [], created_at: date, updated_at: date };
  globalThis.fetch = async (input, init = {}) => {
    const url = new URL(String(input));
    assert.equal(url.origin, "http://reqforge.test", "Tests must never contact a real API");
    const path = url.pathname;
    const method = init.method ?? "GET";
    requests.push({ method, path });
    if (path.startsWith("/api/v1/public/feedback/")) return response({ data: {
      title: "Public routing form", project_name: "Public project", product_name: "Public product", description: "Feedback without authentication", allowed_metadata_options: [],
    } });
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
    if (path.endsWith(`/requirements/${REQ}/issues`)) return response({ data: [] });
    if (path.endsWith(`/analysis/requirements/${REQ}/validate`)) return response({ data: { analysis_run_id: RUN, status: "PENDING" } });
    if (path.endsWith(`/analysis-runs/${RUN}`)) { requirement.validation_outdated = false; return response({ data: { id: RUN, project_id: P1, analysis_type: "REQUIREMENT_VALIDATION", status: "COMPLETED", output_json: { issues: [] } } }); }
    if (path.endsWith(`/requirements/${REQ}/approve`)) { requirement.status = "APPROVED"; events.unshift(event("APPROVED", "NEEDS_REVIEW", "APPROVED")); return response({ data: requirement }); }
    if (path.endsWith(`/requirements/${REQ}/reject`)) { requirement.status = "REJECTED"; events.unshift(event("REJECTED", "NEEDS_REVIEW", "REJECTED")); return response({ data: requirement }); }
    if (path.endsWith(`/requirements/${REQ}/reopen`)) { requirement.status = "NEEDS_REVIEW"; requirement.validation_outdated = true; events.unshift(event("REOPENED", "APPROVED", "NEEDS_REVIEW")); return response({ data: requirement }); }
    if (path.endsWith(`/requirements/${REQ}`)) return denyDetail ? response({ error: { message: "Not found" } }, 404) : response({ data: requirement });
    if (path.endsWith("/consistency-findings")) return response({ data: [] });
    if (path.endsWith("/requirements") && includeRequirement) return response(list([requirement]));
    if (["feedback", "needs", "requirements", "analysis-runs"].some((suffix) => path.endsWith(`/${suffix}`))) return response(list([]));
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
function button(label: string) { return [...document.querySelectorAll("button")].find((item) => item.textContent?.trim() === label); }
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
  for (const screen of ["overview", "feedback", "user-needs", "requirements", "analysis", "reports", "settings"]) {
    const path = `/projects/${P1}/${screen}`;
    await mount(path);
    await until(() => !!document.querySelector(`a[aria-current='page'][href='${path}']`) && !document.querySelector("[role='status']"));
    assert.equal(dom.window.location.pathname, path);
    assert.ok(!text().includes("Không thể tải trang"), screen);
    await React.act(async () => root.unmount()); root = null;
  }
});
