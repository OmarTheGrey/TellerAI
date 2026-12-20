"use client";

// Review: documents added as unreviewed (make kb-add) are marked reviewed here, so they can justify
// a write or a tool unlock. The judge-label review is its own page (make review-labels).
import { CheckCircle2, Clock3, ExternalLink, FileText, Info, Tags } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { OperatorApi } from "@/lib/api";
import { ApiError, type ReviewDoc } from "@/lib/types";

import { OperatorLogin, useOperatorKey } from "./OperatorApp";
import { StaffBar } from "./StaffBar";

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
  const all = docs ?? [];
  const waiting = all.filter((d) => !d.reviewed);
  // Waiting documents first, then the reviewed ones.
  const rows = [...waiting, ...all.filter((d) => d.reviewed)];

  return (
    <div className="min-h-dvh bg-canvas">
      <StaffBar title="Document review" current="/review" onSignOut={() => setKey(null)} />
      <div className="mx-auto max-w-5xl space-y-5 px-4 py-6 sm:px-6">
        <section aria-label="Documents to review" className="rounded-2xl border border-border bg-card shadow-card">
          <div className="flex flex-wrap items-start gap-4 border-b border-border p-5">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary-strong">
              <FileText className="size-5" aria-hidden />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-base font-semibold tracking-tight">Documents waiting for review ({waiting.length})</h2>
              <p className="mt-1 flex items-start gap-1.5 text-sm text-muted-foreground">
                <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>An unreviewed document can be searched but can&apos;t justify a change or unlock a tool.</span>
              </p>
            </div>
            <div className="flex gap-2 text-xs">
              <Badge variant="warning" dot>
                {waiting.length} waiting
              </Badge>
              <Badge variant="success" dot>
                {all.length - waiting.length} reviewed
              </Badge>
            </div>
          </div>
          <div className="p-5 pt-4">
            {error ? <Alert variant="warning">{error}</Alert> : null}
            {docs && !waiting.length && !error ? (
              <p className="mb-3 flex items-center gap-2 rounded-xl border border-[#c6ead4] bg-success-soft px-3 py-2.5 text-sm font-medium text-success-text">
                <CheckCircle2 className="size-4" aria-hidden />
                No document is waiting.
              </p>
            ) : null}
            {rows.length ? (
              <div className="scroll-quiet overflow-x-auto rounded-xl border border-border">
                <table className="w-full min-w-[560px] text-sm">
                  <thead>
                    <tr className="bg-subtle text-start text-xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                      <th scope="col" className="px-4 py-2.5 text-start">
                        Document
                      </th>
                      <th scope="col" className="px-4 py-2.5 text-start">
                        Source
                      </th>
                      <th scope="col" className="px-4 py-2.5 text-start">
                        Status
                      </th>
                      <th scope="col" className="px-4 py-2.5 text-end">
                        <span className="sr-only">Action</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rows.map((d) => (
                      <tr key={d.doc_id} className="transition-colors hover:bg-subtle/60">
                        <td className="px-4 py-3 align-middle">
                          <bdi className="block font-medium text-foreground">{d.title ?? d.doc_id}</bdi>
                          {d.title ? (
                            <bdi className="block font-mono text-[11px] text-muted-foreground">{d.doc_id}</bdi>
                          ) : null}
                        </td>
                        <td className="px-4 py-3 align-middle text-xs text-muted-foreground">
                          {d.source ? <bdi className="font-mono">{d.source}</bdi> : "Not recorded"}
                        </td>
                        <td className="px-4 py-3 align-middle">
                          {d.reviewed ? (
                            <Badge variant="success">
                              <CheckCircle2 aria-hidden /> Reviewed
                            </Badge>
                          ) : (
                            <Badge variant="warning">
                              <Clock3 aria-hidden /> Unreviewed
                            </Badge>
                          )}
                        </td>
                        <td className="px-4 py-3 text-end align-middle">
                          {d.reviewed ? null : (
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
                              <CheckCircle2 aria-hidden />
                              Mark {d.title ?? d.doc_id} reviewed
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : docs === null && !error ? (
              <p role="status" className="text-sm text-muted-foreground">
                Loading the document list…
              </p>
            ) : null}
          </div>
        </section>

        <section aria-label="Judge labels" className="flex flex-wrap items-center gap-4 rounded-2xl border border-border bg-card p-5 shadow-card">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-violet-soft text-violet-text">
            <Tags className="size-5" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-semibold tracking-tight">Judge labels</h2>
            <p className="mt-0.5 text-sm text-muted-foreground">
              Label review has its own page:{" "}
              <a className="font-medium text-primary underline underline-offset-4 hover:text-primary-strong" href={labelReviewUrl}>
                open label review
              </a>{" "}
              (started with make review-labels).
            </p>
          </div>
          <ExternalLink className="size-4 text-muted-foreground" aria-hidden />
        </section>
      </div>
    </div>
  );
}
