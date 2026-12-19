import { describe, expect, it } from "vitest";

import { applyEvent, initialThread, reduce, waitingOnCustomer } from "@/lib/thread";
import type { ApprovalRow } from "@/lib/types";

const row: ApprovalRow = {
  approval_id: "t:c1",
  thread_id: "t",
  call_hash: "h",
  tool: "close_bank_account_7392",
  rule: "R7",
  reason: "irreversible",
  reversible: false,
  needs_operator: true,
  requested_at: 0,
  expires_at: 300,
  status: "awaiting_customer",
};

describe("thread events", () => {
  it("never repeats an entry when a resumed stream sends it again", () => {
    let s = initialThread();
    const e = { seq: 0, kind: "customer", data: { text: "hi" } };
    s = applyEvent(s, e);
    s = applyEvent(s, e);
    expect(s.entries).toHaveLength(1);
  });

  it("drops the pending copy when the host's customer event arrives", () => {
    let s = reduce(initialThread(), { type: "queued", pending: { messageId: "m1", text: "hi" } });
    s = applyEvent(s, { seq: 0, kind: "customer", data: { text: "hi", message_id: "m1" } });
    expect(s.pending).toHaveLength(0);
    expect(s.entries).toHaveLength(1);
  });

  it("marks an approval expired", () => {
    let s = applyEvent(initialThread(), { seq: 0, kind: "approval", data: { items: [row] } });
    expect(waitingOnCustomer(s)).toHaveLength(1);
    s = applyEvent(s, { seq: 1, kind: "approval_expired", data: { approval_id: "t:c1" } });
    expect(s.entries[0].type === "approval" && s.entries[0].rows[0].status).toBe("expired");
    expect(waitingOnCustomer(s)).toHaveLength(0);
  });

  it("follows take over, hand back and the autonomy setting", () => {
    let s = applyEvent(initialThread(), { seq: 0, kind: "takeover", data: {} });
    expect(s.takenOver).toBe(true);
    s = applyEvent(s, { seq: 1, kind: "handback", data: {} });
    expect(s.takenOver).toBe(false);
    s = applyEvent(s, { seq: 2, kind: "autonomy", data: { autonomy: "handle_it" } });
    expect(s.autonomy).toBe("handle_it");
  });
});
