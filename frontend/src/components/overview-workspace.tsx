"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import type { ReactElement } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { SystemStatus } from "@/components/system-status";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/state-primitives";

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

    const greetingName: string = user.display_name ?? user.email;

    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
              Welcome, {greetingName}
            </h1>
            <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
              Signed in as {user.email} · Base currency{" "}
              <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
                {user.base_currency}
              </span>
            </p>
          </div>
          <Link
            href="/profile"
            className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
          >
            Profile settings
          </Link>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <Link
            href="/accounts"
            className="rounded-lg border border-neutral-200 bg-white p-5 transition-colors hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900 dark:hover:border-neutral-600"
          >
            <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
              Accounts
            </h2>
            <p className="mt-1 text-xs text-neutral-600 dark:text-neutral-400">
              Manage cash, bank, and credit card accounts with opening balances.
            </p>
          </Link>

          <Link
            href="/transactions"
            className="rounded-lg border border-neutral-200 bg-white p-5 transition-colors hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900 dark:hover:border-neutral-600"
          >
            <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
              Transactions
            </h2>
            <p className="mt-1 text-xs text-neutral-600 dark:text-neutral-400">
              Record, edit, and reverse income, expenses, and transfers.
            </p>
          </Link>

          <Link
            href="/categories"
            className="rounded-lg border border-neutral-200 bg-white p-5 transition-colors hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900 dark:hover:border-neutral-600"
          >
            <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
              Categories
            </h2>
            <p className="mt-1 text-xs text-neutral-600 dark:text-neutral-400">
              Organize default and custom two-level income and expense
              categories.
            </p>
          </Link>
        </div>

        <SystemStatus />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          AMVENOR
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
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
