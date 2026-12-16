"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ChangeEvent, FormEvent, ReactElement } from "react";

import { RequireOnboardedUser } from "@/components/auth/require-onboarded-user";
import { ErrorState, LoadingState } from "@/components/ui/state-primitives";
import {
  ApiClientError,
  downloadFullDataJson,
  downloadTransactionsCsv,
  listAccounts,
  listCategories,
} from "@/lib/api";
import type {
  AccountResponse,
  CategoryResponse,
  CsvExportFilters,
  DownloadedFile,
  TransactionType,
  UserResponse,
} from "@/lib/api";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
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

function triggerFileDownload(file: DownloadedFile): void {
  const objectUrl: string = URL.createObjectURL(file.blob);
  const anchor: HTMLAnchorElement = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = file.filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout((): void => {
    URL.revokeObjectURL(objectUrl);
  }, 1000);
}

interface ExportWorkspaceProps {
  readonly user: UserResponse;
}

function ExportWorkspace({ user }: ExportWorkspaceProps): ReactElement {
  const [accounts, setAccounts] = useState<AccountResponse[]>([]);
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [isLoadingFilters, setIsLoadingFilters] = useState<boolean>(true);
  const [filtersLoadError, setFiltersLoadError] =
    useState<ApiErrorBanner | null>(null);

  // CSV filter state
  const [filterType, setFilterType] = useState<string>("");
  const [filterAccountId, setFilterAccountId] = useState<string>("");
  const [filterCategoryId, setFilterCategoryId] = useState<string>("");
  const [filterDateFrom, setFilterDateFrom] = useState<string>("");
  const [filterDateTo, setFilterDateTo] = useState<string>("");

  // Download feedback state
  const [isDownloadingCsv, setIsDownloadingCsv] = useState<boolean>(false);
  const [csvError, setCsvError] = useState<ApiErrorBanner | null>(null);
  const [csvNotice, setCsvNotice] = useState<string | null>(null);

  const [isDownloadingJson, setIsDownloadingJson] = useState<boolean>(false);
  const [jsonError, setJsonError] = useState<ApiErrorBanner | null>(null);
  const [jsonNotice, setJsonNotice] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);

  const fetchFilterOptions = useCallback(
    (signal: AbortSignal): Promise<void> => {
      return Promise.all([
        listAccounts({ includeArchived: true, signal }),
        listCategories({ includeArchived: true, signal }),
      ])
        .then(
          ([loadedAccounts, loadedCategories]: [
            AccountResponse[],
            CategoryResponse[],
          ]) => {
            if (!signal.aborted) {
              setAccounts(loadedAccounts);
              setCategories(loadedCategories);
              setFiltersLoadError(null);
              setIsLoadingFilters(false);
            }
          },
        )
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setFiltersLoadError(
              toBannerError(
                error,
                "Unable to load account and category filters.",
              ),
            );
            setIsLoadingFilters(false);
          }
        });
    },
    [],
  );

  useEffect(() => {
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    void fetchFilterOptions(controller.signal);
    return (): void => {
      controller.abort();
    };
  }, [fetchFilterOptions]);

  const reloadFilterOptions = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;
    setIsLoadingFilters(true);
    setFiltersLoadError(null);
    void fetchFilterOptions(controller.signal);
  }, [fetchFilterOptions]);

  const hasFilters: boolean =
    Boolean(filterType) ||
    Boolean(filterAccountId) ||
    Boolean(filterCategoryId) ||
    Boolean(filterDateFrom) ||
    Boolean(filterDateTo);

  async function submitCsvExport(): Promise<void> {
    setCsvError(null);
    setCsvNotice(null);

    if (filterDateFrom && filterDateTo && filterDateFrom > filterDateTo) {
      setCsvError({
        code: "validation_error",
        status: 422,
        message: "Start date must be on or before end date.",
      });
      return;
    }

    const filters: CsvExportFilters = {
      ...(filterType
        ? { transaction_type: filterType as TransactionType }
        : {}),
      ...(filterAccountId ? { account_id: filterAccountId } : {}),
      ...(filterCategoryId ? { category_id: filterCategoryId } : {}),
      ...(filterDateFrom ? { date_from: filterDateFrom } : {}),
      ...(filterDateTo ? { date_to: filterDateTo } : {}),
    };

    setIsDownloadingCsv(true);
    try {
      const file: DownloadedFile = await downloadTransactionsCsv(filters);
      triggerFileDownload(file);
      setCsvNotice(`Downloaded ${file.filename}.`);
    } catch (error: unknown) {
      setCsvError(
        toBannerError(error, "Unable to export transactions as CSV."),
      );
    } finally {
      setIsDownloadingCsv(false);
    }
  }

  function handleCsvSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitCsvExport();
  }

  async function handleJsonExport(): Promise<void> {
    setJsonError(null);
    setJsonNotice(null);
    setIsDownloadingJson(true);

    try {
      const file: DownloadedFile = await downloadFullDataJson();
      triggerFileDownload(file);
      setJsonNotice(`Downloaded ${file.filename}.`);
    } catch (error: unknown) {
      setJsonError(
        toBannerError(error, "Unable to export your full data as JSON."),
      );
    } finally {
      setIsDownloadingJson(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Data Export
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Download your financial records for{" "}
          <span className="font-medium text-neutral-900 dark:text-neutral-100">
            {user.email}
          </span>{" "}
          at any time in open, portable formats.
        </p>
      </div>

      {/* Transactions CSV Export */}
      <section
        aria-label="Export transactions as CSV"
        className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <div>
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Transactions (CSV)
          </h2>
          <p className="mt-1 text-xs text-neutral-600 dark:text-neutral-400">
            Export active income, expense, and transfer transactions as RFC 4180
            CSV ready for spreadsheets. Split transactions emit one row per
            split allocation so category totals stay exact. Reversed entries and
            opening balances are excluded, and text fields are protected against
            spreadsheet formula injection.
          </p>
        </div>

        {csvError !== null && (
          <div className="mt-4">
            <ErrorState
              title="CSV export failed"
              code={csvError.code}
              status={csvError.status}
              message={csvError.message}
            />
          </div>
        )}

        {csvNotice !== null && (
          <div
            role="status"
            className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
          >
            {csvNotice}
          </div>
        )}

        <form onSubmit={handleCsvSubmit} className="mt-4 space-y-4" noValidate>
          {isLoadingFilters ? (
            <LoadingState compact label="Loading filter options..." />
          ) : filtersLoadError !== null ? (
            <ErrorState
              compact
              code={filtersLoadError.code}
              status={filtersLoadError.status}
              message={filtersLoadError.message}
              onRetry={reloadFilterOptions}
            />
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div>
                <label
                  htmlFor="export-type"
                  className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                >
                  Type
                </label>
                <select
                  id="export-type"
                  value={filterType}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    setFilterType(event.target.value);
                  }}
                  className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  <option value="">All types</option>
                  <option value="expense">Expenses</option>
                  <option value="income">Income</option>
                  <option value="transfer">Transfers</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="export-account"
                  className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                >
                  Account
                </label>
                <select
                  id="export-account"
                  value={filterAccountId}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    setFilterAccountId(event.target.value);
                  }}
                  className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  <option value="">All accounts</option>
                  {accounts.map((account: AccountResponse): ReactElement => (
                    <option key={account.id} value={account.id}>
                      {account.name}
                      {account.is_archived ? " (Archived)" : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="export-category"
                  className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                >
                  Category
                </label>
                <select
                  id="export-category"
                  value={filterCategoryId}
                  onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                    setFilterCategoryId(event.target.value);
                  }}
                  className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                >
                  <option value="">All categories</option>
                  {categories.map(
                    (category: CategoryResponse): ReactElement => (
                      <option key={category.id} value={category.id}>
                        {category.parent_id !== null ? "└ " : ""}
                        {category.name}
                        {category.is_archived ? " (Archived)" : ""}
                      </option>
                    ),
                  )}
                </select>
              </div>

              <div>
                <label
                  htmlFor="export-date-from"
                  className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                >
                  From date
                </label>
                <input
                  id="export-date-from"
                  type="date"
                  value={filterDateFrom}
                  onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                    setFilterDateFrom(event.target.value);
                  }}
                  className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
              </div>

              <div>
                <label
                  htmlFor="export-date-to"
                  className="block text-[11px] font-medium text-neutral-600 dark:text-neutral-400"
                >
                  To date
                </label>
                <input
                  id="export-date-to"
                  type="date"
                  value={filterDateTo}
                  onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                    setFilterDateTo(event.target.value);
                  }}
                  className="mt-1 block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                />
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={isDownloadingCsv}
              className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              {isDownloadingCsv
                ? "Preparing CSV..."
                : "Download transactions CSV"}
            </button>

            {hasFilters && (
              <button
                type="button"
                onClick={(): void => {
                  setFilterType("");
                  setFilterAccountId("");
                  setFilterCategoryId("");
                  setFilterDateFrom("");
                  setFilterDateTo("");
                  setCsvError(null);
                }}
                className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
              >
                Clear filters
              </button>
            )}
          </div>
        </form>
      </section>

      {/* Full Account Data JSON Export */}
      <section
        aria-label="Export full account data as JSON"
        className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
      >
        <div>
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            Full Account Data (JSON)
          </h2>
          <p className="mt-1 text-xs text-neutral-600 dark:text-neutral-400">
            Download a complete structured snapshot of your profile, active and
            archived accounts with derived balances, categories, monthly
            budgets, recurring rules, savings goals, transaction attachment
            metadata, active transactions, and the full immutable double-entry
            ledger (including opening balances and reversals). Password hashes,
            session tokens, and raw attachment binaries are never included.
          </p>
        </div>

        {jsonError !== null && (
          <div className="mt-4">
            <ErrorState
              title="JSON export failed"
              code={jsonError.code}
              status={jsonError.status}
              message={jsonError.message}
            />
          </div>
        )}

        {jsonNotice !== null && (
          <div
            role="status"
            className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
          >
            {jsonNotice}
          </div>
        )}

        <div className="mt-4">
          <button
            type="button"
            disabled={isDownloadingJson}
            onClick={(): void => {
              void handleJsonExport();
            }}
            className="rounded-md border border-neutral-300 bg-white px-4 py-2 text-xs font-medium text-neutral-900 transition-colors hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:hover:bg-neutral-800"
          >
            {isDownloadingJson ? "Preparing JSON..." : "Download full JSON"}
          </button>
        </div>
      </section>
    </div>
  );
}

export default function ExportPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading export tools...">
      {(user: UserResponse): ReactElement => (
        <ExportWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
