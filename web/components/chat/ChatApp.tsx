"use client";

// The customer's page: the conversation, the autonomy setting, a way to reach a person, and the
// composer. Works the same against the real host or the mock.
import { Settings, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { CustomerApi } from "@/lib/api";
import type { Citation } from "@/lib/types";
import { type RetryPolicy, useThread } from "@/lib/useThread";
import { words } from "@/lib/words";

import { AutonomySetting } from "./AutonomySetting";
import { PassageDialog } from "./Citations";
import { ConnectionBanner } from "./ConnectionBanner";
import { MessageList } from "./MessageList";

export function ChatApp({ api, retry, mock }: { api: CustomerApi; retry?: RetryPolicy; mock?: boolean }) {
  const { state, send, decide, setAutonomy, runHandover, reset, askPerson } = useThread(api, retry);
  const [draft, setDraft] = useState("");
  const [hint, setHint] = useState("");
  const [citation, setCitation] = useState<Citation | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [customers, setCustomers] = useState<{ user_id: string; name: string }[]>([]);
  const [who, setWho] = useState("");
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.customers().then(setCustomers, () => setCustomers([]));
  }, [api]);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [state.entries.length, state.pending.length]);

  // Send is never disabled: while Teller works, a new message waits its turn (decision 177).
  const submit = () => {
    if (!draft.trim()) {
      setHint(words.emptyMessage);
      return;
    }
    setHint("");
    send(draft);
    setDraft("");
  };

  return (
    <div className="mx-auto flex min-h-dvh max-w-3xl flex-col gap-3 p-4">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <div>
          <h1 className="text-xl font-bold">Teller</h1>
          <p className="text-sm text-muted-foreground">Rho-Bank customer support</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {customers.length ? (
            <label className="flex items-center gap-1 text-sm">
              <span>Demo customer</span>
              <select
                className="h-9 rounded-md border border-border bg-background px-2"
                value={who}
                onChange={(e) => setWho(e.target.value)}
              >
                <option value="">Choose…</option>
                {customers.map((c) => (
                  <option key={c.user_id} value={c.user_id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            aria-expanded={showSettings}
            aria-controls="settings"
            onClick={() => setShowSettings((v) => !v)}
          >
            <Settings className="h-4 w-4" aria-hidden /> Settings
          </Button>
          <Button variant="secondary" size="sm" onClick={askPerson}>
            <UserRound className="h-4 w-4" aria-hidden /> Talk to a person
          </Button>
          <Button variant="ghost" size="sm" onClick={reset}>
            New conversation
          </Button>
        </div>
      </header>

      {mock ? (
        <p className="rounded-md bg-muted p-2 text-xs" role="note">
          Demo mode: these answers are pre-written examples and no bank is connected.
        </p>
      ) : null}
      {who ? (
        <p className="text-xs text-muted-foreground">
          Demo login chosen. Teller still checks who you are in the chat before changing anything.
        </p>
      ) : null}

      {showSettings ? (
        <section id="settings" aria-label="Settings" className="rounded-lg border border-border p-3">
          <AutonomySetting value={state.autonomy} onChange={(a) => void setAutonomy(a)} />
        </section>
      ) : null}

      <ConnectionBanner state={state.connection} wasLost={state.wasLost} />
      {state.takenOver ? (
        <p role="status" className="rounded-md bg-muted p-2 text-sm">
          {words.takeover}
        </p>
      ) : null}

      <main className="flex-1">
        <MessageList
          state={state}
          actions={{
            decide: (id, yes) => void decide(id, yes),
            undo: (seq, tool) => send(words.undoMessage(tool), seq),
            runHandover: (id) => void runHandover(id),
            openCitation: setCitation,
            askPerson,
          }}
        />
        <div ref={end} />
      </main>

      {state.error ? <Alert variant="destructive">{state.error}</Alert> : null}

      <form
        className="sticky bottom-0 flex items-end gap-2 bg-background pb-2 pt-1"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label htmlFor="composer" className="sr-only">
          Message
        </label>
        <Textarea
          id="composer"
          dir="auto"
          rows={2}
          placeholder="Write your message"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <Button type="submit">Send</Button>
      </form>
      {hint ? (
        <p role="status" className="text-sm text-muted-foreground">
          {hint}
        </p>
      ) : null}

      <PassageDialog api={api} citation={citation} onClose={() => setCitation(null)} />
    </div>
  );
}
