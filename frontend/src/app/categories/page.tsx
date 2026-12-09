"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ChangeEvent, FormEvent, ReactElement } from "react";

import { RequireOnboardedUser } from "@/components/auth/require-onboarded-user";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/state-primitives";
import {
  ApiClientError,
  createCategory,
  deleteCategory,
  extractValidationFieldErrors,
  listCategories,
  updateCategory,
} from "@/lib/api";
import type { CategoryKind, CategoryResponse, UserResponse } from "@/lib/api";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
}

interface CategoryGroup {
  readonly parent: CategoryResponse;
  readonly children: readonly CategoryResponse[];
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

function toBannerError(
  error: unknown,
  fallbackMessage: string,
): ApiErrorBanner {
  if (error instanceof ApiClientError) {
    return {
      code: error.code,
      status: error.status,
      message: error.message,
    };
  }
  return {
    code: "unexpected_error",
    status: 0,
    message: fallbackMessage,
  };
}

function buildCategoryTree(
  categories: readonly CategoryResponse[],
  kind: CategoryKind,
): {
  readonly groups: readonly CategoryGroup[];
  readonly orphanChildren: readonly CategoryResponse[];
} {
  const filtered: CategoryResponse[] = categories.filter(
    (category: CategoryResponse): boolean => category.kind === kind,
  );
  const parents: CategoryResponse[] = filtered.filter(
    (category: CategoryResponse): boolean => category.parent_id === null,
  );
  const childrenByParent: Map<string, CategoryResponse[]> = new Map();
  const parentIds: Set<string> = new Set(
    parents.map((parent: CategoryResponse): string => parent.id),
  );
  const orphanChildren: CategoryResponse[] = [];

  for (const category of filtered) {
    if (category.parent_id === null) {
      continue;
    }
    if (!parentIds.has(category.parent_id)) {
      orphanChildren.push(category);
      continue;
    }
    const existing: CategoryResponse[] | undefined = childrenByParent.get(
      category.parent_id,
    );
    if (existing !== undefined) {
      existing.push(category);
    } else {
      childrenByParent.set(category.parent_id, [category]);
    }
  }

  const groups: CategoryGroup[] = parents.map(
    (parent: CategoryResponse): CategoryGroup => ({
      parent,
      children: childrenByParent.get(parent.id) ?? [],
    }),
  );

  return { groups, orphanChildren };
}

function CategoriesWorkspace(): ReactElement {
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [includeArchived, setIncludeArchived] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);

  // Create form state
  const [kind, setKind] = useState<CategoryKind>("expense");
  const [parentId, setParentId] = useState<string>("");
  const [name, setName] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isCreating, setIsCreating] = useState<boolean>(false);

  // Inline rename state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState<string>("");
  const [busyCategoryId, setBusyCategoryId] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);

  const fetchCategories = useCallback(
    (showArchived: boolean, signal: AbortSignal): Promise<void> => {
      return listCategories({ includeArchived: showArchived, signal })
        .then((items: CategoryResponse[]) => {
          if (!signal.aborted) {
            setCategories(items);
            setLoadError(null);
            setIsLoading(false);
          }
        })
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(
              toBannerError(error, "Unable to load your categories."),
            );
            setIsLoading(false);
          }
        });
    },
    [],
  );

  useEffect(() => {
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    void fetchCategories(includeArchived, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchCategories, includeArchived]);

  const reloadCategories = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchCategories(includeArchived, controller.signal);
  }, [fetchCategories, includeArchived]);

  const availableParents: readonly CategoryResponse[] = useMemo(
    () =>
      categories.filter(
        (category: CategoryResponse): boolean =>
          category.kind === kind &&
          category.parent_id === null &&
          !category.is_archived,
      ),
    [categories, kind],
  );

  const expenseTree = useMemo(
    () => buildCategoryTree(categories, "expense"),
    [categories],
  );
  const incomeTree = useMemo(
    () => buildCategoryTree(categories, "income"),
    [categories],
  );

  async function submitCreateCategory(): Promise<void> {
    setActionError(null);
    setFieldErrors({});
    const trimmedName: string = name.trim();
    if (!trimmedName) {
      setFieldErrors({ name: "Category name is required." });
      return;
    }

    setIsCreating(true);
    try {
      await createCategory({
        name: trimmedName,
        kind,
        parent_id: parentId || null,
      });
      setName("");
      setParentId("");
      reloadCategories();
    } catch (error: unknown) {
      if (error instanceof ApiClientError) {
        const extracted: Record<string, string> =
          extractValidationFieldErrors(error);
        if (Object.keys(extracted).length > 0 && extracted.body === undefined) {
          setFieldErrors(extracted);
        } else {
          setActionError(toBannerError(error, "Unable to create category."));
        }
      } else {
        setActionError(toBannerError(error, "Unable to create category."));
      }
    } finally {
      setIsCreating(false);
    }
  }

  function handleCreateSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitCreateCategory();
  }

  async function handleSaveRename(categoryId: string): Promise<void> {
    const trimmed: string = editingName.trim();
    if (!trimmed) {
      setActionError({
        code: "validation_error",
        status: 422,
        message: "Category name must not be blank.",
      });
      return;
    }

    setActionError(null);
    setBusyCategoryId(categoryId);
    try {
      await updateCategory(categoryId, { name: trimmed });
      setEditingId(null);
      setEditingName("");
      reloadCategories();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to rename category."));
    } finally {
      setBusyCategoryId(null);
    }
  }

  async function handleToggleArchive(
    category: CategoryResponse,
  ): Promise<void> {
    setActionError(null);
    setBusyCategoryId(category.id);
    try {
      await updateCategory(category.id, {
        is_archived: !category.is_archived,
      });
      reloadCategories();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to update category status."));
    } finally {
      setBusyCategoryId(null);
    }
  }

  async function handleDelete(category: CategoryResponse): Promise<void> {
    setActionError(null);
    setBusyCategoryId(category.id);
    try {
      await deleteCategory(category.id);
      reloadCategories();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete category."));
    } finally {
      setBusyCategoryId(null);
    }
  }

  function renderCategoryRow(
    category: CategoryResponse,
    isChild: boolean,
  ): ReactElement {
    const isBusy: boolean = busyCategoryId === category.id;
    const isEditing: boolean = editingId === category.id;

    return (
      <div
        key={category.id}
        className={`flex flex-wrap items-center justify-between gap-2 py-2.5 ${
          isChild
            ? "pl-6 text-sm text-neutral-700 dark:text-neutral-300"
            : "text-sm font-medium text-neutral-900 dark:text-neutral-100"
        }`}
      >
        <div className="flex min-w-0 flex-1 items-center gap-2">
          {isChild && (
            <span
              aria-hidden="true"
              className="text-xs text-neutral-400 dark:text-neutral-600"
            >
              └
            </span>
          )}

          {isEditing ? (
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                maxLength={100}
                value={editingName}
                onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                  setEditingName(event.target.value);
                }}
                className="rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
              />
              <button
                type="button"
                disabled={isBusy}
                onClick={(): void => {
                  void handleSaveRename(category.id);
                }}
                className="rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900"
              >
                Save
              </button>
              <button
                type="button"
                onClick={(): void => {
                  setEditingId(null);
                  setEditingName("");
                }}
                className="rounded-md border border-neutral-300 px-2 py-1 text-xs text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
              >
                Cancel
              </button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate">{category.name}</span>
              {category.is_default && (
                <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                  Default
                </span>
              )}
              {category.is_archived && (
                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                  Archived
                </span>
              )}
            </div>
          )}
        </div>

        {!isEditing && (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={isBusy}
              onClick={(): void => {
                setEditingId(category.id);
                setEditingName(category.name);
              }}
              className="rounded border border-neutral-300 px-2 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              Rename
            </button>
            <button
              type="button"
              disabled={isBusy}
              onClick={(): void => {
                void handleToggleArchive(category);
              }}
              className="rounded border border-neutral-300 px-2 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
            >
              {category.is_archived ? "Restore" : "Archive"}
            </button>
            <button
              type="button"
              disabled={isBusy}
              onClick={(): void => {
                void handleDelete(category);
              }}
              className="rounded border border-red-200 px-2 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
            >
              Delete
            </button>
          </div>
        )}
      </div>
    );
  }

  function renderSection(
    title: string,
    tree: {
      readonly groups: readonly CategoryGroup[];
      readonly orphanChildren: readonly CategoryResponse[];
    },
  ): ReactElement {
    const isEmpty: boolean =
      tree.groups.length === 0 && tree.orphanChildren.length === 0;

    return (
      <section className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
        <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          {title}
        </h2>
        {isEmpty ? (
          <p className="mt-3 text-xs text-neutral-500 dark:text-neutral-400">
            No categories in this section.
          </p>
        ) : (
          <div className="mt-3 divide-y divide-neutral-100 dark:divide-neutral-800">
            {tree.groups.map((group: CategoryGroup): ReactElement => (
              <div key={group.parent.id} className="py-1">
                {renderCategoryRow(group.parent, false)}
                {group.children.map((child: CategoryResponse): ReactElement =>
                  renderCategoryRow(child, true),
                )}
              </div>
            ))}
            {tree.orphanChildren.map(
              (child: CategoryResponse): ReactElement => (
                <div key={child.id} className="py-1">
                  {renderCategoryRow(child, true)}
                </div>
              ),
            )}
          </div>
        )}
      </section>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            Categories
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Organize income and expenses with top-level categories and optional
            subcategories.
          </p>
        </div>

        <label className="inline-flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(event: ChangeEvent<HTMLInputElement>): void => {
              setIsLoading(true);
              setIncludeArchived(event.target.checked);
            }}
            className="h-4 w-4 rounded border-neutral-300 dark:border-neutral-700"
          />
          Show archived
        </label>
      </div>

      {actionError !== null && (
        <ErrorState
          title="Category action failed"
          code={actionError.code}
          status={actionError.status}
          message={actionError.message}
        />
      )}

      {/* Create Category Form */}
      <section
        aria-label="Create category"
        className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          Add custom category
        </h2>
        <form
          onSubmit={handleCreateSubmit}
          className="mt-4 grid gap-4 sm:grid-cols-3"
          noValidate
        >
          <div>
            <label
              htmlFor="category-kind"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Kind
            </label>
            <select
              id="category-kind"
              name="kind"
              value={kind}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setKind(event.target.value as CategoryKind);
                setParentId("");
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            >
              <option value="expense">Expense</option>
              <option value="income">Income</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="category-parent"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Parent category{" "}
              <span className="font-normal text-neutral-500">(optional)</span>
            </label>
            <select
              id="category-parent"
              name="parent_id"
              value={parentId}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setParentId(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            >
              <option value="">None (top-level category)</option>
              {availableParents.map(
                (parent: CategoryResponse): ReactElement => (
                  <option key={parent.id} value={parent.id}>
                    {parent.name}
                  </option>
                ),
              )}
            </select>
          </div>

          <div>
            <label
              htmlFor="category-name"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Name
            </label>
            <input
              id="category-name"
              name="name"
              type="text"
              maxLength={100}
              placeholder="e.g. Pets"
              value={name}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setName(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            {fieldErrors.name !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.name}
              </p>
            )}
          </div>

          <div className="sm:col-span-3">
            <button
              type="submit"
              disabled={isCreating}
              className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              {isCreating ? "Adding category..." : "Add category"}
            </button>
          </div>
        </form>
      </section>

      {isLoading ? (
        <LoadingState label="Loading your categories..." />
      ) : loadError !== null ? (
        <ErrorState
          title="Unable to load categories"
          code={loadError.code}
          status={loadError.status}
          message={loadError.message}
          onRetry={reloadCategories}
        />
      ) : categories.length === 0 ? (
        <EmptyState
          title="No categories found"
          description="Create a custom category above to classify your income and expenses."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {renderSection("Expense categories", expenseTree)}
          {renderSection("Income categories", incomeTree)}
        </div>
      )}
    </div>
  );
}

export default function CategoriesPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading your categories...">
      {(user: UserResponse): ReactElement => (
        <CategoriesWorkspace key={user.id} />
      )}
    </RequireOnboardedUser>
  );
}
