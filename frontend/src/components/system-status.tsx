"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactElement } from "react";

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
      className="mt-8 w-full max-w-md rounded-lg border border-neutral-200 p-5"
    >
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium text-neutral-900">System Status</h2>
        <button
          type="button"
          onClick={handleRefresh}
          disabled={isLoading}
          className="rounded-md border border-neutral-300 px-3 py-1 text-xs font-medium text-neutral-800 hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isLoading ? "Checking..." : "Refresh"}
        </button>
      </div>

      <dl className="mt-4 space-y-3 text-sm">
        <div className="rounded-md bg-neutral-50 p-3">
          <dt className="text-xs font-medium text-neutral-500">
            API Liveness (<code>/api/v1/health</code>)
          </dt>
          <dd className="mt-1">
            {snapshot.health.status === "loading" && (
              <span className="text-neutral-500">Checking API...</span>
            )}
            {snapshot.health.status === "success" && (
              <span className="text-emerald-700">
                {snapshot.health.data.status} — {snapshot.health.data.service} (
                {snapshot.health.data.environment})
              </span>
            )}
            {snapshot.health.status === "error" && (
              <span className="text-red-700">
                [{snapshot.health.code}] {snapshot.health.message}
                {snapshot.health.httpStatus > 0
                  ? ` (HTTP ${snapshot.health.httpStatus})`
                  : ""}
              </span>
            )}
          </dd>
        </div>

        <div className="rounded-md bg-neutral-50 p-3">
          <dt className="text-xs font-medium text-neutral-500">
            Database Readiness (<code>/api/v1/health/ready</code>)
          </dt>
          <dd className="mt-1">
            {snapshot.readiness.status === "loading" && (
              <span className="text-neutral-500">Checking database...</span>
            )}
            {snapshot.readiness.status === "success" && (
              <span className="text-emerald-700">
                {snapshot.readiness.data.status} — database:{" "}
                {snapshot.readiness.data.database}
              </span>
            )}
            {snapshot.readiness.status === "error" && (
              <span className="text-red-700">
                [{snapshot.readiness.code}] {snapshot.readiness.message}
                {snapshot.readiness.httpStatus > 0
                  ? ` (HTTP ${snapshot.readiness.httpStatus})`
                  : ""}
              </span>
            )}
          </dd>
        </div>
      </dl>
    </section>
  );
}
