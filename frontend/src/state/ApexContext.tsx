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
  selectRace: (season: number | null, roundNumber: number | null, circuitId?: string) => void;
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

function parsePositiveInt(raw: string | null): number | null {
  if (!raw || !/^\d+$/.test(raw.trim())) return null;
  const n = Number(raw.trim());
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

function readInitialUrlContext(): { season: number | null; roundNumber: number | null } {
  if (typeof window === "undefined") return { season: null, roundNumber: null };
  const params = new URLSearchParams(window.location.search);
  const season = parsePositiveInt(params.get("season"));
  const roundNumber = parsePositiveInt(params.get("round") ?? params.get("round_number"));
  return { season, roundNumber };
}

const ApexContext = createContext<ApexContextValue | null>(null);

export const ApexProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const initialUrl = useRef(readInitialUrlContext()).current;
  const [mode, setMode] = useState<OperatingMode>("HISTORICAL");
  const [season, setSeasonState] = useState<number | null>(initialUrl.season);
  const [roundNumber, setRoundNumberState] = useState<number | null>(initialUrl.roundNumber);
  const [selectedDriver, setSelectedDriver] = useState<string>("VER");
  const [selectedCircuitId, setSelectedCircuitId] = useState<string>("");
  const [selectedCorner, setSelectedCorner] = useState<number | null>(null);
  const [races, setRaces] = useState<RaceSummary[]>([]);
  const [racesLoading, setRacesLoading] = useState<boolean>(true);
  const [racesError, setRacesError] = useState<string | null>(null);
  const [cmdOpen, setCmdOpen] = useState(false);

  const selectionRef = useRef({ season, roundNumber });
  selectionRef.current = { season, roundNumber };
  const racesRef = useRef<RaceSummary[]>(races);
  racesRef.current = races;
  const ctrlRef = useRef<AbortController | null>(null);

  const findCircuitId = useCallback((s: number | null, r: number | null): string | undefined => {
    if (s === null || r === null) return undefined;
    return racesRef.current.find((item) => item.season === s && item.round_number === r)?.circuit_id;
  }, []);

  const selectRace = useCallback(
    (nextSeason: number | null, nextRound: number | null, explicitCircuitId?: string) => {
      selectionRef.current = { season: nextSeason, roundNumber: nextRound };
      setSeasonState(nextSeason);
      setRoundNumberState(nextRound);
      if (explicitCircuitId !== undefined) {
        setSelectedCircuitId(explicitCircuitId);
      } else {
        const matchedCircuit = findCircuitId(nextSeason, nextRound);
        if (matchedCircuit !== undefined) {
          setSelectedCircuitId(matchedCircuit);
        } else if (nextSeason === null || nextRound === null) {
          setSelectedCircuitId("");
        }
      }
    },
    [findCircuitId],
  );

  const setSeason = useCallback(
    (nextSeason: number | null) => {
      const curRound = selectionRef.current.roundNumber;
      selectionRef.current = { season: nextSeason, roundNumber: curRound };
      setSeasonState(nextSeason);
      const matchedCircuit = findCircuitId(nextSeason, curRound);
      if (matchedCircuit !== undefined) {
        setSelectedCircuitId(matchedCircuit);
      }
    },
    [findCircuitId],
  );

  const setRoundNumber = useCallback(
    (nextRound: number | null) => {
      const curSeason = selectionRef.current.season;
      selectionRef.current = { season: curSeason, roundNumber: nextRound };
      setRoundNumberState(nextRound);
      const matchedCircuit = findCircuitId(curSeason, nextRound);
      if (matchedCircuit !== undefined) {
        setSelectedCircuitId(matchedCircuit);
      } else if (nextRound === null) {
        setSelectedCircuitId("");
      }
    },
    [findCircuitId],
  );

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
        racesRef.current = list;
        setRaces(list);
        setRacesError(null);
        const { season: curS, roundNumber: curR } = selectionRef.current;
        if (list.length === 0) {
          selectionRef.current = { season: null, roundNumber: null };
          setSeasonState(null);
          setRoundNumberState(null);
          setSelectedCircuitId("");
          return;
        }
        const matched =
          curS !== null && curR !== null
            ? list.find((r) => r.season === curS && r.round_number === curR)
            : undefined;
        if (matched) {
          setSelectedCircuitId((prev) => prev || matched.circuit_id || "");
          return;
        }
        const seasonPool = curS !== null ? list.filter((r) => r.season === curS) : list;
        const pool = seasonPool.length > 0 ? seasonPool : list;
        const fallback = pool.find((r) => r.has_telemetry) ?? pool.find((r) => r.lap_rows > 0) ?? pool[0];
        selectionRef.current = { season: fallback.season, roundNumber: fallback.round_number };
        setSeasonState(fallback.season);
        setRoundNumberState(fallback.round_number);
        setSelectedCircuitId(fallback.circuit_id || "");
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
    if (typeof window === "undefined") return;
    if (season === null && roundNumber === null) return;
    const url = new URL(window.location.href);
    let changed = false;
    if (season !== null) {
      const next = String(season);
      if (url.searchParams.get("season") !== next) {
        url.searchParams.set("season", next);
        changed = true;
      }
    }
    if (roundNumber !== null) {
      const next = String(roundNumber);
      if (url.searchParams.get("round") !== next) {
        url.searchParams.set("round", next);
        changed = true;
      }
      if (url.searchParams.has("round_number")) {
        url.searchParams.delete("round_number");
        changed = true;
      }
    }
    if (changed) {
      window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
    }
  }, [season, roundNumber]);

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

  return (
    <ApexContext.Provider
      value={{
        mode,
        setMode,
        season,
        setSeason,
        roundNumber,
        setRoundNumber,
        selectRace,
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
