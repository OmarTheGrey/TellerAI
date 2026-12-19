// The lost-connection state: the customer's place is kept and nothing is sent twice.
import { Alert } from "@/components/ui/alert";
import { words } from "@/lib/words";

export function ConnectionBanner({ state, wasLost }: { state: "open" | "lost"; wasLost: boolean }) {
  if (state === "lost") return <Alert variant="warning">{words.connectionLost}</Alert>;
  if (wasLost)
    return (
      <p role="status" className="text-xs text-muted-foreground">
        {words.reconnected}
      </p>
    );
  return null;
}
