// The lost-connection state: the customer's place is kept and nothing is sent twice.
import { Wifi, WifiOff } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { words } from "@/lib/words";

export function ConnectionBanner({ state, wasLost }: { state: "open" | "lost"; wasLost: boolean }) {
  if (state === "lost")
    return (
      <Alert variant="warning" icon={<WifiOff className="mt-0.5 size-4 shrink-0 text-warning-text" aria-hidden />}>
        {words.connectionLost}
      </Alert>
    );
  if (wasLost)
    return (
      <p
        role="status"
        className="mx-auto flex w-fit items-center gap-2 rounded-full border border-[#c6ead4] bg-success-soft px-3 py-1 text-xs font-medium text-success-text"
      >
        <Wifi className="size-3.5" aria-hidden />
        {words.reconnected}
      </p>
    );
  return null;
}
