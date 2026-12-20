"use client";

// The conversation: messages, cards and states, in order. Every entry reads in its own direction,
// so Arabic, English and mixed messages each lay out correctly. Each run of tool steps shows as one
// "What Teller did" timeline; changes keep their own card with Undo.
import { ArrowUpRight, Clock3, CreditCard, Landmark, LifeBuoy, ReceiptText, ShieldCheck, UserRound } from "lucide-react";
import * as React from "react";

import { PersonAvatar, TellerAvatar } from "@/components/brand/Brand";
import { Button } from "@/components/ui/button";
import { direction } from "@/lib/text";
import type { Entry, ThreadState } from "@/lib/thread";
import type { Citation } from "@/lib/types";
import { cn } from "@/lib/utils";
import { groupEntries, type ToolEntry } from "@/lib/view";
import { words } from "@/lib/words";

import { ActivityTimeline } from "./ActivityTimeline";
import { ApprovalCard } from "./ApprovalCard";
import { CitedText } from "./Citations";
import { ConfidenceBadge } from "./ConfidenceBadge";
import { HandoverCard } from "./HandoverCard";
import { PlanProgress } from "./PlanProgress";
import { ToolCard } from "./ToolCard";

export interface ListActions {
  decide: (id: string, approve: boolean) => void;
  undo: (seq: number, tool: string) => void;
  runHandover: (id: string) => void;
  openCitation: (c: Citation) => void;
  askPerson: () => void;
  /** Fill the message box with an example question (the empty state's suggestions). */
  suggest?: (text: string) => void;
}

type Who = "customer" | "teller" | "staff";

function Bubble({
  who,
  name,
  text,
  children,
  testId,
  initials,
  pending,
}: {
  who: Who;
  name: string;
  text: string;
  children?: React.ReactNode;
  testId?: string;
  initials?: string;
  pending?: boolean;
}) {
  const dir = direction(text);
  const mine = who === "customer";
  return (
    <div className={cn("flex animate-rise items-end gap-2.5 sm:gap-3", mine ? "flex-row-reverse" : "flex-row")}>
      {who === "teller" ? (
        <TellerAvatar className="mb-0.5" />
      ) : (
        <PersonAvatar className="mb-0.5" initials={mine ? initials : undefined} tone={mine ? "customer" : "staff"} />
      )}
      <div
        dir={dir}
        lang={dir === "rtl" ? "ar" : undefined}
        data-testid={testId}
        className={cn(
          "flex min-w-0 flex-col gap-1 text-start",
          who === "teller" ? "max-w-[min(100%,44rem)]" : "max-w-[min(85%,36rem)]",
        )}
      >
        <p
          className={cn(
            "px-1 text-xs font-semibold text-muted-foreground",
            mine ? "text-right" : "text-left",
          )}
        >
          {name}
          {who === "staff" ? (
            <span className="ms-1.5 rounded-full bg-violet-soft px-1.5 py-px text-[10px] font-bold uppercase tracking-wider text-violet-text">
              Rho-Bank
            </span>
          ) : null}
        </p>
        <div
          className={cn(
            "rounded-2xl px-4 py-3 text-[15px] leading-7",
            mine
              ? "rounded-br-md bg-primary text-primary-foreground shadow-card"
              : who === "staff"
                ? "rounded-bl-md border border-[#ddd5ff] bg-violet-soft text-foreground shadow-card"
                : "rounded-bl-md border border-border bg-card text-foreground shadow-card",
            pending ? "border border-dashed border-white/60" : "",
          )}
        >
          {children}
        </div>
      </div>
    </div>
  );
}

/** Indents a card to line up with Teller's messages (past the avatar). */
function Indented({ children }: { children: React.ReactNode }) {
  return <div className="animate-rise ps-[42px] sm:ps-11">{children}</div>;
}

function EntryView({
  e,
  state,
  actions,
  initials,
}: {
  e: Entry;
  state: ThreadState;
  actions: ListActions;
  initials?: string;
}) {
  switch (e.type) {
    case "customer":
      return (
        <Bubble who="customer" name="You" text={e.text} testId="customer-message" initials={initials}>
          <p className="whitespace-pre-wrap">{e.text}</p>
        </Bubble>
      );
    case "reply":
      return (
        <Bubble who="teller" name="Teller" text={e.data.text} testId="teller-message">
          <CitedText text={e.data.text} citations={e.data.citations ?? []} onOpen={actions.openCitation} />
          {e.data.no_policy ? (
            <div
              className="mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-border bg-subtle p-3 text-sm"
              dir="ltr"
            >
              <LifeBuoy className="size-4 shrink-0 text-primary" aria-hidden />
              <span className="min-w-0 flex-1">{words.noPolicy}</span>
              <Button size="sm" variant="soft" onClick={actions.askPerson}>
                Talk to a person
              </Button>
            </div>
          ) : null}
          {e.data.confidence || e.data.progress ? (
            <div dir="ltr" className="mt-3 border-t border-border pt-3">
              <ConfidenceBadge confidence={e.data.confidence} />
              <PlanProgress progress={e.data.progress} />
            </div>
          ) : null}
        </Bubble>
      );
    case "tool": {
      const undone = state.entries.some((x) => x.type === "customer" && x.undoOf === e.seq);
      const card = (
        <ToolCard
          data={e.data}
          seq={e.seq}
          autonomy={state.autonomy}
          busy={state.busy}
          undone={undone}
          onUndo={actions.undo}
        />
      );
      return card;
    }
    case "approval":
      return (
        <Indented>
          <div className="space-y-3">
            {e.rows.map((r) => (
              <ApprovalCard
                key={r.approval_id}
                row={r}
                busy={state.busy}
                onDecide={actions.decide}
                onAskPerson={actions.askPerson}
              />
            ))}
          </div>
        </Indented>
      );
    case "handover":
      return (
        <Indented>
          <HandoverCard data={e.data} busy={state.busy} onRun={actions.runHandover} />
        </Indented>
      );
    case "operator":
      return (
        <Bubble who="staff" name="Bank staff" text={e.text} testId="operator-message">
          <p className="whitespace-pre-wrap">{e.text}</p>
        </Bubble>
      );
    case "escalate":
      return (
        <Indented>
          <div
            role="status"
            className="flex items-start gap-3 rounded-2xl border border-[#ddd5ff] bg-gradient-to-br from-violet-soft to-card p-4 shadow-card"
          >
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-violet-text text-white">
              <UserRound className="size-5" aria-hidden />
            </span>
            <div className="min-w-0 space-y-1 text-sm leading-relaxed">
              <p className="font-medium text-foreground">{e.text}</p>
              <p className="text-muted-foreground">{words.escalated}</p>
            </div>
          </div>
        </Indented>
      );
    case "notice":
      return (
        <div className="flex items-center gap-3">
          <span aria-hidden className="h-px flex-1 bg-border" />
          <p
            role="status"
            className="rounded-full border border-border bg-card px-3 py-1 text-center text-xs font-medium text-muted-foreground shadow-card"
          >
            {e.text}
          </p>
          <span aria-hidden className="h-px flex-1 bg-border" />
        </div>
      );
  }
}

/** One entry that fails to draw shows a plain line instead of blanking the whole page (a persona
 * saw a blank page after "Talk to a person"; decision 177). */
export class EntryBoundary extends React.Component<{ children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    /* shown below; nothing is lost from the conversation */
  }
  render() {
    if (this.state.failed)
      return (
        <p role="status" className="text-center text-sm text-muted-foreground">
          {words.entryUnreadable}
        </p>
      );
    return this.props.children;
  }
}

function ToolRun({
  entries,
  state,
  actions,
}: {
  entries: ToolEntry[];
  state: ThreadState;
  actions: ListActions;
}) {
  return (
    <Indented>
      <div className="space-y-2">
        <EntryBoundary>
          <ActivityTimeline steps={entries.map((t) => t.data)} />
        </EntryBoundary>
        {entries.map((t) => (
          <EntryBoundary key={t.key}>
            <EntryView e={t} state={state} actions={actions} />
          </EntryBoundary>
        ))}
      </div>
    </Indented>
  );
}

const SUGGESTIONS: { icon: typeof ReceiptText; title: string; text: string }[] = [
  { icon: ReceiptText, title: "A fee I don't recognise", text: "Why was I charged a monthly maintenance fee?" },
  { icon: CreditCard, title: "Lost or stolen card", text: "I think I lost my debit card. Can you freeze it?" },
  { icon: Landmark, title: "My accounts", text: "What accounts and cards do I have with you?" },
  { icon: ShieldCheck, title: "Fees and policies", text: "How can I avoid overdraft fees on my checking account?" },
];

function EmptyState({ suggest }: { suggest?: (text: string) => void }) {
  return (
    <div data-testid="empty-state" className="mx-auto flex max-w-2xl flex-col items-center py-6 text-center sm:py-12">
      <div className="relative">
        <span aria-hidden className="absolute inset-0 -z-10 scale-150 rounded-full bg-primary/10 blur-2xl" />
        <TellerAvatar className="size-16" />
      </div>
      <h2 className="mt-5 text-2xl font-bold tracking-tight text-foreground sm:text-[28px]">How can Teller help today?</h2>
      <p className="mt-2 max-w-md text-[15px] leading-relaxed text-muted-foreground">{words.empty}</p>
      {suggest ? (
        <ul className="mt-8 grid w-full gap-3 sm:grid-cols-2" aria-label="Example questions">
          {SUGGESTIONS.map((s) => (
            <li key={s.title}>
              <button
                type="button"
                onClick={() => suggest(s.text)}
                className="group flex h-full w-full items-start gap-3 rounded-2xl border border-border bg-card p-4 text-start shadow-card transition-all hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-raised focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary-strong transition-colors group-hover:bg-primary group-hover:text-white">
                  <s.icon className="size-[18px]" aria-hidden />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-foreground">{s.title}</span>
                  <span className="mt-0.5 block text-[13px] leading-snug text-muted-foreground">{s.text}</span>
                </span>
                <ArrowUpRight
                  className="size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary"
                  aria-hidden
                />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function MessageList({
  state,
  actions,
  initials,
}: {
  state: ThreadState;
  actions: ListActions;
  /** The demo customer's initials, for their avatar. */
  initials?: string;
}) {
  const empty = state.entries.length === 0 && state.pending.length === 0;
  return (
    <div role="log" aria-live="polite" aria-label="Conversation" className="flex flex-col gap-5">
      {empty ? <EmptyState suggest={actions.suggest} /> : null}
      {groupEntries(state.entries).map((r) =>
        r.kind === "tools" ? (
          <ToolRun key={r.key} entries={r.entries} state={state} actions={actions} />
        ) : (
          <EntryBoundary key={r.entry.key}>
            <EntryView e={r.entry} state={state} actions={actions} initials={initials} />
          </EntryBoundary>
        ),
      )}
      {state.pending.map((p) => (
        <Bubble
          key={p.messageId}
          who="customer"
          name="You"
          text={p.text}
          testId="pending-message"
          initials={initials}
          pending
        >
          <p className="whitespace-pre-wrap">{p.text}</p>
          <p className="mt-1 flex items-center gap-1.5 text-xs text-primary-foreground">
            <Clock3 className="size-3.5 shrink-0" aria-hidden />
            <span>
              {state.connection === "lost"
                ? "Not sent yet. It will be sent once, when you're back online."
                : words.sending}
            </span>
          </p>
        </Bubble>
      ))}
      {state.busy && state.connection === "open" ? (
        <div role="status" data-testid="loading" className="flex animate-rise items-center gap-3">
          <TellerAvatar />
          <span className="flex items-center gap-3 rounded-2xl rounded-bl-md border border-border bg-card px-4 py-3 text-sm text-muted-foreground shadow-card">
            <span className="flex items-center gap-1" aria-hidden>
              <span className="size-1.5 animate-blink rounded-full bg-primary" />
              <span className="size-1.5 animate-blink rounded-full bg-primary [animation-delay:0.15s]" />
              <span className="size-1.5 animate-blink rounded-full bg-primary [animation-delay:0.3s]" />
            </span>
            <span>{words.loading}</span>
          </span>
        </div>
      ) : null}
    </div>
  );
}
