import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ActivityTimeline } from "@/components/chat/ActivityTimeline";
import { ChatApp } from "@/components/chat/ChatApp";
import { CitedText } from "@/components/chat/Citations";
import { type ListActions, MessageList } from "@/components/chat/MessageList";
import { OperatorApp } from "@/components/operator/OperatorApp";
import { PacketView } from "@/components/operator/PacketView";
import { Replay } from "@/components/operator/Replay";
import { MockApi } from "@/lib/mock";
import { applyEvent, initialThread } from "@/lib/thread";
import type { Packet, ServerEvent, ToolData } from "@/lib/types";

beforeEach(() => sessionStorage.clear());

const step = (over: Partial<ToolData> = {}): ToolData => ({
  call_id: "c1",
  tool: "search_policy",
  ok: true,
  attempt: 1,
  writes: false,
  reversible: false,
  undo_tool: null,
  ...over,
});

const noop: ListActions = {
  decide: vi.fn(),
  undo: vi.fn(),
  runHandover: vi.fn(),
  openCitation: vi.fn(),
  askPerson: vi.fn(),
};

describe("what Teller did", () => {
  it("lists every step, reads included, each with its state, once opened", async () => {
    render(
      <ActivityTimeline
        steps={[
          step(),
          step({ call_id: "c2", tool: "get_user_details" }),
          step({ call_id: "c3", tool: "get_statement_4410", ok: false, unavailable: true }),
        ]}
      />,
    );
    const toggle = screen.getByRole("button", { name: /What Teller did/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveTextContent("3 steps, 1 not completed");
    await userEvent.click(toggle);
    const list = screen.getByRole("list", { name: "Steps Teller took" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("Look up the bank's policy");
    expect(items[0]).toHaveTextContent("Completed");
    expect(items[1]).toHaveTextContent("Get user details");
    expect(items[2]).toHaveTextContent("Not available");
    // The timeline only describes: it never says "Done:" nor offers Undo.
    expect(list.textContent).not.toMatch(/Done:/);
    expect(within(list).queryByRole("button")).toBeNull();
  });

  it("shows in the conversation for a run of tool steps, while a change keeps its Undo card", () => {
    const events: Omit<ServerEvent, "seq">[] = [
      { kind: "tool", data: { ...step() } },
      { kind: "tool", data: { ...step({ call_id: "c2", tool: "freeze_debit_card_3892", writes: true, reversible: true, undo_tool: "u" }) } },
    ];
    const s = events.reduce((st, e, i) => applyEvent(st, { ...e, seq: i }), initialThread());
    render(<MessageList state={s} actions={noop} />);
    expect(screen.getAllByRole("button", { name: /What Teller did/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Undo freeze debit card" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Done: freeze debit card.");
  });
});

describe("reply markdown", () => {
  it("draws headings, a table and inline code, and numbers sources across the whole reply", () => {
    const text = [
      "## Your accounts",
      "| Account | Balance |",
      "|---|---:|",
      "| Checking [doc:d1] | $0.00 |",
      "",
      "**How to avoid it**",
      "Keep `$625` daily [doc:d2] and see [doc:d1].",
    ].join("\n");
    const { container } = render(<CitedText text={text} citations={[]} onOpen={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "Your accounts" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "How to avoid it" })).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Account", "Balance"]);
    expect(within(table).getByRole("button", { name: "Source 1: open the policy" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Source 2: open the policy" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Source 1: open the policy" })).toHaveLength(2);
    expect(container.querySelector("code")).toHaveTextContent("$625");
    expect(container.textContent).not.toMatch(/\|---|\*\*/);
  });
});

describe("customer page", () => {
  it("fills the message box from an example question", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={{ delays: [10] }} />);
    const examples = within(screen.getByTestId("empty-state")).getByRole("list", { name: "Example questions" });
    await userEvent.click(within(examples).getAllByRole("button")[0]);
    expect(screen.getByLabelText("Message")).toHaveValue("Why was I charged a monthly maintenance fee?");
  });

  it("shows the identity status from the conversation", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={{ delays: [10] }} />);
    expect(screen.getByText("Not verified yet")).toBeInTheDocument();
    // The demo customer's initials show once one is chosen.
    await userEvent.selectOptions(await screen.findByLabelText("Demo customer"), "demo_u1");
    expect(screen.getByText("Demo customer one", { selector: "p" })).toBeInTheDocument();
    expect(screen.getByText("DO")).toBeInTheDocument();
    expect(screen.getByText("Demo login chosen. Teller still checks who you are in the chat before changing anything.")).toBeInTheDocument();
  });

  it("closes the settings panel with Escape", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={{ delays: [10] }} />);
    await userEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(screen.getByRole("region", { name: "Settings" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("region", { name: "Settings" })).toBeNull();
  });
});

describe("escalation packet, drawn for reading", () => {
  const packet = (over: Partial<Packet> = {}): Packet => ({
    reason: "tool_calls_per_turn",
    summary: "Customer was charged twice.",
    verification: { verified: true, customer_id: "123" },
    plan: { steps: [{ tool: "get_user_information_by_email", status: "done" } as never, { intent: "find the fee", status: "failed" }] },
    evidence: Array.from({ length: 8 }, (_, i) => ({ doc_id: `doc_${i}`, title: `Policy ${i}` })),
    failed_attempts: [
      'get_credit_card_accounts_by_user: {"code":"POLICY_BLOCKED","message":"verify the customer first","retryable":false}',
    ],
    suggested_next_action: "take over the conversation",
    trace_id: "trace-1",
    ...over,
  });

  it("shows verification as a pill, plan steps by tool or intent, and failed attempts by code", () => {
    render(<PacketView packet={packet()} traceUrl="http://x/explore?trace-1" />);
    const region = screen.getByRole("region", { name: "Escalation packet" });
    expect(within(region).getByText("Verified · customer 123")).toBeInTheDocument();
    expect(within(region).getByText("Get user information by email")).toBeInTheDocument();
    expect(within(region).getByText("find the fee")).toBeInTheDocument();
    expect(within(region).getByText("POLICY_BLOCKED")).toBeInTheDocument();
    expect(within(region).getByText("verify the customer first")).toBeInTheDocument();
    expect(region.textContent).not.toMatch(/"doc_id"|\{ "verified"/);
  });

  it("caps the sources at six, with a toggle for the rest", async () => {
    render(<PacketView packet={packet()} traceUrl="http://x" />);
    expect(screen.getByText("Policy 5")).toBeInTheDocument();
    expect(screen.queryByText("Policy 6")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show all 8 sources" }));
    expect(screen.getByText("Policy 7")).toBeInTheDocument();
    expect(screen.getByText("doc_7")).toBeInTheDocument();
  });

  it("says Not verified when the customer wasn't verified", () => {
    render(<PacketView packet={packet({ verification: { verified: false, customer_id: null } })} traceUrl="http://x" />);
    expect(screen.getByText("Not verified")).toBeInTheDocument();
  });
});

describe("replay timeline", () => {
  it("keeps one plain line per event, and the slider steps through them", async () => {
    const events: ServerEvent[] = [
      { seq: 0, kind: "customer", data: { text: "freeze my card" } },
      { seq: 1, kind: "tool", data: { tool: "freeze_debit_card_3892", ok: true } },
      { seq: 2, kind: "reply", data: { text: "Frozen." } },
    ];
    render(<Replay events={events} />);
    const region = screen.getByRole("region", { name: "Replay" });
    expect(within(region).getAllByText(/^Customer: /)).toHaveLength(1);
    expect(within(region).getAllByText(/Tool freeze_debit_card_3892: ok/)).toHaveLength(1);
    expect(within(region).getByText("Event 3 of 3")).toBeInTheDocument();
  });
});

describe("operator console", () => {
  it("polls the queue on its interval, not after every render", async () => {
    const api = new MockApi(null, true);
    const queue = vi.spyOn(api.operator, "queue");
    sessionStorage.setItem("teller.operator", "k");
    render(<OperatorApp api={api.operator} pollMs={60_000} />);
    await screen.findByRole("heading", { name: "Teller operator console" });
    await new Promise((r) => setTimeout(r, 300));
    expect(queue.mock.calls.length).toBeLessThan(5);
  });

  it("shows the summary, the queues and the packet of a chosen escalation", async () => {
    const api = new MockApi(null, true);
    sessionStorage.setItem("teller.operator", "k");
    render(<OperatorApp api={api.operator} pollMs={60_000} />);
    const escalations = await screen.findByRole("region", { name: "Escalations" });
    const item = await within(escalations).findByRole("button", { name: /demo-escalated/ });
    await userEvent.click(item);
    const packet = await screen.findByRole("region", { name: "Escalation packet" });
    expect(within(packet).getByText("Reason", { selector: "dt" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Trace" })).toHaveAttribute("href", expect.stringContaining("demo-escalated"));
    expect(screen.getByRole("region", { name: "Prompt versions" })).toHaveTextContent("v001");
    await userEvent.click(screen.getByRole("button", { name: "Take over" }));
    expect(await screen.findByLabelText("Message to the customer")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hand back to Teller" })).toBeInTheDocument();
  });
});
