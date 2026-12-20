// shadcn/ui alert (copied in), with an icon per tone.
import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, Info, OctagonAlert } from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";

const alertVariants = cva("relative flex w-full items-start gap-3 rounded-xl border p-3.5 text-sm leading-relaxed", {
  variants: {
    variant: {
      default: "border-border bg-card text-foreground shadow-card",
      warning: "border-[#f3d48a] bg-warning-soft text-foreground",
      destructive: "border-[#f3bcc4] bg-destructive-soft text-foreground",
    },
  },
  defaultVariants: { variant: "default" },
});

const ICON = {
  default: <Info className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />,
  warning: <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning-text" aria-hidden />,
  destructive: <OctagonAlert className="mt-0.5 size-4 shrink-0 text-destructive-text" aria-hidden />,
};

export const Alert = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement> & VariantProps<typeof alertVariants> & { icon?: React.ReactNode | false }
>(({ className, variant, role, icon, children, ...props }, ref) => (
  <div ref={ref} role={role ?? "alert"} className={cn(alertVariants({ variant }), className)} {...props}>
    {icon === false ? null : (icon ?? ICON[variant ?? "default"])}
    <div className="min-w-0 flex-1">{children}</div>
  </div>
));
Alert.displayName = "Alert";
