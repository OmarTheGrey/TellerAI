import * as React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApprovalCard } from "@/components/chat/ApprovalCard";
import { AutonomySetting } from "@/components/chat/AutonomySetting";
import { CitedText, PassageDialog } from "@/components/chat/Citations";
import { ConfidenceBadge } from "@/components/chat/ConfidenceBadge";
import { ConnectionBanner } from "@/components/chat/ConnectionBanner";
import { HandoverCard } from "@/components/chat/HandoverCard";
import { EntryBoundary, type ListActions, MessageList } from "@/components/chat/MessageList";
import { ToolCard } from "@/components/chat/ToolCard";
import { PacketView } from "@/components/operator/PacketView";
import { applyEvent, initialThread, type ThreadState } from "@/lib/thread";
import type { ApprovalRow, Citation, Packet, ServerEvent, ToolData } from "@/lib/types";
import { words } from "@/lib/words";

const noop: ListActions = {
  decide: vi.fn(),
  undo: vi.fn(),
  runHandover: vi.fn(),
  openCitation: vi.fn(),
  askPerson: vi.fn(),
};

function withEvents(events: Omit<ServerEvent, "seq">[], base: ThreadState = initialThread()) {
  return events.reduce((s, e, i) => applyEvent(s, { ...e, seq: i }), base);
}

const row = (over: Partial<ApprovalRow> = {}): ApprovalRow => ({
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
  ...over,
});

const tool = (over: Partial<ToolData> = {}): ToolData => ({
  call_id: "c1",
  tool: "freeze_debit_card_3892",
  ok: true,
  attempt: 1,
  writes: true,
  reversible: true,
  undo_tool: "unfreeze_debit_card_3893",
  ...over,
});

describe("message list", () => {
  it("lays out Arabic right to left, English left to right, and mixed text by its main script", () => {
    const s = withEvents([
      { kind: "customer", data: { text: "مرحبا، لماذا دفعت رسوم fee هذا الشهر؟" } },
      { kind: "reply", data: { text: "The fee is waived for students [doc:d1].", citations: [], confidence: null, progress: null, no_policy: false } },
      { kind: "reply", data: { text: "الرسوم تُلغى للطلاب [doc:d1] see policy", citations: [], confidence: null, progress: null, no_policy: false } },
    ]);
    render(<MessageList state={s} actions={noop} />);
    const [mine] = screen.getAllByTestId("customer-message");
    expect(mine).toHaveAttribute("dir", "rtl");
    expect(mine).toHaveAttribute("lang", "ar");
    const [en, mixed] = screen.getAllByTestId("teller-message");
    expect(en).toHaveAttribute("dir", "ltr");
    expect(mixed).toHaveAttribute("dir", "rtl");
    // The citation inside right-to-left text is still a working, named button.
    expect(within(mixed).getByRole("button", { name: /Source 1/ })).toBeInTheDocument();
  });

  it("shows the empty state, then the loading state", () => {
    const { rerender } = render(<MessageList state={initialThread()} actions={noop} />);
    expect(screen.getByTestId("empty-state")).toHaveTextContent(words.empty);
    rerender(<MessageList state={{ ...initialThread(), busy: true, pending: [{ messageId: "m", text: "hi" }] }} actions={noop} />);
    expect(screen.getByTestId("loading")).toHaveTextContent(words.loading);
  });

  it("offers a person when no policy was found", async () => {
    const askPerson = vi.fn();
    const s = withEvents([
      { kind: "reply", data: { text: "I don't know.", citations: [], confidence: { level: "Low", reason: "No closely matching policy was found" }, progress: null, no_policy: true } },
    ]);
    render(<MessageList state={s} actions={{ ...noop, askPerson }} />);
    expect(screen.getByText(words.noPolicy)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Talk to a person" }));
    expect(askPerson).toHaveBeenCalled();
  });

  it("shows an escalation, a take over and an operator message in plain words", () => {
    const s = withEvents([
      { kind: "escalate", data: { message: "I'm passing this to a person at the bank.", reason: "stuck" } },
      { kind: "takeover", data: {} },
      { kind: "operator", data: { text: "Hi, I'm Sam from the bank." } },
    ]);
    render(<MessageList state={s} actions={noop} />);
    expect(screen.getByText(words.escalated)).toBeInTheDocument();
    expect(screen.getByText(words.takeover)).toBeInTheDocument();
    expect(screen.getByTestId("operator-message")).toHaveTextContent("Bank staff");
  });
});

describe("approval card", () => {
  it("has a name and a role, and asks in plain words", async () => {
    const onDecide = vi.fn();
    render(<ApprovalCard row={row()} onDecide={onDecide} />);
    const card = screen.getByRole("group", { name: "Teller wants to: close bank account" });
    expect(card).toHaveTextContent("can't be undone");
    await userEvent.click(within(card).getByRole("button", { name: "Yes, close bank account" }));
    expect(onDecide).toHaveBeenCalledWith("t:c1", true);
  });

  it("says expired, and offers nothing to press", () => {
    render(<ApprovalCard row={row({ status: "expired" })} onDecide={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent(words.approvalExpired);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says when a person at the bank must still approve", () => {
    render(<ApprovalCard row={row({ status: "awaiting_operator" })} onDecide={vi.fn()} />);
    expect(screen.getByRole("status")).toHaveTextContent(words.waitingOperator);
  });
});

describe("confidence badge", () => {
  it("shows the level and the reason, with an accessible name", () => {
    render(<ConfidenceBadge confidence={{ level: "High", reason: "Backed by a matching policy" }} />);
    expect(screen.getByLabelText("Confidence: High. Backed by a matching policy")).toBeInTheDocument();
  });

  it("never shows a percentage", () => {
    const { container } = render(
      <ConfidenceBadge confidence={{ level: "Medium", reason: "I'm 97% sure (confidence 0.97)" } as never} />,
    );
    expect(container.textContent).not.toMatch(/%|97/);
    expect(container.textContent).toMatch(/Medium/);
  });

  it("shows nothing for a level that isn't High, Medium or Low", () => {
    const { container } = render(<ConfidenceBadge confidence={{ level: "unscored", reason: "x" } as never} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("citations", () => {
  it("open the passage with the cited span marked", async () => {
    const api = {
      policy: vi.fn(async (id: string) => ({ doc_id: id, title: "Fee waivers", content: "Intro. The fee is waived for students. End." })),
    };
    function Harness() {
      const [c, setC] = React.useState<Citation | null>(null);
      return (
        <>
          <CitedText text="Waived [doc:d1]." citations={[{ doc_id: "d1", span: "The fee is waived for students." }]} onOpen={setC} />
          <PassageDialog api={api} citation={c} onClose={() => setC(null)} />
        </>
      );
    }
    render(<Harness />);
    await userEvent.click(screen.getByRole("button", { name: "Source 1: open the policy" }));
    const dialog = await screen.findByRole("dialog", { name: "Fee waivers" });
    expect(await within(dialog).findByTestId("cited-span")).toHaveTextContent("The fee is waived for students.");
    expect(api.policy).toHaveBeenCalledWith("d1");
  });
});

describe("tool card", () => {
  it("offers undo only for a reversible change", async () => {
    const onUndo = vi.fn();
    const { rerender } = render(<ToolCard data={tool()} seq={4} autonomy="ask_important" onUndo={onUndo} />);
    await userEvent.click(screen.getByRole("button", { name: "Undo freeze debit card" }));
    expect(onUndo).toHaveBeenCalledWith(4, "freeze_debit_card_3892");
    rerender(<ToolCard data={tool({ tool: "close_bank_account_7392", reversible: false, undo_tool: null })} seq={5} autonomy="ask_important" onUndo={onUndo} />);
    expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("can't be undone");
  });

  it("says plainly when a tool is down", () => {
    render(<ToolCard data={tool({ ok: false, tool: "get_statement_4410", writes: false, code: "UPSTREAM", unavailable: true })} seq={1} autonomy="ask_important" onUndo={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent(words.toolDown("get_statement_4410"));
  });

  it("says a write's outcome is being checked", () => {
    render(<ToolCard data={tool({ ok: false, code: "TIMEOUT", unavailable: true, outcome_unknown: true })} seq={1} autonomy="ask_important" onUndo={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent(/checking whether/);
    expect(screen.getByRole("alert")).toHaveTextContent(/before trying again/);
  });

  it("hides reads that worked", () => {
    const { container } = render(<ToolCard data={tool({ tool: "get_current_time", writes: false, reversible: false })} seq={1} autonomy="ask_important" onUndo={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("handover card", () => {
  it("shows the handed-over step and runs it once pressed", async () => {
    const onRun = vi.fn();
    render(<HandoverCard data={{ handover_id: "t-h1", tool: "update_contact_preferences_1102", arguments: { sms_alerts: true }, status: "waiting" }} onRun={onRun} />);
    const card = screen.getByRole("group", { name: "Your step: update contact preferences" });
    await userEvent.click(within(card).getByRole("button", { name: /Do it now/ }));
    expect(onRun).toHaveBeenCalledWith("t-h1");
  });
});

describe("connection banner", () => {
  it("says the place is kept and nothing repeats", () => {
    const { rerender } = render(<ConnectionBanner state="lost" wasLost />);
    expect(screen.getByRole("alert")).toHaveTextContent(words.connectionLost);
    rerender(<ConnectionBanner state="open" wasLost />);
    expect(screen.getByRole("status")).toHaveTextContent(words.reconnected);
  });
});

describe("autonomy setting", () => {
  it("is a named radio group and reports the choice", async () => {
    const onChange = vi.fn();
    render(<AutonomySetting value="ask_important" onChange={onChange} />);
    const group = screen.getByRole("radiogroup", { name: "When Teller can make changes" });
    expect(within(group).getByRole("radio", { name: /Ask for important changes/ })).toBeChecked();
    await userEvent.click(within(group).getByRole("radio", { name: /Handle it/ }));
    expect(onChange).toHaveBeenCalledWith("handle_it");
  });
});

describe("operator packet", () => {
  it("shows all eight parts", () => {
    const packet: Packet = {
      reason: "stuck",
      summary: "Customer wants a refund.",
      verification: { customer_id: "U1" },
      plan: { steps: [{ intent: "find the fee", status: "done" }] },
      evidence: [{ doc_id: "doc_fees" }],
      failed_attempts: ["apply_credit: POLICY_BLOCKED"],
      suggested_next_action: "transfer to a human agent",
      trace_id: "trace-1",
    };
    render(<PacketView packet={packet} traceUrl="http://localhost:3001/explore?x=trace-1" />);
    const region = screen.getByRole("region", { name: "Escalation packet" });
    for (const part of ["Reason", "Summary", "Verification", "Plan", "Evidence", "Failed attempts", "Suggested next action", "Trace"]) {
      expect(within(region).getByText(part, { selector: "dt" })).toBeInTheDocument();
    }
    expect(within(region).getByRole("link", { name: /Open trace/ })).toHaveAttribute("href", expect.stringContaining("trace-1"));
  });
});

describe("decision 177: the persona round's fixes", () => {
  it("never reports a search or an identity record as a change", () => {
    const { container, rerender } = render(
      <ToolCard data={tool({ tool: "search_policy", writes: false, account_change: false, reversible: false })} seq={1} autonomy="ask_important" onUndo={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
    rerender(
      <ToolCard data={tool({ tool: "log_verification", writes: true, account_change: false, reversible: false })} seq={2} autonomy="ask_important" onUndo={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
    expect(container.textContent).not.toMatch(/can't be undone/);
  });

  it("says what happens next while the bank decides, with the expiry, and offers a way out", async () => {
    const onDecide = vi.fn();
    const onAskPerson = vi.fn();
    const expires = new Date(2025, 0, 1, 14, 35).getTime() / 1000;
    render(<ApprovalCard row={row({ status: "awaiting_operator", expires_at: expires })} onDecide={onDecide} onAskPerson={onAskPerson} />);
    const card = screen.getByRole("group", { name: /close bank account/ });
    expect(card).toHaveTextContent("What happens next");
    expect(card).toHaveTextContent(new Date(expires * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
    expect(card).toHaveTextContent("nothing is changed");
    await userEvent.click(within(card).getByRole("button", { name: "Cancel this request" }));
    expect(onDecide).toHaveBeenCalledWith("t:c1", false);
    await userEvent.click(within(card).getByRole("button", { name: "Talk to a person" }));
    expect(onAskPerson).toHaveBeenCalled();
  });

  it("asks only the customer to confirm the identity check, in plain words, without repeating their details", () => {
    render(
      <ApprovalCard
        row={row({ tool: "log_verification", approver: "customer", needs_operator: false, call: { tool: "log_verification", args: { address: "742 Maple Street" } } })}
        onDecide={vi.fn()}
      />,
    );
    const card = screen.getByRole("group", { name: "Teller wants to: record that your identity was checked" });
    expect(card).toHaveTextContent(words.customerApproves);
    expect(card).not.toHaveTextContent("person at the bank");
    expect(card).not.toHaveTextContent("Maple");
  });

  it("shows a plain line instead of blanking the page when one entry can't be drawn", () => {
    const Broken = () => {
      throw new Error("bad event");
    };
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    render(
      <div>
        <EntryBoundary>
          <Broken />
        </EntryBoundary>
        <p>still here</p>
      </div>,
    );
    spy.mockRestore();
    expect(screen.getByRole("status")).toHaveTextContent(words.entryUnreadable);
    expect(screen.getByText("still here")).toBeInTheDocument();
  });
});
