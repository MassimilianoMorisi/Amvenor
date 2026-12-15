"use client";

import Link from "next/link";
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
  createRecurringRule,
  deleteRecurringRule,
  extractValidationFieldErrors,
  listAccounts,
  listCategories,
  listRecurringRules,
  postNextRecurringOccurrence,
  processDueRecurringRules,
  skipNextRecurringOccurrence,
  updateRecurringRule,
} from "@/lib/api";
import type {
  AccountResponse,
  CategoryKind,
  CategoryResponse,
  PostNextOccurrenceResponse,
  ProcessDueResponse,
  RecurrenceFrequency,
  RecurringProcessFailure,
  RecurringRuleListResponse,
  RecurringRuleResponse,
  TransactionType,
  UserResponse,
} from "@/lib/api";
import {
  formatMoneyDisplay,
  getAmountPlaceholder,
  getTodayIsoDate,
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

const FREQUENCY_SINGULAR: Readonly<Record<RecurrenceFrequency, string>> = {
  daily: "day",
  weekly: "week",
  monthly: "month",
  yearly: "year",
};

const FREQUENCY_PLURAL: Readonly<Record<RecurrenceFrequency, string>> = {
  daily: "days",
  weekly: "weeks",
  monthly: "months",
  yearly: "years",
};

function formatScheduleLabel(
  frequency: RecurrenceFrequency,
  interval: number,
): string {
  if (interval === 1) {
    return `Every ${FREQUENCY_SINGULAR[frequency]}`;
  }
  return `Every ${interval} ${FREQUENCY_PLURAL[frequency]}`;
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

function groupActiveCategories(
  categories: readonly CategoryResponse[],
  kind: CategoryKind,
): readonly GroupedCategoryOptions[] {
  const active: CategoryResponse[] = categories.filter(
    (category: CategoryResponse): boolean =>
      category.kind === kind && !category.is_archived,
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

interface RecurringWorkspaceProps {
  readonly user: UserResponse;
}

function RecurringWorkspace({ user }: RecurringWorkspaceProps): ReactElement {
  const baseCurrency: string = user.base_currency ?? "EUR";

  const [accounts, setAccounts] = useState<AccountResponse[]>([]);
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [ruleList, setRuleList] = useState<RecurringRuleListResponse | null>(
    null,
  );
  const [includeInactive, setIncludeInactive] = useState<boolean>(false);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [processFailures, setProcessFailures] = useState<
    readonly RecurringProcessFailure[]
  >([]);

  // Create / Edit form state
  const [editingRuleId, setEditingRuleId] = useState<string | null>(null);
  const [txType, setTxType] = useState<TransactionType>("expense");
  const [amount, setAmount] = useState<string>("");
  const [description, setDescription] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [accountId, setAccountId] = useState<string>("");
  const [destinationAccountId, setDestinationAccountId] = useState<string>("");
  const [categoryId, setCategoryId] = useState<string>("");
  const [frequency, setFrequency] = useState<RecurrenceFrequency>("monthly");
  const [intervalValue, setIntervalValue] = useState<string>("1");
  const [startDate, setStartDate] = useState<string>(getTodayIsoDate);
  const [endDate, setEndDate] = useState<string>("");
  const [nextRunDate, setNextRunDate] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [isProcessingDue, setIsProcessingDue] = useState<boolean>(false);
  const [busyRuleId, setBusyRuleId] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);

  const fetchWorkspaceData = useCallback(
    (showInactive: boolean, signal: AbortSignal): Promise<void> => {
      return Promise.all([
        listAccounts({ includeArchived: false, signal }),
        listCategories({ includeArchived: false, signal }),
        listRecurringRules({ includeInactive: showInactive, signal }),
      ])
        .then(
          ([loadedAccounts, loadedCategories, loadedRules]: [
            AccountResponse[],
            CategoryResponse[],
            RecurringRuleListResponse,
          ]) => {
            if (!signal.aborted) {
              setAccounts(loadedAccounts);
              setCategories(loadedCategories);
              setRuleList(loadedRules);
              setLoadError(null);
              setIsLoading(false);
            }
          },
        )
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(
              toBannerError(error, "Unable to load recurring transactions."),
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
    void fetchWorkspaceData(includeInactive, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchWorkspaceData, includeInactive]);

  const reloadWorkspace = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchWorkspaceData(includeInactive, controller.signal);
  }, [fetchWorkspaceData, includeInactive]);

  const groupedExpenseCategories = useMemo(
    () => groupActiveCategories(categories, "expense"),
    [categories],
  );
  const groupedIncomeCategories = useMemo(
    () => groupActiveCategories(categories, "income"),
    [categories],
  );
  const formCategoryGroups: readonly GroupedCategoryOptions[] =
    txType === "income" ? groupedIncomeCategories : groupedExpenseCategories;

  const resetForm = useCallback((): void => {
    setEditingRuleId(null);
    setTxType("expense");
    setAmount("");
    setDescription("");
    setNotes("");
    setAccountId("");
    setDestinationAccountId("");
    setCategoryId("");
    setFrequency("monthly");
    setIntervalValue("1");
    setStartDate(getTodayIsoDate());
    setEndDate("");
    setNextRunDate("");
    setFieldErrors({});
  }, []);

  function startEditing(rule: RecurringRuleResponse): void {
    setActionError(null);
    setActionNotice(null);
    setFieldErrors({});
    setEditingRuleId(rule.id);
    setTxType(rule.transaction_type);
    setAmount(rule.amount);
    setDescription(rule.description);
    setNotes(rule.notes ?? "");
    setAccountId(rule.account_id);
    setDestinationAccountId(rule.destination_account_id ?? "");
    setCategoryId(rule.category_id ?? "");
    setFrequency(rule.frequency);
    setIntervalValue(String(rule.interval));
    setStartDate(rule.start_date);
    setEndDate(rule.end_date ?? "");
    setNextRunDate(rule.next_run_date ?? "");
  }

  async function submitRuleForm(): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setProcessFailures([]);

    const localErrors: Record<string, string> = {};
    const trimmedAmount: string = amount.trim();
    const trimmedDescription: string = description.trim();
    const firstAccount: AccountResponse | undefined = accounts[0];
    const resolvedAccountId: string = accountId || (firstAccount?.id ?? "");
    const parsedInterval: number = Number.parseInt(intervalValue.trim(), 10);

    if (!trimmedAmount) {
      localErrors.amount = "Amount is required.";
    }
    if (!trimmedDescription) {
      localErrors.description = "Description is required.";
    }
    if (!resolvedAccountId) {
      localErrors.account_id = "Please select an account.";
    }
    if (
      !Number.isInteger(parsedInterval) ||
      parsedInterval < 1 ||
      parsedInterval > 365
    ) {
      localErrors.interval = "Interval must be a whole number from 1 to 365.";
    }
    if (!startDate) {
      localErrors.start_date = "Start date is required.";
    }
    if (endDate && startDate && endDate < startDate) {
      localErrors.end_date = "End date must be on or after start date.";
    }

    if (txType === "transfer") {
      if (!destinationAccountId) {
        localErrors.destination_account_id =
          "Please select a destination account.";
      } else if (destinationAccountId === resolvedAccountId) {
        localErrors.destination_account_id =
          "Destination account must differ from source account.";
      }
    } else if (!categoryId) {
      localErrors.category_id = "Please select a category.";
    }

    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      return;
    }

    setFieldErrors({});
    setIsSubmitting(true);

    try {
      if (editingRuleId !== null) {
        await updateRecurringRule(editingRuleId, {
          amount: trimmedAmount,
          description: trimmedDescription,
          notes: notes.trim() || null,
          account_id: resolvedAccountId,
          destination_account_id:
            txType === "transfer" ? destinationAccountId : null,
          category_id: txType === "transfer" ? null : categoryId,
          frequency,
          interval: parsedInterval,
          end_date: endDate || null,
          next_run_date: nextRunDate || null,
        });
        setActionNotice("Recurring rule updated.");
      } else {
        await createRecurringRule({
          transaction_type: txType,
          amount: trimmedAmount,
          description: trimmedDescription,
          notes: notes.trim() || null,
          account_id: resolvedAccountId,
          destination_account_id:
            txType === "transfer" ? destinationAccountId : null,
          category_id: txType === "transfer" ? null : categoryId,
          frequency,
          interval: parsedInterval,
          start_date: startDate,
          end_date: endDate || null,
        });
        setActionNotice("Recurring rule created.");
      }
      resetForm();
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
          setActionError(
            toBannerError(error, "Unable to save recurring rule."),
          );
        }
      } else {
        setActionError(toBannerError(error, "Unable to save recurring rule."));
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleFormSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitRuleForm();
  }

  async function handleProcessDue(): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setProcessFailures([]);
    setIsProcessingDue(true);

    try {
      const result: ProcessDueResponse = await processDueRecurringRules();
      setProcessFailures(result.failed_rules);
      if (result.posted_count === 0 && result.failed_rules.length === 0) {
        setActionNotice(
          `No due recurring occurrences to post as of ${result.as_of_date}.`,
        );
      } else {
        const moreSuffix: string = result.has_more
          ? " More due occurrences remain—run again to continue."
          : "";
        setActionNotice(
          `Posted ${result.posted_count} recurring transaction(s) as of ${result.as_of_date}.${moreSuffix}`,
        );
      }
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to process due recurring transactions."),
      );
    } finally {
      setIsProcessingDue(false);
    }
  }

  async function handlePostNext(rule: RecurringRuleResponse): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setProcessFailures([]);
    setBusyRuleId(rule.id);

    try {
      const result: PostNextOccurrenceResponse =
        await postNextRecurringOccurrence(rule.id);
      setActionNotice(
        `Posted "${result.transaction.description}" for ${result.transaction.transaction_date}.`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to post the next occurrence."),
      );
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleSkipNext(rule: RecurringRuleResponse): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setProcessFailures([]);
    setBusyRuleId(rule.id);

    try {
      const updated: RecurringRuleResponse = await skipNextRecurringOccurrence(
        rule.id,
      );
      setActionNotice(
        updated.next_run_date !== null
          ? `Skipped occurrence for "${updated.description}". Next run: ${updated.next_run_date}.`
          : `Skipped final occurrence for "${updated.description}".`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to skip the next occurrence."),
      );
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleToggleActive(
    rule: RecurringRuleResponse,
  ): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setProcessFailures([]);
    setBusyRuleId(rule.id);

    try {
      await updateRecurringRule(rule.id, { is_active: !rule.is_active });
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to update recurring rule status."),
      );
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleDelete(rule: RecurringRuleResponse): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setProcessFailures([]);
    setBusyRuleId(rule.id);

    try {
      await deleteRecurringRule(rule.id);
      if (editingRuleId === rule.id) {
        resetForm();
      }
      setActionNotice(
        `Deleted recurring rule "${rule.description}". Previously posted transactions remain unchanged.`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete recurring rule."));
    } finally {
      setBusyRuleId(null);
    }
  }

  const selectedAccountId: string = accountId || (accounts[0]?.id ?? "");
  const dueCount: number = ruleList?.due_count ?? 0;
  const rules: readonly RecurringRuleResponse[] = ruleList?.rules ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            Recurring Transactions
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Schedule repeating income, expenses, and transfers in{" "}
            <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
              {baseCurrency}
            </span>
            . Nothing posts automatically until you trigger it.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
            <input
              type="checkbox"
              checked={includeInactive}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setIsLoading(true);
                setIncludeInactive(event.target.checked);
              }}
              className="h-4 w-4 rounded border-neutral-300 dark:border-neutral-700"
            />
            Show paused
          </label>

          <button
            type="button"
            disabled={isProcessingDue || isLoading || dueCount === 0}
            onClick={(): void => {
              void handleProcessDue();
            }}
            className="rounded-md bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            {isProcessingDue
              ? "Posting due..."
              : dueCount > 0
                ? `Process due (${dueCount})`
                : "No items due"}
          </button>
        </div>
      </div>

      {actionError !== null && (
        <ErrorState
          title="Recurring action failed"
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

      {processFailures.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-amber-200 bg-amber-50/80 p-4 dark:border-amber-900/60 dark:bg-amber-950/30"
        >
          <h2 className="text-xs font-semibold text-amber-900 dark:text-amber-200">
            Some due rules could not be posted
          </h2>
          <ul className="mt-2 space-y-1 text-xs text-amber-800 dark:text-amber-300">
            {processFailures.map(
              (failure: RecurringProcessFailure): ReactElement => (
                <li key={`${failure.rule_id}-${failure.scheduled_date}`}>
                  <span className="font-medium">{failure.description}</span> (
                  {failure.scheduled_date}): {failure.message} [{failure.code}]
                </li>
              ),
            )}
          </ul>
        </div>
      )}

      {!isLoading && loadError === null && accounts.length === 0 ? (
        <EmptyState
          title="Create an account first"
          description="You need at least one active money account before scheduling recurring transactions."
          action={
            <Link
              href="/accounts"
              className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              Go to Accounts
            </Link>
          }
        />
      ) : (
        <>
          {/* Create / Edit Rule Form */}
          <section
            aria-label={
              editingRuleId !== null
                ? "Edit recurring rule"
                : "Create recurring rule"
            }
            className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                {editingRuleId !== null
                  ? "Edit recurring rule (affects future occurrences only)"
                  : "Add recurring rule"}
              </h2>
              {editingRuleId !== null && (
                <button
                  type="button"
                  onClick={resetForm}
                  className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
                >
                  Cancel edit
                </button>
              )}
            </div>

            <form
              onSubmit={handleFormSubmit}
              className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
              noValidate
            >
              <div>
                <label
                  htmlFor="rec-type"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Type
                </label>
                <select
                  id="rec-type"
                  name="transaction_type"
                  disabled={editingRuleId !== null}
                  value={txType}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    const nextType: TransactionType = event.target
                      .value as TransactionType;
                    setTxType(nextType);
                    setCategoryId("");
                    setDestinationAccountId("");
                    setFieldErrors({});
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  <option value="expense">Expense</option>
                  <option value="income">Income</option>
                  <option value="transfer">Transfer</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="rec-amount"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Amount ({baseCurrency})
                </label>
                <input
                  id="rec-amount"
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

              <div>
                <label
                  htmlFor="rec-description"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Description
                </label>
                <input
                  id="rec-description"
                  name="description"
                  type="text"
                  maxLength={200}
                  placeholder="e.g. Monthly rent"
                  value={description}
                  onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                    setDescription(event.target.value);
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
                {fieldErrors.description !== undefined && (
                  <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                    {fieldErrors.description}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="rec-account"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  {txType === "transfer" ? "From account" : "Account"}
                </label>
                <select
                  id="rec-account"
                  name="account_id"
                  value={selectedAccountId}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    setAccountId(event.target.value);
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  {accounts.map((account: AccountResponse): ReactElement => (
                    <option key={account.id} value={account.id}>
                      {account.name}
                    </option>
                  ))}
                </select>
                {fieldErrors.account_id !== undefined && (
                  <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                    {fieldErrors.account_id}
                  </p>
                )}
              </div>

              {txType === "transfer" ? (
                <div>
                  <label
                    htmlFor="rec-dest-account"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    To account
                  </label>
                  <select
                    id="rec-dest-account"
                    name="destination_account_id"
                    value={destinationAccountId}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setDestinationAccountId(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="">Select destination account...</option>
                    {accounts
                      .filter(
                        (account: AccountResponse): boolean =>
                          account.id !== selectedAccountId,
                      )
                      .map((account: AccountResponse): ReactElement => (
                        <option key={account.id} value={account.id}>
                          {account.name}
                        </option>
                      ))}
                  </select>
                  {fieldErrors.destination_account_id !== undefined && (
                    <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                      {fieldErrors.destination_account_id}
                    </p>
                  )}
                </div>
              ) : (
                <div>
                  <label
                    htmlFor="rec-category"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Category
                  </label>
                  <select
                    id="rec-category"
                    name="category_id"
                    value={categoryId}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setCategoryId(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="">Select a category...</option>
                    {formCategoryGroups.map(
                      (group: GroupedCategoryOptions): ReactElement => (
                        <optgroup
                          key={group.parent.id}
                          label={group.parent.name}
                        >
                          <option value={group.parent.id}>
                            {group.parent.name}
                          </option>
                          {group.children.map(
                            (child: CategoryResponse): ReactElement => (
                              <option key={child.id} value={child.id}>
                                {group.parent.name} / {child.name}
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
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="rec-frequency"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Frequency
                  </label>
                  <select
                    id="rec-frequency"
                    name="frequency"
                    value={frequency}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setFrequency(event.target.value as RecurrenceFrequency);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="daily">Daily</option>
                    <option value="weekly">Weekly</option>
                    <option value="monthly">Monthly</option>
                    <option value="yearly">Yearly</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="rec-interval"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Every
                  </label>
                  <input
                    id="rec-interval"
                    name="interval"
                    type="number"
                    min={1}
                    max={365}
                    value={intervalValue}
                    onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                      setIntervalValue(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 font-mono text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  />
                  {fieldErrors.interval !== undefined && (
                    <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                      {fieldErrors.interval}
                    </p>
                  )}
                </div>
              </div>

              <div>
                <label
                  htmlFor="rec-start-date"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Start date
                </label>
                <input
                  id="rec-start-date"
                  name="start_date"
                  type="date"
                  disabled={editingRuleId !== null}
                  value={startDate}
                  onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                    setStartDate(event.target.value);
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
                {fieldErrors.start_date !== undefined && (
                  <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                    {fieldErrors.start_date}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="rec-end-date"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  End date{" "}
                  <span className="font-normal text-neutral-500">
                    (optional)
                  </span>
                </label>
                <input
                  id="rec-end-date"
                  name="end_date"
                  type="date"
                  value={endDate}
                  onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                    setEndDate(event.target.value);
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
                {fieldErrors.end_date !== undefined && (
                  <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                    {fieldErrors.end_date}
                  </p>
                )}
              </div>

              {editingRuleId !== null && (
                <div>
                  <label
                    htmlFor="rec-next-run-date"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Next run date{" "}
                    <span className="font-normal text-neutral-500">
                      (optional)
                    </span>
                  </label>
                  <input
                    id="rec-next-run-date"
                    name="next_run_date"
                    type="date"
                    value={nextRunDate}
                    onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                      setNextRunDate(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  />
                  {fieldErrors.next_run_date !== undefined && (
                    <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                      {fieldErrors.next_run_date}
                    </p>
                  )}
                </div>
              )}

              <div className="sm:col-span-2 lg:col-span-3">
                <label
                  htmlFor="rec-notes"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Notes{" "}
                  <span className="font-normal text-neutral-500">
                    (optional)
                  </span>
                </label>
                <input
                  id="rec-notes"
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

              <div className="sm:col-span-2 lg:col-span-3">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                >
                  {isSubmitting
                    ? "Saving..."
                    : editingRuleId !== null
                      ? "Save rule changes"
                      : "Add recurring rule"}
                </button>
              </div>
            </form>
          </section>

          {/* Recurring Rules List */}
          {isLoading ? (
            <LoadingState label="Loading your recurring rules..." />
          ) : loadError !== null ? (
            <ErrorState
              title="Unable to load recurring rules"
              code={loadError.code}
              status={loadError.status}
              message={loadError.message}
              onRetry={reloadWorkspace}
            />
          ) : rules.length === 0 ? (
            <EmptyState
              title="No recurring rules yet"
              description="Create a schedule above for rent, salary, subscriptions, or recurring savings transfers."
            />
          ) : (
            <section aria-label="Recurring rules" className="space-y-3">
              {rules.map((rule: RecurringRuleResponse): ReactElement => {
                const isBusy: boolean = busyRuleId === rule.id;
                const isCompleted: boolean = rule.next_run_date === null;
                const amountPrefix: string =
                  rule.transaction_type === "income"
                    ? "+"
                    : rule.transaction_type === "expense"
                      ? "-"
                      : "";
                const amountColor: string =
                  rule.transaction_type === "income"
                    ? "text-emerald-700 dark:text-emerald-400"
                    : rule.transaction_type === "expense"
                      ? "text-red-700 dark:text-red-400"
                      : "text-neutral-900 dark:text-neutral-100";

                return (
                  <div
                    key={rule.id}
                    className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                            {rule.description}
                          </h3>

                          {rule.is_due && (
                            <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                              Due
                            </span>
                          )}
                          {!rule.is_active && (
                            <span className="rounded bg-neutral-200 px-2 py-0.5 text-[11px] font-medium text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
                              Paused
                            </span>
                          )}
                          {isCompleted && (
                            <span className="rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                              Completed
                            </span>
                          )}
                          {rule.category_name !== null ? (
                            <span className="rounded bg-neutral-100 px-2 py-0.5 text-[11px] text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
                              {rule.category_name}
                            </span>
                          ) : (
                            <span className="rounded bg-neutral-100 px-2 py-0.5 text-[11px] text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                              Transfer
                            </span>
                          )}
                        </div>

                        <p className="text-xs text-neutral-600 dark:text-neutral-400">
                          {rule.transaction_type === "transfer" &&
                          rule.destination_account_name !== null
                            ? `${rule.account_name} → ${rule.destination_account_name}`
                            : rule.account_name}{" "}
                          · {formatScheduleLabel(rule.frequency, rule.interval)}
                          {rule.end_date !== null
                            ? ` · Ends ${rule.end_date}`
                            : ""}
                        </p>

                        <p className="text-xs text-neutral-500 dark:text-neutral-400">
                          {rule.next_run_date !== null ? (
                            <>
                              Next run:{" "}
                              <span className="font-mono font-medium text-neutral-800 dark:text-neutral-200">
                                {rule.next_run_date}
                              </span>
                            </>
                          ) : (
                            "No further runs scheduled"
                          )}
                          {rule.occurrences_count > 0 &&
                            rule.last_occurrence_date !== null && (
                              <>
                                {" "}
                                · {rule.occurrences_count} recorded (last:{" "}
                                {rule.last_occurrence_status} on{" "}
                                {rule.last_occurrence_date})
                              </>
                            )}
                        </p>

                        {rule.notes !== null && (
                          <p className="text-xs text-neutral-500 dark:text-neutral-400">
                            {rule.notes}
                          </p>
                        )}
                      </div>

                      <div className="text-right">
                        <p
                          className={`whitespace-nowrap font-mono text-base font-semibold ${amountColor}`}
                        >
                          {amountPrefix}
                          {formatMoneyDisplay(rule.amount, rule.currency)}
                        </p>
                      </div>
                    </div>

                    <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-neutral-100 pt-3 dark:border-neutral-800">
                      {rule.is_active && !isCompleted && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={(): void => {
                            void handlePostNext(rule);
                          }}
                          className="rounded-md bg-neutral-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-neutral-800 disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                        >
                          Post next
                        </button>
                      )}

                      {!isCompleted && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={(): void => {
                            void handleSkipNext(rule);
                          }}
                          className="rounded border border-neutral-300 px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                        >
                          Skip next
                        </button>
                      )}

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(): void => {
                          startEditing(rule);
                        }}
                        className="rounded border border-neutral-300 px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                      >
                        Edit
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(): void => {
                          void handleToggleActive(rule);
                        }}
                        className="rounded border border-neutral-300 px-2.5 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                      >
                        {rule.is_active ? "Pause" : "Resume"}
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(): void => {
                          void handleDelete(rule);
                        }}
                        className="rounded border border-red-200 px-2.5 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                );
              })}
            </section>
          )}
        </>
      )}
    </div>
  );
}

export default function RecurringPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading your recurring rules...">
      {(user: UserResponse): ReactElement => (
        <RecurringWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
