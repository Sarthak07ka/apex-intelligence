import React, { useEffect, useState } from "react";
import { apiGet } from "../api/client";
import { TelemetryTraces } from "../components/TelemetryTraces";
import { useApex } from "../state/ApexContext";

export const TelemetryCompare: React.FC = () => {
  const { season, roundNumber, setSelectedCorner } = useApex();
  const [availableDrivers, setAvailableDrivers] = useState<string[]>([]);
  const [driverA, setDriverA] = useState("VER");
  const [driverB, setDriverB] = useState("NOR");
  const [lapNum, setLapNum] = useState<string>("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!season) return;
    apiGet(`/races/${season}/${roundNumber}`)
      .then((res) => {
        const drvs = (res.race_results || []).map((r: any) => r.driver_code).filter(Boolean);
        setAvailableDrivers(drvs);
        if (drvs.length >= 2) {
          setDriverA(drvs[0]);
          setDriverB(drvs[1]);
        }
      })
      .catch(() => {});
  }, [season, roundNumber]);

  useEffect(() => {
    if (!season || !driverA || !driverB) return;
    setLoading(true);
    const ctrl = new AbortController();
    const q = new URLSearchParams();
    q.append("drivers", driverA);
    q.append("drivers", driverB);
    if (lapNum.trim()) q.append("lap_number", lapNum.trim());
    apiGet(`/races/${season}/${roundNumber}/telemetry/compare?${q.toString()}`, ctrl.signal)
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
    return () => ctrl.abort();
  }, [season, roundNumber, driverA, driverB, lapNum]);

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">DISTANCE-ALIGNED TELEMETRY ENGINE</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">
            Multi-Driver Telemetry Investigation ({season} R{String(roundNumber).padStart(2, "0")})
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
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
            value={driverB}
            onChange={(e) => setDriverB(e.target.value)}
            className="bg-[#080A0D] border border-[#F59E0B]/50 rounded px-2.5 py-1 text-xs font-mono-num text-[#F59E0B]"
          >
            {availableDrivers.map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
          <input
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

      {loading && <div className="apex-panel p-6 text-xs font-mono-num text-[#94A3B8]">Synchronizing car telemetry channels...</div>}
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
