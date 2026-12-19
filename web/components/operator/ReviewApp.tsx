"use client";

// Review: documents added as unreviewed (make kb-add) are marked reviewed here, so they can justify
// a write or a tool unlock. The judge-label review is its own page (make review-labels).
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { OperatorApi } from "@/lib/api";
import { ApiError, type ReviewDoc } from "@/lib/types";

import { OperatorLogin, useOperatorKey } from "./OperatorApp";

export function ReviewApp({ api, labelReviewUrl }: { api: OperatorApi; labelReviewUrl: string }) {
  const [key, setKey] = useOperatorKey();
  const [docs, setDocs] = useState<ReviewDoc[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (key === null) return;
    try {
      setDocs(await api.documents(key));
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setKey(null);
      else if (e instanceof ApiError && e.status === 503)
        setError("Document review isn't available yet: the document list hasn't been set up.");
      else setError("The document list couldn't be loaded. Nothing was changed.");
    }
  }, [api, key, setKey]);

  useEffect(() => {
    void load();
  }, [load]);

  if (key === null) return <OperatorLogin onLogin={setKey} />;
  const waiting = (docs ?? []).filter((d) => !d.reviewed);

  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <h1 className="text-xl font-bold">Review</h1>
        <Link className="text-sm text-primary underline" href="/operator">
          Operator console
        </Link>
      </header>
      <section aria-label="Documents to review" className="space-y-2">
        <h2 className="font-semibold">Documents waiting for review ({waiting.length})</h2>
        <p className="text-sm text-muted-foreground">
          An unreviewed document can be searched but can&apos;t justify a change or unlock a tool.
        </p>
        {error ? <Alert variant="warning">{error}</Alert> : null}
        {docs && !waiting.length && !error ? <p>No document is waiting.</p> : null}
        <ul className="space-y-2">
          {waiting.map((d) => (
            <li key={d.doc_id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border p-2">
              <span>
                <bdi>{d.title ?? d.doc_id}</bdi>
                {d.source ? <span className="text-xs text-muted-foreground"> ({d.source})</span> : null}
              </span>
              <Button
                size="sm"
                onClick={async () => {
                  try {
                    await api.review(key, d.doc_id);
                  } catch {
                    setError("That document couldn't be marked. Nothing was changed.");
                  }
                  await load();
                }}
              >
                Mark {d.title ?? d.doc_id} reviewed
              </Button>
            </li>
          ))}
        </ul>
      </section>
      <section aria-label="Judge labels" className="text-sm">
        <h2 className="font-semibold">Judge labels</h2>
        <p>
          Label review has its own page:{" "}
          <a className="text-primary underline" href={labelReviewUrl}>
            open label review
          </a>{" "}
          (started with make review-labels).
        </p>
      </section>
    </div>
  );
}
