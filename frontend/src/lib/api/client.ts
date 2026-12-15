import type {
  ApiErrorDetails,
  ApiErrorResponse,
  ValidationErrorItem,
} from "./types";

const CSRF_COOKIE_NAME = "amvenor_csrf";
const CSRF_HEADER_NAME = "X-CSRF-Token";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface ApiRequestOptions {
  readonly method?: HttpMethod;
  readonly headers?: HeadersInit;
  readonly json?: unknown;
  readonly formData?: FormData;
  readonly signal?: AbortSignal;
}

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly details?: ApiErrorDetails;

  public constructor(params: {
    readonly status: number;
    readonly code: string;
    readonly message: string;
    readonly details?: ApiErrorDetails;
  }) {
    super(params.message);
    this.name = "ApiClientError";
    this.status = params.status;
    this.code = params.code;
    this.details = params.details;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isValidationErrorItem(value: unknown): value is ValidationErrorItem {
  return (
    isRecord(value) &&
    typeof value.field === "string" &&
    typeof value.message === "string" &&
    typeof value.type === "string"
  );
}

function isValidationErrorList(
  value: ApiErrorDetails | undefined,
): value is readonly ValidationErrorItem[] {
  return Array.isArray(value);
}

function isApiErrorDetails(value: unknown): value is ApiErrorDetails {
  if (Array.isArray(value)) {
    return value.every(isValidationErrorItem);
  }
  return isRecord(value);
}

function isApiErrorResponse(value: unknown): value is ApiErrorResponse {
  if (!isRecord(value) || !isRecord(value.error)) {
    return false;
  }

  const errorObj: Record<string, unknown> = value.error;
  if (
    typeof errorObj.code !== "string" ||
    typeof errorObj.message !== "string"
  ) {
    return false;
  }

  if (errorObj.details !== undefined && !isApiErrorDetails(errorObj.details)) {
    return false;
  }

  return true;
}

function assertSameOriginApiPath(path: string): string {
  if (!path.startsWith("/api/")) {
    throw new Error(
      `API path must start with "/api/" to preserve the same-origin boundary (received: "${path}").`,
    );
  }
  return path;
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

function isUnsafeMethod(method: HttpMethod): boolean {
  return method !== "GET";
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined" || !document.cookie) {
    return null;
  }

  const prefix = `${name}=`;
  const entries: string[] = document.cookie.split(";");
  for (const rawEntry of entries) {
    const entry: string = rawEntry.trim();
    if (entry.startsWith(prefix)) {
      const rawValue: string = entry.slice(prefix.length);
      try {
        return decodeURIComponent(rawValue);
      } catch {
        return rawValue;
      }
    }
  }
  return null;
}

async function parseJsonSafely(response: Response): Promise<unknown> {
  const rawBody: string = await response.text();
  if (!rawBody) {
    return null;
  }

  try {
    return JSON.parse(rawBody) as unknown;
  } catch {
    return null;
  }
}

export function extractValidationFieldErrors(
  error: ApiClientError,
): Record<string, string> {
  const fieldErrors: Record<string, string> = {};
  if (!isValidationErrorList(error.details)) {
    return fieldErrors;
  }

  for (const item of error.details) {
    const fieldName: string = item.field.startsWith("body.")
      ? item.field.slice("body.".length)
      : item.field;
    if (fieldName && fieldErrors[fieldName] === undefined) {
      fieldErrors[fieldName] = item.message;
    }
  }
  return fieldErrors;
}

export async function apiRequest<TResponse>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<TResponse> {
  const normalizedPath: string = assertSameOriginApiPath(path);
  const method: HttpMethod = options.method ?? "GET";

  if (options.json !== undefined && options.formData !== undefined) {
    throw new Error("Specify either json or formData in apiRequest, not both.");
  }

  const headers: Headers = new Headers(options.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  if (isUnsafeMethod(method) && !headers.has(CSRF_HEADER_NAME)) {
    const csrfToken: string | null = readCookie(CSRF_COOKIE_NAME);
    if (csrfToken) {
      headers.set(CSRF_HEADER_NAME, csrfToken);
    }
  }

  let body: BodyInit | undefined;
  if (options.formData !== undefined) {
    headers.delete("Content-Type");
    body = options.formData;
  } else if (options.json !== undefined) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    body = JSON.stringify(options.json);
  }

  let response: Response;
  try {
    response = await fetch(normalizedPath, {
      method,
      headers,
      body,
      credentials: "include",
      signal: options.signal,
    });
  } catch (error: unknown) {
    if (isAbortError(error)) {
      throw error;
    }
    throw new ApiClientError({
      status: 0,
      code: "network_error",
      message: "Unable to reach the AMVENOR API.",
    });
  }

  if (response.status === 204) {
    return undefined as TResponse;
  }

  const payload: unknown = await parseJsonSafely(response);

  if (!response.ok) {
    if (isApiErrorResponse(payload)) {
      throw new ApiClientError({
        status: response.status,
        code: payload.error.code,
        message: payload.error.message,
        details: payload.error.details,
      });
    }

    throw new ApiClientError({
      status: response.status,
      code: `http_${response.status}`,
      message:
        response.statusText || `Request failed with status ${response.status}.`,
    });
  }

  if (payload === null) {
    throw new ApiClientError({
      status: response.status,
      code: "invalid_json_response",
      message: "The API returned an empty or non-JSON response.",
    });
  }

  return payload as TResponse;
}

export function apiGet<TResponse>(
  path: string,
  options: Omit<ApiRequestOptions, "method" | "json" | "formData"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "GET",
  });
}

export function apiPost<TResponse>(
  path: string,
  json?: unknown,
  options: Omit<ApiRequestOptions, "method" | "json" | "formData"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "POST",
    json,
  });
}

export function apiPostForm<TResponse>(
  path: string,
  formData: FormData,
  options: Omit<ApiRequestOptions, "method" | "json" | "formData"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "POST",
    formData,
  });
}

export function apiPatch<TResponse>(
  path: string,
  json: unknown,
  options: Omit<ApiRequestOptions, "method" | "json" | "formData"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "PATCH",
    json,
  });
}

export function apiPut<TResponse>(
  path: string,
  json: unknown,
  options: Omit<ApiRequestOptions, "method" | "json" | "formData"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "PUT",
    json,
  });
}

export function apiDelete<TResponse = void>(
  path: string,
  options: Omit<ApiRequestOptions, "method" | "json" | "formData"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "DELETE",
  });
}

export interface DownloadedFile {
  readonly blob: Blob;
  readonly filename: string;
}

export interface ApiDownloadOptions {
  readonly accept?: string;
  readonly defaultFilename: string;
  readonly signal?: AbortSignal;
}

function extractFilename(
  contentDisposition: string | null,
  fallback: string,
): string {
  if (!contentDisposition) {
    return fallback;
  }

  const match: RegExpMatchArray | null =
    contentDisposition.match(/filename="([^"]+)"/i);
  const extracted: string | undefined = match?.[1]?.trim();
  return extracted || fallback;
}

export async function apiDownload(
  path: string,
  options: ApiDownloadOptions,
): Promise<DownloadedFile> {
  const normalizedPath: string = assertSameOriginApiPath(path);
  const headers: Headers = new Headers();
  if (options.accept) {
    headers.set("Accept", options.accept);
  }

  let response: Response;
  try {
    response = await fetch(normalizedPath, {
      method: "GET",
      headers,
      credentials: "include",
      signal: options.signal,
    });
  } catch (error: unknown) {
    if (isAbortError(error)) {
      throw error;
    }
    throw new ApiClientError({
      status: 0,
      code: "network_error",
      message: "Unable to reach the AMVENOR API.",
    });
  }

  if (!response.ok) {
    const payload: unknown = await parseJsonSafely(response);
    if (isApiErrorResponse(payload)) {
      throw new ApiClientError({
        status: response.status,
        code: payload.error.code,
        message: payload.error.message,
        details: payload.error.details,
      });
    }

    throw new ApiClientError({
      status: response.status,
      code: `http_${response.status}`,
      message:
        response.statusText || `Request failed with status ${response.status}.`,
    });
  }

  const blob: Blob = await response.blob();
  const filename: string = extractFilename(
    response.headers.get("Content-Disposition"),
    options.defaultFilename,
  );
  return { blob, filename };
}
