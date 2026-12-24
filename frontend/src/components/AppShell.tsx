import React, { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  Database,
  FolderKanban,
  Gauge,
  GitCompare,
  LogOut,
  Menu,
  Play,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/datasets", label: "Datasets", icon: Database },
  { to: "/evaluations/new", label: "New Run", icon: Play },
  { to: "/experiments", label: "Experiments", icon: GitCompare },
  { to: "/metrics", label: "Metrics", icon: Gauge },
];

export function AppShell() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebar = (
    <div className="flex h-full w-56 flex-col border-r border-zinc-800/80 bg-[#0c0c0f]">
      <div className="flex h-12 items-center justify-between border-b border-zinc-800/80 px-4">
        <button
          onClick={() => navigate("/projects")}
          className="flex items-center gap-2 text-left"
        >
          <span className="flex h-5 w-5 items-center justify-center rounded border border-zinc-700 bg-zinc-900">
            <Activity className="h-3 w-3 text-zinc-100" />
          </span>
          <span className="text-sm font-semibold tracking-tight text-zinc-100">EvalForge</span>
        </button>
        <button
          onClick={() => setMobileOpen(false)}
          className="rounded p-1 text-zinc-400 hover:bg-zinc-800 md:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-0.5 p-2" aria-label="Primary">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors",
                isActive
                  ? "bg-zinc-800/80 text-zinc-100"
                  : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
              )
            }
          >
            <Icon className="h-3.5 w-3.5" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-zinc-800/80 p-3">
        <div className="mb-2 truncate text-[11px] font-medium text-zinc-300">
          {user?.email}
        </div>
        <div className="flex items-center justify-between">
          <span className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-zinc-400">
            {user?.role}
          </span>
          <button
            onClick={() => {
              logout();
              navigate("/login");
            }}
            className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-[11px] text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <LogOut className="h-3 w-3" />
            Sign out
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#09090b] text-zinc-100">
      {/* Desktop sidebar */}
      <aside className="hidden shrink-0 md:block">{sidebar}</aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="relative z-10">{sidebar}</div>
          <div
            className="flex-1 bg-black/70"
            onClick={() => setMobileOpen(false)}
          />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <header className="flex h-12 items-center justify-between border-b border-zinc-800/80 bg-[#0c0c0f] px-3 md:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded p-1.5 text-zinc-300 hover:bg-zinc-800"
            aria-label="Open navigation"
          >
            <Menu className="h-4 w-4" />
          </button>
          <span className="text-sm font-semibold tracking-tight">EvalForge</span>
          <div className="w-7" />
        </header>

        <main className="mx-auto w-full max-w-[1360px] flex-1 px-4 py-5 sm:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
