export type AppEnvironment = "development" | "test" | "production";

export interface ValidationErrorItem {
  readonly field: string;
  readonly message: string;
  readonly type: string;
}

export type ApiErrorDetails =
  | readonly ValidationErrorItem[]
  | Readonly<Record<string, unknown>>;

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

export interface UserResponse {
  readonly id: string;
  readonly email: string;
  readonly display_name: string | null;
  readonly base_currency: string | null;
  readonly onboarding_completed: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RegisterPayload {
  readonly email: string;
  readonly password: string;
  readonly display_name?: string | null;
}

export interface LoginPayload {
  readonly email: string;
  readonly password: string;
}

export interface UpdateProfilePayload {
  readonly display_name?: string | null;
  readonly base_currency?: string;
}
