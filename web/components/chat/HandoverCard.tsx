// A step the agent handed to the customer to do themselves (give_discoverable_user_tool).
import { Check, Hand, Play, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { HandoverData } from "@/lib/types";
import { actionName } from "@/lib/words";

const STATUS = {
  waiting: { text: "Ready for you", variant: "info" },
  running: { text: "Running", variant: "warning" },
  done: { text: "Completed", variant: "success" },
  failed: { text: "Didn't work", variant: "danger" },
} as const;

export function HandoverCard({
  data,
  busy,
  onRun,
}: {
  data: HandoverData;
  busy?: boolean;
  onRun: (id: string) => void;
}) {
  const action = actionName(data.tool);
  const titleId = `handover-${data.handover_id}`;
  const args = Object.entries(data.arguments ?? {});
  const status = STATUS[data.status] ?? STATUS.waiting;
  return (
    <div
      role="group"
      aria-labelledby={titleId}
      className="relative overflow-hidden rounded-2xl border border-[#ddd5ff] bg-card shadow-raised before:absolute before:inset-y-0 before:start-0 before:w-1 before:bg-violet-text"
    >
      <div className="flex items-start gap-3 p-4 pb-3 ps-5">
        <span aria-hidden className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-violet-soft text-violet-text">
          <Hand className="size-5" />
        </span>
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
              For you to do
            </span>
            <Badge variant={status.variant} dot>
              {status.text}
            </Badge>
          </div>
          <h3 id={titleId} className="text-[15px] font-semibold leading-snug tracking-tight">
            Your step: {action}
          </h3>
        </div>
      </div>
      <div className="space-y-2 px-4 pb-4 ps-5 text-sm leading-relaxed">
        <p>Teller handed this step to you. It runs on your own account when you press the button.</p>
        {args.length ? (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 rounded-lg border border-border bg-subtle px-3 py-2 text-xs">
            {args.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted-foreground">
                  <bdi>{k.replace(/_/g, " ")}</bdi>
                </dt>
                <dd className="font-mono text-foreground">
                  <bdi>{typeof v === "string" ? v : JSON.stringify(v)}</bdi>
                </dd>
              </div>
            ))}
          </dl>
        ) : null}
        {data.status === "done" ? (
          <p className="flex items-center gap-2 font-medium text-success-text">
            <Check className="size-4" aria-hidden />
            <span role="status">Done.</span>
          </p>
        ) : null}
        {data.status === "failed" ? (
          <p className="flex items-center gap-2 font-medium text-destructive-text">
            <XCircle className="size-4 shrink-0" aria-hidden />
            <span role="alert">That didn&apos;t work. Nothing was changed. Teller has been told.</span>
          </p>
        ) : null}
      </div>
      {data.status === "waiting" ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-border bg-subtle px-4 py-3 ps-5">
          <Button disabled={busy} onClick={() => onRun(data.handover_id)}>
            <Play aria-hidden />
            Do it now: {action}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
