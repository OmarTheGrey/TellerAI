"use client";

// Reply text with its [doc:<id>] markers turned into numbered source buttons, and the Markdown
// models write (headings, lists, tables, **bold**, `code`) drawn as such. A source button opens
// the policy passage, with the cited span marked.
import { BookOpenText, FileText } from "lucide-react";
import { Fragment, useEffect, useState } from "react";

import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import type { CustomerApi } from "@/lib/api";
import { type Align, blocks, inlineRuns, splitCitations } from "@/lib/text";
import type { Citation, PolicyDoc } from "@/lib/types";
import { cn } from "@/lib/utils";

function Marked({ content, span }: { content: string; span?: string }) {
  const at = span ? content.indexOf(span) : -1;
  const body = "whitespace-pre-wrap text-[15px] leading-7 text-foreground";
  if (!span || at < 0) return <p className={body}>{content}</p>;
  return (
    <p className={body}>
      {content.slice(0, at)}
      <mark
        className="rounded-md bg-[#fde68a] px-1 py-0.5 text-foreground shadow-[inset_0_-2px_0_#f59e0b] [box-decoration-break:clone]"
        data-testid="cited-span"
      >
        {span}
      </mark>
      {content.slice(at + span.length)}
    </p>
  );
}

export function PassageDialog({
  api,
  citation,
  onClose,
}: {
  api: Pick<CustomerApi, "policy">;
  citation: Citation | null;
  onClose: () => void;
}) {
  const [doc, setDoc] = useState<PolicyDoc | null>(null);
  const [failed, setFailed] = useState(false);
  const docId = citation?.doc_id;
  useEffect(() => {
    if (!docId) return;
    let live = true;
    setDoc(null);
    setFailed(false);
    api.policy(docId).then(
      (d) => live && setDoc(d),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [api, docId]);
  return (
    <Dialog open={citation !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <div className="flex items-start gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary-strong">
            <BookOpenText className="size-5" aria-hidden />
          </span>
          <div className="min-w-0 space-y-1">
            <DialogTitle>{doc?.title ?? "Policy"}</DialogTitle>
            <DialogDescription>
              Bank policy <bdi className="font-mono text-xs">{citation?.doc_id}</bdi>
            </DialogDescription>
          </div>
        </div>
        <div className="rounded-xl border border-border bg-subtle p-4">
          {failed ? (
            <p role="alert" className="text-sm">
              This policy couldn&apos;t be opened right now. Nothing was changed.
            </p>
          ) : doc ? (
            <Marked content={doc.content} span={citation?.span} />
          ) : (
            <div role="status" className="space-y-2">
              <span className="text-sm text-muted-foreground">Opening the policy…</span>
              <span aria-hidden className="block h-3 w-11/12 animate-pulse rounded bg-muted" />
              <span aria-hidden className="block h-3 w-9/12 animate-pulse rounded bg-muted" />
            </div>
          )}
        </div>
        {citation?.span && doc ? (
          <p className="flex items-center gap-2 text-xs text-muted-foreground">
            <span aria-hidden className="inline-block size-3 rounded-sm bg-[#fde68a] shadow-[inset_0_-2px_0_#f59e0b]" />
            The highlighted passage is the part Teller relied on.
          </p>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

const ALIGN: Record<NonNullable<Align>, string> = { left: "text-left", center: "text-center", right: "text-right" };

export function CitedText({
  text,
  citations,
  onOpen,
}: {
  text: string;
  citations: Citation[];
  onOpen: (c: Citation) => void;
}) {
  const parts = splitCitations(text);
  const byId = new Map(citations.map((c) => [c.doc_id, c]));
  // Source numbers count across the whole reply, whichever paragraph, list item, heading or table
  // cell holds them.
  const number = new Map<string, number>();
  for (const p of parts) if (p.kind === "cite") number.set(p.docId, p.n);
  const markers = new Set(number.keys());
  const extra = citations.filter((c) => !markers.has(c.doc_id));
  const inline = (chunk: string) =>
    splitCitations(chunk).map((p, i) =>
      p.kind === "text" ? (
        <Fragment key={i}>
          {inlineRuns(p.text).map((r, j) =>
            r.kind === "strong" ? (
              <strong key={j} className="font-semibold text-foreground">
                {r.text}
              </strong>
            ) : r.kind === "code" ? (
              <code
                key={j}
                className="rounded-md border border-border bg-muted px-1.5 py-px font-mono text-[0.85em] text-foreground"
              >
                {r.text}
              </code>
            ) : (
              <span key={j}>{r.text}</span>
            ),
          )}
        </Fragment>
      ) : (
        <button
          key={i}
          type="button"
          className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px items-center justify-center rounded-full border border-[#cfdcff] bg-primary-soft px-1.5 align-middle text-[11px] font-bold leading-none text-primary-strong transition-colors hover:border-primary hover:bg-primary hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1"
          aria-label={`Source ${number.get(p.docId) ?? p.n}: open the policy`}
          onClick={() => onOpen(byId.get(p.docId) ?? { doc_id: p.docId })}
        >
          {number.get(p.docId) ?? p.n}
        </button>
      ),
    );
  return (
    <>
      <div className="space-y-3 text-[15px] leading-7">
        {blocks(text).map((b, i) => {
          switch (b.kind) {
            case "p":
              return (
                <p key={i} className="whitespace-pre-wrap">
                  {inline(b.text)}
                </p>
              );
            case "ul":
              return (
                <ul key={i} className="space-y-1.5 ps-1">
                  {b.items.map((it, j) => (
                    <li key={j} className="flex gap-2.5">
                      <span aria-hidden className="mt-[11px] size-1.5 shrink-0 rounded-full bg-primary" />
                      <span className="min-w-0">{inline(it)}</span>
                    </li>
                  ))}
                </ul>
              );
            case "ol":
              return (
                <ol key={i} className="list-none space-y-1.5 ps-0 [counter-reset:item]">
                  {b.items.map((it, j) => (
                    <li key={j} className="flex gap-2.5">
                      <span
                        aria-hidden
                        className="mt-[3px] flex size-[22px] shrink-0 items-center justify-center rounded-full bg-primary-soft text-[11px] font-bold text-primary-strong"
                      >
                        {j + 1}
                      </span>
                      <span className="min-w-0">{inline(it)}</span>
                    </li>
                  ))}
                </ol>
              );
            case "h": {
              if (b.level === 1)
                return (
                  <h3 key={i} className="pt-1 text-lg font-bold leading-snug tracking-tight">
                    {inline(b.text)}
                  </h3>
                );
              if (b.level === 2)
                return (
                  <h4 key={i} className="pt-1 text-base font-bold leading-snug tracking-tight">
                    {inline(b.text)}
                  </h4>
                );
              return (
                <h5
                  key={i}
                  className={cn(
                    "pt-1 font-semibold leading-snug",
                    b.level === 3 ? "text-[15px]" : "text-[13px] uppercase tracking-[0.06em] text-muted-foreground",
                  )}
                >
                  {inline(b.text)}
                </h5>
              );
            }
            case "table":
              return (
                <div key={i} className="scroll-quiet -mx-1 overflow-x-auto px-1">
                  <table className="w-full min-w-max border-separate border-spacing-0 overflow-hidden rounded-xl border border-border text-sm leading-6">
                    <thead>
                      <tr className="bg-subtle">
                        {b.head.map((h, j) => (
                          <th
                            key={j}
                            scope="col"
                            className={cn(
                              "border-b border-border px-3 py-2 text-start text-xs font-semibold uppercase tracking-[0.04em] text-muted-foreground",
                              b.align[j] ? ALIGN[b.align[j]!] : "",
                            )}
                          >
                            {inline(h)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {b.rows.map((r, j) => (
                        <tr key={j} className="even:bg-subtle/70">
                          {r.map((c, k) => (
                            <td
                              key={k}
                              className={cn(
                                "px-3 py-2 align-top tabular-nums",
                                j < b.rows.length - 1 ? "border-b border-border" : "",
                                b.align[k] ? ALIGN[b.align[k]!] : "",
                              )}
                            >
                              {inline(c)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              );
            case "hr":
              return <hr key={i} className="border-border" />;
          }
        })}
      </div>
      {extra.length ? (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
          <span className="font-semibold text-muted-foreground">Sources:</span>
          {extra.map((c, i) => (
            <button
              key={c.doc_id}
              type="button"
              className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-border bg-subtle px-2.5 py-1 font-medium text-foreground transition-colors hover:border-primary/50 hover:bg-primary-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-label={`Source ${markers.size + i + 1}: open the policy`}
              onClick={() => onOpen(c)}
            >
              <FileText className="size-3.5 shrink-0 text-primary" aria-hidden />
              <bdi className="truncate font-mono text-[11px]">{c.doc_id}</bdi>
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}
