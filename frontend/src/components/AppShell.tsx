import React, { useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  ChevronDown,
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
import type { LucideIcon } from "lucide-react";
import { useApex } from "../state/ApexContext";
import { CommandPalette } from "./CommandPalette";
import { StatusBadge } from "./StatusBadge";

interface NavItemConfig {
  to: string;
  label: string;
  icon: LucideIcon;
  aliases?: string[];
  isLive?: boolean;
}

interface NavGroupConfig {
  id: string;
  title: string;
  items: NavItemConfig[];
}

const CORE_NAV_ITEMS: NavItemConfig[] = [
  { to: "/", label: "Command Centre", icon: Compass },
  { to: "/atlas", label: "Historical Atlas", icon: Layers },
  { to: "/replay", label: "Race Replay Studio", icon: Play },
  { to: "/live", label: "Live Pit Wall & Emulator", icon: Radio, isLive: true },
  { to: "/strategy", label: "Strategy & Pit Wall", icon: Sliders },
];

const ADVANCED_NAV_GROUPS: NavGroupConfig[] = [
  {
    id: "telemetry-forensics",
    title: "Telemetry & Forensics",
    items: [
      { to: "/circuits", label: "Circuit & Corner Lab", icon: MapIcon },
      { to: "/telemetry", label: "Telemetry Compare", icon: Activity },
      { to: "/autopsy", label: "Overtake Autopsy", icon: Crosshair },
      { to: "/encounters", label: "Encounters & Defence", icon: Shield },
      { to: "/incidents", label: "Incident Intelligence", icon: AlertTriangle },
    ],
  },
  {
    id: "performance-models",
    title: "Performance & Models",
    items: [
      {
        to: "/drivers",
        label: "Drivers & Constructors",
        icon: Gauge,
        aliases: ["/constructors"],
      },
      { to: "/tyres", label: "Tyre Intelligence", icon: Flame },
      { to: "/predictive", label: "Predictive & Backtest", icon: Cpu },
      { to: "/tournament", label: "Prediction Tournament", icon: Trophy },
    ],
  },
  {
    id: "research-data",
    title: "Research & Data",
    items: [
      { to: "/observatory", label: "Observatory & Coverage", icon: Database },
      { to: "/research", label: "Research & Copilot", icon: BookOpen },
    ],
  },
];

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

const MODE_OPTIONS = [
  { id: "HISTORICAL", label: "HISTORICAL" },
  { id: "LIVE", label: "LIVE / EMULATOR" },
  { id: "SIMLAB", label: "SIM LAB" },
] as const;

function isPathInGroup(pathname: string, group: NavGroupConfig): boolean {
  return group.items.some((item) => {
    if (pathname === item.to || pathname.startsWith(`${item.to}/`)) return true;
    return item.aliases?.some(
      (alias) => pathname === alias || pathname.startsWith(`${alias}/`)
    );
  });
}

const NavItemLink: React.FC<{
  item: NavItemConfig;
  onNavigate: () => void;
}> = ({ item, onNavigate }) => {
  const Icon = item.icon;
  return (
    <NavLink
      to={item.to}
      end={item.to === "/"}
      onClick={onNavigate}
      className={({ isActive }) =>
        `group relative flex items-center gap-2.5 px-3 py-2 rounded-md text-[13px] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE]/80 ${
          isActive
            ? "bg-[#151A22] text-[#F3F1EC] font-medium border border-[#232A36]"
            : "text-[#9CA3AF] hover:text-[#F3F1EC] hover:bg-[#13171E] border border-transparent"
        }`
      }
    >
      {({ isActive }) => (
        <>
          <span
            aria-hidden="true"
            className={`absolute left-0 top-1/2 -translate-y-1/2 w-[2px] h-4 rounded-r origin-center transition-transform duration-150 motion-reduce:transition-none ${
              isActive
                ? "scale-y-100 bg-[#00D2BE]"
                : "scale-y-0 bg-transparent group-hover:scale-y-75 group-hover:bg-[#313A49]"
            }`}
          />
          <Icon
            className={`w-4 h-4 shrink-0 transition-colors duration-150 motion-reduce:transition-none ${
              isActive
                ? "text-[#00D2BE]"
                : "text-[#6B7280] group-hover:text-[#D1D5DB]"
            }`}
          />
          <span className="truncate flex-1">{item.label}</span>
          {item.isLive && (
            <span
              aria-hidden="true"
              className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                isActive ? "bg-[#EF4444]" : "bg-[#EF4444]/60"
              }`}
            />
          )}
        </>
      )}
    </NavLink>
  );
};

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const {
    mode,
    setMode,
    season,
    roundNumber,
    selectRace,
    races,
    racesLoading,
    racesError,
    activeRace,
    setCmdOpen,
  } = useApex();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const mobileDrawerRef = useRef<HTMLElement | null>(null);
  const prevFocusRef = useRef<HTMLElement | null>(null);
  const wasMobileNavOpenRef = useRef(false);
  const nav = useNavigate();
  const { pathname } = useLocation();

  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    for (const grp of ADVANCED_NAV_GROUPS) {
      initial[grp.id] = isPathInGroup(pathname, grp);
    }
    return initial;
  });

  useEffect(() => {
    if (pathname.startsWith("/live")) setMode("LIVE");
    else if (pathname.startsWith("/strategy")) setMode("SIMLAB");
    else setMode("HISTORICAL");
  }, [pathname, setMode]);

  useEffect(() => {
    for (const grp of ADVANCED_NAV_GROUPS) {
      if (isPathInGroup(pathname, grp)) {
        setExpandedGroups((prev) =>
          prev[grp.id] ? prev : { ...prev, [grp.id]: true }
        );
      }
    }
  }, [pathname]);

  useEffect(() => {
    if (mobileNavOpen && !wasMobileNavOpenRef.current) {
      prevFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      window.requestAnimationFrame(() => {
        const first = mobileDrawerRef.current?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
        first?.focus();
      });
    } else if (!mobileNavOpen && wasMobileNavOpenRef.current) {
      const target = prevFocusRef.current;
      prevFocusRef.current = null;
      if (target && target.isConnected) {
        window.requestAnimationFrame(() => target.focus());
      }
    }
    wasMobileNavOpenRef.current = mobileNavOpen;
  }, [mobileNavOpen]);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setMobileNavOpen(false);
        return;
      }
      if (e.key === "Tab" && mobileDrawerRef.current) {
        const focusables = Array.from(
          mobileDrawerRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
        ).filter((el) => el.offsetParent !== null || el === document.activeElement);
        if (focusables.length === 0) {
          e.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement;
        if (e.shiftKey) {
          if (active === first || !mobileDrawerRef.current.contains(active)) {
            e.preventDefault();
            last.focus();
          }
        } else if (active === last || !mobileDrawerRef.current.contains(active)) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileNavOpen]);

  const seasons = Array.from(new Set(races.map((r) => r.season))).sort((a, b) => b - a);
  const seasonRaces = races.filter((r) => season === null || r.season === season);

  const handleModeSwitch = (nextMode: "HISTORICAL" | "LIVE" | "SIMLAB") => {
    setMode(nextMode);
    setMobileNavOpen(false);
    if (nextMode === "LIVE") nav("/live");
    else if (nextMode === "SIMLAB") nav("/strategy");
    else nav("/");
  };

  const toggleGroup = (id: string) => {
    setExpandedGroups((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const closeMobileNav = () => setMobileNavOpen(false);

  return (
    <div className="min-h-screen flex flex-col bg-[#0B0D10] text-[#F3F1EC] antialiased selection:bg-[#00D2BE]/20 selection:text-[#F3F1EC]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:px-3 focus:py-1.5 focus:rounded-md focus:bg-[#151921] focus:border focus:border-[#00D2BE] focus:text-xs focus:font-medium focus:text-[#F3F1EC]"
      >
        Skip to main content
      </a>
      <CommandPalette />

      {/* Top Workstation Header */}
      <header className="h-14 shrink-0 border-b border-[#1D222B] bg-[#0F1216] px-2 min-[380px]:px-3 sm:px-5 flex items-center justify-between gap-1.5 min-[380px]:gap-3 sticky top-0 z-30">
        <div className="flex items-center gap-1.5 min-[380px]:gap-3 min-w-0 shrink-0">
          <button
            type="button"
            onClick={() => setMobileNavOpen((v) => !v)}
            className="lg:hidden p-1.5 min-[380px]:p-2 rounded-md border border-[#232934] bg-[#151921] text-[#9CA3AF] hover:text-[#F3F1EC] hover:border-[#313A49] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE]"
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
            className="flex items-center gap-2 cursor-pointer shrink-0 text-left rounded-md px-0.5 min-[380px]:px-1 py-0.5 transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE]"
          >
            <div className="w-7 h-7 rounded-md bg-[#151921] border border-[#232934] flex items-center justify-center shrink-0">
              <GitBranch className="w-3.5 h-3.5 text-[#00D2BE]" />
            </div>
            <div className="hidden min-[400px]:flex items-baseline gap-1.5 leading-none">
              <span className="font-mono-num font-semibold tracking-[0.14em] text-xs text-[#F3F1EC]">
                APEX
              </span>
              <span className="hidden sm:inline font-mono-num text-[10px] tracking-[0.16em] text-[#737B89]">
                INTELLIGENCE
              </span>
            </div>
          </button>

          <div className="hidden md:block h-5 w-px bg-[#1D222B] mx-0.5" aria-hidden="true" />

          {/* 3-Mode Operating Switcher */}
          <div
            role="group"
            aria-label="Operating mode"
            className="hidden md:flex items-center bg-[#0B0D10] border border-[#1D222B] rounded-md p-0.5 gap-0.5"
          >
            {MODE_OPTIONS.map((m) => {
              const isActive = mode === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => handleModeSwitch(m.id)}
                  aria-pressed={isActive}
                  className={`flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] font-mono-num font-medium tracking-[0.08em] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE] ${
                    isActive
                      ? "bg-[#171C24] text-[#F3F1EC] border border-[#28303E]"
                      : "text-[#737B89] hover:text-[#D1D5DB] border border-transparent"
                  }`}
                >
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className={`w-1.5 h-1.5 rounded-full ${
                        m.id === "LIVE" ? "bg-[#EF4444]" : "bg-[#00D2BE]"
                      }`}
                    />
                  )}
                  {m.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Global Context Filters */}
        <div className="flex items-center gap-1.5 min-[380px]:gap-2 min-w-0 flex-1 justify-end">
          <div className="relative flex items-center shrink-0">
            <select
              aria-label="Select Season"
              disabled={seasons.length === 0}
              value={season ?? ""}
              onChange={(e) => {
                const s = e.target.value ? Number(e.target.value) : null;
                const firstTel = races.find(
                  (r) => (s === null || r.season === s) && r.has_telemetry
                );
                const firstAny = races.find((r) => s === null || r.season === s);
                const firstLap = races.find((race) => (s === null || race.season === s) && race.lap_rows > 0);
                const picked = firstTel ?? firstLap ?? firstAny;
                selectRace(s, picked?.round_number ?? null, picked?.circuit_id ?? "");
              }}
              className="appearance-none bg-[#151921] border border-[#232934] hover:border-[#313A49] rounded-md pl-1.5 pr-5 min-[380px]:pl-2.5 min-[380px]:pr-7 py-1.5 text-[11px] min-[380px]:text-xs font-mono-num text-[#F3F1EC] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:border-[#00D2BE] focus-visible:ring-1 focus-visible:ring-[#00D2BE]/40 disabled:opacity-50 cursor-pointer"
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
            <ChevronDown
              aria-hidden="true"
              className="w-3 h-3 min-[380px]:w-3.5 min-[380px]:h-3.5 text-[#737B89] pointer-events-none absolute right-1.5 min-[380px]:right-2"
            />
          </div>

          <div className="relative flex items-center min-w-0 max-w-[122px] min-[380px]:max-w-[155px] sm:max-w-[220px] md:max-w-[260px]">
            <select
              aria-label="Select Grand Prix"
              value={roundNumber ?? ""}
              disabled={seasonRaces.length === 0}
              onChange={(e) => {
                const nextRound = e.target.value ? Number(e.target.value) : null;
                const matched = seasonRaces.find((r) => r.round_number === nextRound);
                selectRace(season, nextRound, matched?.circuit_id ?? "");
              }}
              className="appearance-none w-full min-w-0 bg-[#151921] border border-[#232934] hover:border-[#313A49] rounded-md pl-1.5 pr-5 min-[380px]:pl-2.5 min-[380px]:pr-7 py-1.5 text-[11px] min-[380px]:text-xs text-[#F3F1EC] truncate transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:border-[#00D2BE] focus-visible:ring-1 focus-visible:ring-[#00D2BE]/40 disabled:opacity-50 cursor-pointer"
            >
              {seasonRaces.length === 0 && (
                <option value="">
                  {racesLoading
                    ? "Loading calendar..."
                    : racesError
                    ? "Calendar unavailable"
                    : "No races indexed"}
                </option>
              )}
              {seasonRaces.map((r) => (
                <option key={`${r.season}-${r.round_number}`} value={r.round_number}>
                  R{String(r.round_number).padStart(2, "0")} {r.race_name}{" "}
                  {r.has_telemetry ? "★" : r.lap_rows > 0 ? "•" : ""}
                </option>
              ))}
            </select>
            <ChevronDown
              aria-hidden="true"
              className="w-3 h-3 min-[380px]:w-3.5 min-[380px]:h-3.5 text-[#737B89] pointer-events-none absolute right-1.5 min-[380px]:right-2"
            />
          </div>

          {activeRace && (
            <div className="hidden xl:flex items-center">
              <StatusBadge status={activeRace.readiness_tier} />
            </div>
          )}

          <button
            type="button"
            onClick={() => setCmdOpen(true)}
            aria-label="Search workspaces and races"
            className="flex items-center gap-2 p-2 sm:px-2.5 sm:py-1.5 rounded-md bg-[#151921] border border-[#232934] hover:border-[#313A49] text-xs text-[#9CA3AF] hover:text-[#F3F1EC] shrink-0 transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE]"
          >
            <Search className="w-3.5 h-3.5 text-[#00D2BE]" />
            <span className="hidden sm:inline">Search</span>
            <kbd className="hidden sm:inline text-[10px] font-mono-num text-[#737B89] px-1.5 py-0.5 bg-[#0B0D10] rounded border border-[#1D222B] leading-none">
              ⌘K
            </kbd>
          </button>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {mobileNavOpen && (
          <div
            className="fixed inset-0 top-14 z-30 bg-black/65 backdrop-blur-[2px] lg:hidden transition-opacity duration-150 motion-reduce:transition-none"
            onClick={closeMobileNav}
            aria-hidden="true"
          />
        )}

        {/* Left Navigation Rail / Mobile Drawer */}
        <aside
          ref={mobileDrawerRef}
          id="primary-navigation"
          role={mobileNavOpen ? "dialog" : undefined}
          aria-modal={mobileNavOpen ? "true" : undefined}
          aria-label="Primary navigation"
          className={`${
            mobileNavOpen
              ? "fixed top-14 bottom-0 left-0 z-40 flex flex-col w-72 max-w-[85vw] shadow-2xl"
              : "hidden"
          } lg:flex lg:flex-col lg:w-64 shrink-0 border-r border-[#1D222B] bg-[#0F1216] overflow-y-auto apex-scrollbar`}
        >
          {/* Mobile Mode Switcher */}
          <div className="md:hidden p-3 border-b border-[#1D222B]">
            <div className="text-[10px] font-semibold tracking-[0.12em] uppercase text-[#6B7280] mb-2">
              Mode
            </div>
            <div className="grid grid-cols-3 gap-1 bg-[#0B0D10] border border-[#1D222B] rounded-md p-0.5">
              {MODE_OPTIONS.map((m) => {
                const isActive = mode === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => handleModeSwitch(m.id)}
                    aria-pressed={isActive}
                    className={`px-2 py-1.5 rounded text-[10px] font-mono-num font-medium tracking-wider text-center transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE] ${
                      isActive
                        ? "bg-[#171C24] text-[#F3F1EC] border border-[#28303E]"
                        : "text-[#737B89] hover:text-[#D1D5DB] border border-transparent"
                    }`}
                  >
                    {m.id === "LIVE" ? "LIVE" : m.id === "SIMLAB" ? "SIM LAB" : "HIST"}
                  </button>
                );
              })}
            </div>
          </div>

          <nav className="flex-1 p-3 space-y-5">
            {/* Always-visible Core Workspaces */}
            <div>
              <div className="px-3 mb-2 text-[10px] font-semibold tracking-[0.12em] uppercase text-[#6B7280]">
                Workspaces
              </div>
              <div className="space-y-1">
                {CORE_NAV_ITEMS.map((item) => (
                  <NavItemLink
                    key={item.to}
                    item={item}
                    onNavigate={closeMobileNav}
                  />
                ))}
              </div>
            </div>

            <div className="border-t border-[#1D222B]" aria-hidden="true" />

            {/* Expandable Advanced Groups */}
            <div className="space-y-2">
              <div className="px-3 text-[10px] font-semibold tracking-[0.12em] uppercase text-[#6B7280]">
                Advanced Analysis
              </div>
              <div className="space-y-1.5">
                {ADVANCED_NAV_GROUPS.map((grp) => {
                  const isOpen = !!expandedGroups[grp.id];
                  const hasActive = isPathInGroup(pathname, grp);
                  const panelId = `nav-group-${grp.id}`;

                  return (
                    <div key={grp.id} className="rounded-md">
                      <button
                        type="button"
                        onClick={() => toggleGroup(grp.id)}
                        aria-expanded={isOpen}
                        aria-controls={panelId}
                        className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-md text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D2BE] ${
                          hasActive
                            ? "text-[#F3F1EC] bg-[#13171E]"
                            : "text-[#9CA3AF] hover:text-[#F3F1EC] hover:bg-[#13171E]/70"
                        }`}
                      >
                        <span className="flex items-center gap-2 truncate">
                          {hasActive && !isOpen && (
                            <span
                              aria-hidden="true"
                              className="w-1.5 h-1.5 rounded-full bg-[#00D2BE] shrink-0"
                            />
                          )}
                          <span className="truncate">{grp.title}</span>
                        </span>
                        <span className="flex items-center gap-1.5 shrink-0">
                          {!isOpen && (
                            <span className="font-mono-num text-[10px] text-[#6B7280]">
                              {grp.items.length}
                            </span>
                          )}
                          <ChevronDown
                            aria-hidden="true"
                            className={`w-3.5 h-3.5 text-[#6B7280] transition-transform duration-150 motion-reduce:transition-none ${
                              isOpen ? "rotate-0" : "-rotate-90"
                            }`}
                          />
                        </span>
                      </button>

                      {isOpen && (
                        <div
                          id={panelId}
                          className="mt-1 pl-2 space-y-0.5 border-l border-[#1D222B] ml-3"
                        >
                          {grp.items.map((item) => (
                            <NavItemLink
                              key={item.to}
                              item={item}
                              onNavigate={closeMobileNav}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </nav>

          {/* Session Telemetry Footer */}
          <div className="mt-auto px-4 py-3 border-t border-[#1D222B] bg-[#0D1014]">
            <div className="flex items-center justify-between gap-2 text-[11px] font-mono-num text-[#737B89]">
              <span className="truncate">
                {activeRace
                  ? `${activeRace.season} · R${String(activeRace.round_number).padStart(2, "0")}`
                  : season
                  ? `SEASON ${season}`
                  : "NO SESSION"}
              </span>
              {activeRace?.has_telemetry && (
                <span className="inline-flex items-center gap-1 text-[10px] text-[#00D2BE]">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#00D2BE]" />
                  TEL
                </span>
              )}
            </div>
          </div>
        </aside>

        {/* Main Workspace Canvas */}
        <main
          id="main-content"
          className="flex-1 min-w-0 overflow-y-auto apex-scrollbar p-4 sm:p-6 lg:p-7"
        >
          {children}
        </main>
      </div>
    </div>
  );
};
