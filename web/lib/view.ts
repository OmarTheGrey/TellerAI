// Pure helpers for how the pages present a conversation: grouping tool steps into one "What Teller
// did" timeline, the identity status the thread shows, initials and relative times. They read the
// reducer's state; they never change it.

import type { Entry } from "./thread";

export type ToolEntry = Extract<Entry, { type: "tool" }>;

export type Row = { kind: "entry"; entry: Entry } | { kind: "tools"; key: string; entries: ToolEntry[] };

/** Entries in order, with each run of consecutive tool steps gathered into one row. */
export function groupEntries(entries: Entry[]): Row[] {
  const rows: Row[] = [];
  for (const e of entries) {
    const last = rows[rows.length - 1];
    if (e.type === "tool") {
      if (last && last.kind === "tools") last.entries.push(e);
      else rows.push({ kind: "tools", key: `tools-${e.key}`, entries: [e] });
    } else {
      rows.push({ kind: "entry", entry: e });
    }
  }
  return rows;
}

export type IdentityStatus = "verified" | "checking" | "unverified";

/** What the conversation shows about the customer's identity check. */
export function identityStatus(entries: Entry[]): IdentityStatus {
  let checking = false;
  for (const e of entries) {
    if (e.type === "tool" && e.data.tool === "log_verification" && e.data.ok) return "verified";
    if (
      e.type === "approval" &&
      e.rows.some((r) => (r.tool || r.call?.tool) === "log_verification" && r.status === "awaiting_customer")
    )
      checking = true;
  }
  return checking ? "checking" : "unverified";
}

/** "Mia Smith" -> "MS"; "" -> "". */
export function initials(name: string | null | undefined): string {
  if (!name) return "";
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "";
  const first = parts[0][0] ?? "";
  const last = parts.length > 1 ? (parts[parts.length - 1][0] ?? "") : "";
  return (first + last).toUpperCase();
}

/** A time as "just now", "4 min ago", "2 h ago" or a date. Accepts epoch seconds or milliseconds. */
export function relativeTime(ts: number | null | undefined, now: number = Date.now()): string {
  if (!ts) return "";
  const ms = ts > 1e12 ? ts : ts * 1000;
  const diff = Math.round((now - ms) / 1000);
  if (diff < 0) return new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (diff < 45) return "just now";
  if (diff < 3600) return `${Math.max(1, Math.round(diff / 60))} min ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`;
  return new Date(ms).toLocaleDateString([], { month: "short", day: "numeric" });
}

export type ToolKind = "search" | "read" | "identity" | "unlock" | "card" | "money" | "change";

/** The kind of step a tool is, for its icon. */
export function toolKind(tool: string, writes: boolean): ToolKind {
  const t = tool.toLowerCase();
  if (t === "log_verification") return "identity";
  if (t.startsWith("unlock_") || t.startsWith("give_")) return "unlock";
  if (t.includes("search") || t.startsWith("kb_")) return "search";
  if (/transfer|payment|credit|refund|deposit|withdraw/.test(t) && writes) return "money";
  if (/card/.test(t) && writes) return "card";
  if (!writes || t.startsWith("get_") || t.startsWith("list_") || t.startsWith("find_")) return "read";
  return "change";
}

// --- the escalation packet ---------------------------------------------------------------------

export interface Failure {
  tool: string;
  code: string;
  message: string;
  raw: string;
}

/** 'tool: {"code":"POLICY_BLOCKED","message":"..."}' -> its parts. A cut-off JSON part is read as
 * far as it goes; anything else is kept as the raw string. */
export function parseFailure(raw: string): Failure {
  const at = raw.indexOf(":");
  const brace = raw.indexOf("{");
  if (at < 0 || brace < 0 || brace < at) return { tool: "", code: "", message: "", raw };
  const tool = raw.slice(0, at).trim();
  const rest = raw.slice(brace);
  try {
    const j = JSON.parse(rest) as Record<string, unknown>;
    return { tool, code: String(j.code ?? ""), message: String(j.message ?? ""), raw };
  } catch {
    const code = rest.match(/"code"\s*:\s*"([^"]*)"/)?.[1] ?? "";
    const msg = rest.match(/"message"\s*:\s*"((?:[^"\\]|\\.)*)/)?.[1] ?? "";
    return { tool, code, message: msg.replace(/\\"/g, '"'), raw };
  }
}

export interface Source {
  docId: string;
  title: string;
}

/** An evidence item ({doc_id, title} or a plain string) as a source. */
export function evidenceSource(e: unknown): Source | null {
  if (typeof e === "string") return { docId: e, title: e };
  if (e && typeof e === "object") {
    const o = e as Record<string, unknown>;
    const docId = typeof o.doc_id === "string" ? o.doc_id : "";
    const title = typeof o.title === "string" && o.title ? o.title : docId;
    if (docId || title) return { docId, title };
  }
  return null;
}

/** A verification object as a short line: "Verified · customer 123" or "Not verified". */
export function verificationText(v: unknown): { verified: boolean; text: string } {
  const o = v && typeof v === "object" ? (v as Record<string, unknown>) : {};
  const id = o.customer_id ?? o.user_id;
  const verified = o.verified === true || (o.verified === undefined && Boolean(id));
  if (!verified) return { verified: false, text: "Not verified" };
  return { verified: true, text: id ? `Verified · customer ${String(id)}` : "Verified" };
}

/** A sentence-case label: "look up the bank's policy" -> "Look up the bank's policy". */
export function sentence(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}
