"use client";

// Replay a conversation event by event.
import { useState } from "react";

import type { ServerEvent } from "@/lib/types";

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
    default:
      return `${e.kind}${d && Object.keys(d).length ? `: ${JSON.stringify(d)}` : ""}`;
  }
}

export function Replay({ events }: { events: ServerEvent[] }) {
  const [at, setAt] = useState(events.length);
  const shown = events.slice(0, Math.min(at, events.length));
  return (
    <section aria-label="Replay" className="space-y-2 text-sm">
      <h3 className="font-semibold">Replay</h3>
      <label className="flex items-center gap-2">
        <span>
          Event {Math.min(at, events.length)} of {events.length}
        </span>
        <input
          type="range"
          min={0}
          max={events.length}
          value={Math.min(at, events.length)}
          onChange={(e) => setAt(Number(e.target.value))}
          aria-label="Replay position"
        />
      </label>
      <ol className="max-h-64 space-y-1 overflow-y-auto rounded-md border border-border p-2" dir="auto">
        {shown.map((e) => (
          <li key={e.seq}>
            <bdi>{line(e)}</bdi>
          </li>
        ))}
      </ol>
    </section>
  );
}
