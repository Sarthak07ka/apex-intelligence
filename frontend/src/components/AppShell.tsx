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
import { InfoTooltip } from "./InfoTooltip";
import { StatusBadge } from "./StatusBadge";

interface NavItemConfig {
  to: string;
  label: string;
  tip: string;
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
  {
    to: "/",
    label: "Command Centre",
    tip: "Overview of indexed seasons, recent Grands Prix, and quick links to replay and analysis tools.",
    icon: Compass,
  },
  {
    to: "/atlas",
    label: "Race Library",
    tip: "Browse and filter every Grand Prix by season, circuit, winner, and available data coverage.",
    icon: Layers,
  },
  {
    to: "/replay",
    label: "Race Replay",
    tip: "Step through any processed race lap by lap with live track positions and key battle moments.",
    icon: Play,
  },
  {
    to: "/live",
    label: "Live Pit Wall",
    tip: "Monitor live timing sessions or replay historical races through the real-time pit wall emulator.",
    icon: Radio,
    isLive: true,
  },
  {
    to: "/strategy",
    label: "Strategy Wall",
    tip: "Simulate pit windows, tyre compounds, and undercut scenarios to compare race strategies.",
    icon: Sliders,
  },
];

const ADVANCED_NAV_GROUPS: NavGroupConfig[] = [
  {
    id: "telemetry-forensics",
    title: "Telemetry & Forensics",
    items: [
      {
        to: "/circuits",
        label: "Circuit Lab",
        tip: "Inspect track layouts, corner geometry, braking zones, and historical overtaking hotspots.",
        icon: MapIcon,
      },
      {
        to: "/telemetry",
        label: "Telemetry",
        tip: "Overlay speed, throttle, braking, and gear traces between two drivers on any lap.",
        icon: Activity,
      },
      {
        to: "/autopsy",
        label: "Overtake Autopsy",
        tip: "Break down individual on-track passes with speed deltas, closing rates, and corner context.",
        icon: Crosshair,
      },
      {
        to: "/encounters",
        label: "Encounters",
        tip: "Analyze wheel-to-wheel battles, sustained pressure, and defensive holds between drivers.",
        icon: Shield,
      },
      {
        to: "/incidents",
        label: "Incidents",
        tip: "Review safety cars, yellow flags, collisions, and race-control disruptions by event.",
        icon: AlertTriangle,
      },
    ],
  },
  {
    id: "performance-models",
    title: "Performance & Models",
    items: [
      {
        to: "/drivers",
        label: "Drivers & Teams",
        tip: "Compare season pace, cornering traits, consistency, and head-to-head team performance.",
        icon: Gauge,
        aliases: ["/constructors"],
      },
      {
        to: "/tyres",
        label: "Tyre Intel",
        tip: "Examine compound degradation curves, stint lengths, and tyre life across circuits.",
        icon: Flame,
      },
      {
        to: "/predictive",
        label: "Backtest Lab",
        tip: "Inspect model accuracy, calibration, and leakage audits on held-out historical races.",
        icon: Cpu,
      },
      {
        to: "/tournament",
        label: "Tournament",
        tip: "Compare competing prediction models side by side across standardized race benchmarks.",
        icon: Trophy,
      },
    ],
  },
  {
    id: "research-data",
    title: "Research & Data",
    items: [
      {
        to: "/observatory",
        label: "Observatory",
        tip: "Check dataset completeness, telemetry ingestion status, and evidence coverage per season.",
        icon: Database,
      },
      {
        to: "/research",
        label: "Research",
        tip: "Read documented findings and run structured queries against the historical F1 archive.",
        icon: BookOpen,
      },
    ],
  },
];

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

const MODE_OPTIONS = [
  {
    id: "HISTORICAL",
    label: "HISTORICAL",
    tip: "Explore completed seasons, official timing records, and full race telemetry archives.",
  },
  {
    id: "LIVE",
    label: "LIVE / EMULATOR",
    tip: "Open the real-time pit wall timing tower or emulate live telemetry from historical races.",
  },
  {
    id: "SIMLAB",
    label: "SIM LAB",
    tip: "Test counterfactual pit stops, tyre compound choices, and race strategy scenarios.",
  },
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
    <InfoTooltip
      title={item.label}
      content={item.tip}
      side="right"
      className="block w-full"
    >
      <NavLink
        to={item.to}
        end={item.to === "/"}
        onClick={onNavigate}
        className={({ isActive }) =>
          `group relative flex w-full items-center gap-2.5 px-2.5 py-1.5 rounded-md text-[12.5px] leading-4 transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600]/80 ${
            isActive
              ? "bg-[#1A1A20] text-[#FAFAFA] font-medium border border-[#2C2C36]"
              : "text-[#A1A1AA] hover:text-[#FAFAFA] hover:bg-[#16161B] border border-transparent"
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span
              aria-hidden="true"
              className={`absolute left-0 top-1/2 -translate-y-1/2 w-[2px] h-4 rounded-r origin-center transition-transform duration-150 motion-reduce:transition-none ${
                isActive
                  ? "scale-y-100 bg-[#E10600]"
                  : "scale-y-0 bg-transparent group-hover:scale-y-75 group-hover:bg-[#3F3F46]"
              }`}
            />
            <Icon
              className={`w-3.5 h-3.5 shrink-0 transition-colors duration-150 motion-reduce:transition-none ${
                isActive
                  ? "text-[#FAFAFA]"
                  : "text-[#71717A] group-hover:text-[#E4E4E7]"
              }`}
            />
            <span className="whitespace-nowrap flex-1">{item.label}</span>
            {item.isLive && (
              <span
                aria-hidden="true"
                className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                  isActive ? "bg-[#E10600]" : "bg-[#FF3333]/75"
                }`}
              />
            )}
          </>
        )}
      </NavLink>
    </InfoTooltip>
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

  // All 3 groups expanded & visible by default so every workspace is immediately scannable
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    for (const grp of ADVANCED_NAV_GROUPS) {
      initial[grp.id] = true;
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
      prevFocusRef.current =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
      window.requestAnimationFrame(() => {
        const first =
          mobileDrawerRef.current?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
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
    <div className="min-h-screen flex flex-col bg-[#09090B] text-[#FAFAFA] antialiased selection:bg-[#E10600]/25 selection:text-[#FAFAFA]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:px-3 focus:py-1.5 focus:rounded-md focus:bg-[#1A1A20] focus:border focus:border-[#E10600] focus:text-xs focus:font-medium focus:text-[#FAFAFA]"
      >
        Skip to main content
      </a>
      <CommandPalette />

      {/* Top Workstation Header */}
      <header className="h-14 shrink-0 border-b border-[#26262E] bg-[#0F0F12] px-2 min-[380px]:px-3 sm:px-5 flex items-center justify-between gap-1.5 min-[380px]:gap-3 sticky top-0 z-30">
        <div className="flex items-center gap-1.5 min-[380px]:gap-3 min-w-0 shrink-0">
          <button
            type="button"
            onClick={() => setMobileNavOpen((v) => !v)}
            className="lg:hidden p-1.5 min-[380px]:p-2 rounded-md border border-[#26262E] bg-[#1A1A20] text-[#A1A1AA] hover:text-[#FAFAFA] hover:border-[#3F3F46] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600]"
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
            className="flex items-center gap-2 cursor-pointer shrink-0 text-left rounded-md px-0.5 min-[380px]:px-1 py-0.5 transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600]"
          >
            <div className="w-7 h-7 rounded-md bg-[#E10600] border border-[#FF2A24]/60 flex items-center justify-center shrink-0 shadow-[0_2px_10px_rgba(225,6,0,0.35)]">
              <GitBranch className="w-3.5 h-3.5 text-[#FAFAFA]" />
            </div>
            <div className="hidden min-[400px]:flex items-baseline gap-1.5 leading-none">
              <span className="font-mono-num font-bold tracking-[0.15em] text-xs text-[#FAFAFA]">
                APEX
              </span>
              <span className="hidden sm:inline font-mono-num text-[10px] tracking-[0.16em] text-[#71717A]">
                INTELLIGENCE
              </span>
            </div>
          </button>

          <div className="hidden md:block h-5 w-px bg-[#26262E] mx-0.5" aria-hidden="true" />

          {/* 3-Mode Operating Switcher */}
          <div
            role="group"
            aria-label="Operating mode"
            className="hidden md:flex items-center bg-[#09090B] border border-[#26262E] rounded-md p-0.5 gap-0.5"
          >
            {MODE_OPTIONS.map((m) => {
              const isActive = mode === m.id;
              return (
                <InfoTooltip
                  key={m.id}
                  title={m.label}
                  content={m.tip}
                  side="bottom"
                  className="inline-flex"
                >
                  <button
                    type="button"
                    onClick={() => handleModeSwitch(m.id)}
                    aria-pressed={isActive}
                    className={`flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] font-mono-num font-semibold tracking-[0.08em] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600] cursor-pointer ${
                      isActive
                        ? "bg-[#1A1A20] text-[#FAFAFA] border border-[#32323C]"
                        : "text-[#71717A] hover:text-[#E4E4E7] border border-transparent"
                    }`}
                  >
                    {isActive && (
                      <span
                        aria-hidden="true"
                        className={`w-1.5 h-1.5 rounded-full ${
                          m.id === "LIVE" ? "bg-[#E10600]" : "bg-[#FAFAFA]"
                        }`}
                      />
                    )}
                    {m.label}
                  </button>
                </InfoTooltip>
              );
            })}
          </div>
        </div>

        {/* Global Context Filters */}
        <div className="flex items-center gap-1.5 min-[380px]:gap-2 min-w-0 flex-1 justify-end">
          <InfoTooltip
            title="Season"
            content="Switch the active Formula 1 season across replay, telemetry, and analysis workspaces."
            side="bottom"
            className="relative flex items-center shrink-0"
          >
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
                const firstLap = races.find(
                  (race) => (s === null || race.season === s) && race.lap_rows > 0
                );
                const picked = firstTel ?? firstLap ?? firstAny;
                selectRace(s, picked?.round_number ?? null, picked?.circuit_id ?? "");
              }}
              className="appearance-none bg-[#1A1A20] border border-[#26262E] hover:border-[#3F3F46] rounded-md pl-1.5 pr-5 min-[380px]:pl-2.5 min-[380px]:pr-7 py-1.5 text-[11px] min-[380px]:text-xs font-mono-num text-[#FAFAFA] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:border-[#E10600] focus-visible:ring-1 focus-visible:ring-[#E10600]/40 disabled:opacity-50 cursor-pointer"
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
              className="w-3 h-3 min-[380px]:w-3.5 min-[380px]:h-3.5 text-[#71717A] pointer-events-none absolute right-1.5 min-[380px]:right-2"
            />
          </InfoTooltip>

          <InfoTooltip
            title="Grand Prix"
            content="Choose the active race weekend. ★ indicates full telemetry; • indicates lap timing."
            side="bottom"
            className="relative flex items-center min-w-0 max-w-[122px] min-[380px]:max-w-[155px] sm:max-w-[220px] md:max-w-[260px]"
          >
            <select
              aria-label="Select Grand Prix"
              value={roundNumber ?? ""}
              disabled={seasonRaces.length === 0}
              onChange={(e) => {
                const nextRound = e.target.value ? Number(e.target.value) : null;
                const matched = seasonRaces.find((r) => r.round_number === nextRound);
                selectRace(season, nextRound, matched?.circuit_id ?? "");
              }}
              className="appearance-none w-full min-w-0 bg-[#1A1A20] border border-[#26262E] hover:border-[#3F3F46] rounded-md pl-1.5 pr-5 min-[380px]:pl-2.5 min-[380px]:pr-7 py-1.5 text-[11px] min-[380px]:text-xs text-[#FAFAFA] truncate transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:border-[#E10600] focus-visible:ring-1 focus-visible:ring-[#E10600]/40 disabled:opacity-50 cursor-pointer"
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
              className="w-3 h-3 min-[380px]:w-3.5 min-[380px]:h-3.5 text-[#71717A] pointer-events-none absolute right-1.5 min-[380px]:right-2"
            />
          </InfoTooltip>

          {activeRace && (
            <div className="hidden xl:flex items-center">
              <StatusBadge status={activeRace.readiness_tier} side="bottom" />
            </div>
          )}

          <InfoTooltip
            title="Command Palette"
            content="Search and jump quickly to any workspace, driver, or Grand Prix (⌘K)."
            side="bottom"
            className="inline-flex shrink-0"
          >
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              aria-label="Search workspaces and races"
              className="flex items-center gap-2 p-2 sm:px-2.5 sm:py-1.5 rounded-md bg-[#1A1A20] border border-[#26262E] hover:border-[#3F3F46] text-xs text-[#A1A1AA] hover:text-[#FAFAFA] shrink-0 transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600] cursor-pointer"
            >
              <Search className="w-3.5 h-3.5 text-[#E10600]" />
              <span className="hidden sm:inline">Search</span>
              <kbd className="hidden sm:inline text-[10px] font-mono-num text-[#71717A] px-1.5 py-0.5 bg-[#09090B] rounded border border-[#26262E] leading-none">
                ⌘K
              </kbd>
            </button>
          </InfoTooltip>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {mobileNavOpen && (
          <div
            className="fixed inset-0 top-14 z-30 bg-black/75 backdrop-blur-[2px] lg:hidden transition-opacity duration-150 motion-reduce:transition-none"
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
              ? "fixed top-14 bottom-0 left-0 z-40 flex flex-col w-64 max-w-[85vw] shadow-2xl"
              : "hidden"
          } lg:flex lg:flex-col lg:w-60 shrink-0 border-r border-[#26262E] bg-[#0F0F12] overflow-y-auto apex-scrollbar`}
        >
          {/* Mobile Mode Switcher */}
          <div className="md:hidden p-2.5 border-b border-[#26262E]">
            <div className="text-[10px] font-semibold tracking-[0.12em] uppercase text-[#71717A] mb-1.5">
              Mode
            </div>
            <div className="grid grid-cols-3 gap-1 bg-[#09090B] border border-[#26262E] rounded-md p-0.5">
              {MODE_OPTIONS.map((m) => {
                const isActive = mode === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => handleModeSwitch(m.id)}
                    aria-pressed={isActive}
                    className={`px-2 py-1.5 rounded text-[10px] font-mono-num font-semibold tracking-wider text-center transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600] ${
                      isActive
                        ? "bg-[#1A1A20] text-[#FAFAFA] border border-[#32323C]"
                        : "text-[#71717A] hover:text-[#E4E4E7] border border-transparent"
                    }`}
                  >
                    {m.id === "LIVE" ? "LIVE" : m.id === "SIMLAB" ? "SIM LAB" : "HIST"}
                  </button>
                );
              })}
            </div>
          </div>

          <nav className="flex-1 px-2.5 py-2.5 space-y-2.5">
            {/* Core Workspaces */}
            <div>
              <div className="px-2.5 mb-1 text-[10px] font-semibold tracking-[0.12em] uppercase text-[#71717A]">
                Workspaces
              </div>
              <div className="space-y-0.5">
                {CORE_NAV_ITEMS.map((item) => (
                  <NavItemLink
                    key={item.to}
                    item={item}
                    onNavigate={closeMobileNav}
                  />
                ))}
              </div>
            </div>

            <div className="border-t border-[#26262E]" aria-hidden="true" />

            {/* All 3 Advanced Groups Expanded by Default */}
            <div className="space-y-1.5">
              <div className="px-2.5 text-[10px] font-semibold tracking-[0.12em] uppercase text-[#71717A]">
                Advanced Analysis
              </div>
              <div className="space-y-1.5">
                {ADVANCED_NAV_GROUPS.map((grp) => {
                  const isOpen = expandedGroups[grp.id] !== false;
                  const hasActive = isPathInGroup(pathname, grp);
                  const panelId = `nav-group-${grp.id}`;

                  return (
                    <div key={grp.id} className="rounded-md">
                      <button
                        type="button"
                        onClick={() => toggleGroup(grp.id)}
                        aria-expanded={isOpen}
                        aria-controls={panelId}
                        className={`w-full flex items-center justify-between gap-2 px-2.5 py-1 rounded-md text-[11px] font-semibold tracking-[0.02em] transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600] cursor-pointer ${
                          hasActive
                            ? "text-[#FAFAFA]"
                            : "text-[#A1A1AA] hover:text-[#FAFAFA]"
                        }`}
                      >
                        <span className="flex items-center gap-1.5 whitespace-nowrap">
                          {hasActive && !isOpen && (
                            <span
                              aria-hidden="true"
                              className="w-1.5 h-1.5 rounded-full bg-[#E10600] shrink-0"
                            />
                          )}
                          <span>{grp.title}</span>
                        </span>
                        <span className="flex items-center gap-1 shrink-0">
                          {!isOpen && (
                            <span className="font-mono-num text-[10px] text-[#71717A]">
                              {grp.items.length}
                            </span>
                          )}
                          <ChevronDown
                            aria-hidden="true"
                            className={`w-3 h-3 text-[#71717A] transition-transform duration-150 motion-reduce:transition-none ${
                              isOpen ? "rotate-0" : "-rotate-90"
                            }`}
                          />
                        </span>
                      </button>

                      {isOpen && (
                        <div
                          id={panelId}
                          className="mt-0.5 pl-1.5 space-y-0.5 border-l border-[#26262E] ml-2.5"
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
          <div className="mt-auto px-3.5 py-2.5 border-t border-[#26262E] bg-[#0B0B0E]">
            <div className="flex items-center justify-between gap-2 text-[11px] font-mono-num text-[#71717A]">
              <span className="truncate">
                {activeRace
                  ? `${activeRace.season} · R${String(activeRace.round_number).padStart(2, "0")}`
                  : season
                  ? `SEASON ${season}`
                  : "NO SESSION"}
              </span>
              {activeRace?.has_telemetry && (
                <InfoTooltip
                  title="Telemetry Ready"
                  content="High-frequency speed, throttle, braking, and track position telemetry is available for this race."
                  side="right"
                >
                  <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-[#00D67D] cursor-help">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#00D67D]" />
                    TEL
                  </span>
                </InfoTooltip>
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
