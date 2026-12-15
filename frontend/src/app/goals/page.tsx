"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ChangeEvent, FormEvent, ReactElement } from "react";

import { RequireOnboardedUser } from "@/components/auth/require-onboarded-user";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/state-primitives";
import {
  ApiClientError,
  addGoalContribution,
  createGoal,
  deleteGoal,
  deleteGoalContribution,
  extractValidationFieldErrors,
  getGoalDetail,
  listAccounts,
  listGoals,
  updateGoal,
} from "@/lib/api";
import type {
  AccountResponse,
  GoalContributionResponse,
  GoalStatus,
  SavingsGoalDetailResponse,
  SavingsGoalListResponse,
  SavingsGoalResponse,
  UserResponse,
} from "@/lib/api";
import {
  formatMoneyDisplay,
  getAmountPlaceholder,
  getTodayIsoDate,
  isNegativeAmount,
  parseMoneyToMinorUnits,
} from "@/lib/money";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
}

type ContributionMode = "deposit" | "withdraw";

const STATUS_BADGE_STYLES: Readonly<
  Record<GoalStatus, { readonly label: string; readonly className: string }>
> = {
  in_progress: {
    label: "In progress",
    className:
      "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300",
  },
  completed: {
    label: "Completed",
    className:
      "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300",
  },
};

const PROGRESS_BAR_STYLES: Readonly<Record<GoalStatus, string>> = {
  in_progress: "bg-indigo-600 dark:bg-indigo-400",
  completed: "bg-emerald-600 dark:bg-emerald-500",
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

function getProgressBarWidth(percentComplete: string): number {
  const parsed: number = Number.parseFloat(percentComplete);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return 0;
  }
  return Math.min(parsed, 100);
}

interface GoalsWorkspaceProps {
  readonly user: UserResponse;
}

function GoalsWorkspace({ user }: GoalsWorkspaceProps): ReactElement {
  const baseCurrency: string = user.base_currency ?? "EUR";

  const [accounts, setAccounts] = useState<AccountResponse[]>([]);
  const [goalList, setGoalList] = useState<SavingsGoalListResponse | null>(
    null,
  );
  const [includeArchived, setIncludeArchived] = useState<boolean>(false);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  // Create / Edit goal form state
  const [editingGoalId, setEditingGoalId] = useState<string | null>(null);
  const [name, setName] = useState<string>("");
  const [targetAmount, setTargetAmount] = useState<string>("");
  const [targetDate, setTargetDate] = useState<string>("");
  const [linkedAccountId, setLinkedAccountId] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isSubmittingGoal, setIsSubmittingGoal] = useState<boolean>(false);
  const [busyGoalId, setBusyGoalId] = useState<string | null>(null);

  // Expanded goal detail + contributions state
  const [expandedGoalId, setExpandedGoalId] = useState<string | null>(null);
  const [expandedDetail, setExpandedDetail] =
    useState<SavingsGoalDetailResponse | null>(null);
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false);
  const [detailError, setDetailError] = useState<ApiErrorBanner | null>(null);

  const [contribMode, setContribMode] = useState<ContributionMode>("deposit");
  const [contribAmount, setContribAmount] = useState<string>("");
  const [contribDate, setContribDate] = useState<string>(getTodayIsoDate);
  const [contribNote, setContribNote] = useState<string>("");
  const [contribFieldError, setContribFieldError] = useState<string | null>(
    null,
  );
  const [isSubmittingContrib, setIsSubmittingContrib] =
    useState<boolean>(false);
  const [deletingContribId, setDeletingContribId] = useState<string | null>(
    null,
  );

  const controllerRef = useRef<AbortController | null>(null);
  const detailControllerRef = useRef<AbortController | null>(null);

  const fetchWorkspaceData = useCallback(
    (showArchived: boolean, signal: AbortSignal): Promise<void> => {
      return Promise.all([
        listAccounts({ includeArchived: false, signal }),
        listGoals({ includeArchived: showArchived, signal }),
      ])
        .then(
          ([loadedAccounts, loadedGoals]: [
            AccountResponse[],
            SavingsGoalListResponse,
          ]) => {
            if (!signal.aborted) {
              setAccounts(loadedAccounts);
              setGoalList(loadedGoals);
              setLoadError(null);
              setIsLoading(false);
            }
          },
        )
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(
              toBannerError(error, "Unable to load your savings goals."),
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
    void fetchWorkspaceData(includeArchived, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchWorkspaceData, includeArchived]);

  useEffect(() => {
    return (): void => {
      detailControllerRef.current?.abort();
    };
  }, []);

  const reloadWorkspace = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchWorkspaceData(includeArchived, controller.signal);
  }, [fetchWorkspaceData, includeArchived]);

  const loadGoalDetail = useCallback((goalId: string): void => {
    detailControllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    detailControllerRef.current = controller;
    setIsLoadingDetail(true);
    setDetailError(null);

    void getGoalDetail(goalId, controller.signal)
      .then((detail: SavingsGoalDetailResponse) => {
        if (!controller.signal.aborted) {
          setExpandedDetail(detail);
          setDetailError(null);
          setIsLoadingDetail(false);
        }
      })
      .catch((error: unknown) => {
        if (!isAbortError(error) && !controller.signal.aborted) {
          setDetailError(
            toBannerError(error, "Unable to load goal contributions."),
          );
          setIsLoadingDetail(false);
        }
      });
  }, []);

  const resetGoalForm = useCallback((): void => {
    setEditingGoalId(null);
    setName("");
    setTargetAmount("");
    setTargetDate("");
    setLinkedAccountId("");
    setNotes("");
    setFieldErrors({});
  }, []);

  function startEditingGoal(goal: SavingsGoalResponse): void {
    setActionError(null);
    setActionNotice(null);
    setFieldErrors({});
    setEditingGoalId(goal.id);
    setName(goal.name);
    setTargetAmount(goal.target_amount);
    setTargetDate(goal.target_date ?? "");
    setLinkedAccountId(goal.linked_account_id ?? "");
    setNotes(goal.notes ?? "");
  }

  function handleToggleExpand(goalId: string): void {
    if (expandedGoalId === goalId) {
      detailControllerRef.current?.abort();
      setExpandedGoalId(null);
      setExpandedDetail(null);
      setDetailError(null);
      setContribFieldError(null);
      return;
    }

    setExpandedGoalId(goalId);
    setExpandedDetail(null);
    setContribMode("deposit");
    setContribAmount("");
    setContribDate(getTodayIsoDate());
    setContribNote("");
    setContribFieldError(null);
    loadGoalDetail(goalId);
  }

  async function submitGoalForm(): Promise<void> {
    setActionError(null);
    setActionNotice(null);

    const localErrors: Record<string, string> = {};
    const trimmedName: string = name.trim();
    const trimmedTarget: string = targetAmount.trim();

    if (!trimmedName) {
      localErrors.name = "Goal name is required.";
    }
    if (!trimmedTarget) {
      localErrors.target_amount = "Target amount is required.";
    }

    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      return;
    }

    setFieldErrors({});
    setIsSubmittingGoal(true);

    try {
      if (editingGoalId !== null) {
        await updateGoal(editingGoalId, {
          name: trimmedName,
          target_amount: trimmedTarget,
          target_date: targetDate || null,
          linked_account_id: linkedAccountId || null,
          notes: notes.trim() || null,
        });
        setActionNotice(`Updated goal "${trimmedName}".`);
        if (expandedGoalId === editingGoalId) {
          loadGoalDetail(editingGoalId);
        }
      } else {
        await createGoal({
          name: trimmedName,
          target_amount: trimmedTarget,
          target_date: targetDate || null,
          linked_account_id: linkedAccountId || null,
          notes: notes.trim() || null,
        });
        setActionNotice(`Created savings goal "${trimmedName}".`);
      }
      resetGoalForm();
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
          setActionError(toBannerError(error, "Unable to save savings goal."));
        }
      } else {
        setActionError(toBannerError(error, "Unable to save savings goal."));
      }
    } finally {
      setIsSubmittingGoal(false);
    }
  }

  function handleGoalFormSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitGoalForm();
  }

  async function handleToggleArchive(goal: SavingsGoalResponse): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setBusyGoalId(goal.id);

    try {
      await updateGoal(goal.id, { is_archived: !goal.is_archived });
      if (expandedGoalId === goal.id) {
        loadGoalDetail(goal.id);
      }
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to update goal status."));
    } finally {
      setBusyGoalId(null);
    }
  }

  async function handleDeleteGoal(goal: SavingsGoalResponse): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setBusyGoalId(goal.id);

    try {
      await deleteGoal(goal.id);
      if (editingGoalId === goal.id) {
        resetGoalForm();
      }
      if (expandedGoalId === goal.id) {
        detailControllerRef.current?.abort();
        setExpandedGoalId(null);
        setExpandedDetail(null);
      }
      setActionNotice(
        `Deleted savings goal "${goal.name}". Your account balances remain unchanged.`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete savings goal."));
    } finally {
      setBusyGoalId(null);
    }
  }

  async function submitContribution(goal: SavingsGoalResponse): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setContribFieldError(null);

    const trimmedAmount: string = contribAmount.trim();
    const parsedMinor: bigint | null = parseMoneyToMinorUnits(
      trimmedAmount,
      goal.currency,
    );
    if (parsedMinor === null || parsedMinor <= BigInt(0)) {
      setContribFieldError(
        `Enter a valid positive amount in ${goal.currency}.`,
      );
      return;
    }

    const signedAmount: string =
      contribMode === "withdraw" ? `-${trimmedAmount}` : trimmedAmount;

    setIsSubmittingContrib(true);
    try {
      const updatedDetail: SavingsGoalDetailResponse =
        await addGoalContribution(goal.id, {
          amount: signedAmount,
          contribution_date: contribDate || null,
          note: contribNote.trim() || null,
        });
      setExpandedDetail(updatedDetail);
      setContribAmount("");
      setContribNote("");
      setActionNotice(
        contribMode === "withdraw"
          ? `Recorded withdrawal of ${formatMoneyDisplay(trimmedAmount, goal.currency)} from "${goal.name}".`
          : `Added ${formatMoneyDisplay(trimmedAmount, goal.currency)} toward "${goal.name}".`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to record goal contribution."),
      );
    } finally {
      setIsSubmittingContrib(false);
    }
  }

  function handleContributionSubmit(
    event: FormEvent<HTMLFormElement>,
    goal: SavingsGoalResponse,
  ): void {
    event.preventDefault();
    void submitContribution(goal);
  }

  async function handleDeleteContribution(
    goal: SavingsGoalResponse,
    contributionId: string,
  ): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setDeletingContribId(contributionId);

    try {
      await deleteGoalContribution(goal.id, contributionId);
      setActionNotice(`Removed contribution from "${goal.name}".`);
      loadGoalDetail(goal.id);
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete contribution."));
    } finally {
      setDeletingContribId(null);
    }
  }

  const goals: readonly SavingsGoalResponse[] = goalList?.goals ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            Savings Goals
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Track dedicated savings targets in{" "}
            <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
              {baseCurrency}
            </span>
            . Goal allocations are virtual and never alter your ledger cashflow
            or expenses.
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
          title="Savings goal action failed"
          code={actionError.code}
          status={actionError.status}
          message={actionError.message}
        />
      )}

      {actionNotice !== null && (
        <div
          role="status"
          className="rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
        >
          {actionNotice}
        </div>
      )}

      {/* Create / Edit Goal Form */}
      <section
        aria-label={
          editingGoalId !== null ? "Edit savings goal" : "Create savings goal"
        }
        className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            {editingGoalId !== null ? "Edit savings goal" : "Add savings goal"}
          </h2>
          {editingGoalId !== null && (
            <button
              type="button"
              onClick={resetGoalForm}
              className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
            >
              Cancel edit
            </button>
          )}
        </div>

        <form
          onSubmit={handleGoalFormSubmit}
          className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
          noValidate
        >
          <div>
            <label
              htmlFor="goal-name"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Goal name
            </label>
            <input
              id="goal-name"
              name="name"
              type="text"
              maxLength={100}
              placeholder="e.g. Emergency Fund"
              value={name}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setName(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            />
            {fieldErrors.name !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.name}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="goal-target-amount"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Target amount ({baseCurrency})
            </label>
            <input
              id="goal-target-amount"
              name="target_amount"
              type="text"
              inputMode="decimal"
              placeholder={getAmountPlaceholder(baseCurrency)}
              value={targetAmount}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setTargetAmount(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 font-mono text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            />
            {fieldErrors.target_amount !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.target_amount}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="goal-target-date"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Target date{" "}
              <span className="font-normal text-neutral-500">(optional)</span>
            </label>
            <input
              id="goal-target-date"
              name="target_date"
              type="date"
              value={targetDate}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setTargetDate(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            />
          </div>

          <div>
            <label
              htmlFor="goal-linked-account"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Linked account{" "}
              <span className="font-normal text-neutral-500">(optional)</span>
            </label>
            <select
              id="goal-linked-account"
              name="linked_account_id"
              value={linkedAccountId}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setLinkedAccountId(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            >
              <option value="">None</option>
              {accounts.map((account: AccountResponse): ReactElement => (
                <option key={account.id} value={account.id}>
                  {account.name}
                </option>
              ))}
            </select>
            {fieldErrors.linked_account_id !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.linked_account_id}
              </p>
            )}
          </div>

          <div className="sm:col-span-2 lg:col-span-4">
            <label
              htmlFor="goal-notes"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Notes{" "}
              <span className="font-normal text-neutral-500">(optional)</span>
            </label>
            <input
              id="goal-notes"
              name="notes"
              type="text"
              maxLength={1000}
              value={notes}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setNotes(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
            />
          </div>

          <div className="sm:col-span-2 lg:col-span-4">
            <button
              type="submit"
              disabled={isSubmittingGoal}
              className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              {isSubmittingGoal
                ? "Saving..."
                : editingGoalId !== null
                  ? "Save goal changes"
                  : "Add savings goal"}
            </button>
          </div>
        </form>
      </section>

      {/* Summary & Goals List */}
      {isLoading ? (
        <LoadingState label="Loading your savings goals..." />
      ) : loadError !== null ? (
        <ErrorState
          title="Unable to load savings goals"
          code={loadError.code}
          status={loadError.status}
          message={loadError.message}
          onRetry={reloadWorkspace}
        />
      ) : goalList === null || goals.length === 0 ? (
        <EmptyState
          title="No savings goals yet"
          description="Create your first goal above to track progress toward an emergency fund, vacation, or major purchase."
        />
      ) : (
        <>
          <section
            aria-label="Savings goals overview"
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Total saved
              </p>
              <p className="mt-2 font-mono text-xl font-semibold tracking-tight text-emerald-700 dark:text-emerald-400">
                {formatMoneyDisplay(goalList.total_saved, goalList.currency)}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {goalList.percent_complete}% of active targets
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Total target
              </p>
              <p className="mt-2 font-mono text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
                {formatMoneyDisplay(goalList.total_target, goalList.currency)}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                {goalList.active_count === 1
                  ? "1 active goal"
                  : `${goalList.active_count} active goals`}
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Remaining
              </p>
              <p className="mt-2 font-mono text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
                {formatMoneyDisplay(
                  goalList.total_remaining,
                  goalList.currency,
                )}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                Left to reach active goals
              </p>
            </div>

            <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
              <p className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
                Completed
              </p>
              <p className="mt-2 font-mono text-xl font-semibold tracking-tight text-emerald-700 dark:text-emerald-400">
                {goalList.completed_count}
              </p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
                Of {goalList.active_count} active goal(s)
              </p>
            </div>
          </section>

          <section aria-label="Savings goals list" className="space-y-4">
            {goals.map((goal: SavingsGoalResponse): ReactElement => {
              const isBusy: boolean = busyGoalId === goal.id;
              const isExpanded: boolean = expandedGoalId === goal.id;
              const badge = STATUS_BADGE_STYLES[goal.status];
              const barWidth: number = getProgressBarWidth(
                goal.percent_complete,
              );

              return (
                <div
                  key={goal.id}
                  className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-base font-semibold text-neutral-900 dark:text-neutral-100">
                          {goal.name}
                        </h3>
                        <span
                          className={`rounded px-2 py-0.5 text-[11px] font-medium ${badge.className}`}
                        >
                          {badge.label}
                        </span>
                        {goal.is_archived && (
                          <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                            Archived
                          </span>
                        )}
                        {goal.linked_account_name !== null && (
                          <span className="rounded bg-neutral-100 px-2 py-0.5 text-[11px] text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
                            Account: {goal.linked_account_name}
                          </span>
                        )}
                      </div>

                      <p className="text-xs text-neutral-500 dark:text-neutral-400">
                        {goal.target_date !== null
                          ? `Target date: ${goal.target_date}`
                          : "No target date"}
                        {" · "}
                        {goal.contributions_count === 1
                          ? "1 contribution"
                          : `${goal.contributions_count} contributions`}
                      </p>

                      {goal.notes !== null && (
                        <p className="text-xs text-neutral-600 dark:text-neutral-400">
                          {goal.notes}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={(): void => {
                          handleToggleExpand(goal.id);
                        }}
                        className="rounded-md bg-neutral-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                      >
                        {isExpanded ? "Hide funds" : "Contributions"}
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(): void => {
                          startEditingGoal(goal);
                        }}
                        className="rounded border border-neutral-300 px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                      >
                        Edit
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(): void => {
                          void handleToggleArchive(goal);
                        }}
                        className="rounded border border-neutral-300 px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                      >
                        {goal.is_archived ? "Restore" : "Archive"}
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(): void => {
                          void handleDeleteGoal(goal);
                        }}
                        className="rounded border border-red-200 px-2.5 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                      >
                        Delete
                      </button>
                    </div>
                  </div>

                  {/* Progress Bar */}
                  <div className="mt-4">
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-neutral-100 dark:bg-neutral-800">
                      <div
                        className={`h-full rounded-full transition-all ${PROGRESS_BAR_STYLES[goal.status]}`}
                        style={{ width: `${barWidth}%` }}
                      />
                    </div>

                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-mono text-neutral-700 dark:text-neutral-300">
                        {formatMoneyDisplay(goal.current_amount, goal.currency)}{" "}
                        of{" "}
                        {formatMoneyDisplay(goal.target_amount, goal.currency)}{" "}
                        <span className="text-neutral-500 dark:text-neutral-400">
                          ({goal.percent_complete}%)
                        </span>
                      </span>

                      <span
                        className={`font-mono font-medium ${
                          goal.status === "completed"
                            ? "text-emerald-700 dark:text-emerald-400"
                            : "text-neutral-600 dark:text-neutral-400"
                        }`}
                      >
                        {goal.status === "completed"
                          ? "Target reached"
                          : `${formatMoneyDisplay(goal.remaining_amount, goal.currency)} to go`}
                      </span>
                    </div>
                  </div>

                  {/* Expanded Contributions Drawer */}
                  {isExpanded && (
                    <div className="mt-5 space-y-4 border-t border-neutral-200 pt-4 dark:border-neutral-800">
                      {!goal.is_archived ? (
                        <form
                          onSubmit={(
                            event: FormEvent<HTMLFormElement>,
                          ): void => {
                            handleContributionSubmit(event, goal);
                          }}
                          className="grid gap-3 rounded-md border border-neutral-200 bg-neutral-50/70 p-4 sm:grid-cols-2 lg:grid-cols-5 dark:border-neutral-800 dark:bg-neutral-950/50"
                          noValidate
                        >
                          <div>
                            <label
                              htmlFor={`contrib-mode-${goal.id}`}
                              className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                            >
                              Action
                            </label>
                            <select
                              id={`contrib-mode-${goal.id}`}
                              value={contribMode}
                              onChange={(
                                event: ChangeEvent<HTMLSelectElement>,
                              ): void => {
                                setContribMode(
                                  event.target.value as ContributionMode,
                                );
                              }}
                              className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                            >
                              <option value="deposit">Add funds (+)</option>
                              <option value="withdraw">Withdraw (-)</option>
                            </select>
                          </div>

                          <div>
                            <label
                              htmlFor={`contrib-amount-${goal.id}`}
                              className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                            >
                              Amount ({goal.currency})
                            </label>
                            <input
                              id={`contrib-amount-${goal.id}`}
                              type="text"
                              inputMode="decimal"
                              placeholder={getAmountPlaceholder(goal.currency)}
                              value={contribAmount}
                              onChange={(
                                event: ChangeEvent<HTMLInputElement>,
                              ): void => {
                                setContribAmount(event.target.value);
                              }}
                              className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                            />
                          </div>

                          <div>
                            <label
                              htmlFor={`contrib-date-${goal.id}`}
                              className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                            >
                              Date
                            </label>
                            <input
                              id={`contrib-date-${goal.id}`}
                              type="date"
                              value={contribDate}
                              onChange={(
                                event: ChangeEvent<HTMLInputElement>,
                              ): void => {
                                setContribDate(event.target.value);
                              }}
                              className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                            />
                          </div>

                          <div>
                            <label
                              htmlFor={`contrib-note-${goal.id}`}
                              className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                            >
                              Note (optional)
                            </label>
                            <input
                              id={`contrib-note-${goal.id}`}
                              type="text"
                              maxLength={200}
                              placeholder="e.g. Monthly savings"
                              value={contribNote}
                              onChange={(
                                event: ChangeEvent<HTMLInputElement>,
                              ): void => {
                                setContribNote(event.target.value);
                              }}
                              className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                            />
                          </div>

                          <div className="flex items-end">
                            <button
                              type="submit"
                              disabled={isSubmittingContrib}
                              className="w-full rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                            >
                              {isSubmittingContrib
                                ? "Saving..."
                                : contribMode === "withdraw"
                                  ? "Withdraw"
                                  : "Add funds"}
                            </button>
                          </div>

                          {contribFieldError !== null && (
                            <p className="text-xs text-red-700 sm:col-span-2 lg:col-span-5 dark:text-red-400">
                              {contribFieldError}
                            </p>
                          )}
                        </form>
                      ) : (
                        <p className="text-xs text-neutral-500 dark:text-neutral-400">
                          Restore this goal to record or remove contributions.
                        </p>
                      )}

                      {isLoadingDetail ? (
                        <LoadingState
                          compact
                          label="Loading contribution history..."
                        />
                      ) : detailError !== null ? (
                        <ErrorState
                          compact
                          code={detailError.code}
                          status={detailError.status}
                          message={detailError.message}
                          onRetry={(): void => {
                            loadGoalDetail(goal.id);
                          }}
                        />
                      ) : expandedDetail === null ||
                        expandedDetail.contributions.length === 0 ? (
                        <p className="text-xs text-neutral-500 dark:text-neutral-400">
                          No contributions recorded for this goal yet.
                        </p>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="min-w-full divide-y divide-neutral-200 text-left text-xs dark:divide-neutral-800">
                            <thead className="text-[11px] font-medium uppercase tracking-wide text-neutral-500 dark:text-neutral-400">
                              <tr>
                                <th className="py-2 pr-4">Date</th>
                                <th className="py-2 pr-4">Note</th>
                                <th className="py-2 pr-4 text-right">Amount</th>
                                {!goal.is_archived && (
                                  <th className="py-2 text-right">Action</th>
                                )}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800">
                              {expandedDetail.contributions.map(
                                (
                                  contrib: GoalContributionResponse,
                                ): ReactElement => {
                                  const isWithdrawal: boolean =
                                    isNegativeAmount(contrib.amount);
                                  const isRemoving: boolean =
                                    deletingContribId === contrib.id;

                                  return (
                                    <tr key={contrib.id}>
                                      <td className="whitespace-nowrap py-2 pr-4 font-mono text-neutral-600 dark:text-neutral-400">
                                        {contrib.contribution_date}
                                      </td>
                                      <td className="py-2 pr-4 text-neutral-700 dark:text-neutral-300">
                                        {contrib.note ?? (
                                          <span className="text-neutral-400 dark:text-neutral-600">
                                            —
                                          </span>
                                        )}
                                      </td>
                                      <td
                                        className={`whitespace-nowrap py-2 pr-4 text-right font-mono font-semibold ${
                                          isWithdrawal
                                            ? "text-red-700 dark:text-red-400"
                                            : "text-emerald-700 dark:text-emerald-400"
                                        }`}
                                      >
                                        {isWithdrawal ? "" : "+"}
                                        {formatMoneyDisplay(
                                          contrib.amount,
                                          contrib.currency,
                                        )}
                                      </td>
                                      {!goal.is_archived && (
                                        <td className="whitespace-nowrap py-2 text-right">
                                          <button
                                            type="button"
                                            disabled={isRemoving}
                                            onClick={(): void => {
                                              void handleDeleteContribution(
                                                goal,
                                                contrib.id,
                                              );
                                            }}
                                            className="rounded border border-red-200 px-2 py-0.5 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                                          >
                                            {isRemoving ? "..." : "Remove"}
                                          </button>
                                        </td>
                                      )}
                                    </tr>
                                  );
                                },
                              )}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </section>
        </>
      )}
    </div>
  );
}

export default function GoalsPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading your savings goals...">
      {(user: UserResponse): ReactElement => (
        <GoalsWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
