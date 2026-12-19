"use client";

// The customer's autonomy setting (HANDOFF "Autonomy the customer controls").
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import type { Autonomy } from "@/lib/types";
import { alwaysAsked, autonomyText } from "@/lib/words";

const ORDER: Autonomy[] = ["ask_first", "ask_important", "handle_it"];

export function AutonomySetting({
  value,
  onChange,
}: {
  value: Autonomy;
  onChange: (a: Autonomy) => void;
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-semibold">When Teller can make changes</legend>
      <RadioGroup
        value={value}
        onValueChange={(v) => onChange(v as Autonomy)}
        aria-label="When Teller can make changes"
      >
        {ORDER.map((a) => (
          <div key={a} className="flex items-start gap-2">
            <RadioGroupItem value={a} id={`autonomy-${a}`} aria-describedby={`autonomy-${a}-detail`} />
            <label htmlFor={`autonomy-${a}`} className="text-sm">
              <span className="font-medium">{autonomyText[a].label}</span>
              <span id={`autonomy-${a}-detail`} className="block text-muted-foreground">
                {autonomyText[a].detail}
              </span>
            </label>
          </div>
        ))}
      </RadioGroup>
      <p className="text-xs text-muted-foreground">{alwaysAsked}</p>
    </fieldset>
  );
}
