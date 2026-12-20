"use client";

// The customer's page: the conversation, the autonomy setting, a way to reach a person, and the
// composer. Works the same against the real host or the mock. On a phone the side panel opens as a
// drawer from the header.
import {
  ArrowUp,
  Headset,
  Menu,
  MessageSquarePlus,
  Settings,
  ShieldAlert,
  ShieldCheck,
  ShieldQuestion,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { PersonAvatar, RhoMark, TellerAvatar, Wordmark } from "@/components/brand/Brand";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { CustomerApi } from "@/lib/api";
import type { Citation } from "@/lib/types";
import { cn } from "@/lib/utils";
import { type RetryPolicy, useThread } from "@/lib/useThread";
import { identityStatus, initials } from "@/lib/view";
import { autonomyText, words } from "@/lib/words";

import { AutonomySetting } from "./AutonomySetting";
import { PassageDialog } from "./Citations";
import { ConnectionBanner } from "./ConnectionBanner";
import { MessageList } from "./MessageList";

const IDENTITY = {
  verified: { icon: ShieldCheck, text: "Identity verified", detail: "Checked in this conversation", tone: "text-[#5eead4]" },
  checking: { icon: ShieldQuestion, text: "Confirming identity", detail: "Answer the request in the chat", tone: "text-[#fcd34d]" },
  unverified: { icon: ShieldAlert, text: "Not verified yet", detail: "Teller checks before any change", tone: "text-ink-muted" },
};

export function ChatApp({ api, retry, mock }: { api: CustomerApi; retry?: RetryPolicy; mock?: boolean }) {
  const { state, send, decide, setAutonomy, runHandover, reset, askPerson } = useThread(api, retry);
  const [draft, setDraft] = useState("");
  const [hint, setHint] = useState("");
  const [citation, setCitation] = useState<Citation | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [menu, setMenu] = useState(false);
  const [customers, setCustomers] = useState<{ user_id: string; name: string }[]>([]);
  const [who, setWho] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    api.customers().then(setCustomers, () => setCustomers([]));
  }, [api]);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [state.entries.length, state.pending.length, state.busy]);

  // The message box grows with its text, up to a limit.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setMenu(false);
      setShowSettings(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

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

  const customerName = customers.find((c) => c.user_id === who)?.name ?? "";
  const mine = initials(customerName);
  const identity = IDENTITY[identityStatus(state.entries)];
  const presence = state.connection === "lost"
    ? { dot: "bg-warning", text: "Reconnecting" }
    : state.takenOver
      ? { dot: "bg-violet-text", text: "Bank staff in the chat" }
      : state.busy
        ? { dot: "bg-primary", text: "Working on your request" }
        : { dot: "bg-success", text: "Online" };

  return (
    <div className="flex h-dvh overflow-hidden bg-canvas">
      {menu ? (
        <div className="fixed inset-0 z-30 bg-ink/50 backdrop-blur-[1px] md:hidden" aria-hidden onClick={() => setMenu(false)} />
      ) : null}

      <aside
        aria-label="Account and help"
        className={cn(
          "scroll-quiet fixed inset-y-0 start-0 z-40 w-[300px] max-w-[86vw] shrink-0 flex-col overflow-y-auto bg-ink text-white shadow-pop md:relative md:z-auto md:flex md:max-w-none md:shadow-none",
          menu ? "flex" : "hidden",
        )}
      >
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-56 bg-[radial-gradient(120%_80%_at_0%_0%,rgba(47,123,255,0.35),transparent_60%)]"
        />
        <div className="relative flex items-center justify-between px-5 pb-4 pt-5">
          <Wordmark tone="dark" sub="Customer support" />
          <button
            type="button"
            onClick={() => setMenu(false)}
            className="rounded-lg p-2 text-ink-muted hover:bg-white/10 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white md:hidden"
          >
            <X className="size-5" aria-hidden />
            <span className="sr-only">Close menu</span>
          </button>
        </div>

        <div className="relative flex flex-1 flex-col gap-4 px-4 pb-5">
          <section className="rounded-2xl border border-white/10 bg-white/[0.06] p-4">
            <div className="flex items-center gap-3">
              <PersonAvatar initials={mine} className="size-11 bg-gradient-to-br from-[#2f7bff] to-[#14b8a6] text-sm text-white" />
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-white">{customerName || "Welcome"}</p>
                <p className="text-xs text-ink-muted">{customerName ? "Personal banking" : "Rho-Bank customer"}</p>
              </div>
            </div>
            {customers.length ? (
              <label className="mt-4 block text-xs font-medium text-ink-muted">
                <span>Demo customer</span>
                <select
                  className="mt-1.5 block h-10 w-full rounded-lg border border-white/15 bg-ink-2 px-3 text-sm text-white [color-scheme:dark] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#5eead4]"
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
            {who ? (
              <p className="mt-2 text-xs leading-relaxed text-ink-muted">
                Demo login chosen. Teller still checks who you are in the chat before changing anything.
              </p>
            ) : null}
            <div className="mt-4 flex items-center gap-3 rounded-xl bg-black/20 px-3 py-2.5">
              <identity.icon className={cn("size-5 shrink-0", identity.tone)} aria-hidden />
              <div className="min-w-0">
                <p className="text-xs font-semibold text-white">{identity.text}</p>
                <p className="text-[11px] text-ink-muted">{identity.detail}</p>
              </div>
            </div>
          </section>

          <section className="rounded-2xl border border-white/10 bg-white/[0.06] p-4">
            <div className="flex items-start gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-white/10 text-[#5eead4]">
                <SlidersHorizontal className="size-[18px]" aria-hidden />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-muted">Teller&apos;s permissions</p>
                <p className="mt-0.5 text-sm font-semibold text-white">{autonomyText[state.autonomy].label}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-ink-muted">{autonomyText[state.autonomy].detail}</p>
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              className="mt-3 w-full border border-white/15 text-white hover:bg-white/10 focus-visible:ring-white focus-visible:ring-offset-ink"
              aria-expanded={showSettings}
              aria-controls="settings"
              onClick={() => {
                setMenu(false);
                setShowSettings((v) => !v);
              }}
            >
              <Settings aria-hidden /> Settings
            </Button>
          </section>

          <div className="mt-auto space-y-2 pt-2">
            <Button
              className="h-11 w-full justify-start bg-white text-ink shadow-card hover:bg-[#e9eef6] focus-visible:ring-white focus-visible:ring-offset-ink"
              onClick={() => {
                setMenu(false);
                askPerson();
              }}
            >
              <Headset aria-hidden /> Talk to a person
            </Button>
            <Button
              variant="ghost"
              className="h-11 w-full justify-start text-white hover:bg-white/10 focus-visible:ring-white focus-visible:ring-offset-ink"
              onClick={() => {
                setMenu(false);
                reset();
              }}
            >
              <MessageSquarePlus aria-hidden /> New conversation
            </Button>
            <p className="px-1 pt-3 text-[11px] leading-relaxed text-ink-muted">
              If your connection drops, your conversation is kept and nothing is sent twice.
            </p>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="z-10 flex h-16 shrink-0 items-center gap-3 border-b border-border bg-card/90 px-4 backdrop-blur sm:px-6">
          <button
            type="button"
            onClick={() => setMenu(true)}
            aria-expanded={menu}
            className="-ms-1 rounded-lg p-2 text-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:hidden"
          >
            <Menu className="size-5" aria-hidden />
            <span className="sr-only">Open menu</span>
          </button>
          <RhoMark className="size-7 md:hidden" />
          <TellerAvatar className="hidden size-9 md:block" />
          <div className="min-w-0 flex-1">
            <h1 className="text-base font-bold leading-tight tracking-tight">Teller</h1>
            <p className="flex items-center gap-1.5 truncate text-xs text-muted-foreground">
              <span aria-hidden className={cn("size-2 shrink-0 rounded-full", presence.dot)} />
              <span className="truncate">
                <span className="hidden sm:inline">Rho-Bank customer support · </span>
                {presence.text}
              </span>
            </p>
          </div>
          <span className="hidden items-center gap-1.5 rounded-full border border-border bg-subtle px-3 py-1 text-xs font-medium text-muted-foreground lg:flex">
            <SlidersHorizontal className="size-3.5 text-primary" aria-hidden />
            {autonomyText[state.autonomy].label}
          </span>
        </header>

        <div className="relative flex min-h-0 flex-1 flex-col">
        {showSettings ? (
          <section
            id="settings"
            aria-label="Settings"
            className="absolute end-3 top-3 z-20 max-h-[calc(100%-1.5rem)] w-[min(calc(100%-1.5rem),26rem)] animate-rise overflow-y-auto rounded-2xl border border-border bg-card p-5 shadow-pop sm:end-6"
          >
            <div className="mb-1 flex items-start justify-between gap-3">
              <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                Teller&apos;s permissions
              </p>
              <button
                type="button"
                onClick={() => setShowSettings(false)}
                className="-me-2 -mt-2 rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <X className="size-4" aria-hidden />
                <span className="sr-only">Close panel</span>
              </button>
            </div>
            <AutonomySetting value={state.autonomy} onChange={(a) => void setAutonomy(a)} />
          </section>
        ) : null}
        <main className="scroll-quiet flex-1 overflow-y-auto">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-6 sm:px-6">
            {mock ? (
              <p className="rounded-xl border border-border bg-card px-3 py-2 text-xs text-muted-foreground" role="note">
                Demo mode: these answers are pre-written examples and no bank is connected.
              </p>
            ) : null}
            <ConnectionBanner state={state.connection} wasLost={state.wasLost} />
            {state.takenOver ? (
              <p
                role="status"
                className="flex items-center gap-2 rounded-xl border border-[#ddd5ff] bg-violet-soft px-3 py-2 text-sm font-medium text-violet-text"
              >
                <Headset className="size-4 shrink-0" aria-hidden />
                {words.takeover}
              </p>
            ) : null}

            <MessageList
              state={state}
              initials={mine}
              actions={{
                decide: (id, yes) => void decide(id, yes),
                undo: (seq, tool) => send(words.undoMessage(tool), seq),
                runHandover: (id) => void runHandover(id),
                openCitation: setCitation,
                askPerson,
                suggest: (text) => {
                  setDraft(text);
                  setHint("");
                  box.current?.focus();
                },
              }}
            />
            {state.error ? <Alert variant="destructive">{state.error}</Alert> : null}
            <div ref={end} />
          </div>
        </main>
        </div>

        <div className="shrink-0 border-t border-border bg-card/95 px-4 pb-3 pt-3 backdrop-blur sm:px-6">
          <form
            className="mx-auto w-full max-w-3xl"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            <div className="flex items-end gap-2 rounded-2xl border border-border-strong bg-card p-2 shadow-raised transition-colors focus-within:border-primary focus-within:ring-2 focus-within:ring-ring/30">
              <label htmlFor="composer" className="sr-only">
                Message
              </label>
              <Textarea
                ref={box}
                id="composer"
                dir="auto"
                rows={1}
                placeholder="Write your message"
                className="max-h-[200px] min-h-[44px] resize-none border-0 bg-transparent px-2 shadow-none hover:border-0 focus-visible:ring-0"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    submit();
                  }
                }}
              />
              <Button type="submit" className="h-11 shrink-0 rounded-xl px-4">
                <ArrowUp aria-hidden />
                <span>Send</span>
              </Button>
            </div>
            <div className="mt-2 flex items-center justify-between gap-3 px-1 text-[11px] text-muted-foreground">
              {hint ? (
                <p role="status" className="text-xs font-medium text-warning-text">
                  {hint}
                </p>
              ) : (
                <p className="hidden sm:block">
                  <kbd className="rounded border border-border bg-subtle px-1 font-sans">Enter</kbd> to send ·{" "}
                  <kbd className="rounded border border-border bg-subtle px-1 font-sans">Shift</kbd> +{" "}
                  <kbd className="rounded border border-border bg-subtle px-1 font-sans">Enter</kbd> for a new line
                </p>
              )}
              <p className="ms-auto text-end">Changes that can&apos;t be undone always need your yes.</p>
            </div>
          </form>
        </div>
      </div>

      <PassageDialog api={api} citation={citation} onClose={() => setCitation(null)} />
    </div>
  );
}
