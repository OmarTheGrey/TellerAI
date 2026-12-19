// Confidence as High, Medium or Low with a short reason (HANDOFF "Confidence"). Never a number:
// the host sends none, and a reason that carries a percentage is not shown.
import { Badge } from "@/components/ui/badge";
import type { Confidence } from "@/lib/types";
import { plainReason } from "@/lib/words";

const VARIANT = { High: "high", Medium: "medium", Low: "low" } as const;

export function ConfidenceBadge({ confidence }: { confidence: Confidence | null | undefined }) {
  if (!confidence || !(confidence.level in VARIANT)) return null;
  const reason = plainReason(confidence.reason);
  const label = `Confidence: ${confidence.level}${reason ? `. ${reason}` : ""}`;
  return (
    <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground" aria-label={label}>
      <Badge variant={VARIANT[confidence.level]} aria-hidden>
        {confidence.level} confidence
      </Badge>
      {reason ? <span aria-hidden>{reason}</span> : null}
    </p>
  );
}
