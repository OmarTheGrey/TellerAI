// A request for the customer's yes or no. Every state reads in plain words; an expired request
// says so and offers nothing to press.
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import type { ApprovalRow } from "@/lib/types";
import { actionName, words } from "@/lib/words";

function argsText(args: Record<string, unknown> | undefined): string {
  if (!args) return "";
  return Object.entries(args)
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(", ");
}

export function ApprovalCard({
  row,
  busy,
  onDecide,
}: {
  row: ApprovalRow;
  busy?: boolean;
  onDecide: (id: string, approve: boolean) => void;
}) {
  const action = actionName(row.tool || row.call?.tool || "this change");
  const titleId = `approval-${row.approval_id}`;
  const details = argsText(row.call?.args);
  return (
    <Card role="group" aria-labelledby={titleId} className="border-primary/40">
      <CardHeader>
        <CardTitle id={titleId}>Teller wants to: {action}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1 text-sm">
        {details ? <p className="text-muted-foreground"><bdi>{details}</bdi></p> : null}
        <p>
          {row.reversible
            ? "This can be undone later."
            : "This can't be undone. After your yes, a person at the bank also approves it."}
        </p>
        {row.status === "awaiting_operator" ? <p role="status">{words.waitingOperator}</p> : null}
        {row.status === "approved" ? <p role="status">Approved. Teller is doing it now.</p> : null}
        {row.status === "declined" ? <p role="status">{words.approvalDeclined}</p> : null}
        {row.status === "expired" ? <p role="alert">{words.approvalExpired}</p> : null}
      </CardContent>
      {row.status === "awaiting_customer" ? (
        <CardFooter>
          <Button disabled={busy} onClick={() => onDecide(row.approval_id, true)}>
            Yes, {action}
          </Button>
          <Button variant="outline" disabled={busy} onClick={() => onDecide(row.approval_id, false)}>
            No, don&apos;t
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  );
}
