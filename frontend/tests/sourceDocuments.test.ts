import assert from "node:assert/strict";
import { after, afterEach, before, beforeEach, test } from "node:test";
import { JSDOM } from "jsdom";
import { createServer } from "vite";
let dom, server, React, ReactDOM, EvidenceHarness, PickerHarness, root;
let rows, calls, listFailure, imageFailure, pending, picked;
const originalFetch = globalThis.fetch;
const originalCreate = URL.createObjectURL, originalRevoke = URL.revokeObjectURL;
const citation = () => ({ document_id: "doc", anchor_id: "anchor", filename: "original.pdf", sha256: "a".repeat(64), mime_type: "application/pdf", page: 2, quote: "Original feedback before BA edit.", binding: "IMMUTABLE_IMPORT_ORIGINAL", geometry: { trusted: true, width: 612, height: 792, rects: [[.1,.2,.4,.25]] } });
function json(data, status = 200) { return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } }); }
before(async () => {
  dom = new JSDOM("<div id='root'></div>", { url: "http://sources.test", pretendToBeVisual: true });
  for (const key of ["window", "document", "HTMLElement", "HTMLInputElement", "Event", "MouseEvent", "MutationObserver"])
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value: dom.window[key] });
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: dom.window.navigator });
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  React = await import("react"); ReactDOM = await import("react-dom/client");
  server = await createServer({ configFile: false, envFile: false, root: process.cwd(), server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true }, esbuild: { jsx: "automatic" }, define: { "import.meta.env.VITE_API_BASE_URL": JSON.stringify("http://reqforge.test") } });
  ({ EvidenceHarness, PickerHarness } = await server.ssrLoadModule("/tests/sourceDocumentsHarness.tsx"));
  URL.createObjectURL = () => "blob:test-source"; URL.revokeObjectURL = () => {};
});
beforeEach(() => {
  dom.window.localStorage.setItem("reqforge.access_token", "private-test-token");
  rows = [citation()]; calls = []; listFailure = 0; imageFailure = false; pending = null; picked = null;
  globalThis.fetch = async (input, init = {}) => {
    const url = new URL(String(input)); assert.equal(url.origin, "http://reqforge.test");
    assert.equal(url.search.includes("token"), false);
    assert.equal(new Headers(init.headers).get("Authorization"), "Bearer private-test-token");
    calls.push({ url, init });
    if (url.pathname.endsWith("source-citations")) {
      if (pending) await pending;
      return listFailure ? json({ error: { message: "Source unavailable" } }, listFailure) : json({ data: rows });
    }
    if (url.pathname.includes("/pages/")) return imageFailure ? json({ error: { message: "Missing original file" } }, 404) : new Response(new Uint8Array([137,80,78,71]), { headers: { "Content-Type": "image/png" } });
    if (url.pathname.endsWith("/documents") && init.method === "POST") return json({ data: { id: "uploaded", filename: "fresh.pdf", status: "STAGED" } });
    if (url.pathname.endsWith("/documents")) return json({ data: [{ id: "doc", filename: "original.pdf", status: "AVAILABLE" }], meta: { total: 21 } });
    throw new Error("Unexpected request "+url.pathname);
  };
  root = ReactDOM.createRoot(document.getElementById("root"));
});
afterEach(async () => { await React.act(async () => root.unmount()); });
after(async () => { globalThis.fetch = originalFetch; URL.createObjectURL = originalCreate; URL.revokeObjectURL = originalRevoke; await server.close(); dom.window.close(); });
async function render(component, props = {}) { await React.act(async () => { root.render(React.createElement(component, props)); }); }
async function click(text) {
  const button = [...document.querySelectorAll("button")].find(b => b.textContent?.includes(text));
  assert.ok(button, `Missing button: ${text}`);
  await React.act(async () => { button.click(); });
}
async function openSource() { await render(EvidenceHarness); await click("Xem bằng chứng nguồn"); await click("original.pdf"); }

test("Source evidence loads on demand and opens the bound page with authenticated raster", async () => {
  await render(EvidenceHarness); assert.equal(calls.length, 0);
  await click("Xem bằng chứng nguồn"); await click("original.pdf");
  assert.ok(document.body.textContent.includes("Original feedback before BA edit."));
  assert.ok(calls.some(c => c.url.pathname.endsWith("/pages/2")));
  assert.equal(document.querySelectorAll("[data-source-highlight]").length, 1);
  assert.ok(document.querySelector("img")?.alt.includes("trang 2"));
});
test("Zoom and rotation transform image and overlay together", async () => {
  await openSource();
  const select = document.querySelector("select");
  await React.act(async () => { select.value = "150"; select.dispatchEvent(new Event("change", { bubbles: true })); });
  await click("Xoay 90°");
  const page = document.querySelector("[data-source-page]");
  assert.ok(page.style.transform.includes("rotate(90deg)"));
  assert.equal(page.style.width, "975px");
  assert.ok(page.querySelector("img") && page.querySelector("[data-source-highlight]"));
});
test("Untrusted geometry opens the right page without any guessed highlight", async () => {
  rows[0].geometry.trusted = false; rows[0].geometry.rects = [[0,0,1,1]];
  await openSource();
  assert.equal(document.querySelectorAll("[data-source-highlight]").length, 0);
  assert.ok(document.body.textContent.includes("Chưa thể highlight chính xác"));
});
test("Legacy source reports missing verification without inventing a document", async () => {
  rows = []; await render(EvidenceHarness); await click("Xem bằng chứng nguồn");
  assert.ok(document.body.textContent.includes("Chưa có tài liệu kiểm chứng"));
  assert.equal(document.querySelectorAll("img").length, 0);
});
for (const status of [403,404]) test(`Source ${status} is visible and recoverable`, async () => {
  listFailure = status; await render(EvidenceHarness); await click("Xem bằng chứng nguồn");
  assert.ok(document.querySelector("[role=alert]"));
  listFailure = 0; await click("Thử lại");
  assert.ok(document.body.textContent.includes("original.pdf"));
});
test("Missing retained bytes shows an error without substituting a live file", async () => {
  imageFailure = true; await openSource();
  assert.ok(document.querySelector("[role=alert]")?.textContent.includes("Missing original file"));
  assert.equal(document.querySelectorAll("img").length, 0);
});
test("Changing Project clears a pending citation response", async () => {
  let release; pending = new Promise(resolve => { release = resolve; });
  await render(EvidenceHarness);
  const button = document.querySelector("button");
  await React.act(async () => button.click());
  await render(EvidenceHarness, { projectId: "other-project" });
  await React.act(async () => { release(); await pending; });
  assert.ok(!document.body.textContent.includes("original.pdf"));
});
test("Requirement picker selects a real backend document and supports pagination", async () => {
  await render(PickerHarness, { onChange: id => { picked = id; } });
  const select = document.querySelector("select");
  await React.act(async () => { select.value = "doc"; select.dispatchEvent(new Event("change", { bubbles: true })); });
  assert.equal(picked, "doc");
  await click("Sau");
  assert.ok(calls.some(c => c.url.searchParams.get("page") === "2"));
  assert.equal(document.querySelectorAll("input[type=text]").length, 0);
});
test("Requirement upload sends file bytes and selects staged document ID", async () => {
  await render(PickerHarness, { onChange: id => { picked = id; } });
  const input = document.querySelector("input[type=file]");
  Object.defineProperty(input, "files", { value: [new File(["%PDF-test"], "fresh.pdf", { type: "application/pdf" })], configurable: true });
  await React.act(async () => input.dispatchEvent(new Event("change", { bubbles: true })));
  assert.equal(picked, "uploaded");
  assert.ok(calls.some(c => c.init.method === "POST" && c.init.body instanceof FormData));
});
