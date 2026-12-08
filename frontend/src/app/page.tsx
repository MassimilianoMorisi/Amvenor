import type { ReactElement } from "react";

import { SystemStatus } from "@/components/system-status";
import { EmptyState } from "@/components/ui/state-primitives";

export default function HomePage(): ReactElement {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
          Overview
        </h1>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          Frontend workspace and API connectivity status.
        </p>
      </div>

      <SystemStatus />

      <EmptyState
        title="No financial workspace configured yet"
        description="Authentication, accounts, transactions, and ledger-derived balances will be enabled in Phases 6–8."
      />
    </div>
  );
}
