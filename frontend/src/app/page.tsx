import type { ReactElement } from "react";

import { SystemStatus } from "@/components/system-status";

export default function HomePage(): ReactElement {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center p-8">
      <h1 className="text-3xl font-semibold tracking-tight">AMVENOR</h1>
      <p className="mt-2 text-sm text-neutral-600">
        Your entire financial life, beautifully organized.
      </p>
      <SystemStatus />
    </main>
  );
}
