import type {
  ApiErrorDetails,
  ApiErrorResponse,
  ValidationErrorItem,
} from "./types";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface ApiRequestOptions {
  readonly method?: HttpMethod;
  readonly headers?: HeadersInit;
  readonly json?: unknown;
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

export async function apiRequest<TResponse>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<TResponse> {
  const normalizedPath: string = assertSameOriginApiPath(path);
  const headers: Headers = new Headers(options.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  let body: string | undefined;
  if (options.json !== undefined) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    body = JSON.stringify(options.json);
  }

  let response: Response;
  try {
    response = await fetch(normalizedPath, {
      method: options.method ?? "GET",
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
  options: Omit<ApiRequestOptions, "method" | "json"> = {},
): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    ...options,
    method: "GET",
  });
}
