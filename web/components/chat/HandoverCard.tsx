// A step the agent handed to the customer to do themselves (give_discoverable_user_tool).
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import type { HandoverData } from "@/lib/types";
import { actionName } from "@/lib/words";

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
  return (
    <Card role="group" aria-labelledby={titleId}>
      <CardHeader>
        <CardTitle id={titleId}>Your step: {action}</CardTitle>
      </CardHeader>
      <CardContent className="text-sm">
        <p>Teller handed this step to you. It runs on your own account when you press the button.</p>
        {args.length ? (
          <ul className="mt-1 list-disc ps-5 text-muted-foreground">
            {args.map(([k, v]) => (
              <li key={k}>
                <bdi>
                  {k.replace(/_/g, " ")}: {typeof v === "string" ? v : JSON.stringify(v)}
                </bdi>
              </li>
            ))}
          </ul>
        ) : null}
        {data.status === "done" ? <p role="status">Done.</p> : null}
        {data.status === "failed" ? (
          <p role="alert">That didn&apos;t work. Nothing was changed. Teller has been told.</p>
        ) : null}
      </CardContent>
      {data.status === "waiting" ? (
        <CardFooter>
          <Button disabled={busy} onClick={() => onRun(data.handover_id)}>
            Do it now: {action}
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  );
}
