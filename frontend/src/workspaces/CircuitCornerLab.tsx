import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../api/client";
import { CircuitMapCanvas } from "../components/CircuitMapCanvas";
import {
  CornerOvertakeStudy,
  type CornerOvertakeStudyData,
} from "../components/CornerOvertakeStudy";
import { CornerWhatIf } from "../components/CornerWhatIf";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { useApex } from "../state/ApexContext";
import { getTeamColor } from "../utils/teamColors";

export const CircuitCornerLab: React.FC = () => {
  const { selectedCircuitId, setSelectedCircuitId, selectedCorner, setSelectedCorner, racesLoading } = useApex();
  const nav = useNavigate();
  const [circuits, setCircuits] = useState<any[]>([]);
  const [circuitsLoaded, setCircuitsLoaded] = useState(false);
  const [cfRaces, setCfRaces] = useState<Array<{ season: number; round_number: number; circuit_id: string }>>([]);
  const [detail, setDetail] = useState<any>(null);
  const [cornerDetail, setCornerDetail] = useState<any>(null);
  const [overtakeStudy, setOvertakeStudy] = useState<CornerOvertakeStudyData | null>(null);
  const [hoveredCorner, setHoveredCorner] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showHeat, setShowHeat] = useState(true);
  const [showNetwork, setShowNetwork] = useState(true);

  useEffect(() => {
    const ctrl = new AbortController();
    apiGet("/circuits", ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        const list = res.circuits || [];
        setCircuits(list);
        setCircuitsLoaded(true);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setError(e?.message || "Failed to load circuits");
          setCircuitsLoaded(true);
        }
      });
    apiGet<{ races?: Array<{ season: number; round_number: number; circuit_id: string }> }>(
      "/telemetry/counterfactual/races",
      ctrl.signal
    )
      .then((res) => {
        if (!ctrl.signal.aborted) setCfRaces(res.races || []);
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, []);

  useEffect(() => {
    if (racesLoading || !circuitsLoaded || circuits.some((c) => c.circuit_id === selectedCircuitId)) return;
    setSelectedCircuitId((circuits.find((c) => c.has_geometry) ?? circuits[0])?.circuit_id ?? "");
  }, [racesLoading, circuitsLoaded, circuits, selectedCircuitId, setSelectedCircuitId]);

  useEffect(() => {
    if (!circuitsLoaded || !selectedCircuitId || !circuits.some((c) => c.circuit_id === selectedCircuitId)) {
      setDetail(null);
      setCornerDetail(null);
      setOvertakeStudy(null);
      setHoveredCorner(null);
      return;
    }
    const ctrl = new AbortController();
    setDetail(null);
    setCornerDetail(null);
    setOvertakeStudy(null);
    setHoveredCorner(null);
    setError(null);
    apiGet(`/circuits/${encodeURIComponent(selectedCircuitId)}`, ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        setDetail(res);
        const corners = res.circuit?.corners || [];
        if (corners.length > 0) {
          setSelectedCorner(corners.some((c: any) => c.number === selectedCorner) ? selectedCorner : corners[0].number);
        } else {
          setSelectedCorner(null);
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") setError(e?.message || "Failed to load circuit details");
      });
    return () => ctrl.abort();
  }, [circuitsLoaded, circuits, selectedCircuitId]);

  useEffect(() => {
    if (!detail?.circuit?.circuit_id || !selectedCorner) {
      setCornerDetail(null);
      return;
    }
    const ctrl = new AbortController();
    setCornerDetail(null);
    apiGet(`/circuits/${encodeURIComponent(detail.circuit.circuit_id)}/corners/${selectedCorner}`, ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) setCornerDetail(data);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") setCornerDetail(null);
      });
    return () => ctrl.abort();
  }, [detail?.circuit?.circuit_id, selectedCorner]);

  const fp = detail?.fingerprint;
  const cornerStats: any[] = detail?.corner_stats || [];
  const activeCornerAgg = cornerStats.find((c) => c.corner_number === selectedCorner);
  const circuit = detail?.circuit;
  const reference = detail?.counterfactual_reference;
  const selectedGeometry = reference?.corners?.find((corner: { number: number }) => corner.number === selectedCorner);

  const overtakeCountsByCorner = useMemo(() => {
    if (!overtakeStudy?.corners?.length) return null;
    const map: Record<number, number | null> = {};
    for (const c of overtakeStudy.corners) {
      map[c.corner_number] = c.assigned_overtakes;
    }
    return map;
  }, [overtakeStudy]);

  return (
    <div className="space-y-4">
      <div className="apex-lab-heading apex-enter flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1>{detail?.circuit?.circuit_name || "Circuit analysis"}</h1>
          <p>Compare corner evidence, race incidents, and telemetry-derived performance.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 min-w-0 max-w-full">
          <select
            aria-label="Select circuit"
            value={selectedCircuitId}
            disabled={circuits.length === 0}
            onChange={(e) => setSelectedCircuitId(e.target.value)}
            className="max-w-full min-w-0 w-full sm:w-auto bg-[#09090B] border border-[#26262E] rounded px-2.5 py-1.5 text-xs text-[#FAFAFA] disabled:opacity-60 focus:border-[#E10600] outline-none"
          >
            {circuits.length === 0 && <option value="">No circuits available</option>}
            {circuits.map((c) => (
              <option key={c.circuit_id} value={c.circuit_id}>
                {c.circuit_name} ({c.corner_count} corners)
              </option>
            ))}
          </select>
          <InfoTooltip
            title="Speed Heatmap Overlay"
            content="Colors each track segment by telemetry speed percentiles (purple/fast straights down to red/slow braking zones)."
          >
            <button
              type="button"
              onClick={() => setShowHeat((v) => !v)}
              aria-pressed={showHeat}
              className={`px-2.5 py-1.5 rounded text-xs font-mono-num border transition-colors ${
                showHeat
                  ? "bg-[#E10600]/15 border-[#E10600]/60 text-[#FAFAFA]"
                  : "bg-[#141418] border-[#26262E] text-[#A1A1AA] hover:border-[#3F3F46]"
              }`}
            >
              Speed Heatmap
            </button>
          </InfoTooltip>
          <InfoTooltip
            title="Opportunity Network Overlay"
            content="Draws causal corner-to-corner links showing where setup exits turn into downstream overtake conversions."
          >
            <button
              type="button"
              onClick={() => setShowNetwork((v) => !v)}
              aria-pressed={showNetwork}
              className={`px-2.5 py-1.5 rounded text-xs font-mono-num border transition-colors ${
                showNetwork
                  ? "bg-[#00D67D]/15 border-[#00D67D]/50 text-[#00D67D]"
                  : "bg-[#141418] border-[#26262E] text-[#A1A1AA] hover:border-[#3F3F46]"
              }`}
            >
              Opportunity Network
            </button>
          </InfoTooltip>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#FF3333]/40 text-xs text-[#FF3333]">{error}</div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-7 space-y-4">
          <div className="apex-panel p-3 apex-enter apex-enter-next">
            <CircuitMapCanvas
              circuit={detail?.circuit || null}
              selectedCorner={selectedCorner}
              hoveredCorner={hoveredCorner}
              onSelectCorner={setSelectedCorner}
              opportunityEdges={detail?.encounter_edges || []}
              overtakeCountsByCorner={overtakeCountsByCorner}
              showSpeedHeat={showHeat}
              showNetwork={showNetwork}
              height={430}
            />
            <div className="mt-2 text-[11px] text-[#A1A1AA] flex flex-wrap items-center justify-between gap-2">
              <span>
                Click any numbered corner node (or hover a row below) to inspect physics, overtake density, and
                incidents.
              </span>
              <span className="font-mono-num text-[#71717A]">Source: {detail?.circuit?.source || "--"}</span>
            </div>
          </div>
        </div>

        {/* Corner Investigation Panel */}
        <div className="xl:col-span-5 space-y-4">
          <div className="apex-panel p-4 apex-enter apex-enter-next">
            <div className="flex items-center justify-between border-b border-[#26262E] pb-2.5 mb-3">
              <div>
                <MetricLabel
                  label="CORNER RESEARCH OBJECT"
                  title="Corner Research Object"
                  tip="Multi-lap aggregated kinematics, attributed overtakes, and stewarded incident counts anchored to the selected corner apex."
                />
                <h2 className="text-base font-semibold text-[#FAFAFA] mt-0.5">
                  Turn {selectedCorner ?? "--"} {cornerDetail?.corner_meta?.letter || ""}
                </h2>
              </div>
              {cornerDetail?.corner_meta && (
                <span className="font-mono-num text-xs text-[#A1A1AA]">
                  @{cornerDetail.corner_meta.distance_m?.toFixed(0)} m
                </span>
              )}
            </div>

            {activeCornerAgg ? (
              <div className="grid grid-cols-3 gap-2 mb-4">
                {[
                  {
                    l: "ENTRY P50",
                    tip: "Median telemetry speed approaching the corner braking zone (~100 m before apex).",
                    v: activeCornerAgg.entry_speed_p50
                      ? `${activeCornerAgg.entry_speed_p50.toFixed(0)} km/h`
                      : "--",
                  },
                  {
                    l: "APEX MIN",
                    tip: "Median minimum speed reached at the geometric apex across recorded laps.",
                    v: activeCornerAgg.min_speed_p50 ? `${activeCornerAgg.min_speed_p50.toFixed(0)} km/h` : "--",
                  },
                  {
                    l: "EXIT P50",
                    tip: "Median exit acceleration speed downstream of the apex toward the following straight.",
                    v: activeCornerAgg.exit_speed_p50 ? `${activeCornerAgg.exit_speed_p50.toFixed(0)} km/h` : "--",
                  },
                  {
                    l: "PEAK BRAKE",
                    tip: "Peak longitudinal deceleration measured in g across braking traversals at this corner.",
                    v: activeCornerAgg.braking_peak_g ? `${activeCornerAgg.braking_peak_g.toFixed(2)} g` : "--",
                  },
                  {
                    l: "PASSAGES",
                    tip: "Total telemetry corner traversals aggregated into these speed and braking quantiles.",
                    v: activeCornerAgg.passages ?? 0,
                  },
                  {
                    l: "GENUINE PASSES",
                    tip: "On-track green-flag overtakes attributed to this corner (excluding pit-lane and lap-1 anomalies).",
                    v: activeCornerAgg.genuine_overtakes ?? 0,
                  },
                ].map((m) => (
                  <div key={m.l} className="apex-well p-2">
                    <MetricLabel label={m.l} tip={m.tip} />
                    <div className="text-sm font-mono-num font-bold text-[#FAFAFA] mt-0.5">{m.v}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-xs text-[#A1A1AA] mb-3">
                Select a corner from a telemetry-processed circuit to view aggregated corner physics.
              </div>
            )}

            {/* Overtakes attributed to this corner */}
            <div className="mb-1.5">
              <MetricLabel
                label="ATTRIBUTED OVERTAKES (ORIGIN OR COMPLETION)"
                tip="Telemetry-verified passes that began building gap at this corner (Origin) or completed the pass here (Completion)."
              />
            </div>
            <div className="space-y-1.5 max-h-44 overflow-y-auto apex-scrollbar mb-3">
              {(cornerDetail?.overtakes || []).map((o: any) => {
                const stripe = getTeamColor(o.attacker_constructor_id, o.attacker);
                return (
                  <button
                    key={o.overtake_id}
                    type="button"
                    onClick={() => nav(`/autopsy/${encodeURIComponent(o.overtake_id)}`)}
                    style={{ borderLeft: `3px solid ${stripe}` }}
                    className="w-full text-left apex-well px-2.5 py-1.5 flex items-center justify-between text-xs hover:border-[#E10600]/60 transition-colors"
                  >
                    <span className="font-mono-num">
                      <strong className="text-[#FAFAFA]">{o.attacker}</strong>{" "}
                      <span className="text-[#00D67D]">&gt;</span>{" "}
                      <span className="text-[#A1A1AA]">{o.defender}</span>{" "}
                      <span className="text-[#71717A]">
                        ({o.season} R{o.round_number} L{o.lap_number})
                      </span>
                    </span>
                    <span className="font-mono-num text-[11px] text-[#A1A1AA]">
                      Orig T{o.origin_corner ?? "?"} → T{o.completion_corner ?? "?"}
                    </span>
                  </button>
                );
              })}
              {(cornerDetail?.overtakes || []).length === 0 && (
                <div className="text-xs text-[#71717A]">No telemetry-verified passes attributed to this corner yet.</div>
              )}
            </div>

            {/* Opportunity Creation Network Table */}
            <div className="mb-1.5">
              <MetricLabel
                label="CROSS-CORNER OPPORTUNITY ATTRIBUTION EDGES"
                tip="Shows how often a close battle emerging from an origin corner converts into a completed pass at a downstream corner."
              />
            </div>
            <div className="space-y-1 max-h-32 overflow-y-auto apex-scrollbar mb-3">
              {(detail?.encounter_edges || []).slice(0, 6).map((e: any, idx: number) => (
                <div key={idx} className="apex-well px-2.5 py-1 flex items-center justify-between text-xs font-mono-num">
                  <span>
                    Origin <strong className="text-[#00D67D]">T{e.origin_corner}</strong> → Conversion{" "}
                    <strong className="text-[#2D9CDB]">T{e.conversion_corner}</strong>
                  </span>
                  <span className="text-[#A1A1AA]">
                    {e.converted_count}/{e.total_encounters} conv
                  </span>
                </div>
              ))}
            </div>

            {/* Seasonal Corner Trend & Incidents */}
            {(cornerDetail?.seasonal_metrics || []).length > 0 && (
              <>
                <div className="mb-1.5">
                  <MetricLabel
                    label="SEASONAL CORNER TREND"
                    tip="Year-by-year median apex/exit speeds and genuine overtake counts recorded at this corner."
                  />
                </div>
                <div className="space-y-1 max-h-32 overflow-y-auto apex-scrollbar mb-3">
                  {cornerDetail.seasonal_metrics.map((sm: any) => (
                    <div
                      key={`${sm.season}-${sm.round_number}`}
                      className="apex-well px-2.5 py-1 flex items-center justify-between text-[11px] font-mono-num"
                    >
                      <span className="text-[#FAFAFA]">
                        {sm.season} {sm.race_name}
                      </span>
                      <span className="text-[#A1A1AA]">
                        Min {sm.min_speed_p50?.toFixed(0) ?? "--"} · Exit {sm.exit_speed_p50?.toFixed(0) ?? "--"} km/h ·{" "}
                        {sm.genuine_overtakes_count} passes
                      </span>
                    </div>
                  ))}
                </div>
              </>
            )}

            {(cornerDetail?.incidents || []).length > 0 && (
              <>
                <div className="mb-1.5">
                  <MetricLabel
                    label="RECORDED CORNER INCIDENTS"
                    className="text-[#FF3333]"
                    tip="Race-control flagged incidents, offs, or retirements matched to this corner distance."
                  />
                </div>
                <div className="space-y-1 max-h-28 overflow-y-auto apex-scrollbar">
                  {cornerDetail.incidents.map((inc: any) => (
                    <div key={inc.incident_id} className="apex-well px-2.5 py-1 text-[11px] text-[#A1A1AA]">
                      <span className="font-mono-num text-[#FF3333] mr-1.5">
                        {inc.season} L{inc.lap_number ?? "?"} {inc.driver_code}
                      </span>
                      {inc.incident_type}
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Balanced full-width evidence & counterfactual row */}
      {(() => {
        const cfMatch = cfRaces.find((r) => r.circuit_id === circuit?.circuit_id) ?? null;
        const cfSeason = cfMatch?.season ?? reference?.season ?? 2022;
        const cfRound = cfMatch?.round_number ?? reference?.round_number ?? 10;
        const cornerList = circuit?.corners || [];
        const activeGeom = selectedGeometry ?? cornerList[0] ?? null;
        const refLen = reference?.length_m || circuit?.length_m || 0;
        const showWhatIf =
          Boolean(cfMatch) &&
          activeGeom &&
          Number.isFinite(activeGeom.distance_m) &&
          activeGeom.distance_m >= 0 &&
          refLen > 0 &&
          activeGeom.distance_m < refLen;

        return (
          <>
            {detail?.circuit && (
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
                <div className={showWhatIf ? "xl:col-span-7 apex-enter apex-enter-last" : "xl:col-span-12 apex-enter apex-enter-last"}>
                  <CornerOvertakeStudy
                    key={`${detail.circuit.circuit_id}-${cfMatch?.season ?? "all"}`}
                    circuitId={detail.circuit.circuit_id}
                    defaultSeason={cfMatch?.season}
                    seasons={Array.from(
                      new Set<number>((detail.historical_races ?? []).map((race: { season: number }) => race.season))
                    )}
                    selectedCorner={selectedCorner}
                    onSelect={setSelectedCorner}
                    onHoverCorner={setHoveredCorner}
                    onStudyLoaded={setOvertakeStudy}
                  />
                </div>
                {showWhatIf && (
                  <div className="xl:col-span-5 apex-enter apex-enter-4">
                    <CornerWhatIf
                      key={`${circuit.circuit_id}-${cfSeason}-${cfRound}-${activeGeom.number}`}
                      number={activeGeom.number}
                      distance={activeGeom.distance_m}
                      length={refLen}
                      season={cfSeason}
                      roundNumber={cfRound}
                      circuitId={circuit.circuit_id}
                      circuitName={circuit.circuit_name}
                    />
                  </div>
                )}
              </div>
            )}

            {fp?.supported && (
              <div className="apex-panel p-4 apex-enter apex-enter-4">
                <div className="mb-3">
                  <MetricLabel
                    label="CIRCUIT PERFORMANCE FINGERPRINT"
                    title="Circuit Performance Fingerprint"
                    tip="Normalized 0–100% engineering profile summarizing braking severity, high-speed aerodynamic demand, traction zones, and overtake difficulty."
                  />
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {Object.entries(fp.dimensions || {}).map(([k, v]: [string, any]) => {
                    const ratio = Math.max(0, Math.min(1, Number(v)));
                    const barColor =
                      ratio >= 0.72
                        ? "#E10600"
                        : ratio >= 0.5
                          ? "#C084FC"
                          : ratio >= 0.3
                            ? "#2D9CDB"
                            : "#00D67D";
                    return (
                      <div key={k} className="apex-well p-2.5">
                        <div className="text-[10px] text-[#71717A] uppercase font-mono-num">{k.replace(/_/g, " ")}</div>
                        <div className="text-sm font-mono-num font-bold text-[#FAFAFA] mt-0.5">
                          {(ratio * 100).toFixed(1)}%
                        </div>
                        <div className="h-1.5 bg-[#26262E] rounded mt-1.5 overflow-hidden">
                          <div
                            className="h-full origin-left apex-bar-sweep"
                            style={{ width: `${(ratio * 100).toFixed(1)}%`, backgroundColor: barColor }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        );
      })()}
    </div>
  );
};
