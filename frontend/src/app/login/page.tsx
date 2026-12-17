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
  loginUser,
} from "@/lib/api";
import type { UserResponse } from "@/lib/api";

export default function LoginPage(): ReactElement {
  const router = useRouter();
  const { status, user, setAuthenticatedUser } = useAuth();

  const [email, setEmail] = useState<string>("");
  const [password, setPassword] = useState<string>("");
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

  async function submitLogin(): Promise<void> {
    setFormError(null);
    setFieldErrors({});
    setIsSubmitting(true);

    try {
      const authenticatedUser: UserResponse = await loginUser({
        email: email.trim(),
        password,
      });
      setAuthenticatedUser(authenticatedUser);
      router.push(authenticatedUser.onboarding_completed ? "/" : "/onboarding");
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
          message: "Unable to sign in right now. Please try again.",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submitLogin();
  }

  return (
    <div className="mx-auto max-w-md">
      <div className="rounded-lg border border-neutral-200 bg-white p-6 dark:border-neutral-800 dark:bg-neutral-900">
        <div className="mb-5 flex justify-center">
          <BrandLogo variant="full" size="sm" priority />
        </div>
        <h1 className="text-xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Sign in to AMVENOR
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Enter your credentials to access your financial workspace.
        </p>

        {formError !== null && (
          <div className="mt-4">
            <ErrorState
              title="Sign in failed"
              code={formError.code}
              status={formError.status}
              message={formError.message}
            />
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          <div>
            <label
              htmlFor="login-email"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Email
            </label>
            <input
              id="login-email"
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
              htmlFor="login-password"
              className="block text-xs font-medium text-neutral-700 dark:text-neutral-300"
            >
              Password
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event: ChangeEvent<HTMLInputElement>): void => {
                setPassword(event.target.value);
              }}
              className="mt-1.5 block w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-100 dark:focus:border-neutral-300"
            />
            {fieldErrors.password !== undefined && (
              <p className="mt-1 text-xs text-red-700 dark:text-red-400">
                {fieldErrors.password}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
          >
            {isSubmitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-neutral-600 dark:text-neutral-400">
          New to AMVENOR?{" "}
          <Link
            href="/register"
            className="font-medium text-neutral-900 underline hover:no-underline dark:text-neutral-100"
          >
            Create an account
          </Link>
        </p>
      </div>
    </div>
  );
}
