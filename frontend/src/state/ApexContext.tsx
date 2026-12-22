import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { apiGet } from "../api/client";
import type { OperatingMode, RaceSummary } from "../types/apex";

interface ApexContextValue {
  mode: OperatingMode;
  setMode: (m: OperatingMode) => void;
  season: number | null;
  setSeason: (s: number | null) => void;
  roundNumber: number | null;
  setRoundNumber: (r: number | null) => void;
  selectedDriver: string;
  setSelectedDriver: (d: string) => void;
  selectedCircuitId: string;
  setSelectedCircuitId: (c: string) => void;
  selectedCorner: number | null;
  setSelectedCorner: (c: number | null) => void;
  races: RaceSummary[];
  telemetryRaces: RaceSummary[];
  racesLoading: boolean;
  racesError: string | null;
  activeRace: RaceSummary | undefined;
  refreshRaces: () => void;
  cmdOpen: boolean;
  setCmdOpen: (v: boolean) => void;
}

const ApexContext = createContext<ApexContextValue | null>(null);

export const ApexProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mode, setMode] = useState<OperatingMode>("HISTORICAL");
  const [season, setSeason] = useState<number | null>(null);
  const [roundNumber, setRoundNumber] = useState<number | null>(null);
  const [selectedDriver, setSelectedDriver] = useState<string>("VER");
  const [selectedCircuitId, setSelectedCircuitId] = useState<string>("");
  const [selectedCorner, setSelectedCorner] = useState<number | null>(null);
  const [races, setRaces] = useState<RaceSummary[]>([]);
  const [racesLoading, setRacesLoading] = useState<boolean>(true);
  const [racesError, setRacesError] = useState<string | null>(null);
  const [cmdOpen, setCmdOpen] = useState(false);

  const selectionRef = useRef({ season, roundNumber });
  selectionRef.current = { season, roundNumber };
  const ctrlRef = useRef<AbortController | null>(null);

  const loadRaces = useCallback(() => {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setRacesLoading(true);
    setRacesError(null);
    apiGet<{ races: RaceSummary[] }>("/races", ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        const list = res.races || [];
        setRaces(list);
        setRacesError(null);
        const { season: curS, roundNumber: curR } = selectionRef.current;
        if (list.length === 0) {
          setSeason(null);
          setRoundNumber(null);
          setSelectedCircuitId("");
          return;
        }
        const currentExists =
          curS !== null && curR !== null && list.some((r) => r.season === curS && r.round_number === curR);
        if (!currentExists) {
          const fallback = list.find((r) => r.has_telemetry) ?? list.find((r) => r.lap_rows > 0) ?? list[0];
          setSeason(fallback.season);
          setRoundNumber(fallback.round_number);
          setSelectedCircuitId(fallback.circuit_id || "");
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setRacesError(e?.message || "Failed to load races");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setRacesLoading(false);
      });
  }, []);

  useEffect(() => {
    loadRaces();
    return () => ctrlRef.current?.abort();
  }, [loadRaces]);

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
  const activeRace =
    season !== null && roundNumber !== null
      ? races.find((r) => r.season === season && r.round_number === roundNumber)
      : undefined;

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
        racesLoading,
        racesError,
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
