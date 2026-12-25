import React, { useEffect, useRef, useState } from "react";
import { apiGet } from "../api/client";
import { InfoTooltip } from "../components/InfoTooltip";
import { TelemetryTraces } from "../components/TelemetryTraces";
import { useApex } from "../state/ApexContext";
import { getTeamColor } from "../utils/teamColors";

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

  const colorA = getTeamColor(undefined, driverA);
  const rawColorB = getTeamColor(undefined, driverB);
  const colorB = rawColorB === colorA ? "#FAFAFA" : rawColorB;

  return (
    <div className="space-y-4">
      <div className="bg-[#0F0F12] border border-[#26262E] rounded-md p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label text-[#A1A1AA]">DISTANCE-ALIGNED TELEMETRY ENGINE</span>
          <h1 className="text-base font-semibold text-[#FAFAFA] mt-0.5">
            Multi-Driver Telemetry Investigation{" "}
            <span className="font-mono-num text-[#A1A1AA] font-normal">
              {season != null && roundNumber != null
                ? `(${season} R${String(roundNumber).padStart(2, "0")})`
                : "(No race selected)"}
            </span>
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex items-center bg-[#09090B] border border-[#26262E] rounded overflow-hidden"
            style={{ borderLeftWidth: 3, borderLeftColor: colorA }}
          >
            <select
              aria-label="Select Driver A"
              value={driverA}
              onChange={(e) => setDriverA(e.target.value)}
              className="bg-transparent px-2.5 py-1.5 text-xs font-mono-num font-semibold text-[#FAFAFA] focus:outline-none"
            >
              {availableDrivers.map((d) => (
                <option key={d} value={d} className="bg-[#09090B] text-[#FAFAFA]">{d}</option>
              ))}
            </select>
          </div>
          <span className="text-[11px] font-mono-num uppercase text-[#71717A] px-0.5">vs</span>
          <div
            className="inline-flex items-center bg-[#09090B] border border-[#26262E] rounded overflow-hidden"
            style={{ borderLeftWidth: 3, borderLeftColor: colorB }}
          >
            <select
              aria-label="Select Driver B"
              value={driverB}
              onChange={(e) => setDriverB(e.target.value)}
              className="bg-transparent px-2.5 py-1.5 text-xs font-mono-num font-semibold text-[#FAFAFA] focus:outline-none"
            >
              {availableDrivers.map((d) => (
                <option key={d} value={d} className="bg-[#09090B] text-[#FAFAFA]">{d}</option>
              ))}
            </select>
          </div>
          <div className="inline-flex items-center gap-1.5">
            <input
              aria-label="Lap number"
              type="number"
              min={1}
              max={80}
              value={lapNum}
              onChange={(e) => setLapNum(e.target.value)}
              placeholder="Fastest clean"
              className="min-w-[130px] w-36 bg-[#09090B] border border-[#26262E] focus:border-[#E10600] focus:outline-none rounded px-2.5 py-1.5 text-xs font-mono-num text-[#FAFAFA] placeholder:text-[#71717A]"
            />
            <InfoTooltip
              title="Lap Selection"
              content="Leave blank to compare each driver's fastest clean (non-pit, representative) race lap automatically. Enter a lap number to inspect a specific lap head-to-head."
              side="bottom"
            />
          </div>
        </div>
      </div>

      {error && (
        <div className="bg-[#0F0F12] border border-[#E10600]/40 rounded-md p-4 text-xs text-[#FCA5A5]">{error}</div>
      )}
      {loading && (
        <div className="bg-[#0F0F12] border border-[#26262E] rounded-md p-6 text-xs font-mono-num text-[#A1A1AA]">
          Synchronizing car telemetry channels...
        </div>
      )}
      {!loading && !error && availableDrivers.length === 0 && (
        <div className="bg-[#0F0F12] border border-[#26262E] rounded-md p-6 text-xs text-[#A1A1AA]">
          {season != null && roundNumber != null
            ? `No race classification roster available for ${season} R${String(roundNumber).padStart(2, "0")}.`
            : "No races indexed yet. Select a telemetry-supported Grand Prix once data is loaded."}
        </div>
      )}
      {!loading && data && !data.supported && (
        <div className="bg-[#0F0F12] border border-[#F5C518]/35 rounded-md p-6 text-xs text-[#F5C518]">
          {data.reason} Select a telemetry-supported Grand Prix (★) from the top context bar.
        </div>
      )}
      {!loading && data?.supported && (
        <div className="bg-[#0F0F12] border border-[#26262E] rounded-md p-3">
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
