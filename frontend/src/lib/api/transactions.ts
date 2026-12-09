import { apiDelete, apiGet, apiPost, apiPut } from "./client";
import type {
  TransactionListFilters,
  TransactionPayload,
  TransactionResponse,
} from "./types";

export function listTransactions(
  filters: TransactionListFilters = {},
  signal?: AbortSignal,
): Promise<TransactionResponse[]> {
  const params: URLSearchParams = new URLSearchParams();
  if (filters.date_from) {
    params.set("date_from", filters.date_from);
  }
  if (filters.date_to) {
    params.set("date_to", filters.date_to);
  }
  if (filters.account_id) {
    params.set("account_id", filters.account_id);
  }
  if (filters.category_id) {
    params.set("category_id", filters.category_id);
  }
  if (filters.transaction_type) {
    params.set("transaction_type", filters.transaction_type);
  }
  if (filters.limit !== undefined) {
    params.set("limit", String(filters.limit));
  }
  if (filters.offset !== undefined) {
    params.set("offset", String(filters.offset));
  }

  const query: string = params.toString();
  const path: string = query
    ? `/api/v1/transactions?${query}`
    : "/api/v1/transactions";
  return apiGet<TransactionResponse[]>(path, { signal });
}

export function createTransaction(
  payload: TransactionPayload,
): Promise<TransactionResponse> {
  return apiPost<TransactionResponse>("/api/v1/transactions", payload);
}

export function updateTransaction(
  transactionId: string,
  payload: TransactionPayload,
): Promise<TransactionResponse> {
  return apiPut<TransactionResponse>(
    `/api/v1/transactions/${transactionId}`,
    payload,
  );
}

export function deleteTransaction(transactionId: string): Promise<void> {
  return apiDelete(`/api/v1/transactions/${transactionId}`);
}
