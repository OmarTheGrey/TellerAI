// What a tool call means to the customer. Reads that worked are not shown. A change that worked is
// reported (with Undo only when it can be undone); a failure says what couldn't be done, that
// nothing changed, and the next step.
import { Undo2 } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { Autonomy, ToolData } from "@/lib/types";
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
      className={
        summary
          ? "flex flex-wrap items-center gap-2 text-xs text-muted-foreground"
          : "flex flex-wrap items-center gap-2 rounded-md border border-border bg-card p-2 text-sm"
      }
      role="status"
    >
      <span>
        Done: {action}.{data.reversible ? "" : " This can't be undone."}
      </span>
      {data.reversible && !undone ? (
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          aria-label={`Undo ${action}`}
          onClick={() => onUndo(seq, data.tool)}
        >
          <Undo2 className="h-4 w-4" aria-hidden /> Undo
        </Button>
      ) : null}
      {undone ? <span>Undo asked for.</span> : null}
    </div>
  );
}
