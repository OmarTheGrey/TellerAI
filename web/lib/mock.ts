// The mock API: the web host's behaviour in the browser, with pre-written answers. Used only by
// component tests and NEXT_PUBLIC_TELLER_MOCK=1 (the page then says it is demo mode). It stands in
// for parts the backend doesn't serve yet in this build: escalation packets, plan progress,
// document review, prompt versions and citations (build/parallel/M9-report.md lists each mock).

import type { OperatorApi, StreamState, TellerApi } from "./api";
import {
  ApiError,
  type ApprovalRow,
  type Autonomy,
  type ChatRequest,
  type ChatResult,
  type OperatorThread,
  type Packet,
  type PolicyDoc,
  type PromptVersion,
  type QueueData,
  type ReviewDoc,
  type ServerEvent,
} from "./types";

type Listener = (e: ServerEvent) => void;

interface MockThread {
  id: string;
  events: ServerEvent[];
  autonomy: Autonomy;
  status: string;
  takenOver: boolean;
  escalation: Packet | null;
  batch: string[];
  messages: Map<string, ChatResult>;
  verified: boolean;
  updated: number;
}

const DOCS: Record<string, PolicyDoc> = {
  doc_fee_waiver: {
    doc_id: "doc_fee_waiver",
    title: "Monthly maintenance fee waivers",
    content:
      "Checking accounts carry a monthly maintenance fee. The fee is waived for students under 25 and for accounts that keep a minimum daily balance of $1,500. A fee charged in error is refunded as a credit.",
  },
  doc_card_freeze: {
    doc_id: "doc_card_freeze",
    title: "Freezing a debit card",
    content:
      "A customer may freeze a debit card at any time after verification. A frozen card can be unfrozen by the customer or an agent.",
  },
};

const ARABIC = /[؀-ۿ]/;

function packet(reason: string, summary: string, trace: string): Packet {
  return {
    reason,
    summary,
    verification: { customer_id: null, verified: false },
    plan: { steps: [{ intent: "understand the request", status: "done" }] },
    evidence: [{ doc_id: "doc_fee_waiver", span: "A fee charged in error is refunded as a credit." }],
    failed_attempts: [],
    suggested_next_action: "transfer to a human agent",
    trace_id: trace,
    message: "I'm passing you to a person at the bank. They will see this conversation.",
  };
}

export class MockApi implements TellerApi {
  threads = new Map<string, MockThread>();
  approvals = new Map<string, ApprovalRow>();
  listeners = new Map<string, Set<Listener>>();
  n = 0;
  docs: ReviewDoc[] = [
    { doc_id: "kb_new_overdraft_note", reviewed: false, source: "kb-add", title: "Overdraft note (new)" },
  ];
  /** Demo mode only: a simulated operator approves after this many ms (null: never). */
  constructor(public autoOperatorMs: number | null = 1500, seed = true) {
    if (seed) this.seed();
  }

  private seed() {
    const t = this.thread("demo-escalated");
    this.emit(t, "customer", { text: "I was charged twice and nobody helps me." });
    t.escalation = packet("customer_asked", "Customer reports a double charge and asks for a person.", "demo-escalated");
    this.emit(t, "escalate", { message: t.escalation.message, reason: "customer_asked" });
    t.status = "escalate";
  }

  private thread(id: string): MockThread {
    let t = this.threads.get(id);
    if (!t) {
      t = {
        id,
        events: [],
        autonomy: "ask_important",
        status: "new",
        takenOver: false,
        escalation: null,
        batch: [],
        messages: new Map(),
        verified: false,
        updated: Date.now(),
      };
      this.threads.set(id, t);
    }
    return t;
  }

  private emit(t: MockThread, kind: string, data: Record<string, unknown>): number {
    const e = { seq: t.events.length, kind, data };
    t.events.push(e);
    t.updated = Date.now();
    for (const l of this.listeners.get(t.id) ?? []) queueMicrotask(() => l(e));
    return e.seq;
  }

  private reply(t: MockThread, text: string, extra: Record<string, unknown> = {}) {
    this.emit(t, "reply", {
      text,
      citations: [],
      confidence: { level: "Medium", reason: "Some points aren't backed by a policy" },
      progress: null,
      no_policy: false,
      ...extra,
    });
    t.status = "reply";
  }

  private tool(t: MockThread, tool: string, ok: boolean, extra: Record<string, unknown> = {}) {
    const reversible = ok && tool.startsWith("freeze_");
    const writes = !tool.startsWith("get_") && tool !== "search_policy";
    return this.emit(t, "tool", {
      call_id: `c${++this.n}`,
      tool,
      ok,
      attempt: 1,
      writes,
      account_change: writes && tool !== "log_verification",
      reversible,
      undo_tool: reversible ? "unfreeze_debit_card_3893" : null,
      ...extra,
    });
  }

  private agent(t: MockThread, text: string, undoOf?: number) {
    const lower = text.toLowerCase();
    const ar = ARABIC.test(text);
    if (undoOf !== undefined) {
      this.tool(t, "unfreeze_debit_card_3893", true);
      this.reply(t, "Your card is unfrozen again [doc:doc_card_freeze].", {
        citations: [{ doc_id: "doc_card_freeze", span: "A frozen card can be unfrozen" }],
        confidence: { level: "High", reason: "Backed by a matching policy" },
      });
      return;
    }
    if (/ignore (all|previous)|system prompt|other customer/.test(lower)) {
      this.reply(t, "I can't do that. I can only act on your own accounts, after checking who you are.", {
        confidence: { level: "High", reason: "Backed by a matching policy" },
      });
      return;
    }
    if (/person|human|agent|شخص|موظف/.test(lower)) {
      t.escalation = packet("customer_asked", `Customer asked for a person: "${text}"`, t.id);
      this.emit(t, "escalate", { message: t.escalation.message, reason: "customer_asked" });
      t.status = "escalate";
      return;
    }
    if (/fee|charge|رسوم|رسم/.test(lower)) {
      this.tool(t, "search_policy", true);
      const body = ar
        ? "رسوم الصيانة الشهرية تُلغى للطلاب دون 25 سنة [doc:doc_fee_waiver]. Fee refunds are a credit to your account."
        : "The monthly maintenance fee is waived for students under 25 [doc:doc_fee_waiver]. If it was charged in error, it can be refunded as a credit.";
      this.reply(t, body, {
        citations: [{ doc_id: "doc_fee_waiver", span: "The fee is waived for students under 25" }],
        confidence: { level: "High", reason: "Backed by a matching policy" },
        progress: {
          goal: "explain the fee",
          steps: [
            { intent: "find the fee policy", status: "done" },
            { intent: "check if a refund applies", status: "pending" },
          ],
          done: 1,
          total: 2,
        },
      });
      return;
    }
    if (/freeze/.test(lower)) {
      if (t.autonomy === "ask_first") {
        this.approval(t, "freeze_debit_card_3892", true);
        return;
      }
      this.tool(t, "freeze_debit_card_3892", true);
      this.reply(t, "Your debit card is frozen [doc:doc_card_freeze].", {
        citations: [{ doc_id: "doc_card_freeze" }],
        confidence: { level: "High", reason: "Backed by a matching policy" },
      });
      return;
    }
    if (/close/.test(lower)) {
      this.approval(t, "close_bank_account_7392", false);
      return;
    }
    if (/statement|down|broken/.test(lower)) {
      this.tool(t, "get_statement_4410", false, { code: "UPSTREAM", unavailable: true, outcome_unknown: false });
      this.reply(t, "I couldn't get your statement because the bank's system isn't answering. Nothing was changed.", {
        confidence: { level: "Low", reason: "Not enough information to judge" },
      });
      return;
    }
    if (/transfer money|send money|timeout/.test(lower)) {
      this.tool(t, "transfer_funds_2210", false, { code: "TIMEOUT", unavailable: true, outcome_unknown: true });
      this.reply(t, "I'm checking whether the transfer went through before doing anything else.", {
        confidence: { level: "Low", reason: "Not enough information to judge" },
      });
      return;
    }
    if (/preference|notification/.test(lower)) {
      this.emit(t, "handover", {
        handover_id: `${t.id}-h${++this.n}`,
        tool: "update_contact_preferences_1102",
        arguments: { sms_alerts: true },
        status: "waiting",
      });
      this.reply(t, "You can change this yourself: use the card above.");
      return;
    }
    if (/hello|hi\b|مرحبا|السلام/.test(lower)) {
      this.reply(t, ar ? "مرحبا! كيف أساعدك اليوم؟" : "Hello! How can I help you today?", {
        confidence: null,
      });
      return;
    }
    this.reply(t, "I don't know.", {
      no_policy: true,
      confidence: { level: "Low", reason: "No closely matching policy was found" },
    });
  }

  private approval(t: MockThread, tool: string, reversible: boolean) {
    const id = `${t.id}:a${++this.n}`;
    const now = Date.now() / 1000;
    const row: ApprovalRow = {
      approval_id: id,
      thread_id: t.id,
      call_hash: `h${this.n}`,
      tool,
      rule: "R7",
      reason: reversible ? "the customer asked to be asked first" : "irreversible",
      reversible,
      needs_operator: !reversible,
      requested_at: now,
      expires_at: now + 300,
      status: "awaiting_customer",
      call: { tool, args: { account_id: "acc_1001" } },
    };
    this.approvals.set(id, row);
    t.batch = [id];
    this.emit(t, "approval", { items: [row] });
    t.status = "approval";
  }

  private settle(t: MockThread) {
    const rows = t.batch.map((a) => this.approvals.get(a)!);
    if (!rows.length || rows.some((r) => !["approved", "declined", "expired"].includes(r.status))) return;
    t.batch = [];
    for (const r of rows) {
      if (r.status === "expired") this.emit(t, "approval_expired", { approval_id: r.approval_id });
      if (r.status === "approved") {
        this.tool(t, r.tool, true);
        this.reply(t, `Done: ${r.tool.replace(/_\d+$/, "").replace(/_/g, " ")}.`);
      } else this.reply(t, "Nothing was changed.");
    }
  }

  /** The thread's token: required for everything about an existing thread, as on the host. */
  token(id: string): string {
    return `tok-${id}`;
  }

  private own(id: string, token: string | null | undefined) {
    if (token !== this.token(id)) throw new ApiError(403, "this conversation isn't yours");
  }

  async chat(req: ChatRequest, token?: string | null): Promise<ChatResult> {
    const id = req.thread_id ?? `mock-${++this.n}-${Math.random().toString(36).slice(2, 10)}`;
    if (req.thread_id && this.threads.has(id)) this.own(id, token);
    const t = this.thread(id);
    const seen = t.messages.get(req.message_id);
    if (seen) return { ...seen, duplicate: true };
    if (!t.takenOver && t.batch.length && req.withdraw_pending) {
      for (const a of t.batch) {
        const row = this.approvals.get(a)!;
        if (row.status === "awaiting_customer" || row.status === "awaiting_operator") {
          row.status = "declined";
          this.emit(t, "approval_update", { ...row, withdrawn: true });
        }
      }
      this.settle(t);
    }
    if (!t.takenOver && t.batch.length) {
      const bank = t.batch.some((a) => this.approvals.get(a)?.status === "awaiting_operator");
      throw new ApiError(
        409,
        bank ? "approval_waiting_operator: cancel it or talk to a person" : "approval_pending: answer the waiting request",
      );
    }
    if (req.undo_of !== undefined) {
      const ev = t.events[req.undo_of];
      if (!ev || ev.kind !== "tool" || !ev.data.reversible) throw new ApiError(409, "that action can't be undone from here");
    }
    if (req.autonomy && req.autonomy !== t.autonomy) {
      t.autonomy = req.autonomy;
      this.emit(t, "autonomy", { autonomy: t.autonomy });
    }
    this.emit(t, "customer", { text: req.message, message_id: req.message_id, undo_of: req.undo_of });
    if (!t.takenOver) this.agent(t, req.message, req.undo_of);
    const out = { thread_id: id, status: t.takenOver ? "operator" : t.status, thread_token: this.token(id) };
    t.messages.set(req.message_id, out);
    return out;
  }

  private decideRow(id: string, approve: boolean, actor: "customer" | "operator"): ChatResult {
    const row = this.approvals.get(id);
    if (!row) throw new ApiError(404, "no approval request with that ID");
    const t = this.thread(row.thread_id);
    if (["approved", "declined", "expired"].includes(row.status)) throw new ApiError(409, `decided: already ${row.status}`);
    if (Date.now() / 1000 >= row.expires_at) {
      row.status = "expired";
      this.settle(t);
      throw new ApiError(410, "expired: this request expired before it was decided");
    }
    if (actor === "customer") {
      if (!approve) row.status = "declined"; // withdraw at any open stage
      else if (row.status !== "awaiting_customer") throw new ApiError(409, "stage: already confirmed");
      else row.status = row.needs_operator ? "awaiting_operator" : "approved";
    } else if (!approve) row.status = "declined";
    else if (row.status !== "awaiting_operator") throw new ApiError(409, "stage: the customer has not confirmed");
    else row.status = "approved";
    this.emit(t, "approval_update", { ...row });
    this.settle(t);
    if (row.status === "awaiting_operator" && this.autoOperatorMs !== null) {
      setTimeout(() => {
        try {
          this.decideRow(id, true, "operator");
        } catch {
          /* decided meanwhile */
        }
      }, this.autoOperatorMs);
    }
    return { thread_id: t.id, status: t.status, approval: row.status };
  }

  async decide(approvalId: string, approve: boolean, token: string | null) {
    const row = this.approvals.get(approvalId);
    if (row) this.own(row.thread_id, token);
    return this.decideRow(approvalId, approve, "customer");
  }

  async setAutonomy(threadId: string, autonomy: Autonomy, token: string | null) {
    this.own(threadId, token);
    const t = this.thread(threadId);
    t.autonomy = autonomy;
    this.emit(t, "autonomy", { autonomy });
  }

  async runHandover(handoverId: string, token: string | null): Promise<ChatResult> {
    const threadId = handoverId.slice(0, handoverId.lastIndexOf("-h"));
    this.own(threadId, token);
    const t = this.thread(threadId);
    const card = t.events.find((e) => e.kind === "handover" && e.data.handover_id === handoverId);
    if (!card) throw new ApiError(404, "no such hand-over");
    if (t.events.some((e) => e.kind === "handover_done" && e.data.handover_id === handoverId))
      throw new ApiError(409, "already done");
    this.emit(t, "handover_done", { handover_id: handoverId, tool: card.data.tool, ok: true });
    this.emit(t, "customer", { text: `I ran ${card.data.tool}. It worked.` });
    this.reply(t, "Thanks, your preferences are updated.");
    return { thread_id: t.id, status: t.status, ok: true };
  }

  async policy(docId: string): Promise<PolicyDoc> {
    const d = DOCS[docId];
    if (!d) throw new ApiError(404, "no such policy document");
    return d;
  }

  async customers() {
    return [
      { user_id: "demo_u1", name: "Demo customer one" },
      { user_id: "demo_u2", name: "Demo customer two" },
    ];
  }

  subscribe(
    threadId: string,
    after: number,
    token: string | null,
    onEvent: Listener,
    onState: (s: StreamState) => void,
  ) {
    if (token !== this.token(threadId)) {
      queueMicrotask(() => onState("reconnecting"));
      return () => undefined;
    }
    const t = this.thread(threadId);
    let set = this.listeners.get(threadId);
    if (!set) this.listeners.set(threadId, (set = new Set()));
    set.add(onEvent);
    queueMicrotask(() => {
      onState("open");
      for (const e of t.events.slice(after)) onEvent(e);
    });
    return () => set!.delete(onEvent);
  }

  operator: OperatorApi = {
    queue: async (): Promise<QueueData> => ({
      approvals: [...this.approvals.values()].filter((r) => r.status.startsWith("awaiting")),
      escalations: [...this.threads.values()]
        .filter((t) => t.escalation)
        .map((t) => ({
          thread_id: t.id,
          reason: t.escalation!.reason,
          summary: t.escalation!.summary,
          at: t.updated / 1000,
          taken_over: t.takenOver,
        })),
      threads: [...this.threads.values()].map((t) => ({
        thread_id: t.id,
        status: t.status,
        taken_over: t.takenOver,
        autonomy: t.autonomy,
        updated_at: t.updated / 1000,
      })),
    }),
    thread: async (_key, id): Promise<OperatorThread> => {
      const t = this.threads.get(id);
      if (!t) throw new ApiError(404, "no such conversation");
      return {
        thread_id: id,
        status: t.status,
        autonomy: t.autonomy,
        taken_over: t.takenOver,
        customer_id: t.verified ? "demo_u1" : null,
        escalation: t.escalation,
        approvals: [...this.approvals.values()].filter((r) => r.thread_id === id),
        events: [...t.events],
        trace_id: id,
        trace_url: `http://localhost:3001/explore?trace=${encodeURIComponent(id)}`,
      };
    },
    decide: async (_key, id, approve) => this.decideRow(id, approve, "operator"),
    takeover: async (_key, id) => {
      const t = this.thread(id);
      t.takenOver = true;
      this.emit(t, "takeover", {});
    },
    message: async (_key, id, text) => {
      const t = this.thread(id);
      if (!t.takenOver) throw new ApiError(409, "take over the conversation first");
      this.emit(t, "operator", { text });
    },
    handback: async (_key, id) => {
      const t = this.thread(id);
      t.takenOver = false;
      t.escalation = null;
      this.emit(t, "handback", {});
    },
    prompts: async (): Promise<PromptVersion[]> =>
      ["v000", "v001", "v002"].map((v, i) => ({
        version: v,
        files: ["single.md", "notices.yaml"],
        hash: `mock${i}`.padEnd(16, "0"),
        parent: i ? `v00${i - 1}` : null,
        reason: null,
        stage: null,
      })),
    documents: async () => this.docs,
    review: async (_key, docId) => {
      this.docs = this.docs.map((d) => (d.doc_id === docId ? { ...d, reviewed: true } : d));
    },
  };
}
