import { act, render, screen, waitFor, within } from "@testing-library/react";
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
  override async chat(req: ChatRequest, token?: string | null) {
    this.sent.push(req);
    if (this.drops > 0) {
      this.drops -= 1;
      throw new NetworkError("offline");
    }
    return super.chat(req, token);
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

describe("decision 177: the persona round's fixes", () => {
  it("keeps Send usable while Teller works, and says so when the message is empty", async () => {
    render(<ChatApp api={new MockApi(null, false)} retry={FAST} />);
    const send = screen.getByRole("button", { name: "Send" });
    expect(send).toBeEnabled();
    await userEvent.click(send);
    expect(screen.getByText(words.emptyMessage)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Message"), "why was I charged a fee?{Enter}");
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("Talk to a person works while the bank decides: the request is withdrawn, nothing runs", async () => {
    const api = new MockApi(null, false);
    render(<ChatApp api={api} retry={FAST} />);
    await userEvent.type(screen.getByLabelText("Message"), "close my account{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Yes, close bank account" }));
    const card = await screen.findByRole("group", { name: /close bank account/ });
    expect(await within(card).findByText(/What happens next/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Talk to a person" }));
    expect(await screen.findByText(/passing you to a person/i)).toBeInTheDocument();
    const row = [...api.approvals.values()][0];
    expect(row.status).toBe("declined");
    const thread = [...api.threads.values()].find((t) => t.id.startsWith("mock-"))!;
    expect(thread.events.some((e) => e.kind === "tool" && e.data.tool === "close_bank_account_7392")).toBe(false);
    expect(screen.queryByText(words.chatWhileApproval)).toBeNull();
  });

  it("never resumes a stored conversation that has no token", async () => {
    sessionStorage.setItem(
      "teller.thread",
      JSON.stringify({ threadId: "web-1", pending: [], autonomy: "ask_important" }),
    );
    const api = new MockApi(null, false);
    render(<ChatApp api={api} retry={FAST} />);
    expect(screen.getByTestId("empty-state")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Message"), "hello{Enter}");
    await screen.findByText(/How can I help/);
    expect(api.threads.has("web-1")).toBe(false);
  });

  it("a different customer's token can't read a conversation", async () => {
    const api = new MockApi(null, false);
    const r = await api.chat({ message: "hello", message_id: "m1" });
    await expect(api.chat({ message: "hi", message_id: "m2", thread_id: r.thread_id }, "tok-someone-else")).rejects.toMatchObject({ status: 403 });
    await expect(api.chat({ message: "hi", message_id: "m3", thread_id: r.thread_id }, r.thread_token)).resolves.toMatchObject({ thread_id: r.thread_id });
  });
});
