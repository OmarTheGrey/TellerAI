// Rho-Bank's mark and wordmark, and the avatars used in conversations. The mark is a geometric rho
// (a ring on a stem) in a rounded square; Teller's avatar uses the same glyph on a round tile.
import { UserRound } from "lucide-react";
import { useId } from "react";

import { cn } from "@/lib/utils";

function Glyph() {
  return (
    <>
      <circle cx="17.5" cy="13.5" r="5.6" fill="none" stroke="#fff" strokeWidth="3.2" />
      <path d="M11.9 13.5V25.2" stroke="#fff" strokeWidth="3.2" strokeLinecap="round" />
      <circle cx="23.6" cy="23.6" r="2.1" fill="#2dd4bf" />
    </>
  );
}

/** The Rho-Bank mark. Decorative unless given a title. */
export function RhoMark({ className, title }: { className?: string; title?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg
      viewBox="0 0 32 32"
      className={cn("size-8 shrink-0", className)}
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      <defs>
        <linearGradient id={`rho-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#2f7bff" />
          <stop offset="1" stopColor="#0b3fb3" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#rho-${id})`} />
      <Glyph />
    </svg>
  );
}

/** Mark plus "Rho-Bank" in type. `tone` is the surface it sits on. */
export function Wordmark({
  tone = "light",
  className,
  sub,
}: {
  tone?: "light" | "dark";
  className?: string;
  sub?: string;
}) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <RhoMark />
      <div className="leading-tight">
        <p className={cn("text-[15px] font-bold tracking-tight", tone === "dark" ? "text-white" : "text-foreground")}>
          Rho-Bank
        </p>
        {sub ? (
          <p className={cn("text-xs font-medium", tone === "dark" ? "text-ink-muted" : "text-muted-foreground")}>
            {sub}
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** Teller's round avatar: no text inside, so it never changes a message's text. */
export function TellerAvatar({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 32 32" className={cn("size-8 shrink-0", className)} aria-hidden>
      <defs>
        <linearGradient id={`tel-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#0f62fe" />
          <stop offset="1" stopColor="#071a3a" />
        </linearGradient>
      </defs>
      <circle cx="16" cy="16" r="16" fill={`url(#tel-${id})`} />
      <g transform="translate(1.2 0.6) scale(0.92)">
        <Glyph />
      </g>
    </svg>
  );
}

/** A person's avatar: initials when known, a silhouette otherwise. */
export function PersonAvatar({
  initials,
  tone = "customer",
  className,
}: {
  initials?: string;
  tone?: "customer" | "staff";
  className?: string;
}) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex size-8 shrink-0 select-none items-center justify-center rounded-full text-xs font-bold tracking-wide",
        tone === "customer" ? "bg-[#dfe9ff] text-primary-strong" : "bg-violet-soft text-violet-text",
        className,
      )}
    >
      {initials || <UserRound className="size-4" />}
    </span>
  );
}
