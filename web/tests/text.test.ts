import { describe, expect, it } from "vitest";

import { direction, splitCitations } from "@/lib/text";
import { actionName, plainReason, words } from "@/lib/words";

describe("direction", () => {
  it("reads Arabic right to left and English left to right", () => {
    expect(direction("مرحبا، أريد معرفة الرسوم")).toBe("rtl");
    expect(direction("Hello, what is this fee?")).toBe("ltr");
  });
  it("reads a mostly Arabic message with English words right to left", () => {
    expect(direction("لماذا تم خصم fee من حسابي الشهر الماضي")).toBe("rtl");
    expect(direction("Why was I charged رسوم this month on my account")).toBe("ltr");
  });
});

describe("citations", () => {
  it("numbers each document once, in order", () => {
    const parts = splitCitations("A [doc:x] and B [doc:y] and again [doc:x].");
    expect(parts.filter((p) => p.kind === "cite")).toEqual([
      { kind: "cite", docId: "x", n: 1 },
      { kind: "cite", docId: "y", n: 2 },
      { kind: "cite", docId: "x", n: 1 },
    ]);
  });
});

describe("plain words", () => {
  it("names tools as actions", () => {
    expect(actionName("freeze_debit_card_3892")).toBe("freeze debit card");
  });
  it("never shows a percentage as a reason", () => {
    expect(plainReason("I'm 95% sure")).toBe("");
    expect(plainReason("Backed by a matching policy")).toBe("Backed by a matching policy");
  });
  it("says what couldn't be done, that nothing changed, and the next step", () => {
    const t = words.toolDown("get_statement_4410");
    expect(t).toMatch(/couldn't get statement/);
    expect(t).toMatch(/Nothing was changed/);
    expect(t).toMatch(/try again|ask for a person/);
  });
});
