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
  createAccount,
  deleteAccount,
  extractValidationFieldErrors,
  listAccounts,
  updateAccount,
} from "@/lib/api";
import type { AccountResponse, AccountType, UserResponse } from "@/lib/api";
import {
  formatMoneyDisplay,
  getAmountPlaceholder,
  getTodayIsoDate,
  isNegativeAmount,
} from "@/lib/money";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
}

const ACCOUNT_TYPE_LABELS: Readonly<Record<AccountType, string>> = {
  cash: "Cash",
  bank: "Bank",
  credit_card: "Credit card",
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

interface AccountsWorkspaceProps {
  readonly user: UserResponse;
}

function AccountsWorkspace({ user }: AccountsWorkspaceProps): ReactElement {
  const baseCurrency: string = user.base_currency ?? "EUR";

  const [accounts, setAccounts] = useState<AccountResponse[]>([]);
  const [includeArchived, setIncludeArchived] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<ApiErrorBanner | null>(null);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);

  // Create form state
  const [name, setName] = useState<string>("");
  const [accountType, setAccountType] = useState<AccountType>("bank");
  const [openingBalance, setOpeningBalance] = useState<string>("");
  const [openingDate, setOpeningDate] = useState<string>(getTodayIsoDate);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isCreating, setIsCreating] = useState<boolean>(false);

  // Inline rename state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState<string>("");
  const [busyAccountId, setBusyAccountId] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);

  const fetchAccounts = useCallback(
    (showArchived: boolean, signal: AbortSignal): Promise<void> => {
      return listAccounts({ includeArchived: showArchived, signal })
        .then((items: AccountResponse[]) => {
          if (!signal.aborted) {
            setAccounts(items);
            setLoadError(null);
            setIsLoading(false);
          }
        })
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setLoadError(toBannerError(error, "Unable to load your accounts."));
            setIsLoading(false);
          }
        });
    },
    [],
  );

  useEffect(() => {
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    void fetchAccounts(includeArchived, controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchAccounts, includeArchived]);

  const reloadAccounts = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoading(true);
    setLoadError(null);
    void fetchAccounts(includeArchived, controller.signal);
  }, [fetchAccounts, includeArchived]);

  async function submitCreateAccount(): Promise<void> {
    setActionError(null);
    setFieldErrors({});
    const trimmedName: string = name.trim();
    if (!trimmedName) {
      setFieldErrors({ name: "Account name is required." });
      return;
    }

    setIsCreating(true);
    try {
      const trimmedOpening: string = openingBalance.trim();
      await createAccount({
        name: trimmedName,
        account_type: accountType,
        opening_balance: trimmedOpening || "0",
        opening_balance_date: trimmedOpening ? openingDate || null : null,
      });
      setName("");
      setOpeningBalance("");
      reloadAccounts();
    } catch (error: unknown) {
      if (error instanceof ApiClientError) {
        const extracted: Record<string, string> =
          extractValidationFieldErrors(error);
        if (Object.keys(extracted).length > 0 && extracted.body === undefined) {
          setFieldErrors(extracted);
        } else {
          setActionError(toBannerError(error, "Unable to create account."));
        }
      } else {
        setActionError(toBannerError(error, "Unable to create account."));
      }
    } finally {
      setIsCreating(false);
    }
  }

  function handleCreateSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitCreateAccount();
  }

  async function handleSaveRename(accountId: string): Promise<void> {
    const trimmed: string = editingName.trim();
    if (!trimmed) {
      setActionError({
        code: "validation_error",
        status: 422,
        message: "Account name must not be blank.",
      });
      return;
    }

    setActionError(null);
    setBusyAccountId(accountId);
    try {
      await updateAccount(accountId, { name: trimmed });
      setEditingId(null);
      setEditingName("");
      reloadAccounts();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to rename account."));
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleToggleArchive(account: AccountResponse): Promise<void> {
    setActionError(null);
    setBusyAccountId(account.id);
    try {
      await updateAccount(account.id, { is_archived: !account.is_archived });
      reloadAccounts();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to update account status."));
    } finally {
      setBusyAccountId(null);
    }
  }

  async function handleDelete(account: AccountResponse): Promise<void> {
    setActionError(null);
    setBusyAccountId(account.id);
    try {
      await deleteAccount(account.id);
      reloadAccounts();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete account."));
    } finally {
      setBusyAccountId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            Accounts
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Track cash, bank, and credit card accounts in{" "}
            <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
              {baseCurrency}
            </span>
            . Balances are derived directly from the ledger.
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
          title="Account action failed"
          code={actionError.code}
          status={actionError.status}
          message={actionError.message}
        />
      )}

      {/* Create Account Form */}
      <section
        aria-label="Create account"
        className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          Add money account
        </h2>
        <form
          onSubmit={handleCreateSubmit}
          className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
          noValidate
        >
          <div>
            <label
              htmlFor="account-name"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Name
            </label>
            <input
              id="account-name"
              name="name"
              type="text"
              maxLength={100}
              placeholder="e.g. Main Checking"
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

          <div>
            <label
              htmlFor="account-type"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Type
            </label>
            <select
              id="account-type"
              name="account_type"
              value={accountType}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setAccountType(event.target.value as AccountType);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            >
              <option value="bank">Bank</option>
              <option value="cash">Cash</option>
              <option value="credit_card">Credit card</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="account-opening-balance"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Opening balance ({baseCurrency})
            </label>
            <input
              id="account-opening-balance"
              name="opening_balance"
              type="text"
              inputMode="decimal"
              placeholder={getAmountPlaceholder(baseCurrency)}
              value={openingBalance}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setOpeningBalance(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 font-mono text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
              Use a negative value for existing credit card debt.
            </p>
            {fieldErrors.opening_balance !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.opening_balance}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="account-opening-date"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Opening date
            </label>
            <input
              id="account-opening-date"
              name="opening_balance_date"
              type="date"
              value={openingDate}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setOpeningDate(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
          </div>

          <div className="sm:col-span-2 lg:col-span-4">
            <button
              type="submit"
              disabled={isCreating}
              className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              {isCreating ? "Adding account..." : "Add account"}
            </button>
          </div>
        </form>
      </section>

      {/* Accounts List */}
      {isLoading ? (
        <LoadingState label="Loading your accounts..." />
      ) : loadError !== null ? (
        <ErrorState
          title="Unable to load accounts"
          code={loadError.code}
          status={loadError.status}
          message={loadError.message}
          onRetry={reloadAccounts}
        />
      ) : accounts.length === 0 ? (
        <EmptyState
          title="No accounts yet"
          description="Add your first cash, bank, or credit card account above to start tracking balances and transactions."
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {accounts.map((account: AccountResponse): ReactElement => {
            const isBusy: boolean = busyAccountId === account.id;
            const isEditing: boolean = editingId === account.id;
            const negative: boolean = isNegativeAmount(account.balance);

            return (
              <div
                key={account.id}
                className="flex flex-col justify-between rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    {isEditing ? (
                      <div className="flex flex-1 items-center gap-2">
                        <input
                          type="text"
                          maxLength={100}
                          value={editingName}
                          onChange={(
                            event: ChangeEvent<HTMLInputElement>,
                          ): void => {
                            setEditingName(event.target.value);
                          }}
                          className="block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                        />
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={(): void => {
                            void handleSaveRename(account.id);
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
                          className="rounded-md border border-neutral-300 px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="min-w-0">
                        <h3 className="truncate text-base font-semibold text-neutral-900 dark:text-neutral-100">
                          {account.name}
                        </h3>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-neutral-100 px-2 py-0.5 text-[11px] font-medium text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
                            {ACCOUNT_TYPE_LABELS[account.account_type]}
                          </span>
                          {account.is_archived && (
                            <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                              Archived
                            </span>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  <p
                    className={`mt-4 font-mono text-2xl font-semibold tracking-tight ${
                      negative
                        ? "text-red-700 dark:text-red-400"
                        : "text-neutral-900 dark:text-neutral-100"
                    }`}
                  >
                    {formatMoneyDisplay(account.balance, account.currency)}
                  </p>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-neutral-100 pt-3 dark:border-neutral-800">
                  {!isEditing && (
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={(): void => {
                        setEditingId(account.id);
                        setEditingName(account.name);
                      }}
                      className="rounded-md border border-neutral-300 px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                    >
                      Rename
                    </button>
                  )}

                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={(): void => {
                      void handleToggleArchive(account);
                    }}
                    className="rounded-md border border-neutral-300 px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                  >
                    {account.is_archived ? "Restore" : "Archive"}
                  </button>

                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={(): void => {
                      void handleDelete(account);
                    }}
                    className="rounded-md border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                  >
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function AccountsPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading your accounts...">
      {(user: UserResponse): ReactElement => (
        <AccountsWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
