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

export type Align = "left" | "center" | "right" | null;

export type Block =
  | { kind: "p"; text: string }
  | { kind: "ul" | "ol"; items: string[] }
  /** 1-3 from "#" to "###" (deeper ones are 3); 4 is a line that is only **bold**. */
  | { kind: "h"; level: 1 | 2 | 3 | 4; text: string }
  | { kind: "table"; head: string[]; align: Align[]; rows: string[][] }
  | { kind: "hr" };

const RULE = /^\s*(-{3,}|\*{3,}|_{3,})\s*$/;

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const HEADING = /^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/;
const BOLD_LINE = /^\s*\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)(:?)\s*$/;
const SEPARATOR = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

function cells(line: string): string[] {
  let t = line.trim();
  if (t.startsWith("|")) t = t.slice(1);
  if (t.endsWith("|") && !t.endsWith("\\|")) t = t.slice(0, -1);
  return t.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function alignOf(cell: string): Align {
  const c = cell.trim();
  const left = c.startsWith(":");
  const right = c.endsWith(":");
  return left && right ? "center" : right ? "right" : left ? "left" : null;
}

/** Splits a reply into the Markdown models write: paragraphs, "- item" and "1." lists, "#"
 * headings, a line that is only **bold** (a subheading) and pipe tables with a |---| row. */
export function blocks(text: string): Block[] {
  const out: Block[] = [];
  let para: string[] = [];
  const flush = () => {
    const t = para.join("\n").trim();
    if (t) out.push({ kind: "p", text: t });
    para = [];
  };
  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.includes("|") && i + 1 < lines.length && lines[i + 1].includes("-") && SEPARATOR.test(lines[i + 1])) {
      const head = cells(line);
      const sep = cells(lines[i + 1]);
      if (head.length > 1 || sep.length > 1 || line.trim().startsWith("|")) {
        flush();
        const rows: string[][] = [];
        let j = i + 2;
        for (; j < lines.length && lines[j].trim() && lines[j].includes("|"); j++) {
          const r = cells(lines[j]).slice(0, head.length);
          while (r.length < head.length) r.push("");
          rows.push(r);
        }
        out.push({ kind: "table", head, align: head.map((_, k) => (sep[k] ? alignOf(sep[k]) : null)), rows });
        i = j - 1;
        continue;
      }
    }
    if (RULE.test(line)) {
      flush();
      out.push({ kind: "hr" });
      continue;
    }
    const h = line.match(HEADING);
    const bold = h ? null : line.match(BOLD_LINE);
    if (h || bold) {
      flush();
      if (h) out.push({ kind: "h", level: Math.min(h[1].length, 3) as 1 | 2 | 3, text: h[2] });
      else out.push({ kind: "h", level: 4, text: plainItalics(bold![1]) + bold![2] });
      continue;
    }
    const b = line.match(BULLET);
    const n = b ? null : line.match(NUMBERED);
    if (b || n) {
      flush();
      const kind = b ? "ul" : "ol";
      const item = (b ?? n)![1];
      const last = out[out.length - 1];
      if (last && last.kind === kind) last.items.push(item);
      else out.push({ kind, items: [item] });
    } else if (!line.trim()) {
      flush();
    } else {
      para.push(line);
    }
  }
  flush();
  return out;
}

// *italic*: shown without its stars (no italics in the chat). "2 * 3" is left alone.
const ITALIC = /(?<![*\w])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![*\w])/g;
const BOLD = /\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)/g;

export function plainItalics(text: string): string {
  return text.replace(ITALIC, "$1");
}

/** Splits text into plain and **strong** runs; an unmatched marker stays as text. */
export function emphasis(text: string): { strong: boolean; text: string }[] {
  const out: { strong: boolean; text: string }[] = [];
  let last = 0;
  for (const m of text.matchAll(BOLD)) {
    if (m.index! > last) out.push({ strong: false, text: plainItalics(text.slice(last, m.index)) });
    out.push({ strong: true, text: plainItalics(m[1]) });
    last = m.index! + m[0].length;
  }
  if (last < text.length) out.push({ strong: false, text: plainItalics(text.slice(last)) });
  return out;
}

export type Run = { kind: "text" | "strong" | "code"; text: string };

/** Splits text into plain, **strong** and `code` runs; unmatched markers stay as text. */
export function inlineRuns(text: string): Run[] {
  const out: Run[] = [];
  const plain = (t: string) => {
    for (const r of emphasis(t)) if (r.text) out.push({ kind: r.strong ? "strong" : "text", text: r.text });
  };
  let last = 0;
  for (const m of text.matchAll(/`([^`\n]+)`/g)) {
    if (m.index! > last) plain(text.slice(last, m.index));
    out.push({ kind: "code", text: m[1] });
    last = m.index! + m[0].length;
  }
  if (last < text.length) plain(text.slice(last));
  return out;
}

export function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `m-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
