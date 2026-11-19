import assert from "node:assert/strict";
import test from "node:test";
import { createMemoryRouter } from "react-router";
import {
  matchingPath, needPath, projectPath, requirementPath, resolveWorkspacePath, safeReturnPath, workspaceRoutes,
} from "../src/utils/routing.ts";

const project = "11111111-1111-4111-8111-111111111111";
const otherProject = "22222222-2222-4222-8222-222222222222";
const item = "33333333-3333-4333-8333-333333333333";

test("all workspace pages and details resolve from direct URL", () => {
  for (const route of workspaceRoutes) {
    const path = route.path.replace(":projectId", project).replace(":needId", item).replace(":requirementId", item).replace(":proposalId", item);
    assert.equal(resolveWorkspacePath(path)?.screen, route.screen);
  }
  assert.equal(resolveWorkspacePath(needPath(project, item))?.needId, item);
  assert.equal(resolveWorkspacePath(requirementPath(project, item))?.requirementId, item);
  assert.equal(resolveWorkspacePath(matchingPath(project, item))?.proposalId, item);
  assert.equal(safeReturnPath(matchingPath(project, item)), matchingPath(project, item));
  assert.equal(resolveWorkspacePath(`/projects/${project}/matching-review/not-a-uuid`), null);
  assert.equal(resolveWorkspacePath("/projects/not-a-uuid/feedback"), null);
  assert.equal(resolveWorkspacePath(`/projects/${project}/unknown`), null);
});

test("post-login destination rejects external URLs, auth loops and sensitive queries", () => {
  const target = requirementPath(project, item);
  assert.equal(safeReturnPath(target), target);
  assert.equal(safeReturnPath(`/projects/${project}`), projectPath(project));
  for (const value of [null, "https://example.org", "//example.org", "/login", "/register", `${target}?token=secret`, `${target}#token`, "/unknown", "/\\example.org"]) {
    assert.equal(safeReturnPath(value), "/dashboard");
  }
});

test("router retains page and project identity through Back, Forward and fresh initialization", async () => {
  const first = projectPath(project, "feedback");
  const second = projectPath(project, "user-needs");
  const third = projectPath(otherProject, "reports");
  const routes = workspaceRoutes.map(({ path }) => ({ path, element: null }));
  const router = createMemoryRouter(routes, { initialEntries: [first] });
  try {
    await router.navigate(second);
    await router.navigate(third);
    await router.navigate(-1);
    assert.equal(router.state.location.pathname, second);
    await router.navigate(-1);
    assert.equal(router.state.location.pathname, first);
    await router.navigate(1);
    assert.equal(router.state.location.pathname, second);
    const restored = createMemoryRouter(routes, { initialEntries: [third] });
    assert.equal(resolveWorkspacePath(restored.state.location.pathname)?.projectId, otherProject);
    restored.dispose();
  } finally { router.dispose(); }
});
