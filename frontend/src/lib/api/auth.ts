import { apiGet, apiPatch, apiPost } from "./client";
import type {
  LoginPayload,
  RegisterPayload,
  UpdateProfilePayload,
  UserResponse,
} from "./types";

export function getCurrentUser(signal?: AbortSignal): Promise<UserResponse> {
  return apiGet<UserResponse>("/api/v1/auth/me", { signal });
}

export function registerUser(payload: RegisterPayload): Promise<UserResponse> {
  return apiPost<UserResponse>("/api/v1/auth/register", payload);
}

export function loginUser(payload: LoginPayload): Promise<UserResponse> {
  return apiPost<UserResponse>("/api/v1/auth/login", payload);
}

export function logoutUser(): Promise<void> {
  return apiPost<void>("/api/v1/auth/logout");
}

export function updateProfile(
  payload: UpdateProfilePayload,
): Promise<UserResponse> {
  return apiPatch<UserResponse>("/api/v1/users/me", payload);
}
