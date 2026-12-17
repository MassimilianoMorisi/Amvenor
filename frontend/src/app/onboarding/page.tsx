"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ChangeEvent, FormEvent, ReactElement } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { BrandLogo } from "@/components/layout/brand-logo";
import { ErrorState, LoadingState } from "@/components/ui/state-primitives";
import {
  ApiClientError,
  extractValidationFieldErrors,
  updateProfile,
} from "@/lib/api";
import type { UserResponse } from "@/lib/api";
import { SUPPORTED_CURRENCIES } from "@/lib/currencies";
import type { CurrencyOption } from "@/lib/currencies";

interface OnboardingFormProps {
  readonly user: UserResponse;
  readonly onCompleted: (updatedUser: UserResponse) => void;
}

function OnboardingForm({
  user,
  onCompleted,
}: OnboardingFormProps): ReactElement {
  const [displayName, setDisplayName] = useState<string>(
    user.display_name ?? "",
  );
  const [baseCurrency, setBaseCurrency] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<{
    readonly code: string;
    readonly status: number;
    readonly message: string;
  } | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  async function submitOnboarding(): Promise<void> {
    setFormError(null);
    if (!baseCurrency) {
      setFieldErrors({ base_currency: "Please select a base currency." });
      return;
    }

    setFieldErrors({});
    setIsSubmitting(true);

    try {
      const updatedUser: UserResponse = await updateProfile({
        display_name: displayName.trim() || null,
        base_currency: baseCurrency,
      });
      onCompleted(updatedUser);
    } catch (error: unknown) {
      if (error instanceof ApiClientError) {
        const extracted: Record<string, string> =
          extractValidationFieldErrors(error);
        if (Object.keys(extracted).length > 0) {
          setFieldErrors(extracted);
        } else {
          setFormError({
            code: error.code,
            status: error.status,
            message: error.message,
          });
        }
      } else {
        setFormError({
          code: "unexpected_error",
          status: 0,
          message: "Unable to complete onboarding right now.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitOnboarding();
  }

  return (
    <div className="mx-auto max-w-md">
      <div className="rounded-lg border border-neutral-200 bg-white p-6 dark:border-neutral-800 dark:bg-neutral-900">
        <div className="mb-5 flex justify-center">
          <BrandLogo variant="full" size="sm" priority />
        </div>
        <p className="text-xs font-medium uppercase tracking-wide text-neutral-500 dark:text-neutral-400">
          Onboarding
        </p>
        <h1 className="mt-1 text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Choose your base currency
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          All accounts and ledger totals in the MVP use this currency. You can
          still change it later until your first financial record is created.
        </p>

        {formError !== null && (
          <div className="mt-4">
            <ErrorState
              title="Could not save onboarding settings"
              code={formError.code}
              status={formError.status}
              message={formError.message}
            />
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          <div>
            <label
              htmlFor="onboarding-display-name"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Display name{" "}
              <span className="font-normal text-neutral-500">(optional)</span>
            </label>
            <input
              id="onboarding-display-name"
              name="display_name"
              type="text"
              maxLength={100}
              value={displayName}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setDisplayName(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            {fieldErrors.display_name !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.display_name}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="onboarding-base-currency"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Base currency
            </label>
            <select
              id="onboarding-base-currency"
              name="base_currency"
              required
              value={baseCurrency}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setBaseCurrency(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            >
              <option value="">Select a currency...</option>
              {SUPPORTED_CURRENCIES.map(
                (currency: CurrencyOption): ReactElement => (
                  <option key={currency.code} value={currency.code}>
                    {currency.code} — {currency.name}
                  </option>
                ),
              )}
            </select>
            {fieldErrors.base_currency !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.base_currency}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            {isSubmitting ? "Saving..." : "Continue to workspace"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default function OnboardingPage(): ReactElement {
  const router = useRouter();
  const { status, user, error, refreshSession, setAuthenticatedUser } =
    useAuth();

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace("/login");
    } else if (
      status === "authenticated" &&
      user !== null &&
      user.onboarding_completed
    ) {
      router.replace("/");
    }
  }, [router, status, user]);

  if (status === "loading") {
    return <LoadingState label="Checking your session..." />;
  }

  if (status === "error" && error !== null) {
    return (
      <ErrorState
        title="Unable to verify your session"
        code={error.code}
        status={error.status}
        message={error.message}
        onRetry={(): void => {
          void refreshSession();
        }}
      />
    );
  }

  if (
    status !== "authenticated" ||
    user === null ||
    user.onboarding_completed
  ) {
    return <LoadingState label="Redirecting..." />;
  }

  return (
    <OnboardingForm
      key={user.id}
      user={user}
      onCompleted={(updatedUser: UserResponse): void => {
        setAuthenticatedUser(updatedUser);
        router.push("/");
      }}
    />
  );
}
