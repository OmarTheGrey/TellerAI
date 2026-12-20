"use client";

// Replay a conversation event by event, as a vertical timeline.
import {
  Bot,
  CheckCircle2,
  Circle,
  Headset,
  type LucideIcon,
  MessageSquare,
  ShieldCheck,
  UserRound,
  Wrench,
  XCircle,
} from "lucide-react";
import { useState } from "react";

import type { ServerEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

function line(e: ServerEvent): string {
  const d = e.data as Record<string, unknown>;
  switch (e.kind) {
    case "customer":
      return `Customer: ${d.text}`;
    case "reply":
      return `Teller: ${d.text}`;
    case "operator":
      return `Operator: ${d.text}`;
    case "tool":
      return `Tool ${d.tool}: ${d.ok ? "ok" : `failed (${d.code})`}`;
    case "approval":
      return `Approval requested (${((d.items as unknown[]) ?? []).length})`;
    case "approval_update":
      return `Approval ${d.approval_id}: ${d.status}`;
    case "approval_expired":
      return `Approval ${d.approval_id}: expired`;
    case "escalate":
      return `Escalated${d.reason ? ` (${d.reason})` : ""}: ${d.message ?? ""}`.trim();
    case "takeover":
      return "Staff took over the conversation";
    case "handback":
      return "Handed back to Teller";
    case "handover":
      return `Step handed to the customer: ${d.tool}`;
    case "handover_done":
      return `Customer step ${d.tool ?? ""}: ${d.ok ? "ok" : "failed"}`;
    case "autonomy":
      return `Setting: ${d.autonomy}`;
    default:
      return `${e.kind}${d && Object.keys(d).length ? `: ${JSON.stringify(d)}` : ""}`;
  }
}

function look(e: ServerEvent): { icon: LucideIcon; dot: string; label: string } {
  const d = e.data as Record<string, unknown>;
  switch (e.kind) {
    case "customer":
      return { icon: UserRound, dot: "bg-primary-soft text-primary-strong", label: "Customer" };
    case "reply":
      return { icon: Bot, dot: "bg-ink text-white", label: "Reply" };
    case "operator":
      return { icon: Headset, dot: "bg-violet-soft text-violet-text", label: "Staff" };
    case "tool":
      return d.ok
        ? { icon: CheckCircle2, dot: "bg-success-soft text-success-text", label: "Tool" }
        : { icon: XCircle, dot: "bg-destructive-soft text-destructive-text", label: "Tool failed" };
    case "approval":
    case "approval_update":
    case "approval_expired":
      return {
        icon: ShieldCheck,
        dot: d.status === "approved" ? "bg-success-soft text-success-text" : "bg-warning-soft text-warning-text",
        label: "Approval",
      };
    case "escalate":
    case "takeover":
    case "handback":
      return { icon: Headset, dot: "bg-violet-soft text-violet-text", label: "Hand-off" };
    case "handover":
    case "handover_done":
      return { icon: Wrench, dot: "bg-primary-soft text-primary-strong", label: "Customer step" };
    case "autonomy":
      return { icon: MessageSquare, dot: "bg-muted text-muted-foreground", label: "Setting" };
    default:
      return { icon: Circle, dot: "bg-muted text-muted-foreground", label: "Event" };
  }
}

export function Replay({ events }: { events: ServerEvent[] }) {
  const [at, setAt] = useState(events.length);
  const pos = Math.min(at, events.length);
  const shown = events.slice(0, pos);
  return (
    <section aria-label="Replay" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-[15px] font-semibold tracking-tight">Replay</h3>
        <label className="flex flex-1 items-center justify-end gap-3 text-xs font-medium text-muted-foreground sm:max-w-sm">
          <span className="shrink-0 tabular-nums">
            Event {pos} of {events.length}
          </span>
          <input
            type="range"
            min={0}
            max={events.length}
            value={pos}
            onChange={(e) => setAt(Number(e.target.value))}
            aria-label="Replay position"
            className="h-1.5 w-full min-w-24 cursor-pointer accent-[#0f62fe]"
          />
        </label>
      </div>
      <ol
        className="scroll-quiet max-h-[28rem] overflow-y-auto rounded-xl border border-border bg-card px-3 py-3"
        dir="auto"
      >
        {shown.length === 0 ? (
          <li className="px-1 py-2 text-sm text-muted-foreground">Move the slider to step through the conversation.</li>
        ) : null}
        {shown.map((e, i) => {
          const l = look(e);
          const last = i === shown.length - 1;
          const message = ["customer", "reply", "operator", "escalate"].includes(e.kind);
          return (
            <li key={e.seq} className="relative flex gap-3 pb-3 last:pb-0">
              {!last ? <span aria-hidden className="absolute start-[13px] top-7 h-[calc(100%-22px)] w-px bg-border" /> : null}
              <span
                aria-hidden
                className={cn("relative z-[1] flex size-7 shrink-0 items-center justify-center rounded-full", l.dot)}
              >
                <l.icon className="size-3.5" />
              </span>
              <div className="min-w-0 flex-1 pt-0.5">
                <span aria-hidden className="block text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                  #{e.seq} · {l.label}
                </span>
                <bdi
                  className={cn(
                    "mt-0.5 block whitespace-pre-wrap break-words text-[13px] leading-relaxed",
                    message ? "text-foreground" : "font-mono text-xs text-muted-foreground",
                  )}
                >
                  {line(e)}
                </bdi>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
