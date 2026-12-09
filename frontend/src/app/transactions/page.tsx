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
  createTransaction,
  deleteTransaction,
  extractValidationFieldErrors,
  listAccounts,
  listCategories,
  listTransactions,
  updateTransaction,
} from "@/lib/api";
import type {
  AccountResponse,
  CategoryKind,
  CategoryResponse,
  TransactionListFilters,
  TransactionPayload,
  TransactionResponse,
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
    const list: CategoryResponse[] | undefined = childrenByParent.get(
      category.parent_id,
    );
    if (list !== undefined) {
      list.push(category);
    } else {
      childrenByParent.set(category.parent_id, [category]);
    }
  }

  return parents.map((parent: CategoryResponse): GroupedCategoryOptions => ({
    parent,
    children: childrenByParent.get(parent.id) ?? [],
  }));
}

interface TransactionsWorkspaceProps {
  readonly user: UserResponse;
}

function TransactionsWorkspace({
  user,
}: TransactionsWorkspaceProps): ReactElement {
  const baseCurrency: string = user.base_currency ?? "EUR";

  const [accounts, setAccounts] = useState<AccountResponse[]>([]);
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [transactions, setTransactions] = useState<TransactionResponse[]>([]);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);

  const [filterType, setFilterType] = useState<string>("");
  const [filterAccountId, setFilterAccountId] = useState<string>("");
  const [filterCategoryId, setFilterCategoryId] = useState<string>("");
  const [filterDateFrom, setFilterDateFrom] = useState<string>("");
  const [filterDateTo, setFilterDateTo] = useState<string>("");

  const [editingTxId, setEditingTxId] = useState<string | null>(null);
  const [txType, setTxType] = useState<TransactionType>("expense");
  const [txDate, setTxDate] = useState<string>(getTodayIsoDate);
  const [amount, setAmount] = useState<string>("");
  const [description, setDescription] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [accountId, setAccountId] = useState<string>("");
  const [destinationAccountId, setDestinationAccountId] = useState<string>("");
  const [categoryId, setCategoryId] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);

  const activeFilters: TransactionListFilters = useMemo(
    () => ({
      ...(filterType
        ? { transaction_type: filterType as TransactionType }
        : {}),
      ...(filterAccountId ? { account_id: filterAccountId } : {}),
      ...(filterCategoryId ? { category_id: filterCategoryId } : {}),
      ...(filterDateFrom ? { date_from: filterDateFrom } : {}),
      ...(filterDateTo ? { date_to: filterDateTo } : {}),
      limit: 100,
    }),
    [
      filterAccountId,
      filterCategoryId,
      filterDateFrom,
      filterDateTo,
      filterType,
    ],
  );

  const fetchWorkspaceData = useCallback(
    (filters: TransactionListFilters, signal: AbortSignal): Promise<void> => {
      return Promise.all([
        listAccounts({ includeArchived: false, signal }),
        listCategories({ includeArchived: false, signal }),
        listTransactions(filters, signal),
      ])
        .then(
          ([loadedAccounts, loadedCategories, loadedTransactions]: [
            AccountResponse[],
            CategoryResponse[],
            TransactionResponse[],
          ]) => {
            if (!signal.aborted) {
              setAccounts(loadedAccounts);
              setCategories(loadedCategories);
              setTransactions(loadedTransactions);
              setLoadError(null);
              setIsLoading(false);
            }
          },
        )
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(
              toBannerError(error, "Unable to load transactions data."),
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
    void fetchWorkspaceData(activeFilters, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [activeFilters, fetchWorkspaceData]);

  const reloadWorkspace = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchWorkspaceData(activeFilters, controller.signal);
  }, [activeFilters, fetchWorkspaceData]);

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
    setEditingTxId(null);
    setTxType("expense");
    setTxDate(getTodayIsoDate());
    setAmount("");
    setDescription("");
    setNotes("");
    setAccountId("");
    setDestinationAccountId("");
    setCategoryId("");
    setFieldErrors({});
  }, []);

  function startEditing(tx: TransactionResponse): void {
    setActionError(null);
    setFieldErrors({});
    setEditingTxId(tx.id);
    setTxType(tx.transaction_type);
    setTxDate(tx.transaction_date);
    setAmount(tx.amount);
    setDescription(tx.description);
    setNotes(tx.notes ?? "");
    setAccountId(tx.account_id);
    setDestinationAccountId(tx.destination_account_id ?? "");
    setCategoryId(tx.category_id ?? "");
  }

  async function submitTransactionForm(): Promise<void> {
    setActionError(null);
    const localErrors: Record<string, string> = {};

    const trimmedAmount: string = amount.trim();
    const trimmedDescription: string = description.trim();
    const firstAccount: AccountResponse | undefined = accounts[0];
    const resolvedAccountId: string = accountId || (firstAccount?.id ?? "");

    if (!trimmedAmount) {
      localErrors.amount = "Amount is required.";
    }
    if (!trimmedDescription) {
      localErrors.description = "Description is required.";
    }
    if (!resolvedAccountId) {
      localErrors.account_id = "Please select an account.";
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

    const payload: TransactionPayload = {
      transaction_type: txType,
      transaction_date: txDate,
      amount: trimmedAmount,
      description: trimmedDescription,
      notes: notes.trim() || null,
      account_id: resolvedAccountId,
      destination_account_id:
        txType === "transfer" ? destinationAccountId : null,
      category_id: txType === "transfer" ? null : categoryId,
    };

    try {
      if (editingTxId !== null) {
        await updateTransaction(editingTxId, payload);
      } else {
        await createTransaction(payload);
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
          setActionError(toBannerError(error, "Unable to save transaction."));
        }
      } else {
        setActionError(toBannerError(error, "Unable to save transaction."));
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleFormSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitTransactionForm();
  }

  async function handleDelete(transactionId: string): Promise<void> {
    setActionError(null);
    setDeletingId(transactionId);
    try {
      await deleteTransaction(transactionId);
      if (editingTxId === transactionId) {
        resetForm();
      }
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete transaction."));
    } finally {
      setDeletingId(null);
    }
  }

  const hasFilters: boolean =
    Boolean(filterType) ||
    Boolean(filterAccountId) ||
    Boolean(filterCategoryId) ||
    Boolean(filterDateFrom) ||
    Boolean(filterDateTo);

  const selectedAccountId: string = accountId || (accounts[0]?.id ?? "");

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Transactions
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Record income, expenses, and transfers. Edits and deletions preserve
          ledger auditability via automatic reversals.
        </p>
      </div>

      {actionError !== null && (
        <ErrorState
          title="Transaction action failed"
          code={actionError.code}
          status={actionError.status}
          message={actionError.message}
        />
      )}

      {!isLoading && loadError === null && accounts.length === 0 ? (
        <EmptyState
          title="Create an account first"
          description="You need at least one active money account before recording transactions."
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
          {/* Create / Edit Transaction Form */}
          <section
            aria-label={
              editingTxId !== null ? "Edit transaction" : "Record transaction"
            }
            className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                {editingTxId !== null
                  ? "Edit transaction (posts reversal + replacement)"
                  : "Record transaction"}
              </h2>
              {editingTxId !== null && (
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
                  htmlFor="tx-type"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Type
                </label>
                <select
                  id="tx-type"
                  name="transaction_type"
                  value={txType}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    const nextType: TransactionType = event.target
                      .value as TransactionType;
                    setTxType(nextType);
                    setCategoryId("");
                    setDestinationAccountId("");
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  <option value="expense">Expense</option>
                  <option value="income">Income</option>
                  <option value="transfer">Transfer</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="tx-date"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Date
                </label>
                <input
                  id="tx-date"
                  name="transaction_date"
                  type="date"
                  required
                  value={txDate}
                  onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                    setTxDate(event.target.value);
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
                {fieldErrors.transaction_date !== undefined && (
                  <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                    {fieldErrors.transaction_date}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="tx-amount"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Amount ({baseCurrency})
                </label>
                <input
                  id="tx-amount"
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
                  htmlFor="tx-account"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  {txType === "transfer" ? "From account" : "Account"}
                </label>
                <select
                  id="tx-account"
                  name="account_id"
                  value={selectedAccountId}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    setAccountId(event.target.value);
                  }}
                  className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  {accounts.map((account: AccountResponse): ReactElement => (
                    <option key={account.id} value={account.id}>
                      {account.name} (
                      {formatMoneyDisplay(account.balance, account.currency)})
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
                    htmlFor="tx-destination-account"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    To account
                  </label>
                  <select
                    id="tx-destination-account"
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
                          {account.name} (
                          {formatMoneyDisplay(
                            account.balance,
                            account.currency,
                          )}
                          )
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
                    htmlFor="tx-category"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Category
                  </label>
                  <select
                    id="tx-category"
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

              <div>
                <label
                  htmlFor="tx-description"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Description
                </label>
                <input
                  id="tx-description"
                  name="description"
                  type="text"
                  maxLength={200}
                  placeholder="e.g. Weekly groceries"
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

              <div className="sm:col-span-2 lg:col-span-3">
                <label
                  htmlFor="tx-notes"
                  className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                >
                  Notes{" "}
                  <span className="font-normal text-neutral-500">
                    (optional)
                  </span>
                </label>
                <input
                  id="tx-notes"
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

              <div className="flex items-center gap-2 sm:col-span-2 lg:col-span-3">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                >
                  {isSubmitting
                    ? "Saving..."
                    : editingTxId !== null
                      ? "Save changes"
                      : "Add transaction"}
                </button>
              </div>
            </form>
          </section>

          {/* Filters */}
          <section
            aria-label="Filter transactions"
            className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <select
                aria-label="Filter by type"
                value={filterType}
                onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                  setIsLoading(true);
                  setFilterType(event.target.value);
                }}
                className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
              >
                <option value="">All types</option>
                <option value="expense">Expenses</option>
                <option value="income">Income</option>
                <option value="transfer">Transfers</option>
              </select>

              <select
                aria-label="Filter by account"
                value={filterAccountId}
                onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                  setIsLoading(true);
                  setFilterAccountId(event.target.value);
                }}
                className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
              >
                <option value="">All accounts</option>
                {accounts.map((account: AccountResponse): ReactElement => (
                  <option key={account.id} value={account.id}>
                    {account.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by category"
                value={filterCategoryId}
                onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                  setIsLoading(true);
                  setFilterCategoryId(event.target.value);
                }}
                className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
              >
                <option value="">All categories</option>
                {categories.map((category: CategoryResponse): ReactElement => (
                  <option key={category.id} value={category.id}>
                    {category.parent_id !== null ? "└ " : ""}
                    {category.name}
                  </option>
                ))}
              </select>

              <input
                aria-label="Filter from date"
                type="date"
                value={filterDateFrom}
                onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                  setIsLoading(true);
                  setFilterDateFrom(event.target.value);
                }}
                className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
              />

              <input
                aria-label="Filter to date"
                type="date"
                value={filterDateTo}
                onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                  setIsLoading(true);
                  setFilterDateTo(event.target.value);
                }}
                className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
              />
            </div>

            {hasFilters && (
              <div className="mt-3 flex justify-end">
                <button
                  type="button"
                  onClick={(): void => {
                    setIsLoading(true);
                    setFilterType("");
                    setFilterAccountId("");
                    setFilterCategoryId("");
                    setFilterDateFrom("");
                    setFilterDateTo("");
                  }}
                  className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
                >
                  Clear filters
                </button>
              </div>
            )}
          </section>

          {/* Transactions List */}
          {isLoading ? (
            <LoadingState label="Loading your transactions..." />
          ) : loadError !== null ? (
            <ErrorState
              title="Unable to load transactions"
              code={loadError.code}
              status={loadError.status}
              message={loadError.message}
              onRetry={reloadWorkspace}
            />
          ) : transactions.length === 0 ? (
            <EmptyState
              title={
                hasFilters
                  ? "No matching transactions"
                  : "No transactions recorded yet"
              }
              description={
                hasFilters
                  ? "Try adjusting or clearing your filters to see more entries."
                  : "Use the form above to record your first income, expense, or transfer."
              }
            />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-900">
              <table className="min-w-full divide-y divide-neutral-200 text-left text-sm dark:divide-neutral-800">
                <thead className="bg-neutral-50 text-xs font-medium uppercase tracking-wide text-neutral-500 dark:bg-neutral-950/60 dark:text-neutral-400">
                  <tr>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Description</th>
                    <th className="px-4 py-3">Account</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3 text-right">Amount</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800">
                  {transactions.map((tx: TransactionResponse): ReactElement => {
                    const isDeleting: boolean = deletingId === tx.id;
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
                        <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-neutral-600 dark:text-neutral-400">
                          {tx.transaction_date}
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-medium text-neutral-900 dark:text-neutral-100">
                            {tx.description}
                          </div>
                          {tx.notes !== null && (
                            <div className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                              {tx.notes}
                            </div>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-xs text-neutral-700 dark:text-neutral-300">
                          {tx.transaction_type === "transfer" &&
                          tx.destination_account_name !== null
                            ? `${tx.account_name} → ${tx.destination_account_name}`
                            : tx.account_name}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-xs">
                          {tx.category_name !== null ? (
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
                          className={`whitespace-nowrap px-4 py-3 text-right font-mono text-xs font-semibold ${amountColor}`}
                        >
                          {amountPrefix}
                          {formatMoneyDisplay(tx.amount, tx.currency)}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={isDeleting}
                              onClick={(): void => {
                                startEditing(tx);
                              }}
                              className="rounded border border-neutral-300 px-2 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              disabled={isDeleting}
                              onClick={(): void => {
                                void handleDelete(tx.id);
                              }}
                              className="rounded border border-red-200 px-2 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                            >
                              {isDeleting ? "Deleting..." : "Delete"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function TransactionsPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading your transactions...">
      {(user: UserResponse): ReactElement => (
        <TransactionsWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
