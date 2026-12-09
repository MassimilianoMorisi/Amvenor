import { apiGet } from "./client";
import type { DashboardSummaryResponse } from "./types";

export function getDashboardSummary(
  options: {
    readonly month?: string;
    readonly signal?: AbortSignal;
  } = {},
): Promise<DashboardSummaryResponse> {
  const params: URLSearchParams = new URLSearchParams();
  if (options.month) {
    params.set("month", options.month);
  }
  const query: string = params.toString();
  const path: string = query
    ? `/api/v1/dashboard/summary?${query}`
    : "/api/v1/dashboard/summary";
  return apiGet<DashboardSummaryResponse>(path, { signal: options.signal });
}
