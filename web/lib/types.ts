// The shapes the web host sends (src/teller/hosts/web.py, decision 172).

export type Autonomy = "ask_first" | "ask_important" | "handle_it";
export type Level = "High" | "Medium" | "Low";

export interface Citation {
  doc_id: string;
  span?: string;
  claim?: string;
}

export interface Confidence {
  level: Level;
  reason: string;
}

export interface Progress {
  goal: string;
  steps: { intent: string; status: string }[];
  done: number;
  total: number;
}

export interface ReplyData {
  text: string;
  citations: Citation[];
  confidence: Confidence | null;
  progress: Progress | null;
  no_policy: boolean;
}

export interface ToolData {
  call_id: string;
  tool: string;
  ok: boolean;
  attempt: number;
  writes: boolean;
  reversible: boolean;
  undo_tool: string | null;
  code?: string;
  unavailable?: boolean;
  outcome_unknown?: boolean;
}

export type ApprovalStatus =
  | "awaiting_customer"
  | "awaiting_operator"
  | "approved"
  | "declined"
  | "expired";

export interface ApprovalRow {
  approval_id: string;
  thread_id: string;
  call_hash: string;
  tool: string;
  rule: string;
  reason: string;
  reversible: boolean;
  needs_operator: boolean;
  requested_at: number;
  expires_at: number;
  status: ApprovalStatus;
  call?: { tool: string; args: Record<string, unknown> };
}

export interface HandoverData {
  handover_id: string;
  tool: string;
  arguments: Record<string, unknown>;
  status: "waiting" | "running" | "done" | "failed";
  ok?: boolean;
  code?: string;
}

export interface ServerEvent {
  seq: number;
  kind: string;
  data: Record<string, unknown>;
}

export interface ChatResult {
  thread_id: string;
  status: string;
  duplicate?: boolean;
  approval?: string;
  ok?: boolean;
}

export interface ChatRequest {
  message: string;
  thread_id?: string;
  message_id: string;
  autonomy?: Autonomy;
  undo_of?: number;
}

export interface Packet {
  reason: string;
  summary: string;
  verification: Record<string, unknown>;
  plan: { steps?: { intent: string; status: string }[] } & Record<string, unknown>;
  evidence: unknown[];
  failed_attempts: string[];
  suggested_next_action: string;
  trace_id: string;
  message?: string;
  at?: number;
}

export interface QueueData {
  approvals: ApprovalRow[];
  escalations: {
    thread_id: string;
    reason: string;
    summary: string;
    at: number;
    taken_over: boolean;
  }[];
  threads: {
    thread_id: string;
    status: string;
    taken_over: boolean;
    autonomy: Autonomy;
    updated_at: number;
  }[];
}

export interface OperatorThread {
  thread_id: string;
  status: string;
  autonomy: Autonomy;
  taken_over: boolean;
  customer_id: string | null;
  escalation: Packet | null;
  approvals: ApprovalRow[];
  events: ServerEvent[];
  trace_id: string;
  trace_url: string;
}

export interface PromptVersion {
  version: string;
  files: string[];
  hash: string;
  parent: string | null;
  reason: string | null;
  stage: string | null;
}

export interface PolicyDoc {
  doc_id: string;
  title: string;
  content: string;
}

export interface ReviewDoc {
  doc_id: string;
  reviewed: boolean;
  source?: string;
  title?: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail);
  }
}
