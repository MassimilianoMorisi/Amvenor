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
  copyPreviousBudgets,
  createBudget,
  deleteBudget,
  extractValidationFieldErrors,
  listCategories,
  listMonthlyBudgets,
  updateBudget,
} from "@/lib/api";
import type {
  BudgetItemResponse,
  BudgetStatus,
  CategoryResponse,
  CopyPreviousBudgetsResponse,
  MonthlyBudgetsResponse,
  UserResponse,
} from "@/lib/api";
import {
  formatMoneyDisplay,
  formatMonthLabel,
  getAmountPlaceholder,
  getCurrentIsoMonth,
  isNegativeAmount,
  shiftIsoMonth,
} from "@/lib/money";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
}

interface GroupedCategoryOptions {
  readonly parent: CategoryResponse;
  readonly children: readonly CategoryResponse[];
}

const MONTH_INPUT_PATTERN = /^[1-9]\d{3}-(0[1-9]|1[0-2])$/;

const STATUS_BADGE_STYLES: Readonly<
  Record<BudgetStatus, { readonly label: string; readonly className: string }>
> = {
  on_track: {
    label: "On track",
    className:
      "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300",
  },
  warning: {
    label: "Near limit",
    className:
      "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
  },
  over_budget: {
    label: "Over budget",
    className: "bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300",
  },
};

const PROGRESS_BAR_STYLES: Readonly<Record<BudgetStatus, string>> = {
  on_track: "bg-emerald-600 dark:bg-emerald-500",
  warning: "bg-amber-500 dark:bg-amber-400",
  over_budget: "bg-red-600 dark:bg-red-500",
};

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

function getProgressBarWidth(percentUsed: string): number {
  const parsed: number = Number.parseFloat(percentUsed);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return 0;
  }
  return Math.min(parsed, 100);
}

function groupExpenseCategories(
  categories: readonly CategoryResponse[],
): readonly GroupedCategoryOptions[] {
  const active: CategoryResponse[] = categories.filter(
    (category: CategoryResponse): boolean =>
      category.kind === "expense" && !category.is_archived,
  );
  const parents: CategoryResponse[] = active.filter(
    (category: CategoryResponse): boolean => category.parent_id === null,
  );
  const childrenByParent: Map<string, CategoryResponse[]> = new Map();

  for (const category of active) {
    if (category.parent_id === null) {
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

  return parents.map((parent: CategoryResponse): GroupedCategoryOptions => ({
    parent,
    children: childrenByParent.get(parent.id) ?? [],
  }));
}

interface BudgetsWorkspaceProps {
  readonly user: UserResponse;
}

function BudgetsWorkspace({ user }: BudgetsWorkspaceProps): ReactElement {
  const baseCurrency: string = user.base_currency ?? "EUR";
  const currentMonth: string = getCurrentIsoMonth();

  const [selectedMonth, setSelectedMonth] = useState<string>(currentMonth);
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [monthlyBudgets, setMonthlyBudgets] =
    useState<MonthlyBudgetsResponse | null>(null);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);
  const [copyNotice, setCopyNotice] = useState<string | null>(null);

  // Create form state
  const [categoryId, setCategoryId] = useState<string>("");
  const [amount, setAmount] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isCreating, setIsCreating] = useState<boolean>(false);
  const [isCopying, setIsCopying] = useState<boolean>(false);

  // Inline edit state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingAmount, setEditingAmount] = useState<string>("");
  const [busyBudgetId, setBusyBudgetId] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);

  const fetchWorkspaceData = useCallback(
    (month: string, signal: AbortSignal): Promise<void> => {
      return Promise.all([
        listCategories({ kind: "expense", includeArchived: false, signal }),
        listMonthlyBudgets({ month, signal }),
      ])
        .then(
          ([loadedCategories, loadedBudgets]: [
            CategoryResponse[],
            MonthlyBudgetsResponse,
          ]) => {
            if (!signal.aborted) {
              setCategories(loadedCategories);
              setMonthlyBudgets(loadedBudgets);
              setLoadError(null);
              setIsLoading(false);
            }
          },
        )
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(toBannerError(error, "Unable to load your budgets."));
            setIsLoading(false);
          }
        });
    },
    [],
  );

  useEffect(() => {
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    void fetchWorkspaceData(selectedMonth, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchWorkspaceData, selectedMonth]);

  const reloadWorkspace = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchWorkspaceData(selectedMonth, controller.signal);
  }, [fetchWorkspaceData, selectedMonth]);

  function changeMonth(nextMonth: string): void {
    if (!MONTH_INPUT_PATTERN.test(nextMonth) || nextMonth === selectedMonth) {
      return;
    }
    setIsLoading(true);
    setLoadError(null);
    setActionError(null);
    setCopyNotice(null);
    setEditingId(null);
    setEditingAmount("");
    setSelectedMonth(nextMonth);
  }

  const groupedCategories = useMemo(
    () => groupExpenseCategories(categories),
    [categories],
  );

  const budgetedCategoryIds: ReadonlySet<string> = useMemo(
    () =>
      new Set(
        (monthlyBudgets?.budgets ?? []).map(
          (item: BudgetItemResponse): string => item.category_id,
        ),
      ),
    [monthlyBudgets],
  );

  async function submitCreateBudget(): Promise<void> {
    setActionError(null);
    setCopyNotice(null);
    const localErrors: Record<string, string> = {};

    if (!categoryId) {
      localErrors.category_id = "Please select an expense category.";
    }
    const trimmedAmount: string = amount.trim();
    if (!trimmedAmount) {
      localErrors.amount = "Monthly limit is required.";
    }

    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      return;
    }

    setFieldErrors({});
    setIsCreating(true);
    try {
      await createBudget({
        category_id: categoryId,
        month: selectedMonth,
        amount: trimmedAmount,
      });
      setCategoryId("");
      setAmount("");
      reloadWorkspace();
    } catch (error: unknown) {
      if (error instanceof ApiClientError) {
        const extracted: Record<string, string> =
          extractValidationFieldErrors(error);
        if (extracted.body !== undefined) {
          setActionError({
            code: error.code,
            status: error.status,
            message: extracted.body,
          });
        } else if (Object.keys(extracted).length > 0) {
          setFieldErrors(extracted);
        } else {
          setActionError(toBannerError(error, "Unable to create budget."));
        }
      } else {
        setActionError(toBannerError(error, "Unable to create budget."));
      }
    } finally {
      setIsCreating(false);
    }
  }

  function handleCreateSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitCreateBudget();
  }

  async function handleCopyPrevious(): Promise<void> {
    setActionError(null);
    setCopyNotice(null);
    setIsCopying(true);

    try {
      const result: CopyPreviousBudgetsResponse = await copyPreviousBudgets({
        target_month: selectedMonth,
      });
      if (result.created_count === 0 && result.skipped_count === 0) {
        setCopyNotice(
          `No budgets found in ${formatMonthLabel(result.source_month)} to copy.`,
        );
      } else if (result.created_count === 0) {
        setCopyNotice(
          `All ${result.skipped_count} budget(s) from ${formatMonthLabel(result.source_month)} are already set or archived.`,
        );
      } else {
        const skippedSuffix: string =
          result.skipped_count > 0 ? ` (${result.skipped_count} skipped)` : "";
        setCopyNotice(
          `Copied ${result.created_count} budget(s) from ${formatMonthLabel(result.source_month)}${skippedSuffix}.`,
        );
        reloadWorkspace();
      }
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to copy budgets from previous month."),
      );
    } finally {
      setIsCopying(false);
    }
  }

  async function handleSaveEdit(budgetId: string): Promise<void> {
    const trimmed: string = editingAmount.trim();
    if (!trimmed) {
      setActionError({
        code: "validation_error",
        status: 422,
        message: "Monthly limit must not be blank.",
      });
      return;
    }

    setActionError(null);
    setBusyBudgetId(budgetId);
    try {
      await updateBudget(budgetId, { amount: trimmed });
      setEditingId(null);
      setEditingAmount("");
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to update budget limit."));
    } finally {
      setBusyBudgetId(null);
    }
  }

  async function handleDelete(budgetId: string): Promise<void> {
    setActionError(null);
    setBusyBudgetId(budgetId);
    try {
      await deleteBudget(budgetId);
      if (editingId === budgetId) {
        setEditingId(null);
        setEditingAmount("");
      }
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete budget."));
    } finally {
      setBusyBudgetId(null);
    }
  }

  const monthLabel: string = formatMonthLabel(selectedMonth);
  const previousMonthLabel: string = formatMonthLabel(
    shiftIsoMonth(selectedMonth, -1),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            Budgets
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Set monthly spending limits in{" "}
            <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
              {baseCurrency}
            </span>{" "}
            for {monthLabel}. Parent category budgets automatically include
            spending in their subcategories.
          </p>
        </div>

        <button
          type="button"
          disabled={isCopying || isLoading}
          onClick={(): void => {
            void handleCopyPrevious();
          }}
          className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
        >
          {isCopying ? "Copying..." : `Copy from ${previousMonthLabel}`}
        </button>
      </div>

      {/* Month Selector */}
      <section
        aria-label="Select budget month"
        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-neutral-200 bg-white px-4 py-3 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={(): void => {
              changeMonth(shiftIsoMonth(selectedMonth, -1));
            }}
            aria-label="Previous month"
            className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            ← Prev
          </button>

          <input
            aria-label="Budget month"
            type="month"
            value={selectedMonth}
            onChange={(event: ChangeEvent<HTMLInputElement>): void => {
              changeMonth(event.target.value);
            }}
            className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
          />

          <button
            type="button"
            onClick={(): void => {
              changeMonth(shiftIsoMonth(selectedMonth, 1));
            }}
            aria-label="Next month"
            className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            Next →
          </button>

          {selectedMonth !== currentMonth && (
            <button
              type="button"
              onClick={(): void => {
                changeMonth(currentMonth);
              }}
              className="rounded-md px-2.5 py-1.5 text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
            >
              This month
            </button>
          )}
        </div>

        <p className="text-[11px] text-neutral-500 dark:text-neutral-400">
          Warning threshold at 80% used · includes split transactions.
        </p>
      </section>

      {actionError !== null && (
        <ErrorState
          title="Budget action failed"
          code={actionError.code}
          status={actionError.status}
          message={actionError.message}
        />
      )}

      {copyNotice !== null && (
        <div
          role="status"
          className="rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
        >
          {copyNotice}
        </div>
      )}

      {/* Create Budget Form */}
      <section
        aria-label="Create monthly budget"
        className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          Add category budget for {monthLabel}
        </h2>
        <form
          onSubmit={handleCreateSubmit}
          className="mt-4 grid gap-4 sm:grid-cols-3"
          noValidate
        >
          <div>
            <label
              htmlFor="budget-category"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Expense category
            </label>
            <select
              id="budget-category"
              name="category_id"
              value={categoryId}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setCategoryId(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            >
              <option value="">Select a category...</option>
              {groupedCategories.map(
                (group: GroupedCategoryOptions): ReactElement => (
                  <optgroup key={group.parent.id} label={group.parent.name}>
                    <option
                      value={group.parent.id}
                      disabled={budgetedCategoryIds.has(group.parent.id)}
                    >
                      {group.parent.name}
                      {budgetedCategoryIds.has(group.parent.id)
                        ? " (budgeted)"
                        : ""}
                    </option>
                    {group.children.map(
                      (child: CategoryResponse): ReactElement => (
                        <option
                          key={child.id}
                          value={child.id}
                          disabled={budgetedCategoryIds.has(child.id)}
                        >
                          {group.parent.name} / {child.name}
                          {budgetedCategoryIds.has(child.id)
                            ? " (budgeted)"
                            : ""}
                        </option>
                      ),
                    )}
                  </optgroup>
                ),
              )}
            </select>
            {fieldErrors.category_id !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.category_id}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="budget-amount"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Monthly limit ({baseCurrency})
            </label>
            <input
              id="budget-amount"
              name="amount"
              type="text"
              inputMode="decimal"
              placeholder={getAmountPlaceholder(baseCurrency)}
              value={amount}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setAmount(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 font-mono text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            />
            {fieldErrors.amount !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.amount}
              </p>
            )}
          </div>

          <div className="flex items-end">
            <button
              type="submit"
              disabled={isCreating}
              className="w-full rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              {isCreating ? "Adding budget..." : "Add budget"}
            </button>
          </div>
        </form>
      </section>

      {/* Monthly Summary & Budget List */}
      {isLoading ? (
        <LoadingState label={`Loading budgets for ${monthLabel}...`} />
      ) : loadError !== null ? (
        <ErrorState
          title="Unable to load budgets"
          code={loadError.code}
          status={loadError.status}
          message={loadError.message}
          onRetry={reloadWorkspace}
        />
      ) : monthlyBudgets === null || monthlyBudgets.budgets.length === 0 ? (
        <EmptyState
          title={`No budgets set for ${monthLabel}`}
          description="Create a monthly spending limit above or copy your limits from the previous month."
        />
      ) : (
        <>
          <section
            aria-label="Monthly budget summary"
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Total budgeted
              </p>
              <p className="mt-2 font-mono text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
                {formatMoneyDisplay(
                  monthlyBudgets.total_budgeted,
                  monthlyBudgets.currency,
                )}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {monthlyBudgets.budgets.length === 1
                  ? "1 category budget"
                  : `${monthlyBudgets.budgets.length} category budgets`}
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Spent against budgets
              </p>
              <p className="mt-2 font-mono text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
                {formatMoneyDisplay(
                  monthlyBudgets.total_spent,
                  monthlyBudgets.currency,
                )}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {monthlyBudgets.percent_used}% of total budget used
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Remaining
              </p>
              <p
                className={`mt-2 font-mono text-xl font-semibold tracking-tight ${
                  isNegativeAmount(monthlyBudgets.total_remaining)
                    ? "text-red-700 dark:text-red-400"
                    : "text-emerald-700 dark:text-emerald-400"
                }`}
              >
                {formatMoneyDisplay(
                  monthlyBudgets.total_remaining,
                  monthlyBudgets.currency,
                )}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {monthlyBudgets.period_start} to {monthlyBudgets.period_end}
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Over budget
              </p>
              <p
                className={`mt-2 font-mono text-xl font-semibold tracking-tight ${
                  monthlyBudgets.over_budget_count > 0
                    ? "text-red-700 dark:text-red-400"
                    : "text-emerald-700 dark:text-emerald-400"
                }`}
              >
                {monthlyBudgets.over_budget_count}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {monthlyBudgets.over_budget_count === 0
                  ? "All budgets within limit"
                  : monthlyBudgets.over_budget_count === 1
                    ? "1 category exceeded limit"
                    : `${monthlyBudgets.over_budget_count} categories exceeded limit`}
              </p>
            </div>
          </section>

          <section aria-label="Category budgets" className="space-y-3">
            {monthlyBudgets.budgets.map(
              (item: BudgetItemResponse): ReactElement => {
                const isBusy: boolean = busyBudgetId === item.id;
                const isEditing: boolean = editingId === item.id;
                const badge = STATUS_BADGE_STYLES[item.status];
                const barWidth: number = getProgressBarWidth(item.percent_used);
                const overLimit: boolean = isNegativeAmount(
                  item.remaining_amount,
                );

                return (
                  <div
                    key={item.id}
                    className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                            {item.category_name}
                          </h3>
                          <span
                            className={`rounded px-2 py-0.5 text-[11px] font-medium ${badge.className}`}
                          >
                            {badge.label}
                          </span>
                          {item.is_parent_category && (
                            <span className="rounded bg-neutral-100 px-2 py-0.5 text-[10px] font-medium text-neutral-600 dark:bg-neutral-800 dark:text-neutral-400">
                              Includes subcategories
                            </span>
                          )}
                          {item.category_is_archived && (
                            <span className="rounded bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                              Archived category
                            </span>
                          )}
                        </div>
                        {item.parent_category_name !== null && (
                          <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                            {item.parent_category_name}
                          </p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        {isEditing ? (
                          <>
                            <input
                              aria-label={`Edit limit for ${item.category_name}`}
                              type="text"
                              inputMode="decimal"
                              value={editingAmount}
                              onChange={(
                                event: ChangeEvent<HTMLInputElement>,
                              ): void => {
                                setEditingAmount(event.target.value);
                              }}
                              className="w-28 rounded-md border border-neutral-300 bg-white px-2.5 py-1 font-mono text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                            />
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={(): void => {
                                void handleSaveEdit(item.id);
                              }}
                              className="rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900"
                            >
                              Save
                            </button>
                            <button
                              type="button"
                              onClick={(): void => {
                                setEditingId(null);
                                setEditingAmount("");
                              }}
                              className="rounded-md border border-neutral-300 px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={(): void => {
                                setEditingId(item.id);
                                setEditingAmount(item.limit_amount);
                              }}
                              className="rounded border border-neutral-300 px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                            >
                              Edit limit
                            </button>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={(): void => {
                                void handleDelete(item.id);
                              }}
                              className="rounded border border-red-200 px-2.5 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                            >
                              Delete
                            </button>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="mt-3">
                      <div className="h-2 w-full overflow-hidden rounded-full bg-neutral-100 dark:bg-neutral-800">
                        <div
                          className={`h-full rounded-full transition-all ${PROGRESS_BAR_STYLES[item.status]}`}
                          style={{ width: `${barWidth}%` }}
                        />
                      </div>

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-mono text-neutral-700 dark:text-neutral-300">
                          {formatMoneyDisplay(item.spent_amount, item.currency)}{" "}
                          of{" "}
                          {formatMoneyDisplay(item.limit_amount, item.currency)}{" "}
                          <span className="text-neutral-500 dark:text-neutral-400">
                            ({item.percent_used}%)
                          </span>
                        </span>

                        <span
                          className={`font-mono font-medium ${
                            overLimit
                              ? "text-red-700 dark:text-red-400"
                              : "text-neutral-600 dark:text-neutral-400"
                          }`}
                        >
                          {overLimit
                            ? `Over by ${formatMoneyDisplay(item.remaining_amount.slice(1), item.currency)}`
                            : `${formatMoneyDisplay(item.remaining_amount, item.currency)} left`}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              },
            )}
          </section>
        </>
      )}
    </div>
  );
}

export default function BudgetsPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading your budgets...">
      {(user: UserResponse): ReactElement => (
        <BudgetsWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
