import { apiRequest } from "./api";
import type { DataResponse } from "./api";
import type { ReviewDecisionStatistics, ReviewSubjectType } from "../types/reviewDecisionStatistics";

const PROJECTS_PATH = "/api/v1/projects";

export interface ReviewDecisionStatisticsFilters {
  subjectType?: ReviewSubjectType | "ALL";
  decidedFrom?: string;
  decidedTo?: string;
}

export async function getReviewDecisionStatistics(
  projectId: string,
  filters: ReviewDecisionStatisticsFilters = {},
): Promise<ReviewDecisionStatistics> {
  const query = new URLSearchParams();
  if (filters.subjectType && filters.subjectType !== "ALL") {
    query.set("subject_type", filters.subjectType);
  }
  if (filters.decidedFrom) query.set("decided_from", filters.decidedFrom);
  if (filters.decidedTo) query.set("decided_to", filters.decidedTo);
  const suffix = query.size ? `?${query.toString()}` : "";
  const response = await apiRequest<DataResponse<ReviewDecisionStatistics>>(
    `${PROJECTS_PATH}/${encodeURIComponent(projectId)}/review-decisions/statistics${suffix}`,
  );
  return response.data;
}
