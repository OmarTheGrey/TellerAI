"use client";

// "What Teller did": every tool step of a turn in one compact, collapsible timeline, reads
// included. It only describes; changes keep their own card (ToolCard) with Undo.
import {
  ArrowLeftRight,
  ChevronDown,
  CreditCard,
  FileSearch,
  KeyRound,
  type LucideIcon,
  PencilLine,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useId, useState } from "react";

import type { ToolData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { sentence, type ToolKind, toolKind } from "@/lib/view";
import { actionName } from "@/lib/words";

const ICON: Record<ToolKind, LucideIcon> = {
  search: Search,
  read: FileSearch,
  identity: ShieldCheck,
  unlock: KeyRound,
  card: CreditCard,
  money: ArrowLeftRight,
  change: PencilLine,
};

function state(d: ToolData): { text: string; tone: "ok" | "fail" | "check" } {
  if (d.ok) return { text: "Completed", tone: "ok" };
  if (d.outcome_unknown) return { text: "Checking", tone: "check" };
  if (d.unavailable) return { text: "Not available", tone: "fail" };
  return { text: "Not allowed", tone: "fail" };
}

const TONE = {
  ok: "bg-success-soft text-success-text",
  fail: "bg-destructive-soft text-destructive-text",
  check: "bg-warning-soft text-warning-text",
};

const DOT = { ok: "bg-success", fail: "bg-destructive", check: "bg-warning" };

export function ActivityTimeline({ steps, defaultOpen = false }: { steps: ToolData[]; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  if (!steps.length) return null;
  const failed = steps.filter((s) => !s.ok).length;
  const preview = steps.slice(0, 3);
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card/80 shadow-card">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-3 px-3 py-2 text-start transition-colors hover:bg-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
      >
        <span className="flex -space-x-1.5" aria-hidden>
          {preview.map((s, i) => {
            const Icon = ICON[toolKind(s.tool, s.writes)];
            return (
              <span
                key={i}
                className="flex size-6 items-center justify-center rounded-full border-2 border-card bg-primary-soft text-primary-strong"
              >
                <Icon className="size-3" />
              </span>
            );
          })}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-xs font-semibold text-foreground">What Teller did</span>
          <span className="block truncate text-xs text-muted-foreground">
            {steps.length} {steps.length === 1 ? "step" : "steps"}
            {failed ? `, ${failed} not completed` : ""} · {sentence(actionName(steps[0].tool))}
            {steps.length > 1 ? ` and ${steps.length - 1} more` : ""}
          </span>
        </span>
        <ChevronDown
          className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open ? "rotate-180" : "")}
          aria-hidden
        />
      </button>
      {open ? (
        <ol id={id} aria-label="Steps Teller took" className="border-t border-border px-3 py-2.5">
          {steps.map((s, i) => {
            const Icon = ICON[toolKind(s.tool, s.writes)];
            const st = state(s);
            return (
              <li key={`${s.call_id}-${i}`} className="relative flex items-center gap-3 py-1.5">
                {i < steps.length - 1 ? (
                  <span aria-hidden className="absolute start-[13px] top-[30px] h-[calc(100%-18px)] w-px bg-border" />
                ) : null}
                <span className="relative flex size-7 shrink-0 items-center justify-center rounded-full border border-border bg-subtle text-foreground">
                  <Icon className="size-3.5" aria-hidden />
                  <span
                    aria-hidden
                    className={cn("absolute -bottom-0.5 -end-0.5 size-2.5 rounded-full border-2 border-card", DOT[st.tone])}
                  />
                </span>
                <span className="min-w-0 flex-1 text-[13px] text-foreground">{sentence(actionName(s.tool))}</span>
                <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold", TONE[st.tone])}>
                  {st.text}
                </span>
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}
