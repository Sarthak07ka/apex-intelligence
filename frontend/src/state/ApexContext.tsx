import React, { createContext, useContext, useEffect, useState } from "react";
import { apiGet } from "../api/client";
import type { OperatingMode, RaceSummary } from "../types/apex";

interface ApexContextValue {
  mode: OperatingMode;
  setMode: (m: OperatingMode) => void;
  season: number | null;
  setSeason: (s: number | null) => void;
  roundNumber: number;
  setRoundNumber: (r: number) => void;
  selectedDriver: string;
  setSelectedDriver: (d: string) => void;
  selectedCircuitId: string;
  setSelectedCircuitId: (c: string) => void;
  selectedCorner: number | null;
  setSelectedCorner: (c: number | null) => void;
  races: RaceSummary[];
  telemetryRaces: RaceSummary[];
  activeRace: RaceSummary | undefined;
  refreshRaces: () => void;
  cmdOpen: boolean;
  setCmdOpen: (v: boolean) => void;
}

const ApexContext = createContext<ApexContextValue | null>(null);

export const ApexProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mode, setMode] = useState<OperatingMode>("HISTORICAL");
  const [season, setSeason] = useState<number | null>(2024);
  const [roundNumber, setRoundNumber] = useState<number>(12);
  const [selectedDriver, setSelectedDriver] = useState<string>("VER");
  const [selectedCircuitId, setSelectedCircuitId] = useState<string>("silverstone");
  const [selectedCorner, setSelectedCorner] = useState<number | null>(null);
  const [races, setRaces] = useState<RaceSummary[]>([]);
  const [cmdOpen, setCmdOpen] = useState(false);

  const loadRaces = () => {
    const ctrl = new AbortController();
    apiGet<{ races: RaceSummary[] }>("/races", ctrl.signal)
      .then((res) => {
        setRaces(res.races || []);
        const tel = (res.races || []).filter((r) => r.has_telemetry);
        if (tel.length > 0) {
          const currentExists = tel.some((r) => r.season === season && r.round_number === roundNumber);
          if (!currentExists) {
            setSeason(tel[0].season);
            setRoundNumber(tel[0].round_number);
            setSelectedCircuitId(tel[0].circuit_id);
          }
        }
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadRaces();
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const telemetryRaces = races.filter((r) => r.has_telemetry);
  const activeRace = races.find((r) => (season === null || r.season === season) && r.round_number === roundNumber);

  useEffect(() => {
    if (activeRace?.circuit_id) {
      setSelectedCircuitId(activeRace.circuit_id);
    }
  }, [activeRace?.circuit_id]);

  return (
    <ApexContext.Provider
      value={{
        mode,
        setMode,
        season,
        setSeason,
        roundNumber,
        setRoundNumber,
        selectedDriver,
        setSelectedDriver,
        selectedCircuitId,
        setSelectedCircuitId,
        selectedCorner,
        setSelectedCorner,
        races,
        telemetryRaces,
        activeRace,
        refreshRaces: loadRaces,
        cmdOpen,
        setCmdOpen,
      }}
    >
      {children}
    </ApexContext.Provider>
  );
};

export function useApex(): ApexContextValue {
  const ctx = useContext(ApexContext);
  if (!ctx) throw new Error("useApex must be used inside ApexProvider");
  return ctx;
}
