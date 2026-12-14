import React, { useEffect, useRef, useState } from "react";
import { Pause, Play, SkipBack, SkipForward } from "lucide-react";
import { apiGet } from "../api/client";
import { CircuitMapCanvas } from "../components/CircuitMapCanvas";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export const RaceReplayStudio: React.FC = () => {
  const { season, roundNumber, selectedDriver, setSelectedDriver } = useApex();
  const [timeline, setTimeline] = useState<any>(null);
  const [frames, setFrames] = useState<any[]>([]);
  const [frameIdx, setFrameIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);
  const [chunkStart, setChunkStart] = useState(0);
  const [loading, setLoading] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!season) return;
    setPlaying(false);
    setLoading(true);
    const ctrl = new AbortController();
    apiGet(`/races/${season}/${roundNumber}`, ctrl.signal)
      .then((res) => {
        setTimeline(res);
        // Start directly at active green-flag racing (min_time + 220s or before first genuine pass)
        const firstOv = (res.overtakes || []).find((o: any) => o.is_genuine_on_track && o.event_time_s > 120);
        const startAt = firstOv ? Math.max(0, firstOv.event_time_s - 25) : Math.max(0, (res.min_time_s || 0) + 210);
        setChunkStart(startAt);
        return apiGet(`/races/${season}/${roundNumber}/replay?start_s=${startAt}&end_s=${startAt + 420}&step_s=1.0`, ctrl.signal);
      })
      .then((rep) => {
        setFrames(rep.frames || []);
        setFrameIdx(0);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
    return () => ctrl.abort();
  }, [season, roundNumber]);

  const loadWindow = (startS: number) => {
    if (!season) return;
    setPlaying(false);
    setLoading(true);
    apiGet(`/races/${season}/${roundNumber}/replay?start_s=${Math.max(0, startS)}&end_s=${Math.max(0, startS) + 420}&step_s=1.0`)
      .then((rep) => {
        setChunkStart(Math.max(0, startS));
        setFrames(rep.frames || []);
        setFrameIdx(0);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (!playing || frames.length === 0) return;
    timerRef.current = window.setInterval(() => {
      setFrameIdx((idx) => {
        if (idx + 1 >= frames.length) {
          setPlaying(false);
          return idx;
        }
        return idx + 1;
      });
    }, Math.max(80, 1000 / speed));
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [playing, speed, frames.length]);

  const curFrame = frames[frameIdx] || { t: chunkStart, cars: [] };
  const cars = curFrame.cars || [];

  return (
    <div className="space-y-4">
      {/* Control Bar */}
      <div className="apex-panel p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">FULL-RACE RECONSTRUCTION & REPLAY</span>
          <h1 className="text-sm font-semibold text-[#EDF2F7]">
            {timeline?.race?.season} {timeline?.race?.race_name || `Round ${roundNumber}`}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => loadWindow(Math.max(timeline?.min_time_s || 0, chunkStart - 360))}
            className="p-1.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
            title="Previous 6 min window"
          >
            <SkipBack className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => setPlaying((p) => !p)}
            disabled={frames.length === 0}
            className="px-3 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/40 text-[#00D2BE] text-xs font-mono-num font-semibold inline-flex items-center gap-1.5"
          >
            {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            {playing ? "PAUSE" : "PLAY"}
          </button>
          <button
            onClick={() => loadWindow(chunkStart + 360)}
            className="p-1.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
            title="Next 6 min window"
          >
            <SkipForward className="w-3.5 h-3.5" />
          </button>

          <div className="flex items-center bg-[#080A0D] border border-[#1E2631] rounded p-0.5 font-mono-num text-[11px]">
            {[1, 4, 10, 20].map((sp) => (
              <button
                key={sp}
                onClick={() => setSpeed(sp)}
                className={`px-2 py-0.5 rounded ${speed === sp ? "bg-[#00D2BE]/20 text-[#00D2BE]" : "text-[#64748B]"}`}
              >
                {sp}x
              </button>
            ))}
          </div>

          <span className="font-mono-num text-xs text-[#94A3B8] ml-1">
            t = {curFrame.t?.toFixed(1)}s {loading ? "(loading...)" : ""}
          </span>
        </div>
      </div>

      {/* Scrubber & Event Jump Strip */}
      <div className="apex-panel p-3 space-y-2">
        <input
          type="range"
          min={0}
          max={Math.max(0, frames.length - 1)}
          value={frameIdx}
          onChange={(e) => setFrameIdx(Number(e.target.value))}
          className="w-full accent-[#00D2BE]"
        />
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="apex-label mr-1">JUMP TO GENUINE PASS:</span>
          {(timeline?.overtakes || [])
            .filter((o: any) => o.is_genuine_on_track && o.event_time_s !== null)
            .slice(0, 8)
            .map((o: any) => (
              <button
                key={o.overtake_id}
                onClick={() => {
                  setSelectedDriver(o.attacker);
                  loadWindow(Math.max(0, o.event_time_s - 45));
                }}
                className="px-2 py-0.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#10B981] text-[10px] font-mono-num text-[#EDF2F7]"
              >
                L{o.lap_number} {o.attacker}&gt;{o.defender}
              </button>
            ))}
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Timing Tower */}
        <div className="xl:col-span-5 apex-panel overflow-hidden">
          <div className="px-3 py-2 border-b border-[#1E2631] flex items-center justify-between">
            <span className="apex-label">SYNCHRONISED TIMING TOWER</span>
            <span className="text-[10px] font-mono-num text-[#64748B]">Click row to focus car</span>
          </div>
          <div className="max-h-[450px] overflow-y-auto apex-scrollbar">
            <table className="w-full text-xs">
              <thead className="bg-[#080A0D] text-[10px] font-mono-num text-[#64748B] uppercase">
                <tr>
                  <th className="px-2.5 py-1.5 text-left">P</th>
                  <th className="px-2.5 py-1.5 text-left">DRV</th>
                  <th className="px-2.5 py-1.5 text-right">LAP</th>
                  <th className="px-2.5 py-1.5 text-right">INT</th>
                  <th className="px-2.5 py-1.5 text-left">TYRE</th>
                  <th className="px-2.5 py-1.5 text-right">SPD</th>
                  <th className="px-2.5 py-1.5 text-right">PROV</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2631]/60 font-mono-num">
                {cars.map((c: any) => (
                  <tr
                    key={c.d}
                    onClick={() => setSelectedDriver(c.d)}
                    className={`cursor-pointer hover:bg-[#141920] ${
                      selectedDriver === c.d ? "bg-[#00D2BE]/10" : ""
                    }`}
                  >
                    <td className="px-2.5 py-1.5 text-[#94A3B8]">{c.p ?? "--"}</td>
                    <td className="px-2.5 py-1.5 font-semibold text-[#EDF2F7]">{c.d}</td>
                    <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">{c.l ?? "--"}</td>
                    <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">
                      {c.int !== null && c.int !== undefined ? `+${c.int.toFixed(2)}` : "--"}
                    </td>
                    <td className="px-2.5 py-1.5">
                      <TyrePill compound={c.comp} age={c.age} />
                    </td>
                    <td className="px-2.5 py-1.5 text-right text-[#00D2BE]">
                      {c.spd !== null && c.spd !== undefined ? `${c.spd.toFixed(0)}` : "--"}
                    </td>
                    <td className="px-2.5 py-1.5 text-right">
                      <StatusBadge status={c.prov === "observed" ? "OBSERVED" : c.prov === "interpolated" ? "INTERPOLATED" : "UNAVAILABLE"} label={c.prov?.slice(0, 3).toUpperCase()} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Circuit Map & Race Control */}
        <div className="xl:col-span-7 space-y-4">
          <div className="apex-panel p-3">
            <CircuitMapCanvas
              circuit={timeline?.circuit || null}
              cars={cars.map((c: any) => ({
                driver_code: c.d,
                x: c.x,
                y: c.y,
                position: c.p,
                compound: c.comp,
                speed_kmh: c.spd,
                provenance: c.prov,
              }))}
              highlightDrivers={[selectedDriver]}
              showSpeedHeat={false}
              showNetwork={false}
              height={360}
            />
          </div>

          <div className="apex-panel p-3">
            <div className="apex-label mb-1.5">FIA RACE CONTROL TIMELINE</div>
            <div className="max-h-28 overflow-y-auto apex-scrollbar space-y-1">
              {(timeline?.race_control || []).slice(0, 12).map((rc: any, i: number) => (
                <div key={i} className="text-[11px] font-mono-num flex items-start gap-2 text-[#94A3B8]">
                  <span className="text-[#64748B] shrink-0">L{rc.lap_number ?? "--"}</span>
                  <span className="text-[#F59E0B] shrink-0">{rc.flag || rc.category}</span>
                  <span className="text-[#EDF2F7]">{rc.message}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
