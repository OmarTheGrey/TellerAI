"use client";

// The operator console: approvals, escalations with the full packet, take over and hand back, trace
// links, replay and prompt versions. Document review is on /review.
import {
  AlertOctagon,
  ArrowUp,
  Check,
  ExternalLink,
  GitBranch,
  Headset,
  Inbox,
  KeyRound,
  Lock,
  MessagesSquare,
  MousePointerClick,
  ShieldCheck,
  Undo2,
  UserRound,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { RhoMark, TellerAvatar } from "@/components/brand/Brand";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/textarea";
import type { OperatorApi } from "@/lib/api";
import { ApiError, type OperatorThread, type PromptVersion, type QueueData, type ServerEvent } from "@/lib/types";
import { cn } from "@/lib/utils";
import { relativeTime } from "@/lib/view";
import { actionName, autonomyText } from "@/lib/words";

import { PacketView } from "./PacketView";
import { Replay } from "./Replay";
import { StaffBar } from "./StaffBar";

export const KEY_STORE = "teller.operator";

export function useOperatorKey(): [string | null, (k: string | null) => void] {
  const [key, setKey] = useState<string | null>(null);
  useEffect(() => {
    try {
      setKey(sessionStorage.getItem(KEY_STORE));
    } catch {
      /* no storage */
    }
  }, []);
  // Stable across renders: the console's polling effect depends on it, and a new function each
  // render re-ran the effect after every state change (back-to-back queue requests).
  const set = useCallback((k: string | null) => {
    setKey(k);
    try {
      if (k === null) sessionStorage.removeItem(KEY_STORE);
      else sessionStorage.setItem(KEY_STORE, k);
    } catch {
      /* no storage */
    }
  }, []);
  return [key, set];
}

export function OperatorLogin({ onLogin, error }: { onLogin: (k: string) => void; error?: string }) {
  const [pw, setPw] = useState("");
  return (
    <div className="grid min-h-dvh bg-canvas lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden overflow-hidden bg-ink p-12 text-white lg:flex lg:flex-col">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(80%_60%_at_10%_10%,rgba(47,123,255,0.45),transparent_60%),radial-gradient(60%_50%_at_90%_90%,rgba(20,184,166,0.25),transparent_60%)]"
        />
        <div aria-hidden className="pointer-events-none absolute -bottom-24 -end-24 size-[28rem] rounded-full border border-white/10" />
        <div aria-hidden className="pointer-events-none absolute -bottom-10 -end-10 size-[18rem] rounded-full border border-white/10" />
        <div className="relative flex items-center gap-3">
          <RhoMark className="size-10" />
          <div className="leading-tight">
            <p className="text-lg font-bold tracking-tight">Rho-Bank</p>
            <p className="text-sm text-ink-muted">Staff console</p>
          </div>
        </div>
        <div className="relative mt-auto max-w-md space-y-6">
          <p className="text-3xl font-bold leading-tight tracking-tight">Every change Teller makes passes through you when it matters.</p>
          <ul className="space-y-3 text-sm text-ink-muted">
            {[
              { icon: ShieldCheck, text: "Approve or decline changes that can't be undone" },
              { icon: Headset, text: "Take over a conversation, then hand it back to Teller" },
              { icon: GitBranch, text: "Read the escalation packet, replay and trace" },
            ].map((f) => (
              <li key={f.text} className="flex items-center gap-3">
                <span className="flex size-8 items-center justify-center rounded-lg bg-white/10 text-[#5eead4]">
                  <f.icon className="size-4" aria-hidden />
                </span>
                {f.text}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="flex items-center justify-center p-4 sm:p-8">
        <form
          className="w-full max-w-sm space-y-5 rounded-2xl border border-border bg-card p-6 shadow-raised sm:p-8"
          onSubmit={(e) => {
            e.preventDefault();
            onLogin(pw);
          }}
        >
          <div className="flex items-center gap-3 lg:hidden">
            <RhoMark className="size-9" />
            <p className="text-base font-bold tracking-tight">Rho-Bank staff</p>
          </div>
          <div className="space-y-1.5">
            <span className="flex size-11 items-center justify-center rounded-xl bg-primary-soft text-primary-strong">
              <KeyRound className="size-5" aria-hidden />
            </span>
            <h1 className="pt-2 text-2xl font-bold tracking-tight">Operator sign-in</h1>
            <p className="text-sm leading-relaxed text-muted-foreground">
              Demo login. The password is generated on first start (operator_password in the secrets volume).
            </p>
          </div>
          <div className="space-y-1.5">
            <label htmlFor="operator-password" className="block text-sm font-semibold">
              Password
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
              <Input
                id="operator-password"
                type="password"
                autoComplete="current-password"
                className="ps-9"
                value={pw}
                onChange={(e) => setPw(e.target.value)}
              />
            </div>
          </div>
          {error ? <Alert variant="destructive">{error}</Alert> : null}
          <Button type="submit" size="lg" className="w-full">
            Sign in
          </Button>
        </form>
      </div>
    </div>
  );
}

function Panel({
  label,
  title,
  count,
  icon: Icon,
  children,
}: {
  label: string;
  title: string;
  count?: number;
  icon: typeof Inbox;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={label} className="rounded-2xl border border-border bg-card shadow-card">
      <div className="flex items-center gap-2.5 border-b border-border px-4 py-3">
        <Icon className="size-4 text-muted-foreground" aria-hidden />
        <h2 className="flex-1 text-sm font-semibold tracking-tight">{title}</h2>
        {count !== undefined ? (
          <span className="min-w-6 rounded-full bg-muted px-2 py-0.5 text-center text-xs font-semibold tabular-nums text-foreground">
            {count}
          </span>
        ) : null}
      </div>
      <div className="p-2">{children}</div>
    </section>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="px-2 py-3 text-[13px] text-muted-foreground">{children}</p>;
}

const STATUS_TONE: Record<string, "info" | "success" | "warning" | "violet" | "secondary" | "danger"> = {
  reply: "success",
  escalate: "violet",
  approval: "warning",
  waiting: "warning",
  error: "danger",
};

function Stat({ label, value, icon: Icon, tone }: { label: string; value: number; icon: typeof Inbox; tone: string }) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-border bg-card p-4 shadow-card">
      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", tone)}>
        <Icon className="size-5" aria-hidden />
      </span>
      <p className="flex min-w-0 flex-col-reverse">
        <span className="mt-1 truncate text-xs font-medium text-muted-foreground">{label}</span>
        <span className="text-2xl font-bold leading-none tabular-nums tracking-tight">{value}</span>
      </p>
    </div>
  );
}

/** The messages of a conversation, for the take-over chat. */
function ChatPreview({ events }: { events: ServerEvent[] }) {
  const msgs = events.filter((e) => e.kind === "customer" || e.kind === "reply" || e.kind === "operator").slice(-8);
  if (!msgs.length) return null;
  return (
    <ol className="scroll-quiet max-h-80 space-y-2.5 overflow-y-auto rounded-xl border border-border bg-subtle p-3" aria-label="Recent messages">
      {msgs.map((e) => {
        const text = String((e.data as Record<string, unknown>).text ?? "").replace(/\[doc:[^\]\s]+\]/g, "");
        const customer = e.kind === "customer";
        return (
          <li key={e.seq} className={cn("flex gap-2", customer ? "justify-start" : "flex-row-reverse")}>
            {e.kind === "reply" ? (
              <TellerAvatar className="size-6" />
            ) : (
              <span
                aria-hidden
                className={cn(
                  "flex size-6 shrink-0 items-center justify-center rounded-full",
                  customer ? "bg-primary-soft text-primary-strong" : "bg-violet-soft text-violet-text",
                )}
              >
                {customer ? <UserRound className="size-3.5" /> : <Headset className="size-3.5" />}
              </span>
            )}
            <div
              dir="auto"
              className={cn(
                "max-w-[85%] rounded-xl px-3 py-2 text-[13px] leading-relaxed",
                customer ? "border border-border bg-card" : e.kind === "operator" ? "bg-violet-soft" : "bg-[#e6eefc]",
              )}
            >
              <span className="mb-0.5 block text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                {customer ? "Customer" : e.kind === "reply" ? "Teller" : "You"}
              </span>
              <span className="line-clamp-4 whitespace-pre-wrap">{text}</span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function OperatorApp({ api, pollMs = 2000 }: { api: OperatorApi; pollMs?: number }) {
  const [key, setKey] = useOperatorKey();
  const [queue, setQueue] = useState<QueueData | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [thread, setThread] = useState<OperatorThread | null>(null);
  const [prompts, setPrompts] = useState<PromptVersion[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loginError, setLoginError] = useState<string | undefined>();
  const [note, setNote] = useState("");

  const k = key ?? "";
  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) {
        setKey(null);
        setLoginError("That password didn't work.");
        return;
      }
      setError(e instanceof ApiError ? e.detail : "The console lost its connection. Retrying…");
    },
    [setKey],
  );

  const refresh = useCallback(async () => {
    if (key === null) return;
    try {
      setQueue(await api.queue(k));
      if (selected) setThread(await api.thread(k, selected));
      setError(null);
    } catch (e) {
      fail(e);
    }
  }, [api, k, key, selected, fail]);

  useEffect(() => {
    if (key === null) return;
    void refresh();
    api.prompts(k).then(setPrompts, () => setPrompts([]));
    const t = setInterval(() => void refresh(), pollMs);
    return () => clearInterval(t);
  }, [api, k, key, pollMs, refresh]);

  if (key === null) return <OperatorLogin onLogin={(pw) => setKey(pw)} error={loginError} />;

  const act = async (f: () => Promise<unknown>) => {
    try {
      await f();
    } catch (e) {
      if (e instanceof ApiError && e.status === 410) setError("That request had expired. Nothing was run.");
      else fail(e);
    }
    await refresh();
  };

  const approvals = queue?.approvals ?? [];
  const escalations = queue?.escalations ?? [];
  const threads = queue?.threads ?? [];
  const needStaff = approvals.filter((r) => r.status === "awaiting_operator").length;
  const item = (id: string) =>
    cn(
      "w-full rounded-xl border px-3 py-2.5 text-start transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
      selected === id ? "border-primary/50 bg-primary-soft" : "border-transparent hover:border-border hover:bg-subtle",
    );

  return (
    <div className="min-h-dvh bg-canvas">
      <StaffBar title="Teller operator console" current="/operator" onSignOut={() => setKey(null)} />
      <div className="mx-auto max-w-[1400px] space-y-5 px-4 py-5 sm:px-6">
        {error ? <Alert variant="warning">{error}</Alert> : null}

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Need your approval" value={needStaff} icon={ShieldCheck} tone="bg-warning-soft text-warning-text" />
          <Stat label="Open escalations" value={escalations.length} icon={AlertOctagon} tone="bg-violet-soft text-violet-text" />
          <Stat label="Live conversations" value={threads.length} icon={MessagesSquare} tone="bg-primary-soft text-primary-strong" />
          <Stat
            label="Taken over by staff"
            value={threads.filter((t) => t.taken_over).length}
            icon={Headset}
            tone="bg-success-soft text-success-text"
          />
        </div>

        <div className="grid items-start gap-5 lg:grid-cols-[minmax(320px,400px)_minmax(0,1fr)]">
          <div className="space-y-4">
            <Panel label="Approvals waiting" title="Approvals waiting" count={approvals.length} icon={ShieldCheck}>
              {approvals.length ? (
                <ul className="space-y-2 p-1">
                  {approvals.map((r) => {
                    const staff = r.status === "awaiting_operator";
                    return (
                      <li
                        key={r.approval_id}
                        className={cn(
                          "rounded-xl border p-3",
                          staff ? "border-[#f3d48a] bg-warning-soft/60" : "border-border bg-card",
                        )}
                      >
                        <div className="flex items-start gap-2">
                          <span className="min-w-0 flex-1">
                            <span className="block text-sm font-semibold">{actionName(r.tool)}</span>
                            <span className="mt-0.5 block text-xs text-muted-foreground">
                              Rule <code className="font-mono">{r.rule}</code>: {r.reason}
                            </span>
                          </span>
                          <Badge variant={r.reversible ? "info" : "warning"}>
                            {r.reversible ? <Undo2 aria-hidden /> : <Lock aria-hidden />}
                            {r.reversible ? "Reversible" : "Permanent"}
                          </Badge>
                        </div>
                        <p className="mt-2 text-[13px]">
                          {staff
                            ? "The customer said yes. Your approval is needed."
                            : "Waiting for the customer to confirm."}
                        </p>
                        <p className="mt-0.5 text-[11px] text-muted-foreground">
                          Requested {relativeTime(r.requested_at)}
                        </p>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <Button
                            size="sm"
                            disabled={!staff}
                            onClick={() => void act(() => api.decide(k, r.approval_id, true))}
                          >
                            <Check aria-hidden />
                            Approve {actionName(r.tool)}
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void act(() => api.decide(k, r.approval_id, false))}
                          >
                            <X aria-hidden />
                            Decline
                          </Button>
                          <Button size="sm" variant="link" onClick={() => setSelected(r.thread_id)}>
                            Open conversation
                          </Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <Empty>No approval is waiting.</Empty>
              )}
            </Panel>

            <Panel label="Escalations" title="Escalations" count={escalations.length} icon={AlertOctagon}>
              {escalations.length ? (
                <ul className="space-y-1">
                  {escalations.map((e) => (
                    <li key={e.thread_id}>
                      <button
                        type="button"
                        aria-current={selected === e.thread_id ? "true" : undefined}
                        className={item(e.thread_id)}
                        onClick={() => setSelected(e.thread_id)}
                      >
                        <span className="flex items-center gap-2">
                          <span aria-hidden className="size-2 shrink-0 rounded-full bg-violet-text" />
                          <span className="min-w-0 flex-1 truncate font-mono text-xs font-medium text-foreground">
                            {e.thread_id}
                          </span>
                          <span className="shrink-0 text-[11px] text-muted-foreground">{relativeTime(e.at)}</span>
                        </span>
                        <span className="mt-1 flex flex-wrap items-center gap-1.5 ps-4">
                          <span className="text-[13px] font-medium text-foreground">{e.reason}</span>
                          {e.taken_over ? (
                            <Badge variant="violet" className="ms-auto">
                              taken over
                            </Badge>
                          ) : null}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>No open escalations.</Empty>
              )}
            </Panel>

            <Panel label="Conversations" title="Conversations" count={threads.length} icon={MessagesSquare}>
              {threads.length ? (
                <ul className="scroll-quiet max-h-[22rem] space-y-1 overflow-y-auto">
                  {threads.map((t) => (
                    <li key={t.thread_id}>
                      <button
                        type="button"
                        aria-current={selected === t.thread_id ? "true" : undefined}
                        className={item(t.thread_id)}
                        onClick={() => setSelected(t.thread_id)}
                      >
                        <span className="flex items-center gap-2">
                          <span className="min-w-0 flex-1 truncate font-mono text-xs font-medium text-foreground">
                            {t.thread_id}
                          </span>
                          <Badge variant={t.taken_over ? "violet" : (STATUS_TONE[t.status] ?? "secondary")}>
                            {t.taken_over ? "staff" : t.status}
                          </Badge>
                        </span>
                        <span className="mt-1 flex items-center gap-2 text-[11px] text-muted-foreground">
                          <span className="truncate">{autonomyText[t.autonomy]?.label ?? t.autonomy}</span>
                          <span aria-hidden>·</span>
                          <span className="shrink-0">{relativeTime(t.updated_at)}</span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>No conversations yet.</Empty>
              )}
            </Panel>

            <Panel label="Prompt versions" title="Prompt versions" count={prompts.length} icon={GitBranch}>
              {prompts.length ? (
                <ul className="divide-y divide-border">
                  {prompts.map((p) => (
                    <li key={p.version} className="flex items-center gap-3 px-2 py-2">
                      <span className="w-12 shrink-0 font-mono text-[13px] font-semibold">{p.version}</span>
                      <code className="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground">{p.hash}</code>
                      <Badge variant={p.stage ? "success" : "secondary"}>{p.stage ?? "not staged"}</Badge>
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>No prompt versions found.</Empty>
              )}
            </Panel>
          </div>

          <section
            aria-label="Conversation detail"
            className="rounded-2xl border border-border bg-card shadow-card lg:sticky lg:top-[84px]"
          >
            {thread ? (
              <>
                <div className="flex flex-wrap items-start gap-4 border-b border-border p-5">
                  <div className="min-w-0 flex-1 space-y-2">
                    <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">Conversation</p>
                    <h2 className="truncate font-mono text-base font-semibold">
                      <bdi>{thread.thread_id}</bdi>
                    </h2>
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      <Badge variant={STATUS_TONE[thread.status] ?? "secondary"} dot>
                        {thread.status}
                      </Badge>
                      <Badge variant={thread.customer_id ? "success" : "warning"}>
                        <UserRound aria-hidden />
                        {thread.customer_id ? `Customer ${thread.customer_id}` : "Not verified yet"}
                      </Badge>
                      <Badge variant="outline">{autonomyText[thread.autonomy]?.label ?? thread.autonomy}</Badge>
                      {thread.taken_over ? <Badge variant="violet">You are in the chat</Badge> : null}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <a
                      className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border-strong bg-card px-3 text-[13px] font-semibold text-primary shadow-card hover:bg-primary-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      href={thread.trace_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ExternalLink className="size-4" aria-hidden />
                      Trace
                    </a>
                    {thread.taken_over ? (
                      <Button size="sm" variant="soft" onClick={() => void act(() => api.handback(k, thread.thread_id))}>
                        <TellerAvatar className="size-4" />
                        Hand back to Teller
                      </Button>
                    ) : (
                      <Button size="sm" onClick={() => void act(() => api.takeover(k, thread.thread_id))}>
                        <Headset aria-hidden />
                        Take over
                      </Button>
                    )}
                  </div>
                </div>
                <div className="space-y-6 p-5">
                  {thread.taken_over ? (
                    <div className="space-y-3 rounded-2xl border border-[#ddd5ff] bg-violet-soft/40 p-4">
                      <p className="flex items-center gap-2 text-sm font-semibold text-violet-text">
                        <Headset className="size-4" aria-hidden />
                        You are talking with the customer
                      </p>
                      <ChatPreview events={thread.events} />
                      <form
                        className="flex items-end gap-2 rounded-xl border border-border-strong bg-card p-1.5 shadow-card focus-within:border-primary focus-within:ring-2 focus-within:ring-ring/30"
                        onSubmit={(e) => {
                          e.preventDefault();
                          if (!note.trim()) return;
                          const text = note;
                          setNote("");
                          void act(() => api.message(k, thread.thread_id, text));
                        }}
                      >
                        <label htmlFor="operator-note" className="sr-only">
                          Message to the customer
                        </label>
                        <Textarea
                          id="operator-note"
                          dir="auto"
                          rows={2}
                          placeholder="Message to the customer"
                          className="resize-none border-0 bg-transparent shadow-none hover:border-0 focus-visible:ring-0"
                          value={note}
                          onChange={(e) => setNote(e.target.value)}
                        />
                        <Button type="submit" className="shrink-0 rounded-lg">
                          <ArrowUp aria-hidden />
                          Send to customer
                        </Button>
                      </form>
                    </div>
                  ) : null}
                  {thread.escalation ? <PacketView packet={thread.escalation} traceUrl={thread.trace_url} /> : null}
                  <Replay key={thread.thread_id} events={thread.events} />
                </div>
              </>
            ) : (
              <div className="flex flex-col items-center justify-center px-6 py-20 text-center">
                <span className="flex size-14 items-center justify-center rounded-2xl bg-primary-soft text-primary-strong">
                  <MousePointerClick className="size-6" aria-hidden />
                </span>
                <p className="mt-4 text-base font-semibold">Nothing selected</p>
                <p className="mt-1 max-w-xs text-sm text-muted-foreground">
                  Choose a conversation, an approval or an escalation.
                </p>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
