import * as React from "react";
import {
  ClipboardList,
  LogOut,
  Map,
  Route,
  ShieldAlert,
  ShieldCheck,
  TrainFront,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import { cn, titleCase } from "@/lib/utils";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  desc: string;
}

const NAV: NavItem[] = [
  { to: "/planner", label: "Maintenance Planner", icon: ClipboardList, desc: "Ranked backlog" },
  { to: "/network", label: "Network Overview", icon: Map, desc: "Sections & blocks" },
  { to: "/traffic", label: "Traffic View", icon: Route, desc: "Reroute & reschedule" },
  { to: "/optimization", label: "Optimization", icon: Workflow, desc: "Run & simulate" },
  { to: "/approvals", label: "Approvals", icon: ShieldCheck, desc: "Sign-off & audit" },
];

export function Layout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();

  return (
    <div className="flex h-full min-h-screen flex-col bg-paper lg:flex-row">
      <aside className="flex shrink-0 flex-col border-b border-line bg-panel lg:w-64 lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-rail text-white">
            <TrainFront className="h-5 w-5" />
          </div>
          <div className="leading-tight">
            <p className="font-display text-[15px] font-semibold text-ink">Block Planning</p>
            <p className="eyebrow">SIH26027 · Console</p>
          </div>
        </div>

        <nav className="flex flex-row gap-1 overflow-x-auto px-3 pb-3 lg:flex-1 lg:flex-col lg:overflow-visible lg:pb-0">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                cn(
                  "focusable group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-colors",
                  isActive
                    ? "bg-rail-light text-rail-dark"
                    : "text-steel hover:bg-line/40 hover:text-ink"
                )
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon
                    className={cn("h-[18px] w-[18px] shrink-0", isActive ? "text-rail" : "text-steel/70")}
                  />
                  <span className="flex flex-col">
                    <span className="font-medium">{item.label}</span>
                    <span className="hidden text-[11px] text-steel/70 lg:block">{item.desc}</span>
                  </span>
                </>
              )}
            </NavLink>
          ))}
        </nav>

        {user ? (
          <div className="hidden items-center gap-3 border-t border-line px-4 py-3 lg:flex">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-ink text-xs font-semibold uppercase text-white">
              {user.username.slice(0, 2)}
            </div>
            <div className="min-w-0 flex-1 leading-tight">
              <p className="truncate text-sm font-medium text-ink">{user.username}</p>
              <p className="flex items-center gap-1 text-[11px] text-steel">
                {titleCase(user.role)}
                {user.mfa_enabled ? (
                  <span title="MFA enabled" className="inline-flex items-center gap-0.5 text-rail-dark">
                    · <ShieldCheck className="h-3 w-3" /> MFA
                  </span>
                ) : null}
              </p>
            </div>
            <button
              onClick={logout}
              className="focusable rounded-lg p-1.5 text-steel hover:bg-line/50 hover:text-signal-red"
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        ) : null}
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <div
          role="note"
          className="flex items-center gap-2 border-b border-signal-amber/30 bg-signal-amber/10 px-5 py-2 text-[12.5px] text-[#7A5200]"
        >
          <ShieldAlert className="h-4 w-4 shrink-0 text-signal-amber" />
          <span>
            <strong className="font-semibold">Decision-support only.</strong> Recommendations are
            advisory. This system never controls signalling, interlocking, or train routing. Running
            on synthetic data.
          </span>
        </div>
        <main className="min-w-0 flex-1 overflow-y-auto px-5 py-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
