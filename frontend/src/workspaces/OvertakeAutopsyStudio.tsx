import React, { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Play } from "lucide-react";
import { apiGet } from "../api/client";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import type { OvertakeRecord } from "../types/apex";

export const OvertakeAutopsyStudio: React.FC = () => {
  const { overtakeId } = useParams<{ overtakeId?: string }>();
  const { season, roundNumber, selectRace } = useApex();
  const nav = useNavigate();
  const [overtakes, setOvertakes] = useState<OvertakeRecord[]>([]);
  const [genuineOnly, setGenuineOnly] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(overtakeId || null);
  const [autopsy, setAutopsy] = useState<any>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autopsyError, setAutopsyError] = useState<string | null>(null);
  const [listRetry, setListRetry] = useState(0);
  const [autopsyRetry, setAutopsyRetry] = useState(0);
  const syncedDeepLinkRef = useRef<string | null>(null);
  const contextRef = useRef({ season, roundNumber, genuineOnly });
  contextRef.current = { season, roundNumber, genuineOnly };

  useEffect(() => {
    if (overtakeId) setSelectedId(overtakeId);
  }, [overtakeId]);

  useEffect(() => {
    setOvertakes([]);
    if (!overtakeId) {
      setSelectedId(null);
      setAutopsy(null);
    }
    if (season == null || roundNumber == null) {
      setLoadingList(false);
      return;
    }
    const ctrl = new AbortController();
    setLoadingList(true);
    setError(null);
    apiGet(`/overtakes?season=${season}&round_number=${roundNumber}&genuine_only=${genuineOnly}&limit=120`, ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        const list: OvertakeRecord[] = res.overtakes || [];
        setOvertakes(list);
        setSelectedId((prev) => {
          if (overtakeId && prev === overtakeId) return prev;
          if (prev && list.some((o) => o.overtake_id === prev)) return prev;
          return list.length > 0 ? list[0].overtake_id : null;
        });
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setOvertakes([]);
          setError(e?.message || "Failed to load overtakes");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingList(false);
      });
    return () => ctrl.abort();
  }, [season, roundNumber, genuineOnly, overtakeId, listRetry]);

  useEffect(() => {
    setAutopsy(null);
    setAutopsyError(null);
    if (!selectedId) return;
    const ctrl = new AbortController();
    apiGet(`/overtakes/${encodeURIComponent(selectedId)}/autopsy`, ctrl.signal)
      .then((result) => {
        if (ctrl.signal.aborted) return;
        setAutopsy(result);
        const rec = result?.overtake;
        if (overtakeId && rec?.overtake_id === overtakeId && syncedDeepLinkRef.current !== overtakeId) {
          syncedDeepLinkRef.current = overtakeId;
          const cur = contextRef.current;
          if (rec.season != null && rec.round_number != null && (rec.season !== cur.season || rec.round_number !== cur.roundNumber)) {
            selectRace(rec.season, rec.round_number, rec.circuit_id);
          }
          if (rec.is_genuine_on_track === false && cur.genuineOnly) {
            setGenuineOnly(false);
          }
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setAutopsy(null);
          setAutopsyError(e?.message || "Failed to load overtake autopsy");
        }
      });
    return () => ctrl.abort();
  }, [selectedId, autopsyRetry, overtakeId, selectRace]);

  const ov = autopsy?.overtake;
  const aut = ov?.autopsy || {};
  const tel: any[] = autopsy?.telemetry || [];

  const handleSelectOvertake = (id: string) => {
    syncedDeepLinkRef.current = id;
    setSelectedId(id);
    nav(`/autopsy/${encodeURIComponent(id)}`);
  };

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">FORENSIC POSITION-EXCHANGE INVESTIGATION</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">Overtake Autopsy Studio</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setGenuineOnly(true)}
            className={`px-2.5 py-1 rounded text-xs border ${
              genuineOnly ? "bg-[#10B981]/15 border-[#10B981]/40 text-[#10B981]" : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"
            }`}
          >
            Genuine On-Track Only
          </button>
          <button
            type="button"
            onClick={() => setGenuineOnly(false)}
            className={`px-2.5 py-1 rounded text-xs border ${
              !genuineOnly ? "bg-[#F59E0B]/15 border-[#F59E0B]/40 text-[#F59E0B]" : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"
            }`}
          >
            Include Pit / L1 / SC Swaps
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="apex-panel p-3 border-[#EF4444]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#F87171]">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setListRetry((n) => n + 1)}
            className="px-2.5 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
          >
            Retry
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Overtakes Event List */}
        <div className="xl:col-span-5 apex-panel overflow-hidden">
          <div className="px-3 py-2 border-b border-[#1E2631] flex items-center justify-between">
            <span className="apex-label">CLASSIFIED EVENTS ({overtakes.length}){loadingList ? " · LOADING..." : ""}</span>
          </div>
          <div className="max-h-[540px] overflow-y-auto apex-scrollbar divide-y divide-[#1E2631]/60">
            {overtakes.map((o) => (
              <button
                key={o.overtake_id}
                type="button"
                onClick={() => handleSelectOvertake(o.overtake_id)}
                className={`w-full text-left px-3 py-2.5 hover:bg-[#141920] transition-colors ${
                  selectedId === o.overtake_id ? "bg-[#00D2BE]/10 border-l-2 border-l-[#00D2BE]" : ""
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono-num text-xs font-semibold">
                    <span className="text-[#00D2BE]">{o.attacker}</span>
                    <span className="text-[#64748B] mx-1">&gt;</span>
                    <span className="text-[#EDF2F7]">{o.defender}</span>
                    <span className="text-[#64748B] ml-2">P{o.new_position}</span>
                  </span>
                  <StatusBadge status={o.is_genuine_on_track ? "VALIDATED" : "RESEARCH_ONLY"} label={o.event_class} />
                </div>
                <div className="flex items-center justify-between mt-1 text-[11px] font-mono-num text-[#94A3B8]">
                  <span>Lap {o.lap_number} · Corner {o.completion_corner ?? "--"}</span>
                  <span>
                    Conf{" "}
                    {o.confidence != null && Number.isFinite(Number(o.confidence))
                      ? `${(Number(o.confidence) * 100).toFixed(0)}%`
                      : "--"}
                  </span>
                </div>
              </button>
            ))}
            {overtakes.length === 0 && (
              <div className="p-6 text-xs text-[#94A3B8] text-center">
                No classified overtakes found for {season} R{roundNumber}. Try another telemetry-supported race.
              </div>
            )}
          </div>
        </div>

        {/* Forensic Autopsy Detail */}
        <div className="xl:col-span-7 space-y-4">
          {autopsyError && (
            <div role="alert" className="apex-panel p-3 border-[#EF4444]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#F87171]">
              <span>{autopsyError}</span>
              <button
                type="button"
                onClick={() => setAutopsyRetry((n) => n + 1)}
                className="px-2.5 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
              >
                Retry
              </button>
            </div>
          )}
          {ov ? (
            <>
              <div className="apex-panel p-4 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1E2631] pb-3">
                  <div>
                    <div className="font-mono-num text-[11px] text-[#00D2BE]">{ov.overtake_id}</div>
                    <h2 className="text-lg font-semibold text-[#EDF2F7]">
                      {ov.attacker} overtakes {ov.defender} for P{ov.new_position} (Lap {ov.lap_number})
                    </h2>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      status={ov.is_genuine_on_track ? "OBSERVED" : "INTERPOLATED"}
                      label={`${ov.event_class} · ${
                        ov.confidence != null && Number.isFinite(Number(ov.confidence))
                          ? `${(Number(ov.confidence) * 100).toFixed(0)}%`
                          : "--"
                      }`}
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (ov.season != null && ov.round_number != null) {
                          selectRace(ov.season, ov.round_number, ov.circuit_id);
                        }
                        nav("/replay");
                      }}
                      className="px-2 py-0.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[11px] font-mono-num inline-flex items-center gap-1"
                    >
                      <Play className="w-2.5 h-2.5 text-[#00D2BE]" /> Replay
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  <div className="apex-well p-2.5">
                    <div className="apex-label">ORIGIN → COMPLETION</div>
                    <div className="text-sm font-mono-num font-bold text-[#10B981] mt-0.5">
                      T{ov.origin_corner ?? "?"} → T{ov.completion_corner ?? "?"}
                    </div>
                  </div>
                  <div className="apex-well p-2.5">
                    <div className="apex-label">SPEED DELTA</div>
                    <div className="text-sm font-mono-num font-bold text-[#00D2BE] mt-0.5">
                      {ov.speed_delta_kmh != null ? `${ov.speed_delta_kmh > 0 ? "+" : ""}${ov.speed_delta_kmh} km/h` : "--"}
                    </div>
                  </div>
                  <div className="apex-well p-2.5">
                    <div className="apex-label">TYRE MATCHUP</div>
                    <div className="flex items-center gap-1 mt-1">
                      <TyrePill compound={ov.attacker_compound} />
                      <span className="text-[10px] text-[#64748B]">vs</span>
                      <TyrePill compound={ov.defender_compound} />
                    </div>
                  </div>
                  <div className="apex-well p-2.5">
                    <div className="apex-label">ASSIST / AGE DELTA</div>
                    <div className="text-sm font-mono-num font-bold text-[#EDF2F7] mt-0.5">
                      {ov.drs_or_assist ? "ASSIST ON" : "NO ASSIST"} · {ov.tyre_age_delta >= 0 ? `+${ov.tyre_age_delta}` : ov.tyre_age_delta}L
                    </div>
                  </div>
                </div>

                {/* Causal Evidence Chain */}
                <div>
                  <div className="apex-label mb-2">STRUCTURED EVIDENCE CHAIN</div>
                  <div className="space-y-2">
                    {(aut.stages || []).map((st: any, i: number) => (
                      <div key={i} className="apex-well p-3 flex items-start gap-3">
                        <div className="px-2 py-0.5 rounded bg-[#00D2BE]/15 text-[#00D2BE] font-mono-num text-[10px] font-semibold shrink-0">
                          {st.stage}
                        </div>
                        <div className="text-xs text-[#EDF2F7]">
                          {st.corner && <span className="font-mono-num text-[#10B981] mr-2">[T{st.corner}]</span>}
                          {st.detail}
                        </div>
                      </div>
                    ))}
                    {aut.classification_reason && (
                      <div className="apex-well p-3 text-xs text-[#F59E0B]">{aut.classification_reason}</div>
                    )}
                  </div>
                </div>

                {/* Alternative Explanations */}
                {aut.alternative_explanations && (
                  <div className="apex-well p-3 border-[#F59E0B]/30">
                    <div className="apex-label text-[#F59E0B] mb-1">ALTERNATIVE HYPOTHESES & LIMITATIONS</div>
                    <ul className="list-disc pl-4 text-xs text-[#94A3B8] space-y-0.5">
                      {aut.alternative_explanations.map((ax: string, i: number) => (
                        <li key={i}>{ax}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              {/* Telemetry Speed Comparison SVG */}
              {tel.length >= 2 && (() => {
                const allTimes = tel.flatMap((x) => x.session_time_s || []).filter((v) => typeof v === "number" && Number.isFinite(v));
                if (allTimes.length < 2) return null;
                const tMin = Math.min(...allTimes);
                const tMax = Math.max(...allTimes);
                return (
                  <div className="apex-panel p-4">
                    <div className="apex-label mb-2">PASS WINDOW SPEED TRACE (LAPS {Math.max(1, ov.lap_number - 1)}–{ov.lap_number})</div>
                    <svg viewBox="0 0 700 170" className="w-full h-auto">
                      {tel.map((tr, idx) => {
                        const tArr: Array<number | null> = tr.session_time_s || [];
                        const sArr: Array<number | null> = tr.speed_kmh || [];
                        const col = idx === 0 ? "#00D2BE" : "#F59E0B";
                        const segs: string[] = [];
                        let inSeg = false;
                        for (let i = 0; i < Math.min(tArr.length, sArr.length); i++) {
                          const t = tArr[i];
                          const s = sArr[i];
                          if (t == null || s == null || !Number.isFinite(t) || !Number.isFinite(s)) {
                            inSeg = false;
                            continue;
                          }
                          const x = 35 + ((t - tMin) / (tMax - tMin || 1)) * 650;
                          const y = 150 - (s / 350) * 130;
                          segs.push(`${inSeg ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`);
                          inSeg = true;
                        }
                        if (segs.length === 0) return null;
                        return <path key={tr.driver_code} fill="none" stroke={col} strokeWidth="1.6" d={segs.join(" ")} />;
                      })}
                    </svg>
                    <div className="flex gap-4 text-[11px] font-mono-num mt-1">
                      {tel.map((tr, i) => (
                        <span key={tr.driver_code} style={{ color: i === 0 ? "#00D2BE" : "#F59E0B" }}>
                          ● {tr.driver_code}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              })()}
            </>
          ) : (
            <div className="apex-panel p-8 text-center text-xs text-[#94A3B8]">
              Select an overtaking event from the left panel to inspect its full forensic autopsy.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
