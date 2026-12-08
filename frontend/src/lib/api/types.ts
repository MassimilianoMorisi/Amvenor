export type AppEnvironment = "development" | "test" | "production";

export interface ValidationErrorItem {
  readonly field: string;
  readonly message: string;
  readonly type: string;
}

export type ApiErrorDetails =
  readonly ValidationErrorItem[] | Readonly<Record<string, unknown>>;

export interface ApiErrorDetail {
  readonly code: string;
  readonly message: string;
  readonly details?: ApiErrorDetails;
}

export interface ApiErrorResponse {
  readonly error: ApiErrorDetail;
}

export interface HealthResponse {
  readonly status: "ok";
  readonly service: string;
  readonly environment: AppEnvironment;
}

export interface ReadinessResponse {
  readonly status: "ok";
  readonly service: string;
  readonly environment: AppEnvironment;
  readonly database: "ok";
}
