import React, { useEffect, useRef, useState } from "react";
import { apiGet } from "../api/client";
import { TelemetryTraces } from "../components/TelemetryTraces";
import { useApex } from "../state/ApexContext";

export const TelemetryCompare: React.FC = () => {
  const { season, roundNumber, setSelectedCorner } = useApex();
  const [availableDrivers, setAvailableDrivers] = useState<string[]>([]);
  const [rosterKey, setRosterKey] = useState<string | null>(null);
  const [driverA, setDriverA] = useState("VER");
  const [driverB, setDriverB] = useState("NOR");
  const driverARef = useRef(driverA);
  const driverBRef = useRef(driverB);
  driverARef.current = driverA;
  driverBRef.current = driverB;
  const [lapNum, setLapNum] = useState<string>("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (season == null || roundNumber == null) {
      setAvailableDrivers([]);
      setRosterKey(null);
      setLapNum("");
      setData(null);
      setError(null);
      return;
    }
    const ctrl = new AbortController();
    const raceKey = `${season}-${roundNumber}`;
    setAvailableDrivers([]);
    setRosterKey(null);
    setLapNum("");
    setData(null);
    setError(null);
    apiGet(`/races/${season}/${roundNumber}`, ctrl.signal)
      .then((res) => {
        const drvs = (res.race_results || []).map((r: any) => r.driver_code).filter(Boolean);
        setAvailableDrivers(drvs);
        setRosterKey(raceKey);
        if (drvs.length >= 2) {
          const nextA = drvs.includes(driverARef.current) ? driverARef.current : drvs[0];
          const curB = driverBRef.current;
          const nextB =
            drvs.includes(curB) && curB !== nextA
              ? curB
              : drvs.find((d: string) => d !== nextA) ?? drvs[1];
          setDriverA(nextA);
          setDriverB(nextB);
        } else if (drvs.length === 1) {
          setDriverA(drvs[0]);
          setDriverB(drvs[0]);
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setAvailableDrivers([]);
          setRosterKey(null);
          setError(e?.message || "Failed to load race roster");
        }
      });
    return () => ctrl.abort();
  }, [season, roundNumber]);

  useEffect(() => {
    if (
      season == null ||
      roundNumber == null ||
      !driverA ||
      !driverB ||
      availableDrivers.length === 0 ||
      rosterKey !== `${season}-${roundNumber}`
    ) {
      return;
    }
    setLoading(true);
    setError(null);
    const ctrl = new AbortController();
    const q = new URLSearchParams();
    q.append("drivers", driverA);
    q.append("drivers", driverB);
    if (lapNum.trim()) q.append("lap_number", lapNum.trim());
    apiGet(`/races/${season}/${roundNumber}/telemetry/compare?${q.toString()}`, ctrl.signal)
      .then(setData)
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setData(null);
          setError(e?.message || "Failed to load telemetry comparison");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
  }, [season, roundNumber, driverA, driverB, lapNum, availableDrivers.length, rosterKey]);

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">DISTANCE-ALIGNED TELEMETRY ENGINE</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">
            Multi-Driver Telemetry Investigation{" "}
            {season != null && roundNumber != null ? `(${season} R${String(roundNumber).padStart(2, "0")})` : "(No race selected)"}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select Driver A"
            value={driverA}
            onChange={(e) => setDriverA(e.target.value)}
            className="bg-[#080A0D] border border-[#00D2BE]/50 rounded px-2.5 py-1 text-xs font-mono-num text-[#00D2BE]"
          >
            {availableDrivers.map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
          <span className="text-xs text-[#64748B]">vs</span>
          <select
            aria-label="Select Driver B"
            value={driverB}
            onChange={(e) => setDriverB(e.target.value)}
            className="bg-[#080A0D] border border-[#F59E0B]/50 rounded px-2.5 py-1 text-xs font-mono-num text-[#F59E0B]"
          >
            {availableDrivers.map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
          <input
            aria-label="Lap number"
            type="number"
            min={1}
            max={80}
            value={lapNum}
            onChange={(e) => setLapNum(e.target.value)}
            placeholder="Fastest clean"
            className="w-28 bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num text-[#EDF2F7]"
          />
        </div>
      </div>

      {error && (
        <div className="apex-panel p-4 border-[#EF4444]/40 text-xs text-[#F87171]">{error}</div>
      )}
      {loading && <div className="apex-panel p-6 text-xs font-mono-num text-[#94A3B8]">Synchronizing car telemetry channels...</div>}
      {!loading && !error && availableDrivers.length === 0 && (
        <div className="apex-panel p-6 text-xs text-[#94A3B8]">
          {season != null && roundNumber != null
            ? `No race classification roster available for ${season} R${String(roundNumber).padStart(2, "0")}.`
            : "No races indexed yet. Select a telemetry-supported Grand Prix once data is loaded."}
        </div>
      )}
      {!loading && data && !data.supported && (
        <div className="apex-panel p-6 text-xs text-[#F59E0B]">
          {data.reason} Select a telemetry-supported Grand Prix (★) from the top context bar.
        </div>
      )}
      {!loading && data?.supported && (
        <div className="apex-panel p-3">
          <TelemetryTraces
            series={data.series}
            corners={data.corners}
            onSelectCorner={(c) => setSelectedCorner(c)}
          />
        </div>
      )}
    </div>
  );
};
