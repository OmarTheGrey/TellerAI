import { describe, expect, it } from "vitest";

import { blocks, direction, emphasis, inlineRuns, splitCitations } from "@/lib/text";
import { actionName, plainReason, words } from "@/lib/words";

describe("blocks", () => {
  it("groups list lines into lists and the rest into paragraphs", () => {
    const text = "Please give two of:\n\n- Date of birth\n- Email\n\nThen:\n1. One\n2. Two\nThanks.";
    expect(blocks(text)).toEqual([
      { kind: "p", text: "Please give two of:" },
      { kind: "ul", items: ["Date of birth", "Email"] },
      { kind: "p", text: "Then:" },
      { kind: "ol", items: ["One", "Two"] },
      { kind: "p", text: "Thanks." },
    ]);
  });
  it("keeps a plain reply as one paragraph, with its line breaks", () => {
    expect(blocks("Hello.\nIt is 3:40.")).toEqual([{ kind: "p", text: "Hello.\nIt is 3:40." }]);
  });
});

describe("emphasis", () => {
  it("turns **bold** into strong runs and leaves the rest", () => {
    expect(emphasis("give **two** of these")).toEqual([
      { strong: false, text: "give " },
      { strong: true, text: "two" },
      { strong: false, text: " of these" },
    ]);
  });
  it("leaves an unmatched marker as text", () => {
    expect(emphasis("a ** b")).toEqual([{ strong: false, text: "a ** b" }]);
  });
});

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

describe("markdown blocks", () => {
  it("turns # headings into heading blocks, capped at level 3", () => {
    expect(blocks("# Title\n## Fees\n### Detail\n#### Deep\nBody.")).toEqual([
      { kind: "h", level: 1, text: "Title" },
      { kind: "h", level: 2, text: "Fees" },
      { kind: "h", level: 3, text: "Detail" },
      { kind: "h", level: 3, text: "Deep" },
      { kind: "p", text: "Body." },
    ]);
  });

  it("treats a line that is only **bold** as a subheading", () => {
    expect(blocks("**Monthly maintenance fee**\n- $20.00 per month\n\n**How to avoid it:**\nKeep $625.")).toEqual([
      { kind: "h", level: 4, text: "Monthly maintenance fee" },
      { kind: "ul", items: ["$20.00 per month"] },
      { kind: "h", level: 4, text: "How to avoid it:" },
      { kind: "p", text: "Keep $625." },
    ]);
    // Bold inside a sentence stays a paragraph.
    expect(blocks("Give **two** of these.")).toEqual([{ kind: "p", text: "Give **two** of these." }]);
  });

  it("turns a pipe table with a separator row into a table", () => {
    const text = [
      "Bank Accounts",
      "| Account | Type | Balance |",
      "|---|:---:|---:|",
      "| 01 | Checking | $0.00 |",
      "| 02 | Savings | $129.02 |",
      "",
      "Anything else?",
    ].join("\n");
    expect(blocks(text)).toEqual([
      { kind: "p", text: "Bank Accounts" },
      {
        kind: "table",
        head: ["Account", "Type", "Balance"],
        align: [null, "center", "right"],
        rows: [
          ["01", "Checking", "$0.00"],
          ["02", "Savings", "$129.02"],
        ],
      },
      { kind: "p", text: "Anything else?" },
    ]);
  });

  it("pads short rows, drops extra cells, and keeps pipes without a separator as text", () => {
    expect(blocks("| A | B |\n|---|---|\n| 1 |\n| 2 | 3 | 4 |")).toEqual([
      { kind: "table", head: ["A", "B"], align: [null, null], rows: [["1", ""], ["2", "3"]] },
    ]);
    expect(blocks("| not | a table |")).toEqual([{ kind: "p", text: "| not | a table |" }]);
  });
});

describe("nested and single-star emphasis", () => {
  it("reads a bold line with *italic* inside as a subheading without stars", () => {
    expect(blocks("**What I *can* do to help:**")).toEqual([
      { kind: "h", level: 4, text: "What I can do to help:" },
    ]);
  });
  it("drops the stars of *italic* inside and outside bold", () => {
    expect(inlineRuns("I **really *can't*** do that, *sorry*.")).toEqual([
      { kind: "text", text: "I " },
      { kind: "strong", text: "really can't" },
      { kind: "text", text: " do that, sorry." },
    ]);
    expect(inlineRuns("2 * 3 * 4")).toEqual([{ kind: "text", text: "2 * 3 * 4" }]);
  });
});

describe("inline runs", () => {
  it("splits text into plain, **strong** and `code` runs", () => {
    expect(inlineRuns("Use **code** `R7-a` now")).toEqual([
      { kind: "text", text: "Use " },
      { kind: "strong", text: "code" },
      { kind: "text", text: " " },
      { kind: "code", text: "R7-a" },
      { kind: "text", text: " now" },
    ]);
  });
  it("leaves an unmatched backtick as text", () => {
    expect(inlineRuns("a ` b")).toEqual([{ kind: "text", text: "a ` b" }]);
  });
});

describe("markdown rules", () => {
  it("turns a --- line into a divider", () => {
    expect(blocks("One.\n---\nTwo.")).toEqual([{ kind: "p", text: "One." }, { kind: "hr" }, { kind: "p", text: "Two." }]);
  });
});
