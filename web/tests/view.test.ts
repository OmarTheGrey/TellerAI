import { describe, expect, it } from "vitest";

import { applyEvent, initialThread } from "@/lib/thread";
import type { ServerEvent } from "@/lib/types";
import {
  evidenceSource,
  groupEntries,
  identityStatus,
  initials,
  parseFailure,
  relativeTime,
  sentence,
  toolKind,
  verificationText,
} from "@/lib/view";

const tool = (name: string, ok = true, writes = false) => ({
  kind: "tool",
  data: { call_id: name, tool: name, ok, attempt: 1, writes, reversible: false, undo_tool: null },
});

function state(events: Omit<ServerEvent, "seq">[]) {
  return events.reduce((s, e, i) => applyEvent(s, { ...e, seq: i }), initialThread());
}

describe("groupEntries", () => {
  it("gathers consecutive tool steps into one row and keeps everything in order", () => {
    const s = state([
      { kind: "customer", data: { text: "hi" } },
      tool("get_user_details"),
      tool("search_policy"),
      { kind: "reply", data: { text: "ok", citations: [], confidence: null, progress: null, no_policy: false } },
      tool("freeze_debit_card_3892", true, true),
    ]);
    const rows = groupEntries(s.entries);
    expect(rows.map((r) => (r.kind === "tools" ? `tools:${r.entries.length}` : r.entry.type))).toEqual([
      "customer",
      "tools:2",
      "reply",
      "tools:1",
    ]);
  });
});

describe("identityStatus", () => {
  it("is unverified, then checking while the customer is asked, then verified once recorded", () => {
    expect(identityStatus(initialThread().entries)).toBe("unverified");
    const asked = state([
      {
        kind: "approval",
        data: { items: [{ approval_id: "a", tool: "log_verification", status: "awaiting_customer", reversible: false }] },
      },
    ]);
    expect(identityStatus(asked.entries)).toBe("checking");
    const done = state([tool("log_verification", true, true)]);
    expect(identityStatus(done.entries)).toBe("verified");
    expect(identityStatus(state([tool("log_verification", false, true)]).entries)).toBe("unverified");
  });
});

describe("small helpers", () => {
  it("makes initials", () => {
    expect(initials("Mia Smith")).toBe("MS");
    expect(initials("  ada  ")).toBe("A");
    expect(initials("Mary Ann Lee")).toBe("ML");
    expect(initials("")).toBe("");
  });

  it("says how long ago, from seconds or milliseconds", () => {
    const now = Date.UTC(2025, 0, 1, 12, 0, 0);
    expect(relativeTime(now / 1000 - 10, now)).toBe("just now");
    expect(relativeTime(now - 5 * 60_000, now)).toBe("5 min ago");
    expect(relativeTime(now / 1000 - 3 * 3600, now)).toBe("3 h ago");
    expect(relativeTime(0, now)).toBe("");
  });

  it("names the kind of each tool step", () => {
    expect(toolKind("search_policy", false)).toBe("search");
    expect(toolKind("KB_search", false)).toBe("search");
    expect(toolKind("get_user_details", false)).toBe("read");
    expect(toolKind("log_verification", true)).toBe("identity");
    expect(toolKind("unlock_discoverable_agent_tool", true)).toBe("unlock");
    expect(toolKind("freeze_debit_card_3892", true)).toBe("card");
    expect(toolKind("transfer_funds_2210", true)).toBe("money");
    expect(toolKind("close_bank_account_7392", true)).toBe("change");
  });

  it("starts a label with a capital", () => {
    expect(sentence("look up the bank's policy")).toBe("Look up the bank's policy");
  });
});

describe("escalation packet parts", () => {
  it("reads a failed attempt's tool, code and message, even when the JSON is cut off", () => {
    const whole = parseFailure('get_cards: {"code":"POLICY_BLOCKED","message":"verify first","retryable":false}');
    expect(whole).toMatchObject({ tool: "get_cards", code: "POLICY_BLOCKED", message: "verify first" });
    const cut = parseFailure('get_cards: {"code":"POLICY_BLOCKED","message":"get_cards: verify the customer first (two of dat');
    expect(cut).toMatchObject({ tool: "get_cards", code: "POLICY_BLOCKED", message: "get_cards: verify the customer first (two of dat" });
    expect(parseFailure("apply_credit: POLICY_BLOCKED")).toMatchObject({ tool: "", code: "", raw: "apply_credit: POLICY_BLOCKED" });
  });

  it("reads evidence as sources", () => {
    expect(evidenceSource({ doc_id: "doc_1", title: "Fees" })).toEqual({ docId: "doc_1", title: "Fees" });
    expect(evidenceSource({ doc_id: "doc_2" })).toEqual({ docId: "doc_2", title: "doc_2" });
    expect(evidenceSource("doc_3")).toEqual({ docId: "doc_3", title: "doc_3" });
    expect(evidenceSource(null)).toBeNull();
  });

  it("reads verification as a short line", () => {
    expect(verificationText({ verified: true, customer_id: "123" })).toEqual({ verified: true, text: "Verified · customer 123" });
    expect(verificationText({ verified: false, customer_id: null })).toEqual({ verified: false, text: "Not verified" });
    expect(verificationText(null).verified).toBe(false);
  });
});
