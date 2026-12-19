// shadcn/ui alert (copied in).
import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/lib/utils";

const alertVariants = cva("relative w-full rounded-lg border p-3 text-sm", {
  variants: {
    variant: {
      default: "border-border bg-card text-foreground",
      warning: "border-warning bg-warning/10 text-foreground",
      destructive: "border-destructive bg-destructive/10 text-foreground",
    },
  },
  defaultVariants: { variant: "default" },
});

export const Alert = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement> & VariantProps<typeof alertVariants>
>(({ className, variant, role, ...props }, ref) => (
  <div ref={ref} role={role ?? "alert"} className={cn(alertVariants({ variant }), className)} {...props} />
));
Alert.displayName = "Alert";
