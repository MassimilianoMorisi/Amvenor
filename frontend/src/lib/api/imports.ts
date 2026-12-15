import { apiPost, apiPostForm } from "./client";
import type {
  CsvCommitPayload,
  CsvCommitResponse,
  CsvImportOptions,
  CsvPreviewResponse,
} from "./types";

export function previewCsvImport(
  file: File,
  options?: CsvImportOptions,
  signal?: AbortSignal,
): Promise<CsvPreviewResponse> {
  const formData: FormData = new FormData();
  formData.append("file", file);
  if (options !== undefined) {
    formData.append("options", JSON.stringify(options));
  }
  return apiPostForm<CsvPreviewResponse>(
    "/api/v1/imports/csv/preview",
    formData,
    {
      signal,
    },
  );
}

export function commitCsvImport(
  payload: CsvCommitPayload,
): Promise<CsvCommitResponse> {
  return apiPost<CsvCommitResponse>("/api/v1/imports/csv/commit", payload);
}
