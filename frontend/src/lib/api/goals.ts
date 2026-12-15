import { apiDelete, apiGet, apiPatch, apiPost } from "./client";
import type {
  CreateGoalContributionPayload,
  CreateGoalPayload,
  SavingsGoalDetailResponse,
  SavingsGoalListResponse,
  SavingsGoalResponse,
  UpdateGoalPayload,
} from "./types";

export function listGoals(
  options: {
    readonly includeArchived?: boolean;
    readonly signal?: AbortSignal;
  } = {},
): Promise<SavingsGoalListResponse> {
  const params: URLSearchParams = new URLSearchParams();
  if (options.includeArchived) {
    params.set("include_archived", "true");
  }
  const query: string = params.toString();
  const path: string = query ? `/api/v1/goals?${query}` : "/api/v1/goals";
  return apiGet<SavingsGoalListResponse>(path, { signal: options.signal });
}

export function getGoalDetail(
  goalId: string,
  signal?: AbortSignal,
): Promise<SavingsGoalDetailResponse> {
  return apiGet<SavingsGoalDetailResponse>(`/api/v1/goals/${goalId}`, {
    signal,
  });
}

export function createGoal(
  payload: CreateGoalPayload,
): Promise<SavingsGoalResponse> {
  return apiPost<SavingsGoalResponse>("/api/v1/goals", payload);
}

export function updateGoal(
  goalId: string,
  payload: UpdateGoalPayload,
): Promise<SavingsGoalResponse> {
  return apiPatch<SavingsGoalResponse>(`/api/v1/goals/${goalId}`, payload);
}

export function deleteGoal(goalId: string): Promise<void> {
  return apiDelete(`/api/v1/goals/${goalId}`);
}

export function addGoalContribution(
  goalId: string,
  payload: CreateGoalContributionPayload,
): Promise<SavingsGoalDetailResponse> {
  return apiPost<SavingsGoalDetailResponse>(
    `/api/v1/goals/${goalId}/contributions`,
    payload,
  );
}

export function deleteGoalContribution(
  goalId: string,
  contributionId: string,
): Promise<void> {
  return apiDelete(`/api/v1/goals/${goalId}/contributions/${contributionId}`);
}
