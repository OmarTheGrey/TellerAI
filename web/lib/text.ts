// Text helpers: reading direction for Arabic and mixed messages, and citation markers.

const ARABIC = /[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]/g;
const LATIN = /[A-Za-z]/g;

/** Right-to-left when Arabic letters are at least as many as Latin ones. */
export function direction(text: string): "rtl" | "ltr" {
  const ar = (text.match(ARABIC) || []).length;
  const la = (text.match(LATIN) || []).length;
  return ar > 0 && ar >= la ? "rtl" : "ltr";
}

export type Part = { kind: "text"; text: string } | { kind: "cite"; docId: string; n: number };

const MARKER = /\[doc:([^\]\s]+)\]/g;

/** Splits reply text into plain text and numbered citation markers ([doc:<id>]). */
export function splitCitations(text: string): Part[] {
  const parts: Part[] = [];
  const numbers = new Map<string, number>();
  let last = 0;
  for (const m of text.matchAll(MARKER)) {
    if (m.index! > last) parts.push({ kind: "text", text: text.slice(last, m.index) });
    const id = m[1];
    if (!numbers.has(id)) numbers.set(id, numbers.size + 1);
    parts.push({ kind: "cite", docId: id, n: numbers.get(id)! });
    last = m.index! + m[0].length;
  }
  if (last < text.length) parts.push({ kind: "text", text: text.slice(last) });
  return parts;
}

export function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `m-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
