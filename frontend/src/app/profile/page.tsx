"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ChangeEvent, FormEvent, ReactElement } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { ErrorState, LoadingState } from "@/components/ui/state-primitives";
import {
  ApiClientError,
  extractValidationFieldErrors,
  updateProfile,
} from "@/lib/api";
import type { UpdateProfilePayload, UserResponse } from "@/lib/api";
import { SUPPORTED_CURRENCIES } from "@/lib/currencies";
import type { CurrencyOption } from "@/lib/currencies";

interface ProfileFormProps {
  readonly user: UserResponse;
  readonly onSaved: (updatedUser: UserResponse) => void;
}

function ProfileForm({ user, onSaved }: ProfileFormProps): ReactElement {
  const [displayName, setDisplayName] = useState<string>(
    user.display_name ?? "",
  );
  const [baseCurrency, setBaseCurrency] = useState<string>(
    user.base_currency ?? "",
  );
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<{
    readonly code: string;
    readonly status: number;
    readonly message: string;
  } | null>(null);
  const [savedNotice, setSavedNotice] = useState<boolean>(false);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  async function submitProfile(): Promise<void> {
    setFormError(null);
    setSavedNotice(false);
    setFieldErrors({});
    setIsSubmitting(true);

    const payload: UpdateProfilePayload = {
      display_name: displayName.trim() || null,
      ...(baseCurrency && baseCurrency !== user.base_currency
        ? { base_currency: baseCurrency }
        : {}),
    };

    try {
      const updatedUser: UserResponse = await updateProfile(payload);
      onSaved(updatedUser);
      setSavedNotice(true);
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
          message: "Unable to update your profile right now.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitProfile();
  }

  return (
    <div className="mx-auto max-w-lg space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Profile
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Manage your display name and base currency preference.
        </p>
      </div>

      <div className="rounded-lg border border-neutral-200 bg-white p-6 dark:border-neutral-800 dark:bg-neutral-900">
        {formError !== null && (
          <div className="mb-4">
            <ErrorState
              title="Profile update failed"
              code={formError.code}
              status={formError.status}
              message={formError.message}
            />
          </div>
        )}

        {savedNotice && (
          <div
            role="status"
            className="mb-4 rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
          >
            Profile changes saved.
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div>
            <label
              htmlFor="profile-email"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Email
            </label>
            <input
              id="profile-email"
              type="email"
              value={user.email}
              disabled
              className="mt-1.5 block w-full cursor-not-allowed rounded-md border border-neutral-200 bg-neutral-100 px-3 py-2 text-sm text-neutral-600 dark:border-neutral-800 dark:bg-neutral-950/60 dark:text-neutral-400"
            />
          </div>

          <div>
            <label
              htmlFor="profile-display-name"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Display name
            </label>
            <input
              id="profile-display-name"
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
              htmlFor="profile-base-currency"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Base currency
            </label>
            <select
              id="profile-base-currency"
              name="base_currency"
              value={baseCurrency}
              onChange={(event: ChangeEvent<HTMLSelectElement>): void => {
                setBaseCurrency(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            >
              {SUPPORTED_CURRENCIES.map(
                (currency: CurrencyOption): ReactElement => (
                  <option key={currency.code} value={currency.code}>
                    {currency.code} — {currency.name}
                  </option>
                ),
              )}
            </select>
            <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
              Editable only while no accounts or ledger entries exist.
            </p>
            {fieldErrors.base_currency !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.base_currency}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            {isSubmitting ? "Saving..." : "Save changes"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default function ProfilePage(): ReactElement {
  const router = useRouter();
  const { status, user, error, refreshSession, setAuthenticatedUser } =
    useAuth();

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace("/login");
    } else if (
      status === "authenticated" &&
      user !== null &&
      !user.onboarding_completed
    ) {
      router.replace("/onboarding");
    }
  }, [router, status, user]);

  if (status === "loading") {
    return <LoadingState label="Loading your profile..." />;
  }

  if (status === "error" && error !== null) {
    return (
      <ErrorState
        title="Unable to load your profile"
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
    !user.onboarding_completed
  ) {
    return <LoadingState label="Redirecting..." />;
  }

  return (
    <ProfileForm
      key={user.id}
      user={user}
      onSaved={(updatedUser: UserResponse): void => {
        setAuthenticatedUser(updatedUser);
      }}
    />
  );
}
