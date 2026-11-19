import { matchRoutes } from "react-router";

export const workspaceScreens = ["dashboard", "feedback", "user-needs", "requirements", "analysis", "matching-review", "reports", "settings"] as const;
export type WorkspaceScreen = typeof workspaceScreens[number];
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function projectPath(projectId: string, screen: WorkspaceScreen = "dashboard"): string {
  return `/projects/${encodeURIComponent(projectId)}/${screen === "dashboard" ? "overview" : screen}`;
}

export function needPath(projectId: string, needId: string): string {
  return `${projectPath(projectId, "user-needs")}/${encodeURIComponent(needId)}`;
}

export function requirementPath(projectId: string, requirementId: string): string {
  return `${projectPath(projectId, "requirements")}/${encodeURIComponent(requirementId)}`;
}

export function matchingPath(projectId: string, proposalId?: string): string {
  const base = projectPath(projectId, "matching-review");
  return proposalId ? `${base}/${encodeURIComponent(proposalId)}` : base;
}

export const workspaceRoutes = [
  ...workspaceScreens.map((screen) => ({
    path: `/projects/:projectId/${screen === "dashboard" ? "overview" : screen}`,
    screen,
  })),
  { path: "/projects/:projectId/user-needs/:needId", screen: "user-needs" as const },
  { path: "/projects/:projectId/requirements/:requirementId", screen: "requirements" as const },
  { path: "/projects/:projectId/matching-review/:proposalId", screen: "matching-review" as const },
];

export function resolveWorkspacePath(pathname: string) {
  const match = matchRoutes(workspaceRoutes, pathname)?.[0];
  if (!match || !match.params.projectId || !uuidPattern.test(match.params.projectId)) return null;
  if (match.params.needId && !uuidPattern.test(match.params.needId)) return null;
  if (match.params.requirementId && !uuidPattern.test(match.params.requirementId)) return null;
  if (match.params.proposalId && !uuidPattern.test(match.params.proposalId)) return null;
  return {
    screen: match.route.screen,
    projectId: match.params.projectId,
    needId: match.params.needId,
    requirementId: match.params.requirementId,
    proposalId: match.params.proposalId,
  };
}

export function safeReturnPath(value: unknown): string {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//")) return "/dashboard";
  // Preserve only known local pathnames, never arbitrary URLs, query strings or fragments.
  if (value.includes("?") || value.includes("#") || value.includes("\\")) return "/dashboard";
  if (value === "/dashboard" || value === "/projects" || value === "/") return "/dashboard";
  const projectIndex = value.match(/^\/projects\/([^/]+)\/?$/);
  if (projectIndex && uuidPattern.test(projectIndex[1])) return projectPath(projectIndex[1]);
  return resolveWorkspacePath(value) ? value : "/dashboard";
}
