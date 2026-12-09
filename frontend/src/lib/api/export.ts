import { apiDownload } from "./client";
import type { DownloadedFile } from "./client";
import type { CsvExportFilters } from "./types";

export function downloadTransactionsCsv(
  filters: CsvExportFilters = {},
  signal?: AbortSignal,
): Promise<DownloadedFile> {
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

  const query: string = params.toString();
  const path: string = query
    ? `/api/v1/export/transactions.csv?${query}`
    : "/api/v1/export/transactions.csv";

  return apiDownload(path, {
    accept: "text/csv, application/json",
    defaultFilename: "amvenor-transactions.csv",
    signal,
  });
}

export function downloadFullDataJson(
  signal?: AbortSignal,
): Promise<DownloadedFile> {
  return apiDownload("/api/v1/export/data.json", {
    accept: "application/json",
    defaultFilename: "amvenor-export.json",
    signal,
  });
}
