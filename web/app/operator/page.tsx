"use client";

import { OperatorApp } from "@/components/operator/OperatorApp";
import { useApi } from "@/lib/useApi";

export default function OperatorPage() {
  const api = useApi();
  if (!api)
    return (
      <p role="status" className="p-4">
        Loading…
      </p>
    );
  return <OperatorApp api={api.operator} />;
}
