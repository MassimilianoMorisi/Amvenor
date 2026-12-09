"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import type { ReactElement } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { ErrorState, LoadingState } from "@/components/ui/state-primitives";
import type { UserResponse } from "@/lib/api";

interface RequireOnboardedUserProps {
  readonly loadingLabel?: string;
  readonly children: (user: UserResponse) => ReactElement;
}

export function RequireOnboardedUser({
  loadingLabel = "Checking your session...",
  children,
}: RequireOnboardedUserProps): ReactElement {
  const router = useRouter();
  const { status, user, error, refreshSession } = useAuth();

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
    return <LoadingState label={loadingLabel} />;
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
    !user.onboarding_completed
  ) {
    return <LoadingState label="Redirecting..." />;
  }

  return children(user);
}
