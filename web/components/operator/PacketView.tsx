"use client";

// The operator's escalation packet: all eight parts (HANDOFF "Escalation"), each drawn for
// reading: verification as a pill, plan steps with their state, evidence as sources, failed
// attempts as tool, code and message.
import {
  AlertOctagon,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Circle,
  CircleDot,
  ExternalLink,
  FileText,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import type { Packet } from "@/lib/types";
import { cn } from "@/lib/utils";
import { evidenceSource, parseFailure, sentence, verificationText } from "@/lib/view";
import { actionName } from "@/lib/words";

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "None";
  if (typeof v === "string") return v;
  return JSON.stringify(v, null, 1);
}

const SHOWN = 6;

function stepTone(status: string) {
  if (status === "done") return { icon: CheckCircle2, cls: "text-success", variant: "success" as const };
  if (status === "failed") return { icon: XCircle, cls: "text-destructive", variant: "danger" as const };
  if (status === "active") return { icon: CircleDot, cls: "text-primary", variant: "info" as const };
  return { icon: Circle, cls: "text-border-strong", variant: "secondary" as const };
}

function Part({ term, children, wide }: { term: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className={cn("rounded-xl border border-border bg-card p-3.5", wide ? "sm:col-span-2" : "")}>
      <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">{term}</dt>
      <dd className="mt-1.5 text-sm leading-relaxed text-foreground">{children}</dd>
    </div>
  );
}

export function PacketView({ packet, traceUrl }: { packet: Packet; traceUrl: string }) {
  const [allSources, setAllSources] = useState(false);
  const steps = (packet.plan?.steps ?? []) as { intent?: string; tool?: string; status?: string }[];
  const sources = (packet.evidence ?? []).map(evidenceSource).filter((s) => s !== null);
  const shownSources = allSources ? sources : sources.slice(0, SHOWN);
  const verification = verificationText(packet.verification);
  return (
    <section aria-label="Escalation packet" className="space-y-3">
      <div className="flex items-center gap-2">
        <span className="flex size-8 items-center justify-center rounded-lg bg-violet-soft text-violet-text">
          <AlertOctagon className="size-4" aria-hidden />
        </span>
        <h3 className="text-[15px] font-semibold tracking-tight">Escalation</h3>
      </div>
      <dl className="grid gap-3 sm:grid-cols-2">
        <Part term="Reason">
          <Badge variant="violet" className="font-mono text-[11px]">
            {show(packet.reason)}
          </Badge>
        </Part>
        <Part term="Verification">
          <Badge variant={verification.verified ? "success" : "warning"}>
            {verification.verified ? <BadgeCheck aria-hidden /> : <ShieldAlert aria-hidden />}
            {verification.text}
          </Badge>
        </Part>
        <Part term="Summary" wide>
          <span className="block whitespace-pre-wrap">{show(packet.summary)}</span>
        </Part>
        <Part term="Plan" wide>
          {steps.length ? (
            <ol className="space-y-1.5">
              {steps.map((s, i) => {
                const tone = stepTone(s.status ?? "");
                const label = s.intent ? s.intent : sentence(actionName(s.tool));
                return (
                  <li key={i} className="flex items-center gap-2.5">
                    <span className="w-5 shrink-0 text-end text-xs tabular-nums text-muted-foreground">{i + 1}</span>
                    <tone.icon className={cn("size-4 shrink-0", tone.cls)} aria-hidden />
                    <span className="min-w-0 flex-1">{label}</span>
                    <Badge variant={tone.variant}>{s.status ?? "unknown"}</Badge>
                  </li>
                );
              })}
            </ol>
          ) : (
            "No plan steps"
          )}
        </Part>
        <Part term="Evidence" wide>
          {sources.length ? (
            <>
              <ul className="grid gap-1.5 sm:grid-cols-2">
                {shownSources.map((s, i) => (
                  <li
                    key={`${s.docId}-${i}`}
                    className="flex min-w-0 items-start gap-2 rounded-lg border border-border bg-subtle px-2.5 py-2"
                  >
                    <FileText className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                    <span className="min-w-0">
                      <bdi className="block text-[13px] font-medium leading-snug">{s.title}</bdi>
                      {s.docId && s.docId !== s.title ? (
                        <bdi className="block truncate font-mono text-[11px] text-muted-foreground">{s.docId}</bdi>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
              {sources.length > SHOWN ? (
                <button
                  type="button"
                  aria-expanded={allSources}
                  onClick={() => setAllSources((v) => !v)}
                  className="mt-2 rounded-md text-[13px] font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {allSources ? "Show fewer sources" : `Show all ${sources.length} sources`}
                </button>
              ) : null}
            </>
          ) : (
            "None"
          )}
        </Part>
        <Part term="Failed attempts" wide>
          {packet.failed_attempts?.length ? (
            <ul className="space-y-2">
              {packet.failed_attempts.map((f, i) => {
                const p = parseFailure(f);
                return (
                  <li key={i} className="rounded-lg border border-[#f6c9cf] bg-destructive-soft/50 px-3 py-2">
                    {p.tool || p.code ? (
                      <>
                        <span className="flex flex-wrap items-center gap-2">
                          <code className="font-mono text-[12px] font-medium text-foreground">{p.tool}</code>
                          {p.code ? <Badge variant="danger">{p.code}</Badge> : null}
                        </span>
                        {p.message ? (
                          <span className="mt-1 block text-[13px] leading-snug text-muted-foreground">{p.message}</span>
                        ) : null}
                      </>
                    ) : (
                      <code className="font-mono text-xs">{f}</code>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            "None"
          )}
        </Part>
        <Part term="Suggested next action" wide>
          <span className="flex items-start gap-2 font-medium">
            <ArrowRight className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
            <span>{show(packet.suggested_next_action)}</span>
          </span>
        </Part>
        <Part term="Trace" wide>
          <a
            className="inline-flex items-center gap-1.5 font-medium text-primary underline underline-offset-4 hover:text-primary-strong"
            href={traceUrl}
            target="_blank"
            rel="noreferrer"
          >
            Open trace <bdi className="font-mono text-xs">{packet.trace_id}</bdi>
            <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </Part>
      </dl>
    </section>
  );
}
