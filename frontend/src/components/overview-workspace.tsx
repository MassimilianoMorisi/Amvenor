"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ChangeEvent, ReactElement } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { BrandLogo } from "@/components/layout/brand-logo";
import { SystemStatus } from "@/components/system-status";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/state-primitives";
import {
  ApiClientError,
  getDashboardSummary,
  processDueRecurringRules,
} from "@/lib/api";
import type {
  AccountResponse,
  AccountType,
  BudgetItemResponse,
  BudgetStatus,
  CategorySpendingItem,
  DashboardSummaryResponse,
  GoalStatus,
  ProcessDueResponse,
  SavingsGoalResponse,
  TransactionResponse,
  UserResponse,
} from "@/lib/api";
import {
  formatMoneyDisplay,
  formatMonthLabel,
  getCurrentIsoMonth,
  isNegativeAmount,
  isZeroAmount,
  shiftIsoMonth,
} from "@/lib/money";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
}

const MONTH_INPUT_PATTERN = /^[1-9]\d{3}-(0[1-9]|1[0-2])$/;

const ACCOUNT_TYPE_LABELS: Readonly<Record<AccountType, string>> = {
  cash: "Cash",
  bank: "Bank",
  credit_card: "Credit card",
};

const BUDGET_PROGRESS_STYLES: Readonly<Record<BudgetStatus, string>> = {
  on_track: "bg-emerald-600 dark:bg-emerald-500",
  warning: "bg-amber-500 dark:bg-amber-400",
  over_budget: "bg-red-600 dark:bg-red-500",
};

const GOAL_PROGRESS_STYLES: Readonly<Record<GoalStatus, string>> = {
  in_progress: "bg-indigo-600 dark:bg-indigo-400",
  completed: "bg-emerald-600 dark:bg-emerald-500",
};

function getProgressBarWidth(percentValue: string): number {
  const parsed: number = Number.parseFloat(percentValue);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return 0;
  }
  return Math.min(parsed, 100);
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

interface AuthenticatedDashboardProps {
  readonly user: UserResponse;
}

function AuthenticatedDashboard({
  user,
}: AuthenticatedDashboardProps): ReactElement {
  const currentMonth: string = getCurrentIsoMonth();
  const [selectedMonth, setSelectedMonth] = useState<string>(currentMonth);
  const [summary, setSummary] = useState<DashboardSummaryResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);

  const [isProcessingDue, setIsProcessingDue] = useState<boolean>(false);
  const [recurringNotice, setRecurringNotice] = useState<string | null>(null);
  const [recurringError, setRecurringError] = useState<ApiErrorBanner | null>(
    null,
  );

  const controllerRef = useRef<AbortController | null>(null);

  const fetchSummary = useCallback(
    (month: string, signal: AbortSignal): Promise<void> => {
      return getDashboardSummary({ month, signal })
        .then((data: DashboardSummaryResponse) => {
          if (!signal.aborted) {
            setSummary(data);
            setLoadError(null);
            setIsLoading(false);
          }
        })
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(
              toBannerError(error, "Unable to load your monthly summary."),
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
    void fetchSummary(selectedMonth, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchSummary, selectedMonth]);

  const reloadSummary = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchSummary(selectedMonth, controller.signal);
  }, [fetchSummary, selectedMonth]);

  function changeMonth(nextMonth: string): void {
    if (!MONTH_INPUT_PATTERN.test(nextMonth) || nextMonth === selectedMonth) {
      return;
    }
    setIsLoading(true);
    setLoadError(null);
    setRecurringNotice(null);
    setRecurringError(null);
    setSelectedMonth(nextMonth);
  }

  async function handleProcessDue(): Promise<void> {
    setRecurringError(null);
    setRecurringNotice(null);
    setIsProcessingDue(true);

    try {
      const result: ProcessDueResponse = await processDueRecurringRules();
      const failureNote: string =
        result.failed_rules.length > 0
          ? ` (${result.failed_rules.length} failed — check Recurring page)`
          : "";
      setRecurringNotice(
        `Posted ${result.posted_count} due recurring transaction(s)${failureNote}.`,
      );
      reloadSummary();
    } catch (error: unknown) {
      setRecurringError(
        toBannerError(error, "Unable to post due recurring transactions."),
      );
    } finally {
      setIsProcessingDue(false);
    }
  }

  const greetingName: string = user.display_name ?? user.email;
  const monthLabel: string = formatMonthLabel(selectedMonth);

  return (
    <div className="space-y-6">
      {/* Header & Quick Actions */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            Welcome, {greetingName}
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Monthly overview for{" "}
            <span className="font-medium text-neutral-900 dark:text-neutral-100">
              {monthLabel}
            </span>{" "}
            · Base currency{" "}
            <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
              {user.base_currency}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/transactions"
            className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            Add transaction
          </Link>
          <Link
            href="/budgets"
            className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            Budgets
          </Link>
          <Link
            href="/goals"
            className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            Goals
          </Link>
          <Link
            href="/accounts"
            className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            Accounts
          </Link>
        </div>
      </div>

      {/* Month Selector */}
      <section
        aria-label="Select reporting month"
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
            aria-label="Reporting month"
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
          Opening balances and transfers are excluded from monthly income &amp;
          expenses.
        </p>
      </section>

      {isLoading ? (
        <LoadingState label={`Loading summary for ${monthLabel}...`} />
      ) : loadError !== null ? (
        <ErrorState
          title="Unable to load dashboard summary"
          code={loadError.code}
          status={loadError.status}
          message={loadError.message}
          onRetry={reloadSummary}
        />
      ) : summary !== null ? (
        <>
          {recurringError !== null && (
            <ErrorState
              title="Recurring processing failed"
              code={recurringError.code}
              status={recurringError.status}
              message={recurringError.message}
            />
          )}

          {recurringNotice !== null && (
            <div
              role="status"
              className="rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
            >
              {recurringNotice}
            </div>
          )}

          {summary.due_recurring_count > 0 && (
            <section
              aria-label="Due recurring transactions"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50/80 px-4 py-3 dark:border-amber-900/60 dark:bg-amber-950/30"
            >
              <p className="text-xs font-medium text-amber-900 dark:text-amber-200">
                {summary.due_recurring_count === 1
                  ? "1 recurring rule has an occurrence due."
                  : `${summary.due_recurring_count} recurring rules have occurrences due.`}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={isProcessingDue}
                  onClick={(): void => {
                    void handleProcessDue();
                  }}
                  className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                >
                  {isProcessingDue ? "Posting..." : "Post due now"}
                </button>
                <Link
                  href="/recurring"
                  className="rounded-md border border-amber-300 bg-white px-3 py-1.5 text-xs font-medium text-amber-900 transition-colors hover:bg-amber-100 dark:border-amber-800 dark:bg-neutral-900 dark:text-amber-200 dark:hover:bg-amber-950/60"
                >
                  Review rules
                </Link>
              </div>
            </section>
          )}

          {/* KPI Summary Cards */}
          <section
            aria-label="Monthly financial metrics"
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Total balance
              </p>
              <p
                className={`mt-2 font-mono text-xl font-semibold tracking-tight ${
                  isNegativeAmount(summary.total_balance)
                    ? "text-red-700 dark:text-red-400"
                    : "text-neutral-900 dark:text-neutral-100"
                }`}
              >
                {formatMoneyDisplay(summary.total_balance, summary.currency)}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {summary.accounts.length === 1
                  ? "Across 1 active account"
                  : `Across ${summary.accounts.length} active accounts`}
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Monthly income
              </p>
              <p
                className={`mt-2 font-mono text-xl font-semibold tracking-tight ${
                  isZeroAmount(summary.monthly_income)
                    ? "text-neutral-900 dark:text-neutral-100"
                    : "text-emerald-700 dark:text-emerald-400"
                }`}
              >
                {isZeroAmount(summary.monthly_income) ? "" : "+"}
                {formatMoneyDisplay(summary.monthly_income, summary.currency)}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {summary.period_start} to {summary.period_end}
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Monthly expenses
              </p>
              <p
                className={`mt-2 font-mono text-xl font-semibold tracking-tight ${
                  isZeroAmount(summary.monthly_expense)
                    ? "text-neutral-900 dark:text-neutral-100"
                    : "text-red-700 dark:text-red-400"
                }`}
              >
                {isZeroAmount(summary.monthly_expense) ? "" : "-"}
                {formatMoneyDisplay(summary.monthly_expense, summary.currency)}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {summary.expense_by_category.length === 1
                  ? "1 spending category"
                  : `${summary.expense_by_category.length} spending categories`}
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Net cashflow
              </p>
              <p
                className={`mt-2 font-mono text-xl font-semibold tracking-tight ${
                  isZeroAmount(summary.net_cashflow)
                    ? "text-neutral-900 dark:text-neutral-100"
                    : isNegativeAmount(summary.net_cashflow)
                      ? "text-red-700 dark:text-red-400"
                      : "text-emerald-700 dark:text-emerald-400"
                }`}
              >
                {!isZeroAmount(summary.net_cashflow) &&
                !isNegativeAmount(summary.net_cashflow)
                  ? "+"
                  : ""}
                {formatMoneyDisplay(summary.net_cashflow, summary.currency)}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                Income minus expenses
              </p>
            </div>
          </section>

          {/* Accounts & Category Breakdown */}
          <div className="grid gap-6 lg:grid-cols-2">
            <section
              aria-label="Active account balances"
              className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  Account balances
                </h2>
                <Link
                  href="/accounts"
                  className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
                >
                  Manage
                </Link>
              </div>

              {summary.accounts.length === 0 ? (
                <div className="mt-4">
                  <EmptyState
                    title="No accounts yet"
                    description="Add a cash, bank, or credit card account to track your balances."
                    action={
                      <Link
                        href="/accounts"
                        className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                      >
                        Add account
                      </Link>
                    }
                  />
                </div>
              ) : (
                <ul className="mt-4 divide-y divide-neutral-100 dark:divide-neutral-800">
                  {summary.accounts.map(
                    (account: AccountResponse): ReactElement => {
                      const negative: boolean = isNegativeAmount(
                        account.balance,
                      );
                      return (
                        <li
                          key={account.id}
                          className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                        >
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium text-neutral-900 dark:text-neutral-100">
                              {account.name}
                            </p>
                            <p className="text-xs text-neutral-500 dark:text-neutral-400">
                              {ACCOUNT_TYPE_LABELS[account.account_type]}
                            </p>
                          </div>
                          <span
                            className={`whitespace-nowrap font-mono text-sm font-semibold ${
                              negative
                                ? "text-red-700 dark:text-red-400"
                                : "text-neutral-900 dark:text-neutral-100"
                            }`}
                          >
                            {formatMoneyDisplay(
                              account.balance,
                              account.currency,
                            )}
                          </span>
                        </li>
                      );
                    },
                  )}
                </ul>
              )}
            </section>

            <section
              aria-label="Monthly expenses by category"
              className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  Expenses by category
                </h2>
                <Link
                  href="/categories"
                  className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
                >
                  Categories
                </Link>
              </div>

              {summary.expense_by_category.length === 0 ? (
                <p className="mt-4 text-sm text-neutral-500 dark:text-neutral-400">
                  No expenses recorded for {monthLabel}.
                </p>
              ) : (
                <ul className="mt-4 divide-y divide-neutral-100 dark:divide-neutral-800">
                  {summary.expense_by_category.map(
                    (item: CategorySpendingItem): ReactElement => (
                      <li
                        key={item.category_id}
                        className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium text-neutral-900 dark:text-neutral-100">
                            {item.category_name}
                          </p>
                          {item.parent_category_name !== null && (
                            <p className="truncate text-xs text-neutral-500 dark:text-neutral-400">
                              {item.parent_category_name}
                            </p>
                          )}
                        </div>
                        <span className="whitespace-nowrap font-mono text-sm font-semibold text-red-700 dark:text-red-400">
                          -{formatMoneyDisplay(item.amount, summary.currency)}
                        </span>
                      </li>
                    ),
                  )}
                </ul>
              )}
            </section>
          </div>

          {/* Monthly Budgets Summary */}
          <section
            aria-label="Monthly budgets progress"
            className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  Monthly budgets
                </h2>
                {summary.budget_summary.over_budget_count > 0 && (
                  <span className="rounded bg-red-100 px-2 py-0.5 text-[11px] font-medium text-red-700 dark:bg-red-950/60 dark:text-red-300">
                    {summary.budget_summary.over_budget_count} over limit
                  </span>
                )}
              </div>
              <Link
                href="/budgets"
                className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
              >
                Manage budgets
              </Link>
            </div>

            {summary.budget_summary.items.length === 0 ? (
              <div className="mt-4">
                <EmptyState
                  title={`No budgets for ${monthLabel}`}
                  description="Set monthly spending limits on your expense categories to monitor progress here."
                  action={
                    <Link
                      href="/budgets"
                      className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                      Set up budgets
                    </Link>
                  }
                />
              </div>
            ) : (
              <div className="mt-4 space-y-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                  <span className="text-neutral-600 dark:text-neutral-400">
                    Spent{" "}
                    <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
                      {formatMoneyDisplay(
                        summary.budget_summary.total_spent,
                        summary.currency,
                      )}
                    </span>{" "}
                    of{" "}
                    <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
                      {formatMoneyDisplay(
                        summary.budget_summary.total_budgeted,
                        summary.currency,
                      )}
                    </span>{" "}
                    ({summary.budget_summary.percent_used}%)
                  </span>
                  <span
                    className={`font-mono font-medium ${
                      isNegativeAmount(summary.budget_summary.total_remaining)
                        ? "text-red-700 dark:text-red-400"
                        : "text-emerald-700 dark:text-emerald-400"
                    }`}
                  >
                    {formatMoneyDisplay(
                      summary.budget_summary.total_remaining,
                      summary.currency,
                    )}{" "}
                    remaining
                  </span>
                </div>

                <ul className="grid gap-3 sm:grid-cols-2">
                  {summary.budget_summary.items.map(
                    (item: BudgetItemResponse): ReactElement => {
                      const barWidth: number = getProgressBarWidth(
                        item.percent_used,
                      );
                      return (
                        <li
                          key={item.id}
                          className="rounded-md border border-neutral-200/80 bg-neutral-50/70 p-3 dark:border-neutral-800 dark:bg-neutral-950/50"
                        >
                          <div className="flex items-center justify-between gap-2 text-xs">
                            <span className="truncate font-medium text-neutral-900 dark:text-neutral-100">
                              {item.category_name}
                            </span>
                            <span className="whitespace-nowrap font-mono text-neutral-600 dark:text-neutral-400">
                              {formatMoneyDisplay(
                                item.spent_amount,
                                item.currency,
                              )}{" "}
                              /{" "}
                              {formatMoneyDisplay(
                                item.limit_amount,
                                item.currency,
                              )}
                            </span>
                          </div>
                          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-neutral-200 dark:bg-neutral-800">
                            <div
                              className={`h-full rounded-full ${BUDGET_PROGRESS_STYLES[item.status]}`}
                              style={{ width: `${barWidth}%` }}
                            />
                          </div>
                        </li>
                      );
                    },
                  )}
                </ul>
              </div>
            )}
          </section>

          {/* Savings Goals Summary */}
          <section
            aria-label="Savings goals progress"
            className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  Savings goals
                </h2>
                {summary.goals_summary.completed_count > 0 && (
                  <span className="rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                    {summary.goals_summary.completed_count} completed
                  </span>
                )}
              </div>
              <Link
                href="/goals"
                className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
              >
                Manage goals
              </Link>
            </div>

            {summary.goals_summary.items.length === 0 ? (
              <div className="mt-4">
                <EmptyState
                  title="No active savings goals"
                  description="Set up savings targets to track progress toward your financial milestones here."
                  action={
                    <Link
                      href="/goals"
                      className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                      Create a goal
                    </Link>
                  }
                />
              </div>
            ) : (
              <div className="mt-4 space-y-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                  <span className="text-neutral-600 dark:text-neutral-400">
                    Saved{" "}
                    <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
                      {formatMoneyDisplay(
                        summary.goals_summary.total_saved,
                        summary.currency,
                      )}
                    </span>{" "}
                    of{" "}
                    <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
                      {formatMoneyDisplay(
                        summary.goals_summary.total_target,
                        summary.currency,
                      )}
                    </span>{" "}
                    ({summary.goals_summary.percent_complete}%)
                  </span>
                  <span className="font-mono font-medium text-neutral-600 dark:text-neutral-400">
                    {formatMoneyDisplay(
                      summary.goals_summary.total_remaining,
                      summary.currency,
                    )}{" "}
                    remaining
                  </span>
                </div>

                <ul className="grid gap-3 sm:grid-cols-2">
                  {summary.goals_summary.items.map(
                    (goal: SavingsGoalResponse): ReactElement => {
                      const barWidth: number = getProgressBarWidth(
                        goal.percent_complete,
                      );
                      return (
                        <li
                          key={goal.id}
                          className="rounded-md border border-neutral-200/80 bg-neutral-50/70 p-3 dark:border-neutral-800 dark:bg-neutral-950/50"
                        >
                          <div className="flex items-center justify-between gap-2 text-xs">
                            <span className="truncate font-medium text-neutral-900 dark:text-neutral-100">
                              {goal.name}
                            </span>
                            <span className="whitespace-nowrap font-mono text-neutral-600 dark:text-neutral-400">
                              {formatMoneyDisplay(
                                goal.current_amount,
                                goal.currency,
                              )}{" "}
                              /{" "}
                              {formatMoneyDisplay(
                                goal.target_amount,
                                goal.currency,
                              )}
                            </span>
                          </div>
                          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-neutral-200 dark:bg-neutral-800">
                            <div
                              className={`h-full rounded-full ${GOAL_PROGRESS_STYLES[goal.status]}`}
                              style={{ width: `${barWidth}%` }}
                            />
                          </div>
                          {goal.target_date !== null && (
                            <p className="mt-1.5 text-[11px] text-neutral-500 dark:text-neutral-400">
                              Target: {goal.target_date}
                            </p>
                          )}
                        </li>
                      );
                    },
                  )}
                </ul>
              </div>
            )}
          </section>

          {/* Recent Transactions */}
          <section
            aria-label="Recent transactions"
            className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                Recent transactions in {monthLabel}
              </h2>
              <Link
                href="/transactions"
                className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
              >
                View all
              </Link>
            </div>

            {summary.recent_transactions.length === 0 ? (
              <div className="mt-4">
                <EmptyState
                  title={`No transactions in ${monthLabel}`}
                  description="Record an income, expense, or transfer to see monthly activity here."
                  action={
                    <Link
                      href="/transactions"
                      className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                      Record transaction
                    </Link>
                  }
                />
              </div>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="min-w-full divide-y divide-neutral-200 text-left text-sm dark:divide-neutral-800">
                  <thead className="text-xs font-medium uppercase tracking-wide text-neutral-500 dark:text-neutral-400">
                    <tr>
                      <th className="py-2 pr-4">Date</th>
                      <th className="py-2 pr-4">Description</th>
                      <th className="py-2 pr-4">Account</th>
                      <th className="py-2 pr-4">Category</th>
                      <th className="py-2 text-right">Amount</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800">
                    {summary.recent_transactions.map(
                      (tx: TransactionResponse): ReactElement => {
                        const amountPrefix: string =
                          tx.transaction_type === "income"
                            ? "+"
                            : tx.transaction_type === "expense"
                              ? "-"
                              : "";
                        const amountColor: string =
                          tx.transaction_type === "income"
                            ? "text-emerald-700 dark:text-emerald-400"
                            : tx.transaction_type === "expense"
                              ? "text-red-700 dark:text-red-400"
                              : "text-neutral-900 dark:text-neutral-100";

                        return (
                          <tr key={tx.id}>
                            <td className="whitespace-nowrap py-2.5 pr-4 font-mono text-xs text-neutral-600 dark:text-neutral-400">
                              {tx.transaction_date}
                            </td>
                            <td className="py-2.5 pr-4 font-medium text-neutral-900 dark:text-neutral-100">
                              {tx.description}
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-4 text-xs text-neutral-700 dark:text-neutral-300">
                              {tx.transaction_type === "transfer" &&
                              tx.destination_account_name !== null
                                ? `${tx.account_name} → ${tx.destination_account_name}`
                                : tx.account_name}
                            </td>
                            <td className="whitespace-nowrap py-2.5 pr-4 text-xs">
                              {tx.is_split ? (
                                <span
                                  title={tx.splits
                                    .map((s) => s.category_name)
                                    .join(", ")}
                                  className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                                >
                                  Split ({tx.splits.length})
                                </span>
                              ) : tx.category_name !== null ? (
                                <span className="rounded bg-neutral-100 px-2 py-0.5 text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
                                  {tx.category_name}
                                </span>
                              ) : (
                                <span className="rounded bg-neutral-100 px-2 py-0.5 text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                                  Transfer
                                </span>
                              )}
                            </td>
                            <td
                              className={`whitespace-nowrap py-2.5 text-right font-mono text-xs font-semibold ${amountColor}`}
                            >
                              {amountPrefix}
                              {formatMoneyDisplay(tx.amount, tx.currency)}
                            </td>
                          </tr>
                        );
                      },
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : null}

      <SystemStatus />
    </div>
  );
}

export function OverviewWorkspace(): ReactElement {
  const router = useRouter();
  const { status, user, error, refreshSession } = useAuth();

  useEffect(() => {
    if (
      status === "authenticated" &&
      user !== null &&
      !user.onboarding_completed
    ) {
      router.replace("/onboarding");
    }
  }, [router, status, user]);

  if (status === "loading") {
    return <LoadingState label="Checking your session..." />;
  }

  if (status === "error" && error !== null) {
    return (
      <div className="space-y-6">
        <ErrorState
          title="Unable to load your workspace"
          code={error.code}
          status={error.status}
          message={error.message}
          onRetry={(): void => {
            void refreshSession();
          }}
        />
        <SystemStatus />
      </div>
    );
  }

  if (status === "authenticated" && user !== null) {
    if (!user.onboarding_completed) {
      return <LoadingState label="Redirecting to onboarding..." />;
    }

    return <AuthenticatedDashboard key={user.id} user={user} />;
  }

  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <h1>
          <BrandLogo variant="mark" size="lg" priority />
        </h1>
        <p className="text-sm text-neutral-600 dark:text-neutral-400">
          Your entire financial life, beautifully organized.
        </p>
      </div>

      <EmptyState
        title="Sign in to access your financial workspace"
        description="Create an account to select your base currency and get started with AMVENOR."
        action={
          <div className="flex flex-wrap items-center justify-center gap-3">
            <Link
              href="/register"
              className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              Create account
            </Link>
            <Link
              href="/login"
              className="rounded-md border border-neutral-300 bg-white px-4 py-2 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
            >
              Sign in
            </Link>
          </div>
        }
      />

      <SystemStatus />
    </div>
  );
}
