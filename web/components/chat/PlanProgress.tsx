// Plan progress for a reply: how many steps are done, and each step's state.
import type { Progress } from "@/lib/types";

const STATUS: Record<string, string> = {
  done: "done",
  active: "in progress",
  pending: "to do",
  failed: "couldn't be done",
};

export function PlanProgress({ progress }: { progress: Progress | null | undefined }) {
  if (!progress || !progress.total) return null;
  return (
    <div className="mt-2 text-xs">
      <label className="flex items-center gap-2">
        <span>
          Step {progress.done} of {progress.total} done
        </span>
        <progress className="h-2 w-24" max={progress.total} value={progress.done} />
      </label>
      <ol className="mt-1 list-decimal ps-5 text-muted-foreground" aria-label="Plan">
        {progress.steps.map((s, i) => (
          <li key={i}>
            {s.intent} ({STATUS[s.status] ?? s.status})
          </li>
        ))}
      </ol>
    </div>
  );
}
