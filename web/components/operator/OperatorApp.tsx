"use client";

// The operator console: approvals, escalations with the full packet, take over and hand back, trace
// links, replay and prompt versions. Document review is on /review.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/textarea";
import type { OperatorApi } from "@/lib/api";
import { ApiError, type OperatorThread, type PromptVersion, type QueueData } from "@/lib/types";
import { actionName } from "@/lib/words";

import { PacketView } from "./PacketView";
import { Replay } from "./Replay";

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
  const set = (k: string | null) => {
    setKey(k);
    try {
      if (k === null) sessionStorage.removeItem(KEY_STORE);
      else sessionStorage.setItem(KEY_STORE, k);
    } catch {
      /* no storage */
    }
  };
  return [key, set];
}

export function OperatorLogin({ onLogin, error }: { onLogin: (k: string) => void; error?: string }) {
  const [pw, setPw] = useState("");
  return (
    <form
      className="mx-auto mt-16 max-w-sm space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onLogin(pw);
      }}
    >
      <h1 className="text-xl font-bold">Operator sign-in</h1>
      <p className="text-sm text-muted-foreground">
        Demo login. The password is generated on first start (operator_password in the secrets volume).
      </p>
      <label htmlFor="operator-password" className="block text-sm font-medium">
        Password
      </label>
      <Input id="operator-password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} />
      {error ? <Alert variant="destructive">{error}</Alert> : null}
      <Button type="submit">Sign in</Button>
    </form>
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

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <h1 className="text-xl font-bold">Teller operator console</h1>
        <nav className="flex gap-3 text-sm">
          <Link className="text-primary underline" href="/review">
            Document review
          </Link>
          <Button variant="ghost" size="sm" onClick={() => setKey(null)}>
            Sign out
          </Button>
        </nav>
      </header>
      {error ? <Alert variant="warning">{error}</Alert> : null}

      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <div className="space-y-4">
          <section aria-label="Approvals waiting">
            <h2 className="mb-2 font-semibold">Approvals waiting ({queue?.approvals.length ?? 0})</h2>
            <ul className="space-y-2">
              {queue?.approvals.map((r) => (
                <li key={r.approval_id}>
                  <Card>
                    <CardContent className="space-y-1 p-3 text-sm">
                      <p className="font-medium">{actionName(r.tool)}</p>
                      <p className="text-muted-foreground">
                        Rule {r.rule}: {r.reason}
                      </p>
                      <p>
                        {r.status === "awaiting_operator"
                          ? "The customer said yes. Your approval is needed."
                          : "Waiting for the customer to confirm."}
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          disabled={r.status !== "awaiting_operator"}
                          onClick={() => void act(() => api.decide(k, r.approval_id, true))}
                        >
                          Approve {actionName(r.tool)}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => void act(() => api.decide(k, r.approval_id, false))}
                        >
                          Decline
                        </Button>
                        <Button size="sm" variant="link" onClick={() => setSelected(r.thread_id)}>
                          Open conversation
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                </li>
              ))}
            </ul>
          </section>
          <section aria-label="Escalations">
            <h2 className="mb-2 font-semibold">Escalations ({queue?.escalations.length ?? 0})</h2>
            <ul className="space-y-1 text-sm">
              {queue?.escalations.map((e) => (
                <li key={e.thread_id}>
                  <Button variant="link" className="h-auto p-0" onClick={() => setSelected(e.thread_id)}>
                    {e.thread_id}: {e.reason}
                  </Button>
                  {e.taken_over ? <Badge variant="secondary" className="ms-2">taken over</Badge> : null}
                </li>
              ))}
            </ul>
          </section>
          <section aria-label="Conversations">
            <h2 className="mb-2 font-semibold">Conversations</h2>
            <ul className="space-y-1 text-sm">
              {queue?.threads.map((t) => (
                <li key={t.thread_id}>
                  <Button variant="link" className="h-auto p-0" onClick={() => setSelected(t.thread_id)}>
                    {t.thread_id}
                  </Button>{" "}
                  <span className="text-muted-foreground">({t.status})</span>
                </li>
              ))}
            </ul>
          </section>
          <section aria-label="Prompt versions">
            <h2 className="mb-2 font-semibold">Prompt versions</h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-start">
                  <th className="text-start">Version</th>
                  <th className="text-start">Hash</th>
                  <th className="text-start">Stage</th>
                </tr>
              </thead>
              <tbody>
                {prompts.map((p) => (
                  <tr key={p.version}>
                    <td>{p.version}</td>
                    <td>
                      <code>{p.hash}</code>
                    </td>
                    <td>{p.stage ?? "not staged"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>

        <section aria-label="Conversation detail">
          {thread ? (
            <Card>
              <CardHeader>
                <CardTitle>
                  Conversation <bdi>{thread.thread_id}</bdi>
                </CardTitle>
                <p className="text-sm text-muted-foreground">
                  Status: {thread.status}. Customer: {thread.customer_id ?? "not verified yet"}.{" "}
                  <a className="text-primary underline" href={thread.trace_url} target="_blank" rel="noreferrer">
                    Trace
                  </a>
                </p>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap gap-2">
                  {thread.taken_over ? (
                    <Button onClick={() => void act(() => api.handback(k, thread.thread_id))}>
                      Hand back to Teller
                    </Button>
                  ) : (
                    <Button onClick={() => void act(() => api.takeover(k, thread.thread_id))}>
                      Take over
                    </Button>
                  )}
                </div>
                {thread.taken_over ? (
                  <form
                    className="flex items-end gap-2"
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
                      placeholder="Message to the customer"
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                    />
                    <Button type="submit">Send to customer</Button>
                  </form>
                ) : null}
                {thread.escalation ? <PacketView packet={thread.escalation} traceUrl={thread.trace_url} /> : null}
                <Replay key={thread.thread_id} events={thread.events} />
              </CardContent>
            </Card>
          ) : (
            <p className="text-muted-foreground">Choose a conversation, an approval or an escalation.</p>
          )}
        </section>
      </div>
    </div>
  );
}
