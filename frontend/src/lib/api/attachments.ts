import { apiDelete, apiDownload, apiGet, apiPostForm } from "./client";
import type { DownloadedFile } from "./client";
import type { TransactionAttachmentResponse } from "./types";

export function listTransactionAttachments(
  transactionId: string,
  signal?: AbortSignal,
): Promise<TransactionAttachmentResponse[]> {
  return apiGet<TransactionAttachmentResponse[]>(
    `/api/v1/transactions/${transactionId}/attachments`,
    { signal },
  );
}

export function uploadTransactionAttachment(
  transactionId: string,
  file: File,
): Promise<TransactionAttachmentResponse> {
  const formData: FormData = new FormData();
  formData.append("file", file);
  return apiPostForm<TransactionAttachmentResponse>(
    `/api/v1/transactions/${transactionId}/attachments`,
    formData,
  );
}

export function deleteTransactionAttachment(
  transactionId: string,
  attachmentId: string,
): Promise<void> {
  return apiDelete(
    `/api/v1/transactions/${transactionId}/attachments/${attachmentId}`,
  );
}

export function getTransactionAttachmentContentUrl(
  transactionId: string,
  attachmentId: string,
  options: { readonly download?: boolean } = {},
): string {
  const basePath = `/api/v1/transactions/${transactionId}/attachments/${attachmentId}/content`;
  return options.download ? `${basePath}?download=true` : basePath;
}

export function downloadTransactionAttachment(
  transactionId: string,
  attachmentId: string,
  defaultFilename: string,
  options: { readonly download?: boolean; readonly signal?: AbortSignal } = {},
): Promise<DownloadedFile> {
  return apiDownload(
    getTransactionAttachmentContentUrl(transactionId, attachmentId, {
      download: options.download ?? true,
    }),
    {
      accept:
        "image/jpeg, image/png, image/webp, application/pdf, application/json",
      defaultFilename,
      signal: options.signal,
    },
  );
}
