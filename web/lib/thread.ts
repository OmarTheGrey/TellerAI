// A conversation as the customer sees it, built from the host's events. Pure, so it is tested
// without a browser.

import type {
  ApprovalRow,
  Autonomy,
  HandoverData,
  ReplyData,
  ServerEvent,
  ToolData,
} from "./types";
import { autonomyText, words } from "./words";

export type Entry =
  | { type: "customer"; key: string; text: string; undoOf?: number }
  | { type: "reply"; key: string; seq: number; data: ReplyData }
  | { type: "tool"; key: string; seq: number; data: ToolData }
  | { type: "approval"; key: string; seq: number; rows: ApprovalRow[] }
  | { type: "handover"; key: string; seq: number; data: HandoverData }
  | { type: "operator"; key: string; seq: number; text: string }
  | { type: "escalate"; key: string; seq: number; text: string }
  | { type: "notice"; key: string; seq: number; text: string };

export interface Pending {
  messageId: string;
  text: string;
  undoOf?: number;
  /** Withdraw a waiting request first (Talk to a person). */
  withdraw?: boolean;
}

export interface ThreadState {
  threadId: string | null;
  entries: Entry[];
  lastSeq: number;
  autonomy: Autonomy;
  takenOver: boolean;
  busy: boolean;
  connection: "open" | "lost";
  wasLost: boolean;
  pending: Pending[];
  error: string | null;
}

export const initialThread = (autonomy: Autonomy = "ask_important"): ThreadState => ({
  threadId: null,
  entries: [],
  lastSeq: -1,
  autonomy,
  takenOver: false,
  busy: false,
  connection: "open",
  wasLost: false,
  pending: [],
  error: null,
});

export type Action =
  | { type: "event"; event: ServerEvent }
  | { type: "queued"; pending: Pending }
  | { type: "sent"; messageId: string; threadId: string }
  | { type: "dropped"; messageId: string; error: string | null }
  | { type: "busy"; busy: boolean }
  | { type: "connection"; state: "open" | "lost" }
  | { type: "thread"; threadId: string }
  | { type: "forget" }
  | { type: "autonomy"; autonomy: Autonomy }
  | { type: "error"; error: string | null };

function updateRows(entries: Entry[], id: string, patch: Partial<ApprovalRow>): Entry[] {
  return entries.map((e) =>
    e.type === "approval" && e.rows.some((r) => r.approval_id === id)
      ? {
          ...e,
          rows: e.rows.map((r) => (r.approval_id === id ? { ...r, ...patch } : r)),
        }
      : e,
  );
}

export function applyEvent(s: ThreadState, ev: ServerEvent): ThreadState {
  if (ev.seq <= s.lastSeq) return s; // already seen: a resumed stream never repeats an entry
  const key = `e${ev.seq}`;
  const d = ev.data as Record<string, unknown>;
  const next: ThreadState = { ...s, lastSeq: ev.seq };
  const push = (e: Entry) => ({ ...next, entries: [...s.entries, e] });
  switch (ev.kind) {
    case "customer": {
      const id = d.message_id as string | undefined;
      const pending = id ? s.pending.filter((p) => p.messageId !== id) : s.pending;
      return {
        ...push({
          type: "customer",
          key,
          text: String(d.text ?? ""),
          undoOf: d.undo_of as number | undefined,
        }),
        pending,
      };
    }
    case "reply":
      return push({ type: "reply", key, seq: ev.seq, data: d as unknown as ReplyData });
    case "tool":
      return push({ type: "tool", key, seq: ev.seq, data: d as unknown as ToolData });
    case "approval":
      return push({
        type: "approval",
        key,
        seq: ev.seq,
        rows: (d.items as ApprovalRow[]) ?? [],
      });
    case "approval_update":
      return { ...next, entries: updateRows(s.entries, String(d.approval_id), d as Partial<ApprovalRow>) };
    case "approval_expired":
      return { ...next, entries: updateRows(s.entries, String(d.approval_id), { status: "expired" }) };
    case "escalate":
      return push({ type: "escalate", key, seq: ev.seq, text: String(d.message || words.escalated) });
    case "handover":
      return push({ type: "handover", key, seq: ev.seq, data: d as unknown as HandoverData });
    case "handover_done":
      return {
        ...next,
        entries: s.entries.map((e) =>
          e.type === "handover" && e.data.handover_id === d.handover_id
            ? {
                ...e,
                data: {
                  ...e.data,
                  status: d.ok ? "done" : "failed",
                  ok: Boolean(d.ok),
                  code: d.code as string | undefined,
                },
              }
            : e,
        ),
      };
    case "takeover":
      return { ...push({ type: "notice", key, seq: ev.seq, text: words.takeover }), takenOver: true };
    case "operator":
      return push({ type: "operator", key, seq: ev.seq, text: String(d.text ?? "") });
    case "handback":
      return { ...push({ type: "notice", key, seq: ev.seq, text: words.handback }), takenOver: false };
    case "autonomy": {
      const a = d.autonomy as Autonomy;
      return {
        ...push({ type: "notice", key, seq: ev.seq, text: `Setting: ${autonomyText[a]?.label ?? a}` }),
        autonomy: a,
      };
    }
    default:
      return next;
  }
}

export function reduce(s: ThreadState, a: Action): ThreadState {
  switch (a.type) {
    case "event":
      return applyEvent(s, a.event);
    case "queued":
      return { ...s, pending: [...s.pending, a.pending], error: null };
    case "sent":
      return { ...s, threadId: s.threadId ?? a.threadId };
    case "dropped":
      return { ...s, pending: s.pending.filter((p) => p.messageId !== a.messageId), error: a.error };
    case "busy":
      return { ...s, busy: a.busy };
    case "connection":
      return {
        ...s,
        connection: a.state,
        wasLost: a.state === "lost" ? true : s.wasLost,
      };
    case "thread":
      return { ...s, threadId: a.threadId };
    case "forget":
      // The host no longer recognises this browser's conversation: start a clean one.
      return { ...s, threadId: null, entries: [], lastSeq: -1, takenOver: false };
    case "autonomy":
      return { ...s, autonomy: a.autonomy };
    case "error":
      return { ...s, error: a.error };
  }
}

/** Approval rows still open: waiting on the customer or on the bank. */
export function openApprovals(s: ThreadState): ApprovalRow[] {
  return s.entries.flatMap((e) =>
    e.type === "approval"
      ? e.rows.filter((r) => r.status === "awaiting_customer" || r.status === "awaiting_operator")
      : [],
  );
}

/** The approval rows still waiting on the customer. */
export function waitingOnCustomer(s: ThreadState): ApprovalRow[] {
  return s.entries.flatMap((e) =>
    e.type === "approval" ? e.rows.filter((r) => r.status === "awaiting_customer") : [],
  );
}
