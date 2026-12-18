"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ChangeEvent, FormEvent, ReactElement } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { BrandLogo } from "@/components/layout/brand-logo";
import { ErrorState, LoadingState } from "@/components/ui/state-primitives";
import {
  ApiClientError,
  extractValidationFieldErrors,
  registerUser,
} from "@/lib/api";
import type { UserResponse } from "@/lib/api";

const MIN_PASSWORD_LENGTH = 12;

export default function RegisterPage(): ReactElement {
  const router = useRouter();
  const { status, user, setAuthenticatedUser } = useAuth();

  const [displayName, setDisplayName] = useState<string>("");
  const [email, setEmail] = useState<string>("");
  const [password, setPassword] = useState<string>("");
  const [confirmPassword, setConfirmPassword] = useState<string>("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<{
    readonly code: string;
    readonly status: number;
    readonly message: string;
  } | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (status === "authenticated" && user !== null) {
      router.replace(user.onboarding_completed ? "/" : "/onboarding");
    }
  }, [router, status, user]);

  if (status === "loading" || (status === "authenticated" && user !== null)) {
    return <LoadingState label="Checking your session..." />;
  }

  async function submitRegister(): Promise<void> {
    setFormError(null);
    const localErrors: Record<string, string> = {};

    if (password.length < MIN_PASSWORD_LENGTH) {
      localErrors.password = `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`;
    }
    if (password !== confirmPassword) {
      localErrors.confirmPassword = "Passwords do not match.";
    }

    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      return;
    }

    setFieldErrors({});
    setIsSubmitting(true);

    try {
      const createdUser: UserResponse = await registerUser({
        email: email.trim(),
        password,
        display_name: displayName.trim() || null,
      });
      setAuthenticatedUser(createdUser);
      router.push("/onboarding");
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
          message: "Unable to create your account right now.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitRegister();
  }

  return (
    <div className="mx-auto max-w-md">
      <div className="rounded-lg border border-neutral-200 bg-white p-6 dark:border-neutral-800 dark:bg-neutral-900">
        <div className="mb-5 flex justify-center">
          <BrandLogo variant="full" size="sm" priority />
        </div>
        <h1 className="text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Create your AMVENOR account
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Set up your account first, then pick your base currency during
          onboarding.
        </p>

        {formError !== null && (
          <div className="mt-4">
            <ErrorState
              title="Registration failed"
              code={formError.code}
              status={formError.status}
              message={formError.message}
            />
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          <div>
            <label
              htmlFor="register-display-name"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Display name{" "}
              <span className="font-normal text-neutral-500">(optional)</span>
            </label>
            <input
              id="register-display-name"
              name="display_name"
              type="text"
              autoComplete="name"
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
              htmlFor="register-email"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Email
            </label>
            <input
              id="register-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setEmail(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            {fieldErrors.email !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.email}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="register-password"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Password
            </label>
            <input
              id="register-password"
              name="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={MIN_PASSWORD_LENGTH}
              value={password}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setPassword(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-400">
              Minimum {MIN_PASSWORD_LENGTH} characters.
            </p>
            {fieldErrors.password !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.password}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="register-confirm-password"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Confirm password
            </label>
            <input
              id="register-confirm-password"
              name="confirmPassword"
              type="password"
              autoComplete="new-password"
              required
              value={confirmPassword}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setConfirmPassword(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            {fieldErrors.confirmPassword !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.confirmPassword}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            {isSubmitting ? "Creating account..." : "Create account"}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-neutral-600 dark:text-neutral-400">
          Already have an account?{" "}
          <Link
            href="/login"
            className="font-medium text-neutral-900 underline hover:no-underline dark:text-neutral-100"
          >
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
