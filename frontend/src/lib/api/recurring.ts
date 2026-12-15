import { apiDelete, apiGet, apiPatch, apiPost } from "./client";
import type {
  CreateRecurringRulePayload,
  PostNextOccurrenceResponse,
  ProcessDuePayload,
  ProcessDueResponse,
  RecurringRuleListResponse,
  RecurringRuleResponse,
  UpdateRecurringRulePayload,
} from "./types";

export function listRecurringRules(
  options: {
    readonly includeInactive?: boolean;
    readonly asOfDate?: string;
    readonly signal?: AbortSignal;
  } = {},
): Promise<RecurringRuleListResponse> {
  const params: URLSearchParams = new URLSearchParams();
  if (options.includeInactive) {
    params.set("include_inactive", "true");
  }
  if (options.asOfDate) {
    params.set("as_of_date", options.asOfDate);
  }
  const query: string = params.toString();
  const path: string = query
    ? `/api/v1/recurring?${query}`
    : "/api/v1/recurring";
  return apiGet<RecurringRuleListResponse>(path, { signal: options.signal });
}

export function createRecurringRule(
  payload: CreateRecurringRulePayload,
): Promise<RecurringRuleResponse> {
  return apiPost<RecurringRuleResponse>("/api/v1/recurring", payload);
}

export function updateRecurringRule(
  ruleId: string,
  payload: UpdateRecurringRulePayload,
): Promise<RecurringRuleResponse> {
  return apiPatch<RecurringRuleResponse>(
    `/api/v1/recurring/${ruleId}`,
    payload,
  );
}

export function deleteRecurringRule(ruleId: string): Promise<void> {
  return apiDelete(`/api/v1/recurring/${ruleId}`);
}

export function postNextRecurringOccurrence(
  ruleId: string,
): Promise<PostNextOccurrenceResponse> {
  return apiPost<PostNextOccurrenceResponse>(
    `/api/v1/recurring/${ruleId}/post-next`,
  );
}

export function skipNextRecurringOccurrence(
  ruleId: string,
): Promise<RecurringRuleResponse> {
  return apiPost<RecurringRuleResponse>(
    `/api/v1/recurring/${ruleId}/skip-next`,
  );
}

export function processDueRecurringRules(
  payload?: ProcessDuePayload,
): Promise<ProcessDueResponse> {
  return apiPost<ProcessDueResponse>("/api/v1/recurring/process-due", payload);
}
