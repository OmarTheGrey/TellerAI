"use client";

// The conversation: messages, cards and states, in order. Every entry reads in its own direction,
// so Arabic, English and mixed messages each lay out correctly.
import * as React from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { direction } from "@/lib/text";
import type { Entry, ThreadState } from "@/lib/thread";
import type { Citation } from "@/lib/types";
import { cn } from "@/lib/utils";
import { words } from "@/lib/words";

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
}

function Bubble({
  who,
  text,
  mine,
  children,
  testId,
}: {
  who: string;
  text: string;
  mine?: boolean;
  children?: React.ReactNode;
  testId?: string;
}) {
  const dir = direction(text);
  return (
    <div className={cn("flex", mine ? "justify-end" : "justify-start")}>
      <div
        dir={dir}
        lang={dir === "rtl" ? "ar" : undefined}
        data-testid={testId}
        className={cn(
          "max-w-[85%] rounded-lg px-3 py-2 text-start",
          mine ? "bg-primary text-primary-foreground" : "border border-border bg-card",
        )}
      >
        <p className="mb-0.5 text-xs font-semibold opacity-80">{who}</p>
        {children}
      </div>
    </div>
  );
}

function EntryView({
  e,
  state,
  actions,
}: {
  e: Entry;
  state: ThreadState;
  actions: ListActions;
}) {
  switch (e.type) {
    case "customer":
      return (
        <Bubble who="You" text={e.text} mine testId="customer-message">
          <p className="whitespace-pre-wrap">{e.text}</p>
        </Bubble>
      );
    case "reply":
      return (
        <Bubble who="Teller" text={e.data.text} testId="teller-message">
          <CitedText text={e.data.text} citations={e.data.citations ?? []} onOpen={actions.openCitation} />
          {e.data.no_policy ? (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm" dir="ltr">
              <span>{words.noPolicy}</span>
              <Button size="sm" variant="secondary" onClick={actions.askPerson}>
                Talk to a person
              </Button>
            </div>
          ) : null}
          <div dir="ltr">
            <ConfidenceBadge confidence={e.data.confidence} />
            <PlanProgress progress={e.data.progress} />
          </div>
        </Bubble>
      );
    case "tool": {
      const undone = state.entries.some((x) => x.type === "customer" && x.undoOf === e.seq);
      return (
        <ToolCard
          data={e.data}
          seq={e.seq}
          autonomy={state.autonomy}
          busy={state.busy}
          undone={undone}
          onUndo={actions.undo}
        />
      );
    }
    case "approval":
      return (
        <div className="space-y-2">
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
      );
    case "handover":
      return <HandoverCard data={e.data} busy={state.busy} onRun={actions.runHandover} />;
    case "operator":
      return (
        <Bubble who="Bank staff" text={e.text} testId="operator-message">
          <p className="whitespace-pre-wrap">{e.text}</p>
        </Bubble>
      );
    case "escalate":
      return (
        <Alert variant="default" role="status">
          <p>{e.text}</p>
          <p className="text-muted-foreground">{words.escalated}</p>
        </Alert>
      );
    case "notice":
      return (
        <p role="status" className="text-center text-xs text-muted-foreground">
          {e.text}
        </p>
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
        <p role="status" className="text-sm text-muted-foreground">
          {words.entryUnreadable}
        </p>
      );
    return this.props.children;
  }
}

export function MessageList({ state, actions }: { state: ThreadState; actions: ListActions }) {
  const empty = state.entries.length === 0 && state.pending.length === 0;
  return (
    <div role="log" aria-live="polite" aria-label="Conversation" className="flex flex-col gap-3">
      {empty ? (
        <p className="py-8 text-center text-muted-foreground" data-testid="empty-state">
          {words.empty}
        </p>
      ) : null}
      {state.entries.map((e) => (
        <EntryBoundary key={e.key}>
          <EntryView e={e} state={state} actions={actions} />
        </EntryBoundary>
      ))}
      {state.pending.map((p) => (
        <Bubble key={p.messageId} who="You" text={p.text} mine testId="pending-message">
          <p className="whitespace-pre-wrap">{p.text}</p>
          <p className="text-xs opacity-80">
            {state.connection === "lost" ? "Not sent yet. It will be sent once, when you're back online." : words.sending}
          </p>
        </Bubble>
      ))}
      {state.busy && state.connection === "open" ? (
        <p role="status" className="text-sm text-muted-foreground" data-testid="loading">
          {words.loading}
        </p>
      ) : null}
    </div>
  );
}
