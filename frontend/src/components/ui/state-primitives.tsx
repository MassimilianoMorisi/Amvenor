import type { ReactElement, ReactNode } from "react";

interface LoadingStateProps {
  readonly label?: string;
  readonly compact?: boolean;
}

export function LoadingState({
  label = "Loading...",
  compact = false,
}: LoadingStateProps): ReactElement {
  return (
    <div
      role="status"
      aria-live="polite"
      className={
        compact
          ? "inline-flex items-center gap-2 text-xs text-neutral-600 dark:text-neutral-400"
          : "flex flex-col items-center justify-center rounded-lg border border-neutral-200 bg-white p-8 text-center dark:border-neutral-800 dark:bg-neutral-900"
      }
    >
      <span
        aria-hidden="true"
        className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-neutral-300 border-t-neutral-900 dark:border-neutral-700 dark:border-t-neutral-100"
      />
      <span className={compact ? undefined : "mt-3 text-sm font-medium"}>
        {label}
      </span>
    </div>
  );
}

interface EmptyStateProps {
  readonly title: string;
  readonly description: string;
  readonly action?: ReactNode;
}

export function EmptyState({
  title,
  description,
  action,
}: EmptyStateProps): ReactElement {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-neutral-300 bg-white p-8 text-center dark:border-neutral-800 dark:bg-neutral-900/60">
      <h3 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
        {title}
      </h3>
      <p className="mt-1.5 max-w-md text-sm text-neutral-600 dark:text-neutral-400">
        {description}
      </p>
      {action !== undefined && <div className="mt-4">{action}</div>}
    </div>
  );
}

interface ErrorStateProps {
  readonly title?: string;
  readonly message: string;
  readonly code?: string;
  readonly status?: number;
  readonly onRetry?: () => void;
  readonly compact?: boolean;
}

export function ErrorState({
  title = "Something went wrong",
  message,
  code,
  status,
  onRetry,
  compact = false,
}: ErrorStateProps): ReactElement {
  const metadataLabel: string | null =
    code !== undefined
      ? status !== undefined && status > 0
        ? `${code} · HTTP ${status}`
        : code
      : status !== undefined && status > 0
        ? `HTTP ${status}`
        : null;

  if (compact) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-2 text-xs text-red-700 dark:text-red-400"
      >
        <span>
          {metadataLabel !== null ? `[${metadataLabel}] ` : ""}
          {message}
        </span>
        {onRetry !== undefined && (
          <button
            type="button"
            onClick={onRetry}
            className="underline hover:no-underline"
          >
            Retry
          </button>
        )}
      </div>
    );
  }

  return (
    <div
      role="alert"
      className="rounded-lg border border-red-200 bg-red-50/70 p-6 dark:border-red-900/60 dark:bg-red-950/30"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-red-900 dark:text-red-200">
          {title}
        </h3>
        {metadataLabel !== null && (
          <span className="rounded bg-red-100 px-2 py-0.5 font-mono text-xs text-red-800 dark:bg-red-900/50 dark:text-red-300">
            {metadataLabel}
          </span>
        )}
      </div>
      <p className="mt-1.5 text-sm text-red-800 dark:text-red-300">{message}</p>
      {onRetry !== undefined && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-800 transition-colors hover:bg-red-100 dark:border-red-800 dark:bg-red-950 dark:text-red-200 dark:hover:bg-red-900/50"
        >
          Try again
        </button>
      )}
    </div>
  );
}
