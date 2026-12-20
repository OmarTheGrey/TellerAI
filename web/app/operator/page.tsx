"use client";

import { PageLoading } from "@/components/brand/PageLoading";
import { OperatorApp } from "@/components/operator/OperatorApp";
import { useApi } from "@/lib/useApi";

export default function OperatorPage() {
  const api = useApi();
  if (!api) return <PageLoading text="Loading…" />;
  return <OperatorApp api={api.operator} />;
}
