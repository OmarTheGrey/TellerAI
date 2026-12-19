// The client for the web host. The browser calls /api/*, which next.config.mjs forwards to the
// FastAPI host. With NEXT_PUBLIC_TELLER_MOCK=1 the in-browser mock (lib/mock.ts) answers instead.

import {
  ApiError,
  type Autonomy,
  type ChatRequest,
  type ChatResult,
  type OperatorThread,
  type PolicyDoc,
  type PromptVersion,
  type QueueData,
  type ReviewDoc,
  type ServerEvent,
} from "./types";

export class NetworkError extends Error {}

export type StreamState = "open" | "reconnecting";

/** Every call about a conversation carries its token (decision 177): only its customer may
 * read or act on it. */
export interface CustomerApi {
  chat(req: ChatRequest, token?: string | null): Promise<ChatResult>;
  decide(approvalId: string, approve: boolean, token: string | null): Promise<ChatResult>;
  setAutonomy(threadId: string, autonomy: Autonomy, token: string | null): Promise<void>;
  runHandover(handoverId: string, token: string | null): Promise<ChatResult>;
  policy(docId: string): Promise<PolicyDoc>;
  customers(): Promise<{ user_id: string; name: string }[]>;
  /** Streams a thread's events after `after`; reconnects by itself. Returns a stop function. */
  subscribe(
    threadId: string,
    after: number,
    token: string | null,
    onEvent: (e: ServerEvent) => void,
    onState: (s: StreamState) => void,
  ): () => void;
}

export interface OperatorApi {
  queue(key: string): Promise<QueueData>;
  thread(key: string, threadId: string): Promise<OperatorThread>;
  decide(key: string, approvalId: string, approve: boolean): Promise<ChatResult>;
  takeover(key: string, threadId: string): Promise<void>;
  message(key: string, threadId: string, text: string): Promise<void>;
  handback(key: string, threadId: string): Promise<void>;
  prompts(key: string): Promise<PromptVersion[]>;
  documents(key: string): Promise<ReviewDoc[]>;
  review(key: string, docId: string): Promise<void>;
}

export type TellerApi = CustomerApi & { operator: OperatorApi };

async function call<T>(
  path: string,
  init: RequestInit & { key?: string; token?: string | null } = {},
  base = "/api",
): Promise<T> {
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (init.key) headers["x-operator-key"] = init.key;
  if (init.token) headers["x-thread-token"] = init.token;
  let res: Response;
  try {
    res = await fetch(`${base}${path}`, { ...init, headers });
  } catch (e) {
    throw new NetworkError(String(e));
  }
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    // The proxy couldn't reach the host: treat it like a lost connection, so the client retries
    // with the same message ID. A 503 with a JSON detail is a real answer from the host.
    const body = await res.json().catch(() => null);
    if (!body || typeof body.detail !== "string") throw new NetworkError(`HTTP ${res.status}`);
    throw new ApiError(res.status, body.detail);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const post = (
  body: unknown,
  key?: string,
  token?: string | null,
): RequestInit & { key?: string; token?: string | null } => ({
  method: "POST",
  body: JSON.stringify(body ?? {}),
  key,
  token,
});

export class HttpApi implements TellerApi {
  constructor(private base = "/api") {}

  chat(req: ChatRequest, token?: string | null) {
    return call<ChatResult>("/chat", post(req, undefined, token), this.base);
  }
  decide(approvalId: string, approve: boolean, token: string | null) {
    const id = encodeURIComponent(approvalId);
    return call<ChatResult>(
      `/approvals/${id}`,
      post({ approve, actor: "customer" }, undefined, token),
      this.base,
    );
  }
  async setAutonomy(threadId: string, autonomy: Autonomy, token: string | null) {
    await call(
      `/threads/${encodeURIComponent(threadId)}/autonomy`,
      post({ autonomy }, undefined, token),
      this.base,
    );
  }
  runHandover(handoverId: string, token: string | null) {
    return call<ChatResult>(
      `/handover/${encodeURIComponent(handoverId)}`,
      post({}, undefined, token),
      this.base,
    );
  }
  policy(docId: string) {
    return call<PolicyDoc>(`/policy/${encodeURIComponent(docId)}`, {}, this.base);
  }
  customers() {
    return call<{ user_id: string; name: string }[]>("/demo/customers", {}, this.base);
  }
  subscribe(
    threadId: string,
    after: number,
    token: string | null,
    onEvent: (e: ServerEvent) => void,
    onState: (s: StreamState) => void,
  ) {
    // EventSource reconnects by itself and sends Last-Event-ID, so the stream resumes after the
    // last event seen. The host closes each stream after `wait` seconds; that is not an outage.
    // EventSource can't send headers, so the thread's token goes in the URL.
    const q = new URLSearchParams({ wait: "25", after: String(after), token: token ?? "" });
    const url = `${this.base}/events/${encodeURIComponent(threadId)}?${q}`;
    const source = new EventSource(url);
    const kinds = [
      "customer",
      "reply",
      "tool",
      "approval",
      "approval_update",
      "approval_expired",
      "escalate",
      "handover",
      "handover_done",
      "takeover",
      "operator",
      "handback",
      "autonomy",
    ];
    let lastSeq = after - 1;
    // A stream the host closed reopens within a second (the host sends `retry: 1000`). Only one
    // that stays down for several seconds is shown as lost, and anything arriving clears it.
    let timer: ReturnType<typeof setTimeout> | null = null;
    let lost = false;
    const alive = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      if (lost || source.readyState === EventSource.OPEN) {
        lost = false;
        onState("open");
      }
    };
    for (const kind of kinds) {
      source.addEventListener(kind, (msg) => {
        alive();
        const m = msg as MessageEvent<string>;
        const seq = Number(m.lastEventId);
        if (seq <= lastSeq) return;
        lastSeq = seq;
        try {
          onEvent({ seq, kind, data: JSON.parse(m.data) });
        } catch {
          /* a malformed event is skipped, never fatal */
        }
      });
    }
    source.onopen = alive;
    source.onerror = () => {
      if (timer) return;
      timer = setTimeout(() => {
        timer = null;
        if (source.readyState !== EventSource.OPEN) {
          lost = true;
          onState("reconnecting");
        }
      }, navigator.onLine ? 6000 : 0);
    };
    const offline = () => {
      lost = true;
      onState("reconnecting");
    };
    const online = () => {
      if (source.readyState === EventSource.OPEN) alive();
    };
    window.addEventListener("offline", offline);
    window.addEventListener("online", online);
    return () => {
      if (timer) clearTimeout(timer);
      source.close();
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", online);
    };
  }

  operator: OperatorApi = {
    queue: (key) => call<QueueData>("/operator/queue", { key }, this.base),
    thread: (key, id) =>
      call<OperatorThread>(`/operator/threads/${encodeURIComponent(id)}`, { key }, this.base),
    decide: (key, approvalId, approve) =>
      call<ChatResult>(
        `/approvals/${encodeURIComponent(approvalId)}`,
        post({ approve, actor: "operator" }, key),
        this.base,
      ),
    takeover: async (key, id) => {
      await call(`/operator/threads/${encodeURIComponent(id)}/takeover`, post({}, key), this.base);
    },
    message: async (key, id, text) => {
      await call(
        `/operator/threads/${encodeURIComponent(id)}/message`,
        post({ text }, key),
        this.base,
      );
    },
    handback: async (key, id) => {
      await call(`/operator/threads/${encodeURIComponent(id)}/handback`, post({}, key), this.base);
    },
    prompts: async (key) =>
      (await call<{ versions: PromptVersion[] }>("/operator/prompts", { key }, this.base))
        .versions,
    documents: async (key) =>
      (await call<{ documents: ReviewDoc[] }>("/operator/documents", { key }, this.base))
        .documents,
    review: async (key, docId) => {
      await call(
        `/operator/documents/${encodeURIComponent(docId)}/review`,
        post({}, key),
        this.base,
      );
    },
  };
}

let cached: TellerApi | null = null;

export async function getApi(): Promise<TellerApi> {
  if (cached) return cached;
  if (process.env.NEXT_PUBLIC_TELLER_MOCK === "1") {
    const { MockApi } = await import("./mock");
    cached = new MockApi();
  } else {
    cached = new HttpApi();
  }
  return cached;
}
