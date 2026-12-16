"use client";

import Link from "next/link";
import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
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
  deleteTransactionAttachment,
  downloadTransactionAttachment,
  extractValidationFieldErrors,
  listAccounts,
  listCategories,
  listTransactions,
  updateTransaction,
  uploadTransactionAttachment,
} from "@/lib/api";
import type {
  AccountResponse,
  CategoryKind,
  CategoryResponse,
  DownloadedFile,
  TransactionAttachmentResponse,
  TransactionListFilters,
  TransactionPayload,
  TransactionResponse,
  TransactionSplitInput,
  TransactionSplitResponse,
  TransactionType,
  UserResponse,
} from "@/lib/api";
import {
  formatMinorUnits,
  formatMoneyDisplay,
  getAmountPlaceholder,
  getTodayIsoDate,
  parseMoneyToMinorUnits,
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

interface SplitDraftRow {
  readonly key: string;
  readonly categoryId: string;
  readonly amount: string;
  readonly memo: string;
}

interface ImagePreviewModalState {
  readonly attachment: TransactionAttachmentResponse;
  readonly transactionId: string;
  readonly objectUrl: string;
}

const MAX_SPLIT_ROWS = 50;
const MAX_ATTACHMENT_SIZE_BYTES = 5 * 1024 * 1024;
const MAX_ATTACHMENTS_PER_TRANSACTION = 5;

const CONTENT_TYPE_LABELS: Readonly<Record<string, string>> = {
  "image/jpeg": "JPEG",
  "image/png": "PNG",
  "image/webp": "WebP",
  "application/pdf": "PDF",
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

function formatFileSize(sizeBytes: number): string {
  if (sizeBytes < 1024) {
    return `${sizeBytes} B`;
  }
  if (sizeBytes < 1024 * 1024) {
    return `${(sizeBytes / 1024).toFixed(1)} KB`;
  }
  return `${(sizeBytes / (1024 * 1024)).toFixed(2)} MB`;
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

function createInitialSplitRows(
  nextKey: () => string,
  initialCategoryId = "",
  initialAmount = "",
): SplitDraftRow[] {
  return [
    {
      key: nextKey(),
      categoryId: initialCategoryId,
      amount: initialAmount,
      memo: "",
    },
    {
      key: nextKey(),
      categoryId: "",
      amount: "",
      memo: "",
    },
  ];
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
  const [actionNotice, setActionNotice] = useState<string | null>(null);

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
  const [isSplitMode, setIsSplitMode] = useState<boolean>(false);
  const [splitRows, setSplitRows] = useState<SplitDraftRow[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  // Receipts / Attachments drawer & preview modal state
  const [expandedAttachmentsTxId, setExpandedAttachmentsTxId] = useState<
    string | null
  >(null);
  const [uploadingTxId, setUploadingTxId] = useState<string | null>(null);
  const [busyAttachmentId, setBusyAttachmentId] = useState<string | null>(null);
  const [previewModal, setPreviewModal] =
    useState<ImagePreviewModalState | null>(null);

  const controllerRef = useRef<AbortController | null>(null);
  const splitKeyCounterRef = useRef<number>(0);

  const nextSplitKey = useCallback((): string => {
    splitKeyCounterRef.current += 1;
    return `split-row-${splitKeyCounterRef.current}`;
  }, []);

  const closePreviewModal = useCallback((): void => {
    setPreviewModal(
      (prev: ImagePreviewModalState | null): ImagePreviewModalState | null => {
        if (prev !== null) {
          URL.revokeObjectURL(prev.objectUrl);
        }
        return null;
      },
    );
  }, []);

  useEffect(() => {
    return (): void => {
      if (previewModal !== null) {
        URL.revokeObjectURL(previewModal.objectUrl);
      }
    };
  }, [previewModal]);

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

  const splitAllocationSummary = useMemo(() => {
    const totalMinor: bigint | null = parseMoneyToMinorUnits(
      amount,
      baseCurrency,
    );
    let allocatedMinor: bigint = BigInt(0);
    let hasInvalidSplitAmount = false;

    for (const row of splitRows) {
      const trimmed: string = row.amount.trim();
      if (!trimmed) {
        continue;
      }
      const parsed: bigint | null = parseMoneyToMinorUnits(
        trimmed,
        baseCurrency,
      );
      if (parsed === null || parsed <= BigInt(0)) {
        hasInvalidSplitAmount = true;
      } else {
        allocatedMinor += parsed;
      }
    }

    const remainingMinor: bigint | null =
      totalMinor !== null && totalMinor > BigInt(0) && !hasInvalidSplitAmount
        ? totalMinor - allocatedMinor
        : null;

    return {
      totalMinor,
      allocatedMinor,
      remainingMinor,
      hasInvalidSplitAmount,
    };
  }, [amount, baseCurrency, splitRows]);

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
    setIsSplitMode(false);
    setSplitRows([]);
    setFieldErrors({});
  }, []);

  function handleToggleSplitMode(enabled: boolean): void {
    setFieldErrors({});
    setIsSplitMode(enabled);
    if (enabled) {
      setSplitRows(createInitialSplitRows(nextSplitKey, categoryId, ""));
      setCategoryId("");
    } else {
      const firstCategory: string = splitRows[0]?.categoryId ?? "";
      setCategoryId(firstCategory);
      setSplitRows([]);
    }
  }

  function handleUpdateSplitRow(
    rowKey: string,
    patch: Partial<Omit<SplitDraftRow, "key">>,
  ): void {
    setSplitRows((prev: SplitDraftRow[]): SplitDraftRow[] =>
      prev.map((row: SplitDraftRow): SplitDraftRow =>
        row.key === rowKey ? { ...row, ...patch } : row,
      ),
    );
  }

  function handleAddSplitRow(): void {
    if (splitRows.length >= MAX_SPLIT_ROWS) {
      return;
    }
    setSplitRows((prev: SplitDraftRow[]): SplitDraftRow[] => [
      ...prev,
      { key: nextSplitKey(), categoryId: "", amount: "", memo: "" },
    ]);
  }

  function handleRemoveSplitRow(rowKey: string): void {
    if (splitRows.length <= 2) {
      return;
    }
    setSplitRows((prev: SplitDraftRow[]): SplitDraftRow[] =>
      prev.filter((row: SplitDraftRow): boolean => row.key !== rowKey),
    );
  }

  function startEditing(tx: TransactionResponse): void {
    setActionError(null);
    setActionNotice(null);
    setFieldErrors({});
    setEditingTxId(tx.id);
    setTxType(tx.transaction_type);
    setTxDate(tx.transaction_date);
    setAmount(tx.amount);
    setDescription(tx.description);
    setNotes(tx.notes ?? "");
    setAccountId(tx.account_id);
    setDestinationAccountId(tx.destination_account_id ?? "");

    if (tx.is_split && tx.splits.length >= 2) {
      setIsSplitMode(true);
      setCategoryId("");
      setSplitRows(
        tx.splits.map((split: TransactionSplitResponse): SplitDraftRow => ({
          key: nextSplitKey(),
          categoryId: split.category_id,
          amount: split.amount,
          memo: split.memo ?? "",
        })),
      );
    } else {
      setIsSplitMode(false);
      setCategoryId(tx.category_id ?? "");
      setSplitRows([]);
    }
  }

  async function submitTransactionForm(): Promise<void> {
    setActionError(null);
    setActionNotice(null);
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

    let splitInputs: TransactionSplitInput[] | null = null;

    if (txType === "transfer") {
      if (!destinationAccountId) {
        localErrors.destination_account_id =
          "Please select a destination account.";
      } else if (destinationAccountId === resolvedAccountId) {
        localErrors.destination_account_id =
          "Destination account must differ from source account.";
      }
    } else if (isSplitMode) {
      if (splitRows.length < 2) {
        localErrors.splits = "Split transactions require at least two items.";
      } else {
        const totalMinor: bigint | null = parseMoneyToMinorUnits(
          trimmedAmount,
          baseCurrency,
        );
        let splitsMinorSum: bigint = BigInt(0);
        let allSplitAmountsValid = true;
        const prepared: TransactionSplitInput[] = [];

        splitRows.forEach((row: SplitDraftRow, index: number): void => {
          if (!row.categoryId) {
            localErrors[`splits.${index}.category_id`] =
              "Please select a category.";
          }
          const trimmedRowAmount: string = row.amount.trim();
          const parsedRowAmount: bigint | null = parseMoneyToMinorUnits(
            trimmedRowAmount,
            baseCurrency,
          );
          if (!trimmedRowAmount) {
            localErrors[`splits.${index}.amount`] = "Amount is required.";
            allSplitAmountsValid = false;
          } else if (parsedRowAmount === null || parsedRowAmount <= BigInt(0)) {
            localErrors[`splits.${index}.amount`] =
              "Enter a valid positive amount.";
            allSplitAmountsValid = false;
          } else {
            splitsMinorSum += parsedRowAmount;
          }

          prepared.push({
            category_id: row.categoryId,
            amount: trimmedRowAmount,
            memo: row.memo.trim() || null,
          });
        });

        if (
          allSplitAmountsValid &&
          totalMinor !== null &&
          totalMinor > BigInt(0) &&
          splitsMinorSum !== totalMinor
        ) {
          localErrors.splits =
            "Split amounts must sum exactly to the transaction amount.";
        }
        splitInputs = prepared;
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
      category_id: txType === "transfer" || isSplitMode ? null : categoryId,
      splits: txType === "transfer" || !isSplitMode ? null : splitInputs,
    };

    try {
      if (editingTxId !== null) {
        const updatedTx: TransactionResponse = await updateTransaction(
          editingTxId,
          payload,
        );
        if (expandedAttachmentsTxId === editingTxId) {
          setExpandedAttachmentsTxId(updatedTx.id);
        }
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
    setActionNotice(null);
    setDeletingId(transactionId);
    try {
      await deleteTransaction(transactionId);
      if (editingTxId === transactionId) {
        resetForm();
      }
      if (expandedAttachmentsTxId === transactionId) {
        setExpandedAttachmentsTxId(null);
      }
      if (previewModal?.transactionId === transactionId) {
        closePreviewModal();
      }
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete transaction."));
    } finally {
      setDeletingId(null);
    }
  }

  async function handleUploadAttachment(
    tx: TransactionResponse,
    event: ChangeEvent<HTMLInputElement>,
  ): Promise<void> {
    const inputEl: HTMLInputElement = event.target;
    const file: File | undefined = inputEl.files?.[0];
    inputEl.value = "";
    if (file === undefined) {
      return;
    }

    setActionError(null);
    setActionNotice(null);

    if (file.size === 0) {
      setActionError({
        code: "empty_file",
        status: 422,
        message: "The selected file is empty.",
      });
      return;
    }
    if (file.size > MAX_ATTACHMENT_SIZE_BYTES) {
      setActionError({
        code: "file_too_large",
        status: 413,
        message: "Attachment exceeds the 5 MiB size limit.",
      });
      return;
    }

    setUploadingTxId(tx.id);
    try {
      const uploaded: TransactionAttachmentResponse =
        await uploadTransactionAttachment(tx.id, file);
      setActionNotice(
        `Attached "${uploaded.original_filename}" to "${tx.description}".`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to upload attachment."));
    } finally {
      setUploadingTxId(null);
    }
  }

  async function handleViewAttachment(
    transactionId: string,
    attachment: TransactionAttachmentResponse,
  ): Promise<void> {
    setActionError(null);
    setBusyAttachmentId(attachment.id);
    try {
      const file: DownloadedFile = await downloadTransactionAttachment(
        transactionId,
        attachment.id,
        attachment.original_filename,
        { download: false },
      );
      const objectUrl: string = URL.createObjectURL(file.blob);
      if (attachment.content_type.startsWith("image/")) {
        setPreviewModal(
          (prev: ImagePreviewModalState | null): ImagePreviewModalState => {
            if (prev !== null) {
              URL.revokeObjectURL(prev.objectUrl);
            }
            return {
              attachment,
              transactionId,
              objectUrl,
            };
          },
        );
      } else {
        const openedWindow: Window | null = window.open(
          objectUrl,
          "_blank",
          "noopener,noreferrer",
        );
        if (openedWindow === null) {
          triggerFileDownload(file);
        }
        window.setTimeout((): void => {
          URL.revokeObjectURL(objectUrl);
        }, 60_000);
      }
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to open attachment."));
    } finally {
      setBusyAttachmentId(null);
    }
  }

  async function handleDownloadAttachment(
    transactionId: string,
    attachment: TransactionAttachmentResponse,
  ): Promise<void> {
    setActionError(null);
    setBusyAttachmentId(attachment.id);
    try {
      const file: DownloadedFile = await downloadTransactionAttachment(
        transactionId,
        attachment.id,
        attachment.original_filename,
        { download: true },
      );
      triggerFileDownload(file);
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to download attachment."));
    } finally {
      setBusyAttachmentId(null);
    }
  }

  async function handleDeleteAttachment(
    tx: TransactionResponse,
    attachment: TransactionAttachmentResponse,
  ): Promise<void> {
    setActionError(null);
    setActionNotice(null);
    setBusyAttachmentId(attachment.id);
    try {
      await deleteTransactionAttachment(tx.id, attachment.id);
      if (previewModal?.attachment.id === attachment.id) {
        closePreviewModal();
      }
      setActionNotice(
        `Removed "${attachment.original_filename}" from "${tx.description}".`,
      );
      reloadWorkspace();
    } catch (error: unknown) {
      setActionError(toBannerError(error, "Unable to delete attachment."));
    } finally {
      setBusyAttachmentId(null);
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
          Record income, expenses, splits, and transfers, and attach receipts.
          Edits and deletions preserve ledger auditability via automatic
          reversals.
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

      {actionNotice !== null && (
        <div
          role="status"
          className="rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
        >
          {actionNotice}
        </div>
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
                    setFieldErrors({});
                    if (nextType === "transfer") {
                      setIsSplitMode(false);
                      setSplitRows([]);
                    } else if (isSplitMode) {
                      setSplitRows((prev: SplitDraftRow[]): SplitDraftRow[] =>
                        prev.map((row: SplitDraftRow): SplitDraftRow => ({
                          ...row,
                          categoryId: "",
                        })),
                      );
                    }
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
                  Total amount ({baseCurrency})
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
              ) : !isSplitMode ? (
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
              ) : (
                <div className="flex items-end">
                  <div className="w-full rounded-md border border-neutral-200 bg-neutral-50 px-3 py-2 text-xs text-neutral-600 dark:border-neutral-800 dark:bg-neutral-950/60 dark:text-neutral-400">
                    Categories are assigned per split below.
                  </div>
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

              {txType !== "transfer" && (
                <div className="sm:col-span-2 lg:col-span-3">
                  <label className="inline-flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
                    <input
                      type="checkbox"
                      checked={isSplitMode}
                      onChange={(
                        event: ChangeEvent<HTMLInputElement>,
                      ): void => {
                        handleToggleSplitMode(event.target.checked);
                      }}
                      className="h-4 w-4 rounded border-neutral-300 dark:border-neutral-700"
                    />
                    Split across multiple categories
                  </label>
                </div>
              )}

              {txType !== "transfer" && isSplitMode && (
                <div className="space-y-3 rounded-md border border-neutral-200 bg-neutral-50/70 p-4 sm:col-span-2 lg:col-span-3 dark:border-neutral-800 dark:bg-neutral-950/50">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                      Split allocations ({splitRows.length})
                    </span>

                    <div className="flex flex-wrap items-center gap-3 font-mono text-xs">
                      <span className="text-neutral-600 dark:text-neutral-400">
                        Allocated:{" "}
                        {formatMoneyDisplay(
                          formatMinorUnits(
                            splitAllocationSummary.allocatedMinor,
                            baseCurrency,
                          ),
                          baseCurrency,
                        )}
                      </span>
                      {splitAllocationSummary.remainingMinor !== null && (
                        <span
                          className={
                            splitAllocationSummary.remainingMinor === BigInt(0)
                              ? "font-semibold text-emerald-700 dark:text-emerald-400"
                              : "font-semibold text-amber-700 dark:text-amber-400"
                          }
                        >
                          {splitAllocationSummary.remainingMinor === BigInt(0)
                            ? "Balanced"
                            : `Remaining: ${formatMoneyDisplay(
                                formatMinorUnits(
                                  splitAllocationSummary.remainingMinor,
                                  baseCurrency,
                                ),
                                baseCurrency,
                              )}`}
                        </span>
                      )}
                    </div>
                  </div>

                  {fieldErrors.splits !== undefined && (
                    <p className="text-xs text-red-700 dark:text-red-400">
                      {fieldErrors.splits}
                    </p>
                  )}

                  <div className="space-y-2.5">
                    {splitRows.map(
                      (row: SplitDraftRow, index: number): ReactElement => {
                        const categoryError: string | undefined =
                          fieldErrors[`splits.${index}.category_id`];
                        const amountError: string | undefined =
                          fieldErrors[`splits.${index}.amount`];

                        return (
                          <div
                            key={row.key}
                            className="grid gap-2.5 sm:grid-cols-12 sm:items-start"
                          >
                            <div className="sm:col-span-5">
                              <select
                                aria-label={`Split ${index + 1} category`}
                                value={row.categoryId}
                                onChange={(
                                  event: ChangeEvent<HTMLSelectElement>,
                                ): void => {
                                  handleUpdateSplitRow(row.key, {
                                    categoryId: event.target.value,
                                  });
                                }}
                                className="block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                              >
                                <option value="">Select category...</option>
                                {formCategoryGroups.map(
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
                                            {group.parent.name} / {child.name}
                                          </option>
                                        ),
                                      )}
                                    </optgroup>
                                  ),
                                )}
                              </select>
                              {categoryError !== undefined && (
                                <p className="mt-1 text-[11px] text-red-700 dark:text-red-400">
                                  {categoryError}
                                </p>
                              )}
                            </div>

                            <div className="sm:col-span-3">
                              <input
                                aria-label={`Split ${index + 1} amount`}
                                type="text"
                                inputMode="decimal"
                                placeholder={getAmountPlaceholder(baseCurrency)}
                                value={row.amount}
                                onChange={(
                                  event: ChangeEvent<HTMLInputElement>,
                                ): void => {
                                  handleUpdateSplitRow(row.key, {
                                    amount: event.target.value,
                                  });
                                }}
                                className="block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                              />
                              {amountError !== undefined && (
                                <p className="mt-1 text-[11px] text-red-700 dark:text-red-400">
                                  {amountError}
                                </p>
                              )}
                            </div>

                            <div className="sm:col-span-3">
                              <input
                                aria-label={`Split ${index + 1} memo`}
                                type="text"
                                maxLength={200}
                                placeholder="Memo (optional)"
                                value={row.memo}
                                onChange={(
                                  event: ChangeEvent<HTMLInputElement>,
                                ): void => {
                                  handleUpdateSplitRow(row.key, {
                                    memo: event.target.value,
                                  });
                                }}
                                className="block w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100"
                              />
                            </div>

                            <div className="flex justify-end sm:col-span-1">
                              <button
                                type="button"
                                disabled={splitRows.length <= 2}
                                onClick={(): void => {
                                  handleRemoveSplitRow(row.key);
                                }}
                                aria-label={`Remove split ${index + 1}`}
                                className="rounded border border-neutral-300 px-2 py-1.5 text-xs text-neutral-600 hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-40 dark:border-neutral-700 dark:text-neutral-400 dark:hover:bg-neutral-800"
                              >
                                ×
                              </button>
                            </div>
                          </div>
                        );
                      },
                    )}
                  </div>

                  <div>
                    <button
                      type="button"
                      disabled={splitRows.length >= MAX_SPLIT_ROWS}
                      onClick={handleAddSplitRow}
                      className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800"
                    >
                      + Add split
                    </button>
                  </div>
                </div>
              )}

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
                    const isAttachmentsOpen: boolean =
                      expandedAttachmentsTxId === tx.id;
                    const isUploadingHere: boolean = uploadingTxId === tx.id;
                    const attachmentCount: number = tx.attachments.length;
                    const atLimit: boolean =
                      attachmentCount >= MAX_ATTACHMENTS_PER_TRANSACTION;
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
                      <Fragment key={tx.id}>
                        <tr>
                          <td className="whitespace-nowrap px-4 py-3 align-top font-mono text-xs text-neutral-600 dark:text-neutral-400">
                            {tx.transaction_date}
                          </td>
                          <td className="px-4 py-3 align-top">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-medium text-neutral-900 dark:text-neutral-100">
                                {tx.description}
                              </span>
                              {attachmentCount > 0 && (
                                <button
                                  type="button"
                                  onClick={(): void => {
                                    setExpandedAttachmentsTxId(
                                      isAttachmentsOpen ? null : tx.id,
                                    );
                                  }}
                                  className="rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-medium text-neutral-700 hover:bg-neutral-200 dark:bg-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-700"
                                >
                                  {attachmentCount === 1
                                    ? "1 receipt"
                                    : `${attachmentCount} receipts`}
                                </button>
                              )}
                            </div>
                            {tx.notes !== null && (
                              <div className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                                {tx.notes}
                              </div>
                            )}
                            {tx.is_split && tx.splits.length > 0 && (
                              <ul className="mt-1.5 space-y-0.5 text-xs text-neutral-600 dark:text-neutral-400">
                                {tx.splits.map(
                                  (
                                    split: TransactionSplitResponse,
                                  ): ReactElement => (
                                    <li
                                      key={split.id}
                                      className="flex flex-wrap items-baseline gap-x-2"
                                    >
                                      <span className="font-medium text-neutral-700 dark:text-neutral-300">
                                        • {split.category_name}
                                      </span>
                                      {split.memo !== null && (
                                        <span className="text-neutral-500 dark:text-neutral-400">
                                          ({split.memo})
                                        </span>
                                      )}
                                      <span className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400">
                                        {formatMoneyDisplay(
                                          split.amount,
                                          tx.currency,
                                        )}
                                      </span>
                                    </li>
                                  ),
                                )}
                              </ul>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 align-top text-xs text-neutral-700 dark:text-neutral-300">
                            {tx.transaction_type === "transfer" &&
                            tx.destination_account_name !== null
                              ? `${tx.account_name} → ${tx.destination_account_name}`
                              : tx.account_name}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 align-top text-xs">
                            {tx.is_split ? (
                              <span className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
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
                            className={`whitespace-nowrap px-4 py-3 align-top text-right font-mono text-xs font-semibold ${amountColor}`}
                          >
                            {amountPrefix}
                            {formatMoneyDisplay(tx.amount, tx.currency)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 align-top text-right">
                            <div className="inline-flex items-center gap-1.5">
                              <button
                                type="button"
                                disabled={isDeleting}
                                aria-expanded={isAttachmentsOpen}
                                onClick={(): void => {
                                  setExpandedAttachmentsTxId(
                                    isAttachmentsOpen ? null : tx.id,
                                  );
                                }}
                                className={
                                  isAttachmentsOpen
                                    ? "rounded bg-neutral-900 px-2 py-1 text-[11px] font-medium text-white dark:bg-neutral-100 dark:text-neutral-900"
                                    : "rounded border border-neutral-300 px-2 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                                }
                              >
                                {attachmentCount > 0
                                  ? `Receipts (${attachmentCount})`
                                  : "Receipts"}
                              </button>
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

                        {isAttachmentsOpen && (
                          <tr className="bg-neutral-50/70 dark:bg-neutral-950/50">
                            <td colSpan={6} className="px-4 py-4">
                              <div className="space-y-3">
                                <div className="flex flex-wrap items-center justify-between gap-3">
                                  <div>
                                    <p className="text-xs font-semibold text-neutral-900 dark:text-neutral-100">
                                      Receipts &amp; Attachments (
                                      {attachmentCount}/
                                      {MAX_ATTACHMENTS_PER_TRANSACTION})
                                    </p>
                                    <p className="text-[11px] text-neutral-500 dark:text-neutral-400">
                                      JPEG, PNG, WebP, or PDF up to 5 MiB.
                                      Stored privately and carried over if this
                                      transaction is edited.
                                    </p>
                                  </div>

                                  <label
                                    className={
                                      atLimit || isUploadingHere
                                        ? "inline-flex cursor-not-allowed items-center rounded-md bg-neutral-300 px-3 py-1.5 text-xs font-medium text-neutral-600 dark:bg-neutral-800 dark:text-neutral-500"
                                        : "inline-flex cursor-pointer items-center rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                                    }
                                  >
                                    <span>
                                      {isUploadingHere
                                        ? "Uploading..."
                                        : atLimit
                                          ? "Limit reached"
                                          : "Attach file"}
                                    </span>
                                    <input
                                      type="file"
                                      accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf"
                                      disabled={atLimit || isUploadingHere}
                                      onChange={(
                                        event: ChangeEvent<HTMLInputElement>,
                                      ): void => {
                                        void handleUploadAttachment(tx, event);
                                      }}
                                      className="sr-only"
                                    />
                                  </label>
                                </div>

                                {attachmentCount === 0 ? (
                                  <p className="text-xs text-neutral-500 dark:text-neutral-400">
                                    No receipts attached to this transaction
                                    yet.
                                  </p>
                                ) : (
                                  <ul className="divide-y divide-neutral-200 rounded-md border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900">
                                    {tx.attachments.map(
                                      (
                                        att: TransactionAttachmentResponse,
                                      ): ReactElement => {
                                        const isBusy: boolean =
                                          busyAttachmentId === att.id;
                                        const typeLabel: string =
                                          CONTENT_TYPE_LABELS[
                                            att.content_type
                                          ] ?? att.content_type;

                                        return (
                                          <li
                                            key={att.id}
                                            className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                                          >
                                            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                                              <span className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
                                                {typeLabel}
                                              </span>
                                              <span className="truncate font-medium text-neutral-900 dark:text-neutral-100">
                                                {att.original_filename}
                                              </span>
                                              <span className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400">
                                                {formatFileSize(att.size_bytes)}
                                              </span>
                                            </div>

                                            <div className="flex items-center gap-1.5">
                                              <button
                                                type="button"
                                                disabled={isBusy}
                                                onClick={(): void => {
                                                  void handleViewAttachment(
                                                    tx.id,
                                                    att,
                                                  );
                                                }}
                                                className="rounded border border-neutral-300 px-2 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                                              >
                                                View
                                              </button>
                                              <button
                                                type="button"
                                                disabled={isBusy}
                                                onClick={(): void => {
                                                  void handleDownloadAttachment(
                                                    tx.id,
                                                    att,
                                                  );
                                                }}
                                                className="rounded border border-neutral-300 px-2 py-1 text-[11px] font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
                                              >
                                                Download
                                              </button>
                                              <button
                                                type="button"
                                                disabled={isBusy}
                                                onClick={(): void => {
                                                  void handleDeleteAttachment(
                                                    tx,
                                                    att,
                                                  );
                                                }}
                                                className="rounded border border-red-200 px-2 py-1 text-[11px] font-medium text-red-700 hover:bg-red-50 disabled:opacity-50 dark:border-red-900/60 dark:text-red-400 dark:hover:bg-red-950/40"
                                              >
                                                Remove
                                              </button>
                                            </div>
                                          </li>
                                        );
                                      },
                                    )}
                                  </ul>
                                )}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {/* Image Preview Modal */}
      {previewModal !== null && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Preview of ${previewModal.attachment.original_filename}`}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          onClick={closePreviewModal}
        >
          <div
            className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-lg border border-neutral-200 bg-white shadow-xl dark:border-neutral-800 dark:bg-neutral-900"
            onClick={(event): void => {
              event.stopPropagation();
            }}
          >
            <div className="flex items-center justify-between gap-3 border-b border-neutral-200 px-4 py-3 dark:border-neutral-800">
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                  {previewModal.attachment.original_filename}
                </p>
                <p className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400">
                  {previewModal.attachment.content_type} ·{" "}
                  {formatFileSize(previewModal.attachment.size_bytes)}
                </p>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={(): void => {
                    void handleDownloadAttachment(
                      previewModal.transactionId,
                      previewModal.attachment,
                    );
                  }}
                  className="rounded-md border border-neutral-300 px-3 py-1.5 text-xs font-medium text-neutral-800 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-200 dark:hover:bg-neutral-800"
                >
                  Download
                </button>
                <button
                  type="button"
                  onClick={closePreviewModal}
                  className="rounded-md bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                >
                  Close
                </button>
              </div>
            </div>

            <div className="flex flex-1 items-center justify-center overflow-auto bg-neutral-100 p-4 dark:bg-neutral-950">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={previewModal.objectUrl}
                alt={previewModal.attachment.original_filename}
                className="max-h-[72vh] max-w-full rounded object-contain"
              />
            </div>
          </div>
        </div>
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
