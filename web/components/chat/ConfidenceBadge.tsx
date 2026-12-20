// Confidence as High, Medium or Low with a short reason (HANDOFF "Confidence"). Never a number:
// the host sends none, and a reason that carries a percentage is not shown.
import { Badge } from "@/components/ui/badge";
import type { Confidence } from "@/lib/types";
import { plainReason } from "@/lib/words";

const VARIANT = { High: "high", Medium: "medium", Low: "low" } as const;
const BARS = { High: 3, Medium: 2, Low: 1 } as const;

export function ConfidenceBadge({ confidence }: { confidence: Confidence | null | undefined }) {
  if (!confidence || !(confidence.level in VARIANT)) return null;
  const reason = plainReason(confidence.reason);
  const label = `Confidence: ${confidence.level}${reason ? `. ${reason}` : ""}`;
  const bars = BARS[confidence.level];
  return (
    <div role="note" className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground" aria-label={label}>
      <Badge variant={VARIANT[confidence.level]} aria-hidden>
        <span className="flex items-end gap-[2px]" aria-hidden>
          {[1, 2, 3].map((n) => (
            <span
              key={n}
              className={n <= bars ? "w-[3px] rounded-sm bg-current" : "w-[3px] rounded-sm bg-current opacity-25"}
              style={{ height: 4 + n * 2 }}
            />
          ))}
        </span>
        {confidence.level} confidence
      </Badge>
      {reason ? <span aria-hidden>{reason}</span> : null}
    </div>
  );
}
