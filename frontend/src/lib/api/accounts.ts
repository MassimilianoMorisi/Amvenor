import { apiDelete, apiGet, apiPatch, apiPost } from "./client";
import type {
  AccountResponse,
  CreateAccountPayload,
  UpdateAccountPayload,
} from "./types";

export function listAccounts(
  options: {
    readonly includeArchived?: boolean;
    readonly signal?: AbortSignal;
  } = {},
): Promise<AccountResponse[]> {
  const params: URLSearchParams = new URLSearchParams();
  if (options.includeArchived) {
    params.set("include_archived", "true");
  }
  const query: string = params.toString();
  const path: string = query ? `/api/v1/accounts?${query}` : "/api/v1/accounts";
  return apiGet<AccountResponse[]>(path, { signal: options.signal });
}

export function createAccount(
  payload: CreateAccountPayload,
): Promise<AccountResponse> {
  return apiPost<AccountResponse>("/api/v1/accounts", payload);
}

export function updateAccount(
  accountId: string,
  payload: UpdateAccountPayload,
): Promise<AccountResponse> {
  return apiPatch<AccountResponse>(`/api/v1/accounts/${accountId}`, payload);
}

export function deleteAccount(accountId: string): Promise<void> {
  return apiDelete(`/api/v1/accounts/${accountId}`);
}
