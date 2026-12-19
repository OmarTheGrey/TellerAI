"use client";

// Reply text with its [doc:<id>] markers turned into numbered source buttons. A button opens the
// policy passage, with the cited span marked.
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import type { CustomerApi } from "@/lib/api";
import { splitCitations } from "@/lib/text";
import type { Citation, PolicyDoc } from "@/lib/types";

function Marked({ content, span }: { content: string; span?: string }) {
  const at = span ? content.indexOf(span) : -1;
  if (!span || at < 0) return <p className="whitespace-pre-wrap">{content}</p>;
  return (
    <p className="whitespace-pre-wrap">
      {content.slice(0, at)}
      <mark className="rounded bg-warning/40 px-0.5" data-testid="cited-span">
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
        <DialogTitle>{doc?.title ?? "Policy"}</DialogTitle>
        <DialogDescription>
          Bank policy <bdi>{citation?.doc_id}</bdi>
        </DialogDescription>
        {failed ? (
          <p role="alert">This policy couldn&apos;t be opened right now. Nothing was changed.</p>
        ) : doc ? (
          <Marked content={doc.content} span={citation?.span} />
        ) : (
          <p role="status">Opening the policy…</p>
        )}
      </DialogContent>
    </Dialog>
  );
}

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
  const markers = new Set(parts.filter((p) => p.kind === "cite").map((p) => (p as { docId: string }).docId));
  const extra = citations.filter((c) => !markers.has(c.doc_id));
  return (
    <>
      <p className="whitespace-pre-wrap">
        {parts.map((p, i) =>
          p.kind === "text" ? (
            <span key={i}>{p.text}</span>
          ) : (
            <Button
              key={i}
              variant="link"
              size="sm"
              className="mx-0.5 h-auto px-0.5 py-0 align-baseline text-xs"
              aria-label={`Source ${p.n}: open the policy`}
              onClick={() => onOpen(byId.get(p.docId) ?? { doc_id: p.docId })}
            >
              [{p.n}]
            </Button>
          ),
        )}
      </p>
      {extra.length ? (
        <p className="mt-1 text-xs">
          Sources:{" "}
          {extra.map((c, i) => (
            <Button
              key={c.doc_id}
              variant="link"
              size="sm"
              className="h-auto px-1 py-0 text-xs"
              aria-label={`Source ${markers.size + i + 1}: open the policy`}
              onClick={() => onOpen(c)}
            >
              <bdi>{c.doc_id}</bdi>
            </Button>
          ))}
        </p>
      ) : null}
    </>
  );
}
