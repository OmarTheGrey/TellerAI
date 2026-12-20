// Plan progress for a reply: how many steps are done, and each step's state.
import { CheckCircle2, Circle, CircleDot, XCircle } from "lucide-react";

import type { Progress } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<string, string> = {
  done: "done",
  active: "in progress",
  pending: "to do",
  failed: "couldn't be done",
};

function StepIcon({ status }: { status: string }) {
  if (status === "done") return <CheckCircle2 className="size-4 text-success" aria-hidden />;
  if (status === "active") return <CircleDot className="size-4 text-primary" aria-hidden />;
  if (status === "failed") return <XCircle className="size-4 text-destructive" aria-hidden />;
  return <Circle className="size-4 text-border-strong" aria-hidden />;
}

export function PlanProgress({ progress }: { progress: Progress | null | undefined }) {
  if (!progress || !progress.total) return null;
  const pct = Math.round((Math.min(progress.done, progress.total) / progress.total) * 100);
  return (
    <div className="mt-3 rounded-xl border border-border bg-subtle p-3 text-xs">
      <div className="flex items-center gap-3">
        <span className="font-semibold text-foreground">
          Step {progress.done} of {progress.total} done
        </span>
      </div>
      <div
        role="progressbar"
        aria-label="Plan progress"
        aria-valuemin={0}
        aria-valuemax={progress.total}
        aria-valuenow={progress.done}
        aria-valuetext={`Step ${progress.done} of ${progress.total} done`}
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#dfe4ec]"
      >
        <div
          className="h-full rounded-full bg-gradient-to-r from-primary to-teal transition-[width] duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>
      <ol className="mt-2.5 space-y-1.5" aria-label="Plan">
        {progress.steps.map((s, i) => (
          <li key={i} className="flex items-center gap-2">
            <StepIcon status={s.status} />
            <span className={cn("min-w-0 flex-1", s.status === "done" ? "text-muted-foreground" : "text-foreground")}>
              {s.intent}
            </span>
            <span className="shrink-0 text-muted-foreground">{STATUS[s.status] ?? s.status}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
