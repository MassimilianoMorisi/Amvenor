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
  commitCsvImport,
  listAccounts,
  listCategories,
  previewCsvImport,
} from "@/lib/api";
import type {
  AccountResponse,
  CategoryKind,
  CategoryResponse,
  CsvAmountMode,
  CsvColumnMapping,
  CsvCommitResponse,
  CsvCommitRowInput,
  CsvDateFormat,
  CsvDecimalSeparator,
  CsvImportOptions,
  CsvPreviewResponse,
  CsvPreviewRow,
  CsvPreviewRowStatus,
  UserResponse,
} from "@/lib/api";
import { formatMoneyDisplay } from "@/lib/money";

interface ApiErrorBanner {
  readonly code: string;
  readonly status: number;
  readonly message: string;
}

interface GroupedCategoryOptions {
  readonly parent: CategoryResponse;
  readonly children: readonly CategoryResponse[];
}

type RowStatusFilter = "all" | CsvPreviewRowStatus;

const MAX_FILE_BYTES = 2 * 1024 * 1024;
const CATEGORY_REQUIRED_ERROR_PREFIX = "Category is required";

const STATUS_BADGE_STYLES: Readonly<
  Record<
    CsvPreviewRowStatus,
    { readonly label: string; readonly className: string }
  >
> = {
  ready: {
    label: "Ready",
    className:
      "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300",
  },
  duplicate: {
    label: "Duplicate",
    className:
      "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
  },
  skipped: {
    label: "Skipped",
    className:
      "bg-neutral-100 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-400",
  },
  error: {
    label: "Error",
    className: "bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300",
  },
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

function formatDelimiterLabel(delimiter: string): string {
  if (delimiter === ",") {
    return "Comma (,)";
  }
  if (delimiter === ";") {
    return "Semicolon (;)";
  }
  if (delimiter === "\t") {
    return "Tab (\\t)";
  }
  return delimiter;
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

function getBlockingParseErrors(row: CsvPreviewRow): readonly string[] {
  return row.errors.filter(
    (message: string): boolean =>
      !message.startsWith(CATEGORY_REQUIRED_ERROR_PREFIX),
  );
}

function isRowStructurallyValid(row: CsvPreviewRow): boolean {
  return (
    (row.transaction_type === "income" || row.transaction_type === "expense") &&
    row.transaction_date !== null &&
    row.amount !== null &&
    row.description !== null &&
    getBlockingParseErrors(row).length === 0
  );
}

interface ImportWorkspaceProps {
  readonly user: UserResponse;
}

function ImportWorkspace({ user }: ImportWorkspaceProps): ReactElement {
  const baseCurrency: string = user.base_currency ?? "EUR";

  // Reference data
  const [accounts, setAccounts] = useState<AccountResponse[]>([]);
  const [categories, setCategories] = useState<CategoryResponse[]>([]);
  const [isLoadingRefs, setIsLoadingRefs] = useState<boolean>(true);
  const [refsLoadError, setRefsLoadError] = useState<ApiErrorBanner | null>(
    null,
  );

  // Step 1: file & parsing options
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [accountId, setAccountId] = useState<string>("");
  const [delimiterOverride, setDelimiterOverride] = useState<string>("");
  const [dateFormatOverride, setDateFormatOverride] = useState<string>("");
  const [decimalSeparator, setDecimalSeparator] =
    useState<CsvDecimalSeparator>(".");
  const [defaultExpenseCategoryId, setDefaultExpenseCategoryId] =
    useState<string>("");
  const [defaultIncomeCategoryId, setDefaultIncomeCategoryId] =
    useState<string>("");

  // Step 2: column mapping state
  const [mapDateColumn, setMapDateColumn] = useState<string>("");
  const [mapDescriptionColumn, setMapDescriptionColumn] = useState<string>("");
  const [mapAmountMode, setMapAmountMode] = useState<CsvAmountMode>("signed");
  const [mapAmountColumn, setMapAmountColumn] = useState<string>("");
  const [mapDebitColumn, setMapDebitColumn] = useState<string>("");
  const [mapCreditColumn, setMapCreditColumn] = useState<string>("");
  const [mapTypeColumn, setMapTypeColumn] = useState<string>("");
  const [mapCategoryColumn, setMapCategoryColumn] = useState<string>("");
  const [mapNotesColumn, setMapNotesColumn] = useState<string>("");
  const [mapInvertSign, setMapInvertSign] = useState<boolean>(false);

  // Step 3: preview & interactive selection/categorization
  const [preview, setPreview] = useState<CsvPreviewResponse | null>(null);
  const [selectedRowNumbers, setSelectedRowNumbers] = useState<
    ReadonlySet<number>
  >(() => new Set());
  const [categoryOverrides, setCategoryOverrides] = useState<
    Readonly<Record<number, string>>
  >({});
  const [statusFilter, setStatusFilter] = useState<RowStatusFilter>("all");
  const [skipDuplicatesOnCommit, setSkipDuplicatesOnCommit] =
    useState<boolean>(true);

  // Operation state
  const [isPreviewing, setIsPreviewing] = useState<boolean>(false);
  const [isCommitting, setIsCommitting] = useState<boolean>(false);
  const [actionError, setActionError] = useState<ApiErrorBanner | null>(null);
  const [commitResult, setCommitResult] = useState<CsvCommitResponse | null>(
    null,
  );

  const refsControllerRef = useRef<AbortController | null>(null);
  const previewControllerRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const fetchReferenceData = useCallback(
    (signal: AbortSignal): Promise<void> => {
      return Promise.all([
        listAccounts({ includeArchived: false, signal }),
        listCategories({ includeArchived: false, signal }),
      ])
        .then(
          ([loadedAccounts, loadedCategories]: [
            AccountResponse[],
            CategoryResponse[],
          ]) => {
            if (!signal.aborted) {
              setAccounts(loadedAccounts);
              setCategories(loadedCategories);
              setRefsLoadError(null);
              setIsLoadingRefs(false);
            }
          },
        )
        .catch((error: unknown) => {
          if (!isAbortError(error) && !signal.aborted) {
            setRefsLoadError(
              toBannerError(
                error,
                "Unable to load your accounts and categories.",
              ),
            );
            setIsLoadingRefs(false);
          }
        });
    },
    [],
  );

  useEffect(() => {
    const controller: AbortController = new AbortController();
    refsControllerRef.current = controller;
    void fetchReferenceData(controller.signal);
    return (): void => {
      controller.abort();
      previewControllerRef.current?.abort();
    };
  }, [fetchReferenceData]);

  const reloadReferenceData = useCallback((): void => {
    refsControllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    refsControllerRef.current = controller;
    setIsLoadingRefs(true);
    setRefsLoadError(null);
    void fetchReferenceData(controller.signal);
  }, [fetchReferenceData]);

  const effectiveAccountId: string = accountId || (accounts[0]?.id ?? "");

  const groupedExpenseCategories = useMemo(
    () => groupActiveCategories(categories, "expense"),
    [categories],
  );
  const groupedIncomeCategories = useMemo(
    () => groupActiveCategories(categories, "income"),
    [categories],
  );

  const hydrateMappingFields = useCallback(
    (mapping: CsvColumnMapping | null): void => {
      if (mapping === null) {
        setMapDateColumn("");
        setMapDescriptionColumn("");
        setMapAmountMode("signed");
        setMapAmountColumn("");
        setMapDebitColumn("");
        setMapCreditColumn("");
        setMapTypeColumn("");
        setMapCategoryColumn("");
        setMapNotesColumn("");
        setMapInvertSign(false);
        return;
      }
      setMapDateColumn(mapping.date_column);
      setMapDescriptionColumn(mapping.description_column);
      setMapAmountMode(mapping.amount_mode);
      setMapAmountColumn(mapping.amount_column ?? "");
      setMapDebitColumn(mapping.debit_column ?? "");
      setMapCreditColumn(mapping.credit_column ?? "");
      setMapTypeColumn(mapping.type_column ?? "");
      setMapCategoryColumn(mapping.category_column ?? "");
      setMapNotesColumn(mapping.notes_column ?? "");
      setMapInvertSign(Boolean(mapping.invert_sign));
    },
    [],
  );

  const runPreview = useCallback(
    async (
      file: File,
      options: CsvImportOptions,
      syncMappingFromResponse: boolean,
    ): Promise<void> => {
      previewControllerRef.current?.abort();
      const controller: AbortController = new AbortController();
      previewControllerRef.current = controller;

      setActionError(null);
      setCommitResult(null);
      setIsPreviewing(true);

      try {
        const result: CsvPreviewResponse = await previewCsvImport(
          file,
          options,
          controller.signal,
        );
        if (controller.signal.aborted) {
          return;
        }
        setPreview(result);
        setCategoryOverrides({});
        setStatusFilter("all");
        setSelectedRowNumbers(
          new Set(
            result.rows
              .filter((row: CsvPreviewRow): boolean => row.selected)
              .map((row: CsvPreviewRow): number => row.row_number),
          ),
        );
        if (syncMappingFromResponse) {
          hydrateMappingFields(
            result.applied_mapping ?? result.suggested_mapping,
          );
        }
      } catch (error: unknown) {
        if (!isAbortError(error) && !controller.signal.aborted) {
          setActionError(toBannerError(error, "Unable to preview CSV file."));
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsPreviewing(false);
        }
      }
    },
    [hydrateMappingFields],
  );

  function buildExplicitMapping(): CsvColumnMapping | null {
    if (!mapDateColumn || !mapDescriptionColumn) {
      return null;
    }
    if (mapAmountMode === "signed") {
      if (!mapAmountColumn) {
        return null;
      }
      return {
        date_column: mapDateColumn,
        description_column: mapDescriptionColumn,
        amount_mode: "signed",
        amount_column: mapAmountColumn,
        category_column: mapCategoryColumn || null,
        notes_column: mapNotesColumn || null,
        invert_sign: mapInvertSign,
      };
    }
    if (mapAmountMode === "debit_credit") {
      if (!mapDebitColumn || !mapCreditColumn) {
        return null;
      }
      return {
        date_column: mapDateColumn,
        description_column: mapDescriptionColumn,
        amount_mode: "debit_credit",
        debit_column: mapDebitColumn,
        credit_column: mapCreditColumn,
        category_column: mapCategoryColumn || null,
        notes_column: mapNotesColumn || null,
        invert_sign: false,
      };
    }
    if (!mapTypeColumn || !mapAmountColumn) {
      return null;
    }
    return {
      date_column: mapDateColumn,
      description_column: mapDescriptionColumn,
      amount_mode: "type_column",
      type_column: mapTypeColumn,
      amount_column: mapAmountColumn,
      category_column: mapCategoryColumn || null,
      notes_column: mapNotesColumn || null,
      invert_sign: false,
    };
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>): void {
    const file: File | undefined = event.target.files?.[0];
    setActionError(null);
    setCommitResult(null);

    if (file === undefined) {
      setSelectedFile(null);
      setPreview(null);
      setSelectedRowNumbers(new Set());
      setCategoryOverrides({});
      hydrateMappingFields(null);
      return;
    }

    if (file.size > MAX_FILE_BYTES) {
      setActionError({
        code: "file_too_large",
        status: 413,
        message: "CSV file exceeds the 2 MiB size limit.",
      });
      setSelectedFile(null);
      setPreview(null);
      return;
    }

    setSelectedFile(file);
    const initialOptions: CsvImportOptions = {
      ...(effectiveAccountId ? { account_id: effectiveAccountId } : {}),
      ...(delimiterOverride ? { delimiter: delimiterOverride } : {}),
      ...(dateFormatOverride
        ? { date_format: dateFormatOverride as CsvDateFormat }
        : {}),
      decimal_separator: decimalSeparator,
      ...(defaultExpenseCategoryId
        ? { default_expense_category_id: defaultExpenseCategoryId }
        : {}),
      ...(defaultIncomeCategoryId
        ? { default_income_category_id: defaultIncomeCategoryId }
        : {}),
    };
    void runPreview(file, initialOptions, true);
  }

  function handleRefreshPreview(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    if (selectedFile === null) {
      setActionError({
        code: "validation_error",
        status: 422,
        message: "Select a CSV file first.",
      });
      return;
    }

    const explicitMapping: CsvColumnMapping | null = buildExplicitMapping();
    if (preview !== null && explicitMapping === null) {
      setActionError({
        code: "validation_error",
        status: 422,
        message:
          "Complete all required column mappings (Date, Description, and Amount columns) before re-validating.",
      });
      return;
    }

    const options: CsvImportOptions = {
      ...(effectiveAccountId ? { account_id: effectiveAccountId } : {}),
      ...(delimiterOverride ? { delimiter: delimiterOverride } : {}),
      ...(dateFormatOverride
        ? { date_format: dateFormatOverride as CsvDateFormat }
        : {}),
      decimal_separator: decimalSeparator,
      ...(explicitMapping !== null ? { mapping: explicitMapping } : {}),
      ...(defaultExpenseCategoryId
        ? { default_expense_category_id: defaultExpenseCategoryId }
        : {}),
      ...(defaultIncomeCategoryId
        ? { default_income_category_id: defaultIncomeCategoryId }
        : {}),
    };
    void runPreview(selectedFile, options, explicitMapping === null);
  }

  function handleResetImport(): void {
    previewControllerRef.current?.abort();
    setSelectedFile(null);
    setPreview(null);
    setSelectedRowNumbers(new Set());
    setCategoryOverrides({});
    setCommitResult(null);
    setActionError(null);
    setStatusFilter("all");
    hydrateMappingFields(null);
    if (fileInputRef.current !== null) {
      fileInputRef.current.value = "";
    }
  }

  const getEffectiveCategoryId = useCallback(
    (row: CsvPreviewRow): string => {
      return categoryOverrides[row.row_number] ?? row.category_id ?? "";
    },
    [categoryOverrides],
  );

  const getEffectiveRowStatus = useCallback(
    (row: CsvPreviewRow): CsvPreviewRowStatus => {
      if (row.status === "skipped") {
        return "skipped";
      }
      if (!isRowStructurallyValid(row)) {
        return "error";
      }
      const catId: string = getEffectiveCategoryId(row);
      if (!catId) {
        return "error";
      }
      return row.status === "duplicate" ? "duplicate" : "ready";
    },
    [getEffectiveCategoryId],
  );

  function handleCategoryOverride(
    row: CsvPreviewRow,
    nextCategoryId: string,
  ): void {
    setCategoryOverrides((prev: Readonly<Record<number, string>>) => ({
      ...prev,
      [row.row_number]: nextCategoryId,
    }));

    if (nextCategoryId && isRowStructurallyValid(row)) {
      if (row.status !== "duplicate") {
        setSelectedRowNumbers((prev: ReadonlySet<number>): Set<number> => {
          const next: Set<number> = new Set(prev);
          next.add(row.row_number);
          return next;
        });
      }
    } else {
      setSelectedRowNumbers((prev: ReadonlySet<number>): Set<number> => {
        if (!prev.has(row.row_number)) {
          return new Set(prev);
        }
        const next: Set<number> = new Set(prev);
        next.delete(row.row_number);
        return next;
      });
    }
  }

  function handleToggleRowSelection(rowNumber: number, checked: boolean): void {
    setSelectedRowNumbers((prev: ReadonlySet<number>): Set<number> => {
      const next: Set<number> = new Set(prev);
      if (checked) {
        next.add(rowNumber);
      } else {
        next.delete(rowNumber);
      }
      return next;
    });
  }

  function handleSelectAllReady(): void {
    if (preview === null) {
      return;
    }
    const next: Set<number> = new Set();
    for (const row of preview.rows) {
      if (getEffectiveRowStatus(row) === "ready") {
        next.add(row.row_number);
      }
    }
    setSelectedRowNumbers(next);
  }

  function handleDeselectAll(): void {
    setSelectedRowNumbers(new Set());
  }

  const effectiveCounts = useMemo(() => {
    if (preview === null) {
      return {
        total: 0,
        ready: 0,
        duplicate: 0,
        skipped: 0,
        error: 0,
        selected: 0,
        selectedDuplicates: 0,
      };
    }

    let ready = 0;
    let duplicate = 0;
    let skipped = 0;
    let error = 0;
    let selected = 0;
    let selectedDuplicates = 0;

    for (const row of preview.rows) {
      const effStatus: CsvPreviewRowStatus = getEffectiveRowStatus(row);
      if (effStatus === "ready") {
        ready += 1;
      } else if (effStatus === "duplicate") {
        duplicate += 1;
      } else if (effStatus === "skipped") {
        skipped += 1;
      } else {
        error += 1;
      }

      if (
        selectedRowNumbers.has(row.row_number) &&
        (effStatus === "ready" || effStatus === "duplicate")
      ) {
        selected += 1;
        if (effStatus === "duplicate") {
          selectedDuplicates += 1;
        }
      }
    }

    return {
      total: preview.rows.length,
      ready,
      duplicate,
      skipped,
      error,
      selected,
      selectedDuplicates,
    };
  }, [getEffectiveRowStatus, preview, selectedRowNumbers]);

  const filteredPreviewRows: readonly CsvPreviewRow[] = useMemo(() => {
    if (preview === null) {
      return [];
    }
    if (statusFilter === "all") {
      return preview.rows;
    }
    return preview.rows.filter(
      (row: CsvPreviewRow): boolean =>
        getEffectiveRowStatus(row) === statusFilter,
    );
  }, [getEffectiveRowStatus, preview, statusFilter]);

  async function handleCommitImport(): Promise<void> {
    if (preview === null || !effectiveAccountId) {
      return;
    }

    const rowsToCommit: CsvCommitRowInput[] = [];
    for (const row of preview.rows) {
      if (!selectedRowNumbers.has(row.row_number)) {
        continue;
      }
      const effStatus: CsvPreviewRowStatus = getEffectiveRowStatus(row);
      if (effStatus !== "ready" && effStatus !== "duplicate") {
        continue;
      }
      if (
        (row.transaction_type !== "income" &&
          row.transaction_type !== "expense") ||
        row.transaction_date === null ||
        row.amount === null ||
        row.description === null
      ) {
        continue;
      }
      const catId: string = getEffectiveCategoryId(row);
      if (!catId) {
        continue;
      }

      rowsToCommit.push({
        row_number: row.row_number,
        transaction_type: row.transaction_type,
        transaction_date: row.transaction_date,
        amount: row.amount,
        description: row.description,
        notes: row.notes,
        category_id: catId,
      });
    }

    if (rowsToCommit.length === 0) {
      setActionError({
        code: "validation_error",
        status: 422,
        message: "Select at least one valid row to import.",
      });
      return;
    }

    setActionError(null);
    setIsCommitting(true);

    try {
      const response: CsvCommitResponse = await commitCsvImport({
        account_id: effectiveAccountId,
        skip_duplicates: skipDuplicatesOnCommit,
        rows: rowsToCommit,
      });
      setCommitResult(response);
      setPreview(null);
      setSelectedRowNumbers(new Set());
      setCategoryOverrides({});
    } catch (error: unknown) {
      setActionError(
        toBannerError(error, "Unable to commit imported transactions."),
      );
    } finally {
      setIsCommitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          CSV Import
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Upload a bank statement or exported AMVENOR CSV in{" "}
          <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
            {baseCurrency}
          </span>
          , map columns, review duplicates, and post transactions atomically to
          the ledger.
        </p>
      </div>

      {actionError !== null && (
        <ErrorState
          title="Import action failed"
          code={actionError.code}
          status={actionError.status}
          message={actionError.message}
        />
      )}

      {commitResult !== null && (
        <section
          role="status"
          className="rounded-lg border border-emerald-200 bg-emerald-50/80 p-5 dark:border-emerald-900/60 dark:bg-emerald-950/30"
        >
          <h2 className="text-sm font-semibold text-emerald-900 dark:text-emerald-200">
            Import completed
          </h2>
          <p className="mt-1 text-xs text-emerald-800 dark:text-emerald-300">
            Imported{" "}
            <span className="font-mono font-semibold">
              {commitResult.imported_count}
            </span>{" "}
            transaction(s) in {commitResult.currency}
            {commitResult.skipped_duplicate_count > 0
              ? ` (${commitResult.skipped_duplicate_count} duplicate row(s) skipped).`
              : "."}
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Link
              href="/transactions"
              className="rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
            >
              View transactions
            </Link>
            <button
              type="button"
              onClick={handleResetImport}
              className="rounded-md border border-emerald-300 bg-white px-3.5 py-1.5 text-xs font-medium text-emerald-900 transition-colors hover:bg-emerald-100 dark:border-emerald-800 dark:bg-neutral-900 dark:text-emerald-200 dark:hover:bg-emerald-950/60"
            >
              Import another CSV
            </button>
          </div>
        </section>
      )}

      {isLoadingRefs ? (
        <LoadingState label="Loading your accounts and categories..." />
      ) : refsLoadError !== null ? (
        <ErrorState
          title="Unable to load accounts and categories"
          code={refsLoadError.code}
          status={refsLoadError.status}
          message={refsLoadError.message}
          onRetry={reloadReferenceData}
        />
      ) : accounts.length === 0 ? (
        <EmptyState
          title="Create an account first"
          description="You need at least one active money account before importing transactions from CSV."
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
          {/* Step 1: Upload & Format Settings */}
          <form
            onSubmit={handleRefreshPreview}
            className="space-y-6"
            noValidate
          >
            <section
              aria-label="Upload CSV and configure format"
              className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  1. File &amp; Import Settings
                </h2>
                {selectedFile !== null && (
                  <button
                    type="button"
                    onClick={handleResetImport}
                    className="text-xs font-medium text-neutral-600 underline hover:no-underline dark:text-neutral-400"
                  >
                    Clear file
                  </button>
                )}
              </div>

              <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <label
                    htmlFor="import-account"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Target account
                  </label>
                  <select
                    id="import-account"
                    value={effectiveAccountId}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      const nextAccountId: string = event.target.value;
                      setAccountId(nextAccountId);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    {accounts.map((account: AccountResponse): ReactElement => (
                      <option key={account.id} value={account.id}>
                        {account.name} ({account.currency})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="import-file"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    CSV file{" "}
                    <span className="font-normal text-neutral-500">
                      (UTF-8, max 2 MiB, up to 1,000 rows)
                    </span>
                  </label>
                  <input
                    ref={fileInputRef}
                    id="import-file"
                    type="file"
                    accept=".csv,text/csv"
                    onChange={handleFileChange}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-sm text-neutral-900 file:mr-3 file:rounded file:border-0 file:bg-neutral-900 file:px-3 file:py-1 file:text-xs file:font-medium file:text-white hover:file:bg-neutral-800 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:file:bg-neutral-100 dark:file:text-neutral-900"
                  />
                </div>

                <div>
                  <label
                    htmlFor="import-delimiter"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Delimiter
                  </label>
                  <select
                    id="import-delimiter"
                    value={delimiterOverride}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setDelimiterOverride(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="">
                      Auto
                      {preview !== null
                        ? ` (detected: ${formatDelimiterLabel(preview.detected_delimiter)})`
                        : ""}
                    </option>
                    <option value=",">Comma (,)</option>
                    <option value=";">Semicolon (;)</option>
                    <option value={"\t"}>Tab (\t)</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="import-date-format"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Date format
                  </label>
                  <select
                    id="import-date-format"
                    value={dateFormatOverride}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setDateFormatOverride(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="">
                      Auto
                      {preview !== null
                        ? ` (detected: ${preview.detected_date_format})`
                        : ""}
                    </option>
                    <option value="YYYY-MM-DD">YYYY-MM-DD (ISO)</option>
                    <option value="DD/MM/YYYY">DD/MM/YYYY</option>
                    <option value="MM/DD/YYYY">MM/DD/YYYY</option>
                    <option value="DD.MM.YYYY">DD.MM.YYYY</option>
                    <option value="DD-MM-YYYY">DD-MM-YYYY</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="import-decimal-sep"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Decimal separator
                  </label>
                  <select
                    id="import-decimal-sep"
                    value={decimalSeparator}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setDecimalSeparator(
                        event.target.value as CsvDecimalSeparator,
                      );
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value=".">Dot — 1,234.56 (default)</option>
                    <option value=",">Comma — 1.234,56</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="import-default-expense-cat"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Fallback expense category{" "}
                    <span className="font-normal text-neutral-500">
                      (optional)
                    </span>
                  </label>
                  <select
                    id="import-default-expense-cat"
                    value={defaultExpenseCategoryId}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setDefaultExpenseCategoryId(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="">None (assign per row)</option>
                    {groupedExpenseCategories.map(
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
                </div>

                <div>
                  <label
                    htmlFor="import-default-income-cat"
                    className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                  >
                    Fallback income category{" "}
                    <span className="font-normal text-neutral-500">
                      (optional)
                    </span>
                  </label>
                  <select
                    id="import-default-income-cat"
                    value={defaultIncomeCategoryId}
                    onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                      setDefaultIncomeCategoryId(event.target.value);
                    }}
                    className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                  >
                    <option value="">None (assign per row)</option>
                    {groupedIncomeCategories.map(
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
                </div>
              </div>
            </section>

            {/* Step 2: Column Mapping */}
            {preview !== null && (
              <section
                aria-label="Map CSV columns"
                className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                      2. Column Mapping
                    </h2>
                    <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                      File:{" "}
                      <span className="font-mono text-neutral-700 dark:text-neutral-300">
                        {preview.filename}
                      </span>{" "}
                      · {preview.headers.length} columns detected
                    </p>
                  </div>

                  <button
                    type="submit"
                    disabled={isPreviewing}
                    className="rounded-md bg-neutral-900 px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                  >
                    {isPreviewing
                      ? "Validating..."
                      : "Apply settings & re-validate"}
                  </button>
                </div>

                <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <div>
                    <label
                      htmlFor="map-date-col"
                      className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                    >
                      Date column
                    </label>
                    <select
                      id="map-date-col"
                      value={mapDateColumn}
                      onChange={(
                        event: ChangeEvent<HTMLSelectElement>,
                      ): void => {
                        setMapDateColumn(event.target.value);
                      }}
                      className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                    >
                      <option value="">Select column...</option>
                      {preview.headers.map((header: string): ReactElement => (
                        <option key={header} value={header}>
                          {header}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="map-desc-col"
                      className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                    >
                      Description column
                    </label>
                    <select
                      id="map-desc-col"
                      value={mapDescriptionColumn}
                      onChange={(
                        event: ChangeEvent<HTMLSelectElement>,
                      ): void => {
                        setMapDescriptionColumn(event.target.value);
                      }}
                      className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                    >
                      <option value="">Select column...</option>
                      {preview.headers.map((header: string): ReactElement => (
                        <option key={header} value={header}>
                          {header}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="map-amount-mode"
                      className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                    >
                      Amount layout
                    </label>
                    <select
                      id="map-amount-mode"
                      value={mapAmountMode}
                      onChange={(
                        event: ChangeEvent<HTMLSelectElement>,
                      ): void => {
                        setMapAmountMode(event.target.value as CsvAmountMode);
                      }}
                      className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                    >
                      <option value="signed">
                        Single signed column (+ income / - expense)
                      </option>
                      <option value="debit_credit">
                        Separate Debit &amp; Credit columns
                      </option>
                      <option value="type_column">
                        Transaction Type + positive Amount (AMVENOR CSV)
                      </option>
                    </select>
                  </div>

                  {mapAmountMode === "signed" && (
                    <div>
                      <label
                        htmlFor="map-amount-col"
                        className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                      >
                        Amount column
                      </label>
                      <select
                        id="map-amount-col"
                        value={mapAmountColumn}
                        onChange={(
                          event: ChangeEvent<HTMLSelectElement>,
                        ): void => {
                          setMapAmountColumn(event.target.value);
                        }}
                        className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                      >
                        <option value="">Select column...</option>
                        {preview.headers.map((header: string): ReactElement => (
                          <option key={header} value={header}>
                            {header}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  {mapAmountMode === "debit_credit" && (
                    <>
                      <div>
                        <label
                          htmlFor="map-debit-col"
                          className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                        >
                          Debit (expense) column
                        </label>
                        <select
                          id="map-debit-col"
                          value={mapDebitColumn}
                          onChange={(
                            event: ChangeEvent<HTMLSelectElement>,
                          ): void => {
                            setMapDebitColumn(event.target.value);
                          }}
                          className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                        >
                          <option value="">Select column...</option>
                          {preview.headers.map(
                            (header: string): ReactElement => (
                              <option key={header} value={header}>
                                {header}
                              </option>
                            ),
                          )}
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="map-credit-col"
                          className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                        >
                          Credit (income) column
                        </label>
                        <select
                          id="map-credit-col"
                          value={mapCreditColumn}
                          onChange={(
                            event: ChangeEvent<HTMLSelectElement>,
                          ): void => {
                            setMapCreditColumn(event.target.value);
                          }}
                          className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                        >
                          <option value="">Select column...</option>
                          {preview.headers.map(
                            (header: string): ReactElement => (
                              <option key={header} value={header}>
                                {header}
                              </option>
                            ),
                          )}
                        </select>
                      </div>
                    </>
                  )}

                  {mapAmountMode === "type_column" && (
                    <>
                      <div>
                        <label
                          htmlFor="map-type-col"
                          className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                        >
                          Type column
                        </label>
                        <select
                          id="map-type-col"
                          value={mapTypeColumn}
                          onChange={(
                            event: ChangeEvent<HTMLSelectElement>,
                          ): void => {
                            setMapTypeColumn(event.target.value);
                          }}
                          className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                        >
                          <option value="">Select column...</option>
                          {preview.headers.map(
                            (header: string): ReactElement => (
                              <option key={header} value={header}>
                                {header}
                              </option>
                            ),
                          )}
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="map-type-amount-col"
                          className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                        >
                          Amount column
                        </label>
                        <select
                          id="map-type-amount-col"
                          value={mapAmountColumn}
                          onChange={(
                            event: ChangeEvent<HTMLSelectElement>,
                          ): void => {
                            setMapAmountColumn(event.target.value);
                          }}
                          className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                        >
                          <option value="">Select column...</option>
                          {preview.headers.map(
                            (header: string): ReactElement => (
                              <option key={header} value={header}>
                                {header}
                              </option>
                            ),
                          )}
                        </select>
                      </div>
                    </>
                  )}

                  <div>
                    <label
                      htmlFor="map-category-col"
                      className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                    >
                      Category column{" "}
                      <span className="font-normal text-neutral-500">
                        (optional)
                      </span>
                    </label>
                    <select
                      id="map-category-col"
                      value={mapCategoryColumn}
                      onChange={(
                        event: ChangeEvent<HTMLSelectElement>,
                      ): void => {
                        setMapCategoryColumn(event.target.value);
                      }}
                      className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                    >
                      <option value="">None</option>
                      {preview.headers.map((header: string): ReactElement => (
                        <option key={header} value={header}>
                          {header}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="map-notes-col"
                      className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
                    >
                      Notes column{" "}
                      <span className="font-normal text-neutral-500">
                        (optional)
                      </span>
                    </label>
                    <select
                      id="map-notes-col"
                      value={mapNotesColumn}
                      onChange={(
                        event: ChangeEvent<HTMLSelectElement>,
                      ): void => {
                        setMapNotesColumn(event.target.value);
                      }}
                      className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                    >
                      <option value="">None</option>
                      {preview.headers.map((header: string): ReactElement => (
                        <option key={header} value={header}>
                          {header}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {mapAmountMode === "signed" && (
                  <label className="mt-4 inline-flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
                    <input
                      type="checkbox"
                      checked={mapInvertSign}
                      onChange={(
                        event: ChangeEvent<HTMLInputElement>,
                      ): void => {
                        setMapInvertSign(event.target.checked);
                      }}
                      className="h-4 w-4 rounded border-neutral-300 dark:border-neutral-700"
                    />
                    Invert amount sign (positive values represent expenses, e.g.
                    some credit card exports)
                  </label>
                )}

                {preview.sample_rows.length > 0 && (
                  <details className="mt-4 rounded-md border border-neutral-200 bg-neutral-50/70 p-3 dark:border-neutral-800 dark:bg-neutral-950/40">
                    <summary className="cursor-pointer text-xs font-medium text-neutral-700 dark:text-neutral-300">
                      Inspect first {preview.sample_rows.length} raw CSV row(s)
                    </summary>
                    <div className="mt-3 overflow-x-auto">
                      <table className="min-w-full divide-y divide-neutral-200 text-left text-xs dark:divide-neutral-800">
                        <thead className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400">
                          <tr>
                            {preview.headers.map(
                              (header: string): ReactElement => (
                                <th key={header} className="px-2 py-1">
                                  {header}
                                </th>
                              ),
                            )}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-neutral-100 font-mono text-[11px] text-neutral-700 dark:divide-neutral-800 dark:text-neutral-300">
                          {preview.sample_rows.map(
                            (
                              rawRow: readonly string[],
                              rowIndex: number,
                            ): ReactElement => (
                              <tr key={rowIndex}>
                                {rawRow.map(
                                  (
                                    cell: string,
                                    cellIndex: number,
                                  ): ReactElement => (
                                    <td
                                      key={cellIndex}
                                      className="max-w-44 truncate px-2 py-1"
                                    >
                                      {cell || "—"}
                                    </td>
                                  ),
                                )}
                              </tr>
                            ),
                          )}
                        </tbody>
                      </table>
                    </div>
                  </details>
                )}
              </section>
            )}
          </form>

          {isPreviewing && <LoadingState label="Analyzing CSV file..." />}

          {/* Step 3: Preview Table & Commit */}
          {!isPreviewing && preview !== null && (
            <section
              aria-label="Review and commit imported rows"
              className="space-y-4 rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                    3. Review &amp; Commit
                  </h2>
                  <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                    Assign missing categories inline and uncheck any rows you do
                    not want to post.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSelectAllReady}
                    className="rounded border border-neutral-300 px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                  >
                    Select all ready
                  </button>
                  <button
                    type="button"
                    onClick={handleDeselectAll}
                    className="rounded border border-neutral-300 px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                  >
                    Deselect all
                  </button>
                </div>
              </div>

              {preview.rows.length === 0 ? (
                <EmptyState
                  title="No mapped rows to preview"
                  description="Select the required Date, Description, and Amount columns above and click 'Apply settings & re-validate'."
                />
              ) : (
                <>
                  {/* Summary Filter Strip */}
                  <div className="flex flex-wrap items-center gap-2">
                    {(
                      [
                        {
                          key: "all",
                          label: `All (${effectiveCounts.total})`,
                        },
                        {
                          key: "ready",
                          label: `Ready (${effectiveCounts.ready})`,
                        },
                        {
                          key: "duplicate",
                          label: `Duplicates (${effectiveCounts.duplicate})`,
                        },
                        {
                          key: "error",
                          label: `Errors (${effectiveCounts.error})`,
                        },
                        {
                          key: "skipped",
                          label: `Skipped (${effectiveCounts.skipped})`,
                        },
                      ] as const
                    ).map(
                      (tab: {
                        readonly key: RowStatusFilter;
                        readonly label: string;
                      }): ReactElement => {
                        const isActive: boolean = statusFilter === tab.key;
                        return (
                          <button
                            key={tab.key}
                            type="button"
                            onClick={(): void => {
                              setStatusFilter(tab.key);
                            }}
                            className={
                              isActive
                                ? "rounded-md bg-neutral-900 px-2.5 py-1 text-xs font-medium text-white dark:bg-neutral-100 dark:text-neutral-900"
                                : "rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-300 dark:hover:bg-neutral-800"
                            }
                          >
                            {tab.label}
                          </button>
                        );
                      },
                    )}
                  </div>

                  {/* Preview Table */}
                  <div className="overflow-x-auto rounded-md border border-neutral-200 dark:border-neutral-800">
                    <table className="min-w-full divide-y divide-neutral-200 text-left text-xs dark:divide-neutral-800">
                      <thead className="bg-neutral-50 text-[11px] font-medium uppercase tracking-wide text-neutral-500 dark:bg-neutral-950/60 dark:text-neutral-400">
                        <tr>
                          <th className="px-3 py-2.5">Import</th>
                          <th className="px-3 py-2.5">Row</th>
                          <th className="px-3 py-2.5">Status</th>
                          <th className="px-3 py-2.5">Date</th>
                          <th className="px-3 py-2.5">Description</th>
                          <th className="px-3 py-2.5">Category</th>
                          <th className="px-3 py-2.5 text-right">Amount</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-neutral-100 dark:divide-neutral-800">
                        {filteredPreviewRows.map(
                          (row: CsvPreviewRow): ReactElement => {
                            const effStatus: CsvPreviewRowStatus =
                              getEffectiveRowStatus(row);
                            const badge = STATUS_BADGE_STYLES[effStatus];
                            const structurallyValid: boolean =
                              isRowStructurallyValid(row);
                            const effectiveCategoryId: string =
                              getEffectiveCategoryId(row);
                            const canSelect: boolean =
                              structurallyValid && Boolean(effectiveCategoryId);
                            const isChecked: boolean =
                              canSelect &&
                              selectedRowNumbers.has(row.row_number);
                            const blockingErrors: readonly string[] =
                              getBlockingParseErrors(row);
                            const rowCategoryGroups: readonly GroupedCategoryOptions[] =
                              row.transaction_type === "income"
                                ? groupedIncomeCategories
                                : groupedExpenseCategories;

                            const amountPrefix: string =
                              row.transaction_type === "income"
                                ? "+"
                                : row.transaction_type === "expense"
                                  ? "-"
                                  : "";
                            const amountColor: string =
                              row.transaction_type === "income"
                                ? "text-emerald-700 dark:text-emerald-400"
                                : row.transaction_type === "expense"
                                  ? "text-red-700 dark:text-red-400"
                                  : "text-neutral-500 dark:text-neutral-400";

                            return (
                              <tr key={row.row_number}>
                                <td className="px-3 py-2.5 align-top">
                                  <input
                                    type="checkbox"
                                    aria-label={`Select row ${row.row_number}`}
                                    disabled={!canSelect}
                                    checked={isChecked}
                                    onChange={(
                                      event: ChangeEvent<HTMLInputElement>,
                                    ): void => {
                                      handleToggleRowSelection(
                                        row.row_number,
                                        event.target.checked,
                                      );
                                    }}
                                    className="h-4 w-4 rounded border-neutral-300 disabled:cursor-not-allowed disabled:opacity-40 dark:border-neutral-700"
                                  />
                                </td>
                                <td className="whitespace-nowrap px-3 py-2.5 align-top font-mono text-neutral-500 dark:text-neutral-400">
                                  #{row.row_number}
                                </td>
                                <td className="whitespace-nowrap px-3 py-2.5 align-top">
                                  <span
                                    className={`inline-block rounded px-2 py-0.5 text-[11px] font-medium ${badge.className}`}
                                  >
                                    {badge.label}
                                  </span>
                                </td>
                                <td className="whitespace-nowrap px-3 py-2.5 align-top font-mono text-neutral-700 dark:text-neutral-300">
                                  {row.transaction_date ?? "—"}
                                </td>
                                <td className="min-w-48 px-3 py-2.5 align-top">
                                  <div className="font-medium text-neutral-900 dark:text-neutral-100">
                                    {row.description ?? "—"}
                                  </div>
                                  {row.notes !== null && (
                                    <div className="mt-0.5 text-[11px] text-neutral-500 dark:text-neutral-400">
                                      {row.notes}
                                    </div>
                                  )}
                                  {blockingErrors.map(
                                    (
                                      message: string,
                                      idx: number,
                                    ): ReactElement => (
                                      <p
                                        key={`err-${idx}`}
                                        className="mt-1 text-[11px] text-red-700 dark:text-red-400"
                                      >
                                        {message}
                                      </p>
                                    ),
                                  )}
                                  {structurallyValid &&
                                    !effectiveCategoryId && (
                                      <p className="mt-1 text-[11px] text-red-700 dark:text-red-400">
                                        Assign a category to include this row.
                                      </p>
                                    )}
                                  {row.warnings.map(
                                    (
                                      message: string,
                                      idx: number,
                                    ): ReactElement => (
                                      <p
                                        key={`warn-${idx}`}
                                        className="mt-1 text-[11px] text-amber-700 dark:text-amber-400"
                                      >
                                        {message}
                                      </p>
                                    ),
                                  )}
                                </td>
                                <td className="min-w-44 px-3 py-2.5 align-top">
                                  {structurallyValid ? (
                                    <select
                                      aria-label={`Category for row ${row.row_number}`}
                                      value={effectiveCategoryId}
                                      onChange={(
                                        event: ChangeEvent<HTMLSelectElement>,
                                      ): void => {
                                        handleCategoryOverride(
                                          row,
                                          event.target.value,
                                        );
                                      }}
                                      className="block w-full rounded border border-neutral-300 bg-white px-2 py-1 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                                    >
                                      <option value="">
                                        Select category...
                                      </option>
                                      {rowCategoryGroups.map(
                                        (
                                          group: GroupedCategoryOptions,
                                        ): ReactElement => (
                                          <optgroup
                                            key={group.parent.id}
                                            label={group.parent.name}
                                          >
                                            <option value={group.parent.id}>
                                              {group.parent.name}
                                            </option>
                                            {group.children.map(
                                              (
                                                child: CategoryResponse,
                                              ): ReactElement => (
                                                <option
                                                  key={child.id}
                                                  value={child.id}
                                                >
                                                  {group.parent.name} /{" "}
                                                  {child.name}
                                                </option>
                                              ),
                                            )}
                                          </optgroup>
                                        ),
                                      )}
                                    </select>
                                  ) : (
                                    <span className="text-neutral-400 dark:text-neutral-600">
                                      —
                                    </span>
                                  )}
                                </td>
                                <td
                                  className={`whitespace-nowrap px-3 py-2.5 align-top text-right font-mono font-semibold ${amountColor}`}
                                >
                                  {row.amount !== null
                                    ? `${amountPrefix}${formatMoneyDisplay(row.amount, preview.currency)}`
                                    : "—"}
                                </td>
                              </tr>
                            );
                          },
                        )}
                      </tbody>
                    </table>
                  </div>

                  {/* Commit Controls */}
                  <div className="flex flex-wrap items-center justify-between gap-4 border-t border-neutral-200 pt-4 dark:border-neutral-800">
                    <div className="space-y-1">
                      <label className="inline-flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
                        <input
                          type="checkbox"
                          checked={skipDuplicatesOnCommit}
                          onChange={(
                            event: ChangeEvent<HTMLInputElement>,
                          ): void => {
                            setSkipDuplicatesOnCommit(event.target.checked);
                          }}
                          className="h-4 w-4 rounded border-neutral-300 dark:border-neutral-700"
                        />
                        Skip rows matching existing ledger entries on commit
                      </label>
                      {effectiveCounts.selectedDuplicates > 0 &&
                        skipDuplicatesOnCommit && (
                          <p className="text-[11px] text-amber-700 dark:text-amber-400">
                            {effectiveCounts.selectedDuplicates} selected row(s)
                            are marked as duplicates and will be skipped unless
                            you uncheck the option above.
                          </p>
                        )}
                    </div>

                    <button
                      type="button"
                      disabled={isCommitting || effectiveCounts.selected === 0}
                      onClick={(): void => {
                        void handleCommitImport();
                      }}
                      className="rounded-md bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                    >
                      {isCommitting
                        ? "Importing..."
                        : `Import ${effectiveCounts.selected} transaction(s)`}
                    </button>
                  </div>
                </>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}

export default function ImportPage(): ReactElement {
  return (
    <RequireOnboardedUser loadingLabel="Loading CSV import workspace...">
      {(user: UserResponse): ReactElement => (
        <ImportWorkspace key={user.id} user={user} />
      )}
    </RequireOnboardedUser>
  );
}
