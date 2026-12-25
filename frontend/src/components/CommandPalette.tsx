import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search, X } from "lucide-react";
import { useApex } from "../state/ApexContext";

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

const WORKSPACE_ITEMS = [
  { label: "Command Centre", path: "/", group: "Workspaces" },
  { label: "Historical Intelligence Atlas", path: "/atlas", group: "Workspaces" },
  { label: "Circuit & Corner Lab", path: "/circuits", group: "Workspaces" },
  { label: "Race Replay Studio", path: "/replay", group: "Workspaces" },
  { label: "Telemetry Investigation", path: "/telemetry", group: "Workspaces" },
  { label: "Overtake Autopsy Studio", path: "/autopsy", group: "Workspaces" },
  { label: "Competitive Encounters & Defence", path: "/encounters", group: "Workspaces" },
  { label: "Incident Intelligence", path: "/incidents", group: "Workspaces" },
  { label: "Driver DNA & Constructors", path: "/drivers", group: "Workspaces" },
  { label: "Tyre Intelligence", path: "/tyres", group: "Workspaces" },
  { label: "Strategy Studio & Virtual Pit Wall", path: "/strategy", group: "Workspaces" },
  { label: "Predictive & Backtesting Lab", path: "/predictive", group: "Workspaces" },
  { label: "Prediction Tournament", path: "/tournament", group: "Workspaces" },
  { label: "Research Library & Copilot", path: "/research", group: "Workspaces" },
  { label: "Data Coverage & Research Observatory", path: "/observatory", group: "Workspaces" },
  { label: "Live Pit Wall & Stream Emulator", path: "/live", group: "Live" },
];

export const CommandPalette: React.FC = () => {
  const { cmdOpen, setCmdOpen, races, selectRace } = useApex();
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const prevFocusRef = useRef<HTMLElement | null>(null);
  const wasOpenRef = useRef(false);
  const nav = useNavigate();

  const matches = useMemo(() => {
    const q = query.toLowerCase().trim();
    const ws = WORKSPACE_ITEMS.filter((w) => !q || w.label.toLowerCase().includes(q));
    const rc = races
      .filter((r) => !q || `${r.season} ${r.race_name} ${r.circuit_name}`.toLowerCase().includes(q))
      .slice(0, 6)
      .map((r) => ({
        label: `${r.season} R${String(r.round_number).padStart(2, "0")} — ${r.race_name}`,
        path: "/replay",
        group: r.has_telemetry ? "Telemetry Races" : "Historical Races",
        onPick: () => {
          selectRace(r.season, r.round_number, r.circuit_id);
        },
      }));
    return [...ws, ...rc];
  }, [query, races, selectRace]);

  const close = useCallback(() => {
    setCmdOpen(false);
    setQuery("");
    setActiveIdx(0);
  }, [setCmdOpen]);

  useEffect(() => {
    setActiveIdx(0);
  }, [query, cmdOpen]);

  useEffect(() => {
    if (cmdOpen && !wasOpenRef.current) {
      prevFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    } else if (!cmdOpen && wasOpenRef.current) {
      const target = prevFocusRef.current;
      prevFocusRef.current = null;
      if (target && target.isConnected) {
        window.requestAnimationFrame(() => target.focus());
      }
    }
    wasOpenRef.current = cmdOpen;
  }, [cmdOpen]);

  useEffect(() => {
    if (!cmdOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        close();
        return;
      }
      if (e.key === "Tab" && dialogRef.current) {
        const focusables = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
          (el) => el.offsetParent !== null || el === document.activeElement,
        );
        if (focusables.length === 0) {
          e.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        const active = document.activeElement;
        if (e.shiftKey) {
          if (active === first || !dialogRef.current.contains(active)) {
            e.preventDefault();
            last.focus();
          }
        } else if (active === last || !dialogRef.current.contains(active)) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cmdOpen, close]);

  const pickItem = (item: any) => {
    item.onPick?.();
    nav(item.path);
    close();
  };

  if (!cmdOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-start justify-center pt-20 px-4"
      onClick={close}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-xl apex-panel shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 px-3 py-2.5 border-b border-[#26262E]">
          <Search className="w-4 h-4 text-[#E10600]" />
          <input
            autoFocus
            aria-label="Search workspaces and races"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" && matches.length > 0) {
                e.preventDefault();
                setActiveIdx((i) => (i + 1) % matches.length);
              } else if (e.key === "ArrowUp" && matches.length > 0) {
                e.preventDefault();
                setActiveIdx((i) => (i - 1 + matches.length) % matches.length);
              } else if (e.key === "Enter" && matches.length > 0) {
                e.preventDefault();
                pickItem(matches[activeIdx] || matches[0]);
              }
            }}
            placeholder="Jump to workspace, Grand Prix, circuit, or live Pit Wall..."
            className="flex-1 bg-transparent outline-none text-sm text-[#FAFAFA] placeholder:text-[#71717A]"
          />
          <button type="button" onClick={close} aria-label="Close command palette" className="text-[#71717A] hover:text-[#FAFAFA]">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div role="listbox" aria-label="Matching workspaces and races" className="max-h-80 overflow-y-auto apex-scrollbar divide-y divide-[#26262E]/60">
          {matches.map((item: any, idx) => (
            <button
              key={idx}
              type="button"
              role="option"
              aria-selected={idx === activeIdx}
              onClick={() => pickItem(item)}
              onMouseEnter={() => setActiveIdx(idx)}
              className={`w-full flex items-center justify-between px-3.5 py-2 text-left transition-colors ${
                idx === activeIdx ? "bg-[#1A1A20]" : "hover:bg-[#1A1A20]"
              }`}
            >
              <span className="text-xs font-medium text-[#FAFAFA]">{item.label}</span>
              <span className="text-[10px] font-mono-num uppercase text-[#71717A]">{item.group}</span>
            </button>
          ))}
          {matches.length === 0 && (
            <div className="px-3.5 py-6 text-center text-xs text-[#71717A]">
              No matching workspaces or races for &ldquo;{query}&rdquo;.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
