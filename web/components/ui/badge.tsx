// shadcn/ui badge (copied in), with Rho-Bank's soft status tones.
import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-5 [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-foreground",
        secondary: "border-border bg-muted text-foreground",
        outline: "border-border bg-card text-foreground",
        info: "border-[#cfdcff] bg-primary-soft text-primary-strong",
        success: "border-[#c6ead4] bg-success-soft text-success-text",
        warning: "border-[#f6dfa6] bg-warning-soft text-warning-text",
        danger: "border-[#f6c9cf] bg-destructive-soft text-destructive-text",
        violet: "border-[#ddd5ff] bg-violet-soft text-violet-text",
        high: "border-[#c6ead4] bg-success-soft text-success-text",
        medium: "border-[#f6dfa6] bg-warning-soft text-warning-text",
        low: "border-[#f6c9cf] bg-destructive-soft text-destructive-text",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {
  /** A small leading dot in the badge's colour. */
  dot?: boolean;
}

export function Badge({ className, variant, dot, children, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props}>
      {dot ? <span aria-hidden className="size-1.5 rounded-full bg-current" /> : null}
      {children}
    </span>
  );
}
