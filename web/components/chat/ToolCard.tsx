// What a tool call means to the customer. Reads that worked are not shown here (the "What Teller
// did" timeline lists them). A change that worked is reported (with Undo only when it can be
// undone); a failure says what couldn't be done, that nothing changed, and the next step.
import { CheckCircle2, Lock, Undo2 } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { Autonomy, ToolData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { actionName, words } from "@/lib/words";

export function ToolCard({
  data,
  seq,
  autonomy,
  busy,
  undone,
  onUndo,
}: {
  data: ToolData;
  seq: number;
  autonomy: Autonomy;
  busy?: boolean;
  undone?: boolean;
  onUndo: (seq: number, tool: string) => void;
}) {
  const action = actionName(data.tool);
  const changes = data.account_change ?? data.writes;
  if (!data.ok) {
    if (data.outcome_unknown) return <Alert variant="warning">{words.outcomeUnknown(data.tool)}</Alert>;
    if (data.unavailable) return <Alert variant="destructive">{words.toolDown(data.tool)}</Alert>;
    if (changes) return <Alert variant="default">{words.toolRefused(data.tool)}</Alert>;
    return null;
  }
  // Only a change to the customer's accounts is reported. A search, a lookup or a conversation
  // step (an identity record, an unlock) is never "Done ... can't be undone" (decision 177).
  if (!changes) return null;
  const summary = autonomy === "handle_it";
  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-3 gap-y-2",
        summary
          ? "text-xs text-muted-foreground"
          : "rounded-xl border border-[#c6ead4] bg-gradient-to-r from-success-soft to-card px-3.5 py-2.5 text-sm shadow-card",
      )}
      role="status"
    >
      {summary ? (
        <CheckCircle2 className="size-3.5 text-success" aria-hidden />
      ) : (
        <span className="flex size-7 items-center justify-center rounded-full bg-success text-white">
          <CheckCircle2 className="size-4" aria-hidden />
        </span>
      )}
      <span className={cn("min-w-0 flex-1", summary ? "" : "font-medium text-foreground")}>
        Done: {action}.{data.reversible ? "" : " This can't be undone."}
      </span>
      {!data.reversible && !summary ? <Lock className="size-4 text-muted-foreground" aria-hidden /> : null}
      {data.reversible && !undone ? (
        <Button
          variant="outline"
          size={summary ? "xs" : "sm"}
          disabled={busy}
          aria-label={`Undo ${action}`}
          onClick={() => onUndo(seq, data.tool)}
        >
          <Undo2 aria-hidden /> Undo
        </Button>
      ) : null}
      {undone ? (
        <span className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
          Undo asked for.
        </span>
      ) : null}
    </div>
  );
}
