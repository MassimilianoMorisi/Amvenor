"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactElement } from "react";

import { ErrorState, LoadingState } from "@/components/ui/state-primitives";
import { ApiClientError, getHealth, getReadiness } from "@/lib/api";
import type { HealthResponse, ReadinessResponse } from "@/lib/api";

type EndpointState<TData> =
  | { readonly status: "loading" }
  | { readonly status: "success"; readonly data: TData }
  | {
      readonly status: "error";
      readonly httpStatus: number;
      readonly code: string;
      readonly message: string;
    };

interface SystemStatusSnapshot {
  readonly health: EndpointState<HealthResponse>;
  readonly readiness: EndpointState<ReadinessResponse>;
}

const LOADING_SNAPSHOT: SystemStatusSnapshot = {
  health: { status: "loading" },
  readiness: { status: "loading" },
};

function toEndpointError(reason: unknown): EndpointState<never> {
  if (reason instanceof ApiClientError) {
    return {
      status: "error",
      httpStatus: reason.status,
      code: reason.code,
      message: reason.message,
    };
  }

  return {
    status: "error",
    httpStatus: 0,
    code: "unexpected_error",
    message: "An unexpected client error occurred.",
  };
}

function toEndpointState<TData>(
  result: PromiseSettledResult<TData>,
): EndpointState<TData> {
  if (result.status === "fulfilled") {
    return { status: "success", data: result.value };
  }
  return toEndpointError(result.reason);
}

async function fetchSystemStatus(
  signal: AbortSignal,
): Promise<SystemStatusSnapshot> {
  const [healthResult, readinessResult]: [
    PromiseSettledResult<HealthResponse>,
    PromiseSettledResult<ReadinessResponse>,
  ] = await Promise.allSettled([getHealth(signal), getReadiness(signal)]);

  return {
    health: toEndpointState(healthResult),
    readiness: toEndpointState(readinessResult),
  };
}

export function SystemStatus(): ReactElement {
  const [snapshot, setSnapshot] =
    useState<SystemStatusSnapshot>(LOADING_SNAPSHOT);
  const controllerRef = useRef<AbortController | null>(null);

  const isLoading: boolean =
    snapshot.health.status === "loading" ||
    snapshot.readiness.status === "loading";

  useEffect(() => {
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;

    void fetchSystemStatus(controller.signal).then(
      (nextSnapshot: SystemStatusSnapshot) => {
        if (!controller.signal.aborted) {
          setSnapshot(nextSnapshot);
        }
      },
    );

    return (): void => {
      controller.abort();
    };
  }, []);

  const handleRefresh = useCallback((): void => {
    controllerRef.current?.abort();
    const controller: AbortController = new AbortController();
    controllerRef.current = controller;

    setSnapshot(LOADING_SNAPSHOT);
    void fetchSystemStatus(controller.signal).then(
      (nextSnapshot: SystemStatusSnapshot) => {
        if (!controller.signal.aborted) {
          setSnapshot(nextSnapshot);
        }
      },
    );
  }, []);

  return (
    <section
      aria-label="Backend connectivity status"
      className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900"
    >
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
            System Connectivity
          </h2>
          <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
            Same-origin <code>/api/v1</code> checks via Next.js proxy
          </p>
        </div>
        <button
          type="button"
          onClick={handleRefresh}
          disabled={isLoading}
          className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-950 dark:text-neutral-200 dark:hover:bg-neutral-800"
        >
          {isLoading ? "Checking..." : "Refresh"}
        </button>
      </div>

      <dl className="mt-4 grid gap-3 sm:grid-cols-2">
        <div className="rounded-md border border-neutral-200/80 bg-neutral-50 p-3.5 dark:border-neutral-800 dark:bg-neutral-950/60">
          <dt className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
            API Liveness (<code>/api/v1/health</code>)
          </dt>
          <dd className="mt-1.5">
            {snapshot.health.status === "loading" && (
              <LoadingState compact label="Checking API..." />
            )}
            {snapshot.health.status === "success" && (
              <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                {snapshot.health.data.status} — {snapshot.health.data.service} (
                {snapshot.health.data.environment})
              </span>
            )}
            {snapshot.health.status === "error" && (
              <ErrorState
                compact
                code={snapshot.health.code}
                status={snapshot.health.httpStatus}
                message={snapshot.health.message}
              />
            )}
          </dd>
        </div>

        <div className="rounded-md border border-neutral-200/80 bg-neutral-50 p-3.5 dark:border-neutral-800 dark:bg-neutral-950/60">
          <dt className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
            Database Readiness (<code>/api/v1/health/ready</code>)
          </dt>
          <dd className="mt-1.5">
            {snapshot.readiness.status === "loading" && (
              <LoadingState compact label="Checking database..." />
            )}
            {snapshot.readiness.status === "success" && (
              <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                {snapshot.readiness.data.status} — database:{" "}
                {snapshot.readiness.data.database}
              </span>
            )}
            {snapshot.readiness.status === "error" && (
              <ErrorState
                compact
                code={snapshot.readiness.code}
                status={snapshot.readiness.httpStatus}
                message={snapshot.readiness.message}
              />
            )}
          </dd>
        </div>
      </dl>
    </section>
  );
}
