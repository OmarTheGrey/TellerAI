// A request for the customer's yes or no. Every state reads in plain words; an expired request
// says so and offers nothing to press. The card shows whether the change can be undone, who must
// approve it, and where the request stands.
import { Check, Clock3, Lock, RotateCcw, ShieldCheck, UserRound, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { ApprovalRow, ApprovalStatus } from "@/lib/types";
import { cn } from "@/lib/utils";
import { actionName, words } from "@/lib/words";

function argsText(args: Record<string, unknown> | undefined): string {
  if (!args) return "";
  return Object.entries(args)
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(", ");
}

function clock(epochSeconds: number): string {
  if (!epochSeconds) return "five minutes from the request";
  return new Date(epochSeconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

const STATUS: Record<ApprovalStatus, { text: string; variant: "info" | "warning" | "success" | "secondary" | "danger" }> = {
  awaiting_customer: { text: "Waiting for you", variant: "info" },
  awaiting_operator: { text: "Waiting for the bank", variant: "warning" },
  approved: { text: "Approved", variant: "success" },
  declined: { text: "Declined", variant: "secondary" },
  expired: { text: "Expired", variant: "danger" },
};

/** The approval path as three small steps: your yes, the bank's, then Teller acts. */
function Path({ status, bank }: { status: ApprovalStatus; bank: boolean }) {
  const steps = bank ? ["Your yes", "Bank staff", "Teller acts"] : ["Your yes", "Teller acts"];
  const reached =
    status === "approved"
      ? steps.length
      : status === "awaiting_operator"
        ? 1
        : 0;
  const stopped = status === "declined" || status === "expired";
  return (
    <ol className="flex items-center gap-1.5 text-[11px] font-medium" aria-hidden>
      {steps.map((s, i) => {
        const done = i < reached;
        const current = i === reached && !stopped && status !== "approved";
        return (
          <li key={s} className="flex items-center gap-1.5">
            {i > 0 ? <span className={cn("h-px w-4 sm:w-6", done ? "bg-success" : "bg-border-strong")} /> : null}
            <span
              className={cn(
                "flex items-center gap-1 rounded-full px-2 py-0.5",
                done
                  ? "bg-success-soft text-success-text"
                  : current
                    ? "bg-primary-soft text-primary-strong ring-1 ring-[#cfdcff]"
                    : "bg-muted text-muted-foreground",
              )}
            >
              {done ? <Check className="size-3" /> : null}
              {s}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function ApprovalCard({
  row,
  busy,
  onDecide,
  onAskPerson,
}: {
  row: ApprovalRow;
  busy?: boolean;
  onDecide: (id: string, approve: boolean) => void;
  onAskPerson?: () => void;
}) {
  const action = actionName(row.tool || row.call?.tool || "this change");
  const titleId = `approval-${row.approval_id}`;
  const customerOnly = row.approver === "customer" || (!row.reversible && row.needs_operator === false);
  // The identity check's arguments are the customer's own details: not repeated back on screen.
  const details = customerOnly ? "" : argsText(row.call?.args);
  const status = STATUS[row.status] ?? STATUS.awaiting_customer;
  const open = row.status === "awaiting_customer" || row.status === "awaiting_operator";
  const accent = row.reversible ? "before:bg-primary" : customerOnly ? "before:bg-primary" : "before:bg-warning";
  return (
    <div
      role="group"
      aria-labelledby={titleId}
      className={cn(
        "relative overflow-hidden rounded-2xl border bg-card shadow-raised before:absolute before:inset-y-0 before:start-0 before:w-1",
        open ? "border-[#cfdcff]" : "border-border",
        accent,
      )}
    >
      <div className="flex items-start gap-3 p-4 pb-3 ps-5">
        <span
          aria-hidden
          className={cn(
            "flex size-10 shrink-0 items-center justify-center rounded-xl",
            customerOnly
              ? "bg-primary-soft text-primary-strong"
              : row.reversible
                ? "bg-primary-soft text-primary-strong"
                : "bg-warning-soft text-warning-text",
          )}
        >
          {customerOnly ? (
            <ShieldCheck className="size-5" />
          ) : row.reversible ? (
            <RotateCcw className="size-5" />
          ) : (
            <Lock className="size-5" />
          )}
        </span>
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
              Your approval
            </span>
            <Badge variant={status.variant} dot>
              {status.text}
            </Badge>
          </div>
          <h3 id={titleId} className="text-[15px] font-semibold leading-snug tracking-tight">
            Teller wants to: {action}
          </h3>
          <div className="flex flex-wrap items-center gap-1.5">
            {row.reversible ? (
              <Badge variant="info">
                <RotateCcw aria-hidden /> Can be undone
              </Badge>
            ) : (
              <Badge variant={customerOnly ? "secondary" : "warning"}>
                <Lock aria-hidden /> Permanent
              </Badge>
            )}
            <Badge variant="outline">
              <UserRound aria-hidden /> {customerOnly || row.reversible ? "You approve" : "You and bank staff approve"}
            </Badge>
          </div>
        </div>
      </div>

      <div className="space-y-2 px-4 pb-4 ps-5 text-sm leading-relaxed">
        {details ? (
          <p className="rounded-lg border border-border bg-subtle px-3 py-2 font-mono text-xs text-muted-foreground">
            <bdi>{details}</bdi>
          </p>
        ) : null}
        <p className="text-foreground">
          {row.reversible
            ? "This can be undone later."
            : customerOnly
              ? words.customerApproves
              : "This can't be undone. After your yes, a person at the bank also approves it."}
        </p>
        {!row.reversible && !customerOnly ? <Path status={row.status} bank /> : null}
        {row.status === "awaiting_operator" ? (
          <>
            <p role="status" className="flex items-start gap-2 font-medium text-warning-text">
              <Clock3 className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span>{words.waitingOperator}</span>
            </p>
            <p className="text-muted-foreground">{words.waitingNext(clock(row.expires_at))}</p>
          </>
        ) : null}
        {row.status === "approved" ? (
          <p role="status" className="flex items-center gap-2 font-medium text-success-text">
            <Check className="size-4 shrink-0" aria-hidden />
            <span>Approved. Teller is doing it now.</span>
          </p>
        ) : null}
        {row.status === "declined" ? (
          <p role="status" className="flex items-center gap-2 text-muted-foreground">
            <X className="size-4 shrink-0" aria-hidden />
            <span>{words.approvalDeclined}</span>
          </p>
        ) : null}
        {row.status === "expired" ? (
          <p role="alert" className="flex items-center gap-2 font-medium text-destructive-text">
            <Clock3 className="size-4 shrink-0" aria-hidden />
            <span>{words.approvalExpired}</span>
          </p>
        ) : null}
      </div>

      {row.status === "awaiting_customer" ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-border bg-subtle px-4 py-3 ps-5">
          <Button disabled={busy} onClick={() => onDecide(row.approval_id, true)}>
            <Check aria-hidden />
            Yes, {action}
          </Button>
          <Button variant="outline" disabled={busy} onClick={() => onDecide(row.approval_id, false)}>
            No, don&apos;t
          </Button>
        </div>
      ) : null}
      {row.status === "awaiting_operator" ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-border bg-subtle px-4 py-3 ps-5">
          <Button variant="outline" onClick={() => onDecide(row.approval_id, false)}>
            Cancel this request
          </Button>
          {onAskPerson ? (
            <Button variant="soft" onClick={onAskPerson}>
              Talk to a person
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
