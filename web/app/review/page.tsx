"use client";

import { PageLoading } from "@/components/brand/PageLoading";
import { ReviewApp } from "@/components/operator/ReviewApp";
import { useApi } from "@/lib/useApi";

const LABEL_REVIEW_URL = process.env.NEXT_PUBLIC_LABEL_REVIEW_URL || "http://127.0.0.1:8010/";

export default function ReviewPage() {
  const api = useApi();
  if (!api) return <PageLoading text="Loading…" />;
  return <ReviewApp api={api.operator} labelReviewUrl={LABEL_REVIEW_URL} />;
}
