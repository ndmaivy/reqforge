import { lazy } from "react";

// Split at screen boundaries. Shared widgets stay with their screen/shared chunk.
// React.lazy caches resolved modules; returning to a loaded page needs no new import.
export const Dashboard = lazy(() => import("./components/Dashboard").then((module) => ({ default: module.Dashboard })));
export const FeedbackManagement = lazy(() => import("./components/FeedbackManagement").then((module) => ({ default: module.FeedbackManagement })));
export const UserNeeds = lazy(() => import("./components/UserNeeds").then((module) => ({ default: module.UserNeeds })));
export const Requirements = lazy(() => import("./components/Requirements").then((module) => ({ default: module.Requirements })));
export const Analysis = lazy(() => import("./components/Analysis").then((module) => ({ default: module.Analysis })));
export const MatchingReview = lazy(() => import("./components/MatchingReview").then((module) => ({ default: module.MatchingReview })));
export const Reports = lazy(() => import("./components/Reports").then((module) => ({ default: module.Reports })));
export const ProjectSettings = lazy(() => import("./components/ProjectSettings").then((module) => ({ default: module.ProjectSettings })));
export const PublicFeedbackPage = lazy(() => import("./components/PublicFeedbackPage").then((module) => ({ default: module.PublicFeedbackPage })));
