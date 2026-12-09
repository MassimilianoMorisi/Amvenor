import { apiDelete, apiGet, apiPatch, apiPost } from "./client";
import type {
  CategoryKind,
  CategoryResponse,
  CreateCategoryPayload,
  UpdateCategoryPayload,
} from "./types";

export function listCategories(
  options: {
    readonly kind?: CategoryKind;
    readonly includeArchived?: boolean;
    readonly signal?: AbortSignal;
  } = {},
): Promise<CategoryResponse[]> {
  const params: URLSearchParams = new URLSearchParams();
  if (options.kind !== undefined) {
    params.set("kind", options.kind);
  }
  if (options.includeArchived) {
    params.set("include_archived", "true");
  }
  const query: string = params.toString();
  const path: string = query
    ? `/api/v1/categories?${query}`
    : "/api/v1/categories";
  return apiGet<CategoryResponse[]>(path, { signal: options.signal });
}

export function createCategory(
  payload: CreateCategoryPayload,
): Promise<CategoryResponse> {
  return apiPost<CategoryResponse>("/api/v1/categories", payload);
}

export function updateCategory(
  categoryId: string,
  payload: UpdateCategoryPayload,
): Promise<CategoryResponse> {
  return apiPatch<CategoryResponse>(
    `/api/v1/categories/${categoryId}`,
    payload,
  );
}

export function deleteCategory(categoryId: string): Promise<void> {
  return apiDelete(`/api/v1/categories/${categoryId}`);
}
