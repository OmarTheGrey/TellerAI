"use client";

// The customer's autonomy setting (HANDOFF "Autonomy the customer controls").
import { Lock } from "lucide-react";

import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import type { Autonomy } from "@/lib/types";
import { cn } from "@/lib/utils";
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
    <fieldset className="space-y-3">
      <legend className="mb-3 text-sm font-semibold text-foreground">When Teller can make changes</legend>
      <RadioGroup
        value={value}
        onValueChange={(v) => onChange(v as Autonomy)}
        aria-label="When Teller can make changes"
      >
        {ORDER.map((a) => (
          <div
            key={a}
            className={cn(
              "flex items-start gap-3 rounded-xl border p-3 transition-colors",
              value === a ? "border-primary bg-primary-soft/60 ring-1 ring-primary" : "border-border bg-card hover:border-border-strong",
            )}
          >
            <RadioGroupItem value={a} id={`autonomy-${a}`} aria-describedby={`autonomy-${a}-detail`} />
            <label htmlFor={`autonomy-${a}`} className="flex-1 cursor-pointer text-sm leading-snug">
              <span className="font-semibold text-foreground">{autonomyText[a].label}</span>
              <span id={`autonomy-${a}-detail`} className="mt-0.5 block text-[13px] text-muted-foreground">
                {autonomyText[a].detail}
              </span>
            </label>
          </div>
        ))}
      </RadioGroup>
      <p className="flex items-start gap-2 rounded-lg bg-muted px-3 py-2 text-xs leading-relaxed text-muted-foreground">
        <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        <span>{alwaysAsked}</span>
      </p>
    </fieldset>
  );
}
