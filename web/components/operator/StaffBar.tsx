"use client";

// The staff pages' top bar: brand, page title, navigation and sign-out.
import { FileCheck2, LayoutDashboard, LogOut } from "lucide-react";
import Link from "next/link";

import { RhoMark } from "@/components/brand/Brand";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/operator", label: "Operator console", icon: LayoutDashboard },
  { href: "/review", label: "Document review", icon: FileCheck2 },
] as const;

export function StaffBar({
  title,
  current,
  onSignOut,
}: {
  title: string;
  current: "/operator" | "/review";
  onSignOut: () => void;
}) {
  return (
    <header className="sticky top-0 z-20 bg-ink text-white shadow-[0_1px_0_rgba(255,255,255,0.06)]">
      <div className="mx-auto flex h-16 max-w-[1400px] items-center gap-4 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <RhoMark className="size-8" />
          <div className="min-w-0 leading-tight">
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">Rho-Bank staff</p>
            <h1 className="truncate text-[15px] font-bold tracking-tight sm:text-base">{title}</h1>
          </div>
        </div>
        <nav aria-label="Staff pages" className="ms-auto flex items-center gap-1">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              aria-current={current === n.href ? "page" : undefined}
              className={cn(
                "flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white",
                current === n.href ? "bg-white/12 text-white" : "text-ink-muted hover:bg-white/10 hover:text-white",
              )}
            >
              <n.icon className="size-4" aria-hidden />
              <span className="hidden sm:inline">{n.label}</span>
              <span className="sr-only sm:hidden">{n.label}</span>
            </Link>
          ))}
          <span aria-hidden className="mx-1 h-6 w-px bg-white/15" />
          <button
            type="button"
            onClick={onSignOut}
            className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-ink-muted transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <LogOut className="size-4" aria-hidden />
            <span className="hidden sm:inline">Sign out</span>
            <span className="sr-only sm:hidden">Sign out</span>
          </button>
        </nav>
      </div>
    </header>
  );
}
