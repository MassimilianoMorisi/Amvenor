import { apiDelete, apiGet, apiPatch, apiPost } from "./client";
import type {
  BudgetItemResponse,
  CopyPreviousBudgetsPayload,
  CopyPreviousBudgetsResponse,
  CreateBudgetPayload,
  MonthlyBudgetsResponse,
  UpdateBudgetPayload,
} from "./types";

export function listMonthlyBudgets(
  options: {
    readonly month?: string;
    readonly signal?: AbortSignal;
  } = {},
): Promise<MonthlyBudgetsResponse> {
  const params: URLSearchParams = new URLSearchParams();
  if (options.month) {
    params.set("month", options.month);
  }
  const query: string = params.toString();
  const path: string = query ? `/api/v1/budgets?${query}` : "/api/v1/budgets";
  return apiGet<MonthlyBudgetsResponse>(path, { signal: options.signal });
}

export function createBudget(
  payload: CreateBudgetPayload,
): Promise<BudgetItemResponse> {
  return apiPost<BudgetItemResponse>("/api/v1/budgets", payload);
}

export function updateBudget(
  budgetId: string,
  payload: UpdateBudgetPayload,
): Promise<BudgetItemResponse> {
  return apiPatch<BudgetItemResponse>(`/api/v1/budgets/${budgetId}`, payload);
}

export function deleteBudget(budgetId: string): Promise<void> {
  return apiDelete(`/api/v1/budgets/${budgetId}`);
}

export function copyPreviousBudgets(
  payload: CopyPreviousBudgetsPayload,
): Promise<CopyPreviousBudgetsResponse> {
  return apiPost<CopyPreviousBudgetsResponse>(
    "/api/v1/budgets/copy-previous",
    payload,
  );
}
