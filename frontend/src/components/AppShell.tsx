import React, { useEffect, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Compass,
  Cpu,
  Crosshair,
  Database,
  Flame,
  Gauge,
  GitBranch,
  Layers,
  Map as MapIcon,
  Menu,
  Play,
  Radio,
  Search,
  Shield,
  Sliders,
  Trophy,
  X,
} from "lucide-react";
import { useApex } from "../state/ApexContext";
import { CommandPalette } from "./CommandPalette";
import { StatusBadge } from "./StatusBadge";

const NAV_GROUPS = [
  {
    title: "DISCOVER",
    items: [
      { to: "/", label: "Command Centre", icon: Compass },
      { to: "/atlas", label: "Historical Atlas", icon: Layers },
      { to: "/observatory", label: "Observatory & Coverage", icon: Database },
    ],
  },
  {
    title: "CIRCUIT & RACE",
    items: [
      { to: "/circuits", label: "Circuit & Corner Lab", icon: MapIcon },
      { to: "/replay", label: "Race Replay Studio", icon: Play },
      { to: "/telemetry", label: "Telemetry Compare", icon: Activity },
    ],
  },
  {
    title: "FORENSIC EVENTS",
    items: [
      { to: "/autopsy", label: "Overtake Autopsy", icon: Crosshair },
      { to: "/encounters", label: "Encounters & Defence", icon: Shield },
      { to: "/incidents", label: "Incident Intelligence", icon: AlertTriangle },
    ],
  },
  {
    title: "PERFORMANCE & SIM",
    items: [
      { to: "/drivers", label: "Drivers & Constructors", icon: Gauge },
      { to: "/tyres", label: "Tyre Intelligence", icon: Flame },
      { to: "/strategy", label: "Strategy & Pit Wall", icon: Sliders },
    ],
  },
  {
    title: "PREDICTIVE & RESEARCH",
    items: [
      { to: "/predictive", label: "Predictive & Backtest", icon: Cpu },
      { to: "/tournament", label: "Prediction Tournament", icon: Trophy },
      { to: "/research", label: "Research & Copilot", icon: BookOpen },
    ],
  },
  {
    title: "REAL-TIME",
    items: [{ to: "/live", label: "Live Pit Wall & Emulator", icon: Radio }],
  },
];

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const {
    mode,
    setMode,
    season,
    setSeason,
    roundNumber,
    setRoundNumber,
    races,
    racesLoading,
    racesError,
    activeRace,
    setCmdOpen,
  } = useApex();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const nav = useNavigate();
  const { pathname } = useLocation();

  useEffect(() => {
    if (pathname.startsWith("/live")) setMode("LIVE");
    else if (pathname.startsWith("/strategy")) setMode("SIMLAB");
    else setMode("HISTORICAL");
  }, [pathname, setMode]);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setMobileNavOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileNavOpen]);

  const seasons = Array.from(new Set(races.map((r) => r.season))).sort((a, b) => b - a);
  const seasonRaces = races.filter((r) => season === null || r.season === season);

  const handleModeSwitch = (nextMode: "HISTORICAL" | "LIVE" | "SIMLAB") => {
    setMode(nextMode);
    if (nextMode === "LIVE") nav("/live");
    else if (nextMode === "SIMLAB") nav("/strategy");
    else nav("/");
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#080A0D] text-[#EDF2F7]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-1.5 focus:rounded focus:bg-[#0E1217] focus:border focus:border-[#00D2BE] focus:text-xs focus:text-[#EDF2F7]"
      >
        Skip to main content
      </a>
      <CommandPalette />

      {/* Top Workstation Header */}
      <header className="h-12 shrink-0 border-b border-[#1E2631] bg-[#0E1217] px-3 flex items-center justify-between gap-3 sticky top-0 z-30">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setMobileNavOpen((v) => !v)}
            className="lg:hidden p-1.5 rounded border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7]"
            aria-label="Toggle navigation"
            aria-expanded={mobileNavOpen}
            aria-controls="primary-navigation"
          >
            {mobileNavOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={() => nav("/")}
            aria-label="Apex Intelligence home"
            className="flex items-center gap-2 cursor-pointer shrink-0 text-left focus:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE] rounded"
          >
            <div className="w-6 h-6 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/50 flex items-center justify-center">
              <GitBranch className="w-3.5 h-3.5 text-[#00D2BE]" />
            </div>
            <div className="leading-none">
              <span className="font-mono-num font-bold tracking-wider text-xs text-[#EDF2F7]">
                APEX
              </span>
              <span className="hidden sm:inline font-mono-num text-[10px] text-[#64748B] ml-1.5">
                INTELLIGENCE
              </span>
            </div>
          </button>

          {/* 3-Mode Operating Switcher */}
          <div className="hidden md:flex items-center bg-[#080A0D] border border-[#1E2631] rounded p-0.5 ml-2">
            {(["HISTORICAL", "LIVE", "SIMLAB"] as const).map((m) => (
              <button
                key={m}
                onClick={() => handleModeSwitch(m)}
                className={`px-2.5 py-0.5 rounded text-[10px] font-mono-num font-semibold tracking-wider transition-colors ${
                  mode === m
                    ? m === "LIVE"
                      ? "bg-[#EF4444]/20 text-[#F87171] border border-[#EF4444]/40"
                      : "bg-[#00D2BE]/15 text-[#00D2BE] border border-[#00D2BE]/40"
                    : "text-[#64748B] hover:text-[#EDF2F7]"
                }`}
              >
                {m === "LIVE" ? "LIVE / EMULATOR" : m === "SIMLAB" ? "SIM LAB" : "HISTORICAL"}
              </button>
            ))}
          </div>
        </div>

        {/* Global Context Filters */}
        <div className="flex items-center gap-2 overflow-x-auto">
          <select
            aria-label="Select Season"
            disabled={seasons.length === 0}
            value={season ?? ""}
            onChange={(e) => {
              const s = e.target.value ? Number(e.target.value) : null;
              setSeason(s);
              const firstTel = races.find((r) => (s === null || r.season === s) && r.has_telemetry);
              const firstAny = races.find((r) => s === null || r.season === s);
              if (firstTel) setRoundNumber(firstTel.round_number);
              else if (firstAny) setRoundNumber(firstAny.round_number);
              else setRoundNumber(null);
            }}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num text-[#EDF2F7] outline-none focus:border-[#00D2BE] disabled:opacity-60"
          >
            {seasons.length === 0 ? (
              <option value="">{racesLoading ? "Loading..." : "No seasons"}</option>
            ) : (
              seasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))
            )}
          </select>

          <select
            aria-label="Select Grand Prix"
            value={roundNumber ?? ""}
            disabled={seasonRaces.length === 0}
            onChange={(e) => setRoundNumber(e.target.value ? Number(e.target.value) : null)}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs text-[#EDF2F7] max-w-[200px] sm:max-w-[260px] outline-none focus:border-[#00D2BE] disabled:opacity-60"
          >
            {seasonRaces.length === 0 && (
              <option value="">
                {racesLoading ? "Loading calendar..." : racesError ? "Calendar unavailable" : "No races indexed"}
              </option>
            )}
            {seasonRaces.map((r) => (
              <option key={`${r.season}-${r.round_number}`} value={r.round_number}>
                R{String(r.round_number).padStart(2, "0")} {r.race_name}{" "}
                {r.has_telemetry ? "★" : r.lap_rows > 0 ? "•" : ""}
              </option>
            ))}
          </select>

          {activeRace && (
            <div className="hidden xl:block">
              <StatusBadge status={activeRace.readiness_tier} />
            </div>
          )}

          <button
            type="button"
            onClick={() => setCmdOpen(true)}
            aria-label="Search workspaces and races"
            className="flex items-center gap-1.5 px-2 sm:px-2.5 py-1 rounded bg-[#141920] border border-[#1E2631] hover:border-[#2C3746] text-[11px] text-[#94A3B8] shrink-0"
          >
            <Search className="w-3 h-3 text-[#00D2BE]" />
            <span className="hidden sm:inline">Search</span>
            <kbd className="hidden sm:inline text-[9px] font-mono-num px-1 py-0.2 bg-[#080A0D] rounded border border-[#1E2631]">
              ⌘K
            </kbd>
          </button>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {mobileNavOpen && (
          <div
            className="fixed inset-0 top-12 z-30 bg-black/60 lg:hidden"
            onClick={() => setMobileNavOpen(false)}
            aria-hidden="true"
          />
        )}

        {/* Left Navigation Rail */}
        <aside
          id="primary-navigation"
          aria-label="Primary navigation"
          className={`${
            mobileNavOpen ? "fixed top-12 bottom-0 left-0 z-40 block" : "hidden"
          } lg:block w-56 shrink-0 border-r border-[#1E2631] bg-[#0B0E13] overflow-y-auto apex-scrollbar`}
        >
          <nav className="p-2.5 space-y-4">
            {NAV_GROUPS.map((grp) => (
              <div key={grp.title}>
                <div className="apex-label px-2 mb-1.5">{grp.title}</div>
                <div className="space-y-0.5">
                  {grp.items.map((item) => {
                    const Icon = item.icon;
                    return (
                      <NavLink
                        key={item.to}
                        to={item.to}
                        end={item.to === "/"}
                        onClick={() => setMobileNavOpen(false)}
                        className={({ isActive }) =>
                          `flex items-center gap-2 px-2.5 py-1.5 rounded text-xs transition-colors ${
                            isActive
                              ? "bg-[#00D2BE]/12 text-[#00D2BE] border border-[#00D2BE]/30 font-medium"
                              : "text-[#94A3B8] hover:text-[#EDF2F7] hover:bg-[#141920]/70 border border-transparent"
                          }`
                        }
                      >
                        <Icon className="w-3.5 h-3.5 shrink-0" />
                        <span className="truncate">{item.label}</span>
                      </NavLink>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>
        </aside>

        {/* Main Workspace Canvas */}
        <main id="main-content" className="flex-1 min-w-0 overflow-y-auto apex-scrollbar p-4 lg:p-5">
          {children}
        </main>
      </div>
    </div>
  );
};
