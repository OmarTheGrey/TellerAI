import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { ChatApp } from "@/components/chat/ChatApp";
import { NetworkError } from "@/lib/api";
import { MockApi } from "@/lib/mock";
import type { ChatRequest } from "@/lib/types";
import { words } from "@/lib/words";

const FAST = { delays: [10, 10, 10] };

beforeEach(() => sessionStorage.clear());

/** The mock host, with a connection that drops for the first `drops` chat calls. */
class FlakyApi extends MockApi {
  sent: ChatRequest[] = [];
  constructor(public drops: number) {
    super(null, false);
  }
  override async chat(req: ChatRequest) {
    this.sent.push(req);
    if (this.drops > 0) {
      this.drops -= 1;
      throw new NetworkError("offline");
    }
    return super.chat(req);
  }
}

describe("chat", () => {
  it("reconnect resends with the same message ID and the action happens once", async () => {
    const api = new FlakyApi(2);
    render(<ChatApp api={api} retry={FAST} />);
    await userEvent.type(screen.getByLabelText("Message"), "please freeze my card{Enter}");
    await screen.findByText(/Your debit card is frozen/);
    expect(api.sent).toHaveLength(3);
    expect(new Set(api.sent.map((r) => r.message_id)).size).toBe(1);
    const thread = [...api.threads.values()].find((t) => t.id.startsWith("mock-"))!;
    expect(thread.events.filter((e) => e.kind === "tool")).toHaveLength(1); // no repeated action
    expect(screen.getAllByTestId("customer-message")).toHaveLength(1);
    expect(screen.getByText(words.reconnected)).toBeInTheDocument();
  });

  it("keeps the place across a lost connection: the message waits, marked not sent", async () => {
    const api = new FlakyApi(100);
    render(<ChatApp api={api} retry={{ delays: [5000] }} />);
    await userEvent.type(screen.getByLabelText("Message"), "what is this fee?{Enter}");
    expect(await screen.findByText(words.connectionLost)).toBeInTheDocument();
    expect(screen.getByTestId("pending-message")).toHaveTextContent(/Not sent yet/);
    const saved = JSON.parse(sessionStorage.getItem("teller.thread")!);
    expect(saved.pending[0].text).toBe("what is this fee?");
  });

  it("answers a fee question with a citation, High confidence and plan progress", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={FAST} />);
    await userEvent.type(screen.getByLabelText("Message"), "why was I charged a fee?{Enter}");
    expect(await screen.findByRole("button", { name: "Source 1: open the policy" })).toBeInTheDocument();
    expect(screen.getByLabelText(/Confidence: High/)).toBeInTheDocument();
    expect(screen.getByText(/Step 1 of 2 done/)).toBeInTheDocument();
  });

  it("an irreversible change waits for the customer, then a person at the bank", async () => {
    const api = new MockApi(null, false);
    render(<ChatApp api={api} retry={FAST} />);
    await userEvent.type(screen.getByLabelText("Message"), "close my account{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Yes, close bank account" }));
    expect(await screen.findByText(words.waitingOperator)).toBeInTheDocument();
    const id = [...api.approvals.keys()][0];
    await act(async () => {
      await api.operator.decide("", id, true);
    });
    expect((await screen.findAllByText(/Done: close bank account/)).length).toBeGreaterThan(0);
  });

  it("autonomy Ask me first turns a reversible change into a question", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={FAST} />);
    await userEvent.click(screen.getByRole("button", { name: /Settings/ }));
    await userEvent.click(screen.getByRole("radio", { name: /Ask me first/ }));
    await userEvent.type(screen.getByLabelText("Message"), "freeze my card{Enter}");
    expect(await screen.findByRole("group", { name: /freeze debit card/ })).toBeInTheDocument();
  });

  it("undo sends one undo request for a reversible change", async () => {
    const api = new MockApi(null, false);
    render(<ChatApp api={api} retry={FAST} />);
    await userEvent.type(screen.getByLabelText("Message"), "freeze my card{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Undo freeze debit card" }));
    await screen.findByText(/unfrozen again/);
    await waitFor(() => expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull());
  });

  it("a message while an approval waits gets a plain answer, not a silent approval", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={FAST} />);
    await userEvent.type(screen.getByLabelText("Message"), "close my account{Enter}");
    await screen.findByRole("button", { name: "Yes, close bank account" });
    await userEvent.type(screen.getByLabelText("Message"), "yes{Enter}");
    expect(await screen.findByText(words.chatWhileApproval)).toBeInTheDocument();
  });
});
