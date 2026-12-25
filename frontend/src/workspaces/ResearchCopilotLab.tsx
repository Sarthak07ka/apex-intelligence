import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Send } from "lucide-react";
import { apiGet, apiPost } from "../api/client";
import { EvidenceGraphView } from "../components/EvidenceGraphView";
import { InfoTooltip } from "../components/InfoTooltip";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import type { ResearchFinding } from "../types/apex";
import { getTeamColor } from "../utils/teamColors";

const DICT_KEY_LABELS: Record<string, string> = {
  INTERRUPTED_PIT: "pit-interrupted",
  RACE_END_OR_DNF: "race-end/DNF",
  SAFETY_CAR: "Safety Car",
  RED_FLAG: "red flag",
  VSC: "VSC",
  GENUINE_ON_TRACK: "on-track",
  DEFENDED: "defended",
  CONVERTED: "converted",
  CENSORED: "censored",
};

/** Converts raw Python dict literals inside backend strings (e.g. `{'INTERRUPTED_PIT': 1009, 'RACE_END_OR_DNF': 264}`) into readable English. */
function formatHumanText(raw?: string | null): string {
  if (!raw) return "";
  return raw.replace(/\{[^{}]*['"][A-Z0-9_]+['"]\s*:\s*\d+[^{}]*\}/g, (match) => {
    const pairs: string[] = [];
    const entryRe = /['"]([A-Z0-9_]+)['"]\s*:\s*(\d+)/g;
    let m: RegExpExecArray | null;
    while ((m = entryRe.exec(match)) !== null) {
      const key = m[1];
      const num = Number(m[2]).toLocaleString();
      const label = DICT_KEY_LABELS[key] || key.toLowerCase().replace(/_/g, " ");
      pairs.push(`${num} ${label}`);
    }
    return pairs.length > 0 ? pairs.join(", ") : match;
  });
}

function badgeTooltip(status?: string | null): { title: string; content: string } {
  const s = (status || "").toUpperCase();
  if (s === "VALIDATED") {
    return {
      title: "VALIDATED Finding",
      content:
        "Passed statistical significance testing (p < 0.05) with cluster-robust uncertainty intervals and reproducible code command across indexed races.",
    };
  }
  if (s === "PRELIMINARY" || s === "RESEARCH_ONLY") {
    return {
      title: "PRELIMINARY Finding",
      content:
        "Exploratory evidence with smaller sample size or pending full cross-season replication. Treat as directional rather than definitive.",
    };
  }
  return {
    title: "Inconclusive / Negative",
    content:
      "Insufficient evidence to reject the null hypothesis after accounting for race-level clustering and sample uncertainty.",
  };
}

export const ResearchCopilotLab: React.FC = () => {
  const { season, roundNumber, selectedDriver, selectedCircuitId } = useApex();
  const [findings, setFindings] = useState<ResearchFinding[]>([]);
  const [findingsError, setFindingsError] = useState<string | null>(null);
  const [findingsRetry, setFindingsRetry] = useState(0);
  const [selectedFinding, setSelectedFinding] = useState<ResearchFinding | null>(null);
  const [graph, setGraph] = useState<any>(null);
  const [graphError, setGraphError] = useState<string | null>(null);
  const [graphRetry, setGraphRetry] = useState(0);

  // Copilot
  const [question, setQuestion] = useState("Compare VER defensive effectiveness and overtake evidence");
  const [copilotRes, setCopilotRes] = useState<any>(null);
  const [copilotErr, setCopilotErr] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);

  // Custom Query Builder
  const [qDataset, setQDataset] = useState<"encounters" | "overtakes" | "incidents">("encounters");
  const [qDriver, setQDriver] = useState("");
  const [qResult, setQResult] = useState<any>(null);
  const [qLoading, setQLoading] = useState(false);
  const [qErr, setQErr] = useState<string | null>(null);
  const copilotCtrlRef = useRef<AbortController | null>(null);
  const queryCtrlRef = useRef<AbortController | null>(null);
  const nav = useNavigate();

  useEffect(() => {
    return () => {
      copilotCtrlRef.current?.abort();
      queryCtrlRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    setFindingsError(null);
    apiGet("/research/findings", ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        const list = (res.findings || [])
          .slice()
          .sort((a: ResearchFinding, b: ResearchFinding) => a.finding_id.localeCompare(b.finding_id));
        setFindings(list);
        if (list.length > 0) setSelectedFinding(list[0]);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setFindingsError(e?.message || "Failed to load research findings");
        }
      });
    return () => ctrl.abort();
  }, [findingsRetry]);

  useEffect(() => {
    if (!selectedFinding) {
      setGraph(null);
      setGraphError(null);
      return;
    }
    const ctrl = new AbortController();
    setGraphError(null);
    apiGet(`/research/findings/${encodeURIComponent(selectedFinding.finding_id)}/graph`, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) setGraph(res);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setGraph(null);
          setGraphError(e?.message || "Failed to load evidence graph");
        }
      });
    return () => ctrl.abort();
  }, [selectedFinding?.finding_id, graphRetry]);

  const askCopilot = () => {
    if (!question.trim()) return;
    copilotCtrlRef.current?.abort();
    const ctrl = new AbortController();
    copilotCtrlRef.current = ctrl;
    setAsking(true);
    setCopilotErr(null);
    apiPost(
      "/research/copilot",
      {
        question: question.trim(),
        context: {
          ...(season != null ? { season } : {}),
          ...(roundNumber != null ? { round_number: roundNumber } : {}),
          ...(selectedDriver ? { driver_code: selectedDriver } : {}),
          ...(selectedCircuitId ? { circuit_id: selectedCircuitId } : {}),
        },
      },
      ctrl.signal
    )
      .then((res) => {
        if (!ctrl.signal.aborted) setCopilotRes(res);
      })
      .catch((e) => {
        if (e?.name !== "AbortError" && !ctrl.signal.aborted) {
          setCopilotRes(null);
          setCopilotErr(e?.message || "Copilot request failed");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setAsking(false);
      });
  };

  const runCustomQuery = () => {
    queryCtrlRef.current?.abort();
    const ctrl = new AbortController();
    queryCtrlRef.current = ctrl;
    setQLoading(true);
    setQErr(null);
    apiPost(
      "/research/query",
      {
        dataset: qDataset,
        season: season ?? null,
        driver: qDriver.trim().toUpperCase() || null,
        limit: 50,
      },
      ctrl.signal
    )
      .then((res) => {
        if (!ctrl.signal.aborted) setQResult(res);
      })
      .catch((e) => {
        if (e?.name !== "AbortError" && !ctrl.signal.aborted) {
          setQResult(null);
          setQErr(e?.message || "Query execution failed");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setQLoading(false);
      });
  };

  return (
    <div className="space-y-5 apex-enter">
      {/* Research Copilot Bar */}
      <div className="apex-panel bg-[#0F0F12] border-[#26262E] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="apex-label text-[#71717A]">EVIDENCE-GROUNDED MOTORSPORT ASSISTANT</span>
            <h1 className="text-base font-semibold text-[#FAFAFA]">APEX Research Copilot & Publication Library</h1>
          </div>
          <span className="text-[11px] font-mono-num text-[#71717A]">Grounded in DuckDB + SQLite stores</span>
        </div>

        <div className="flex flex-wrap sm:flex-nowrap gap-2">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && askCopilot()}
            aria-label="Ask APEX Research Copilot"
            placeholder="Ask about driver defence, overtake autopsies, constructor weaknesses, or model validation..."
            className="min-w-0 flex-1 basis-[200px] bg-[#1A1A20] border border-[#26262E] rounded px-3 py-2 text-xs text-[#FAFAFA] placeholder:text-[#71717A] outline-none focus:border-[#E10600]"
          />
          <button
            type="button"
            onClick={askCopilot}
            disabled={asking}
            className="shrink-0 px-3.5 py-2 rounded bg-[#E10600] hover:bg-[#FF1E17] border border-[#E10600] text-[#FAFAFA] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" /> {asking ? "Querying..." : "Ask Copilot"}
          </button>
        </div>

        {copilotErr && (
          <div className="apex-well p-3 border-[#FF3333]/40 bg-[#141418] text-xs text-[#FF3333]">{copilotErr}</div>
        )}

        {copilotRes && (
          <div className="apex-well bg-[#141418] border-[#26262E] p-3.5 space-y-2.5 text-xs">
            <div className="whitespace-pre-line text-[#FAFAFA] leading-relaxed">{formatHumanText(copilotRes.answer)}</div>
            {copilotRes.citations?.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-2 border-t border-[#26262E]">
                {copilotRes.citations.map((c: any, i: number) => (
                  <span
                    key={i}
                    className="px-2 py-0.5 rounded bg-[#1A1A20] border border-[#26262E] font-mono-num text-[10px] text-[#A1A1AA]"
                  >
                    [{c.type}] {formatHumanText(c.summary)}
                  </span>
                ))}
              </div>
            )}
            {copilotRes.recommended_actions?.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {copilotRes.recommended_actions.map((a: any, i: number) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => nav(a.route)}
                    className="px-2.5 py-1 rounded bg-[#1A1A20] border border-[#26262E] hover:border-[#E10600] text-[#FAFAFA] text-[11px] transition-colors"
                  >
                    {a.label} →
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Research Library & Evidence Graph */}
      {findingsError && (
        <div
          role="alert"
          className="apex-panel p-3 border-[#FF3333]/40 bg-[#141418] flex flex-wrap items-center justify-between gap-2 text-xs text-[#FF3333]"
        >
          <span>{findingsError}</span>
          <button
            type="button"
            onClick={() => setFindingsRetry((n) => n + 1)}
            className="px-2.5 py-1 rounded bg-[#1A1A20] border border-[#26262E] hover:border-[#E10600] text-[#FAFAFA]"
          >
            Retry
          </button>
        </div>
      )}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-5 apex-panel bg-[#0F0F12] border-[#26262E] overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#26262E] flex items-center justify-between">
            <span className="apex-label text-[#71717A]">REPRODUCIBLE PUBLICATIONS ({findings.length})</span>
            <InfoTooltip
              title="Publication Validation Badges"
              content="VALIDATED findings passed statistical hypothesis testing (p < 0.05) with cluster-robust intervals. PRELIMINARY findings are exploratory or smaller-sample."
              side="top"
            />
          </div>
          <div className="divide-y divide-[#26262E] max-h-[520px] overflow-y-auto apex-scrollbar">
            {findings.map((f) => {
              const tip = badgeTooltip(f.validation_status);
              const isSelected = selectedFinding?.finding_id === f.finding_id;
              return (
                <button
                  key={f.finding_id}
                  type="button"
                  onClick={() => setSelectedFinding(f)}
                  className={`w-full text-left p-3.5 transition-colors hover:bg-[#141418] ${
                    isSelected ? "bg-[#1A1A20] border-l-2 border-l-[#E10600]" : "border-l-2 border-l-transparent"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-num text-[11px] text-[#A1A1AA]">
                      <span className={isSelected ? "text-[#E10600] font-semibold" : "text-[#FAFAFA]"}>{f.finding_id}</span> · {f.category}
                    </span>
                    <InfoTooltip title={tip.title} content={tip.content} side="top">
                      <span><StatusBadge status={f.validation_status} /></span>
                    </InfoTooltip>
                  </div>
                  <div className="text-xs font-semibold text-[#FAFAFA] mt-1">{f.title}</div>
                  <div className="text-[11px] text-[#71717A] mt-0.5">n = {f.sample_size.toLocaleString()} · {f.dataset_scope}</div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="xl:col-span-7 space-y-4">
          {selectedFinding && (() => {
            const tip = badgeTooltip(selectedFinding.validation_status);
            return (
              <div className="apex-panel apex-card-lift bg-[#0F0F12] border-[#26262E] p-4 space-y-3">
                <div className="flex items-start justify-between gap-2 border-b border-[#26262E] pb-2.5">
                  <div>
                    <span className="font-mono-num text-[11px] text-[#E10600] font-semibold">{selectedFinding.finding_id}</span>
                    <h2 className="text-base font-semibold text-[#FAFAFA]">{selectedFinding.title}</h2>
                  </div>
                  <InfoTooltip title={tip.title} content={tip.content} side="top">
                    <span><StatusBadge status={selectedFinding.validation_status} /></span>
                  </InfoTooltip>
                </div>
                <p className="text-xs text-[#FAFAFA] leading-relaxed">{formatHumanText(selectedFinding.executive_summary)}</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                  <div className="apex-well bg-[#141418] border-[#26262E] p-2.5">
                    <div className="apex-label text-[#71717A] mb-1">METHODOLOGY</div>
                    <div className="text-[#A1A1AA]">{formatHumanText(selectedFinding.methodology)}</div>
                  </div>
                  <div className="apex-well bg-[#141418] border-[#26262E] p-2.5">
                    <div className="apex-label text-[#71717A] mb-1">LIMITATIONS & ALTERNATIVE EXPLANATIONS</div>
                    <div className="text-[#A1A1AA]">
                      {formatHumanText(selectedFinding.alternative_explanations)} {formatHumanText(selectedFinding.limitations)}
                    </div>
                  </div>
                </div>
                {graphError && (
                  <div
                    role="alert"
                    className="apex-well p-2.5 border-[#FF3333]/40 bg-[#141418] flex flex-wrap items-center justify-between gap-2 text-xs text-[#FF3333]"
                  >
                    <span>{graphError}</span>
                    <button
                      type="button"
                      onClick={() => setGraphRetry((n) => n + 1)}
                      className="px-2 py-0.5 rounded bg-[#1A1A20] border border-[#26262E] hover:border-[#E10600] text-[#FAFAFA]"
                    >
                      Retry
                    </button>
                  </div>
                )}
                {graph?.found && (
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="apex-label text-[#71717A]">TRACEABLE EVIDENCE GRAPH (HOVER NODES FOR FULL METADATA)</span>
                      <span className="text-[10px] font-mono-num text-[#71717A]">
                        {graph.nodes?.length ?? 0} nodes · {graph.edges?.length ?? 0} links
                      </span>
                    </div>
                    <EvidenceGraphView nodes={graph.nodes} edges={graph.edges} />
                  </div>
                )}
                <div className="text-[11px] font-mono-num text-[#71717A] bg-[#141418] border border-[#26262E] rounded px-2.5 py-1.5">
                  Reproduce: <code className="text-[#A1A1AA]">{selectedFinding.repro_command}</code>
                </div>
              </div>
            );
          })()}
        </div>
      </div>

      {/* Custom Research Investigation Builder */}
      <div className="apex-panel bg-[#0F0F12] border-[#26262E] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-1.5">
              <span className="apex-label text-[#71717A]">CUSTOM INVESTIGATION BUILDER</span>
              <InfoTooltip
                title="Parameterized Research Query Builder"
                content="Query raw analytical DuckDB tables directly using the active season filter and an optional 3-letter driver code. Export matching rows as reproducible JSON."
                side="top"
              />
            </div>
            <h2 className="text-sm font-semibold text-[#FAFAFA]">Execute Parameterized Analytical Queries</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={qDataset}
              onChange={(e) => setQDataset(e.target.value as any)}
              className="bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2.5 py-1.5 text-xs font-mono-num text-[#FAFAFA] outline-none"
            >
              <option value="encounters">Competitive Encounters</option>
              <option value="overtakes">Classified Overtakes</option>
              <option value="incidents">Incidents</option>
            </select>
            <input
              value={qDriver}
              onChange={(e) => setQDriver(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && runCustomQuery()}
              placeholder="Driver (e.g. VER)"
              className="min-w-[140px] w-44 bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2.5 py-1.5 text-xs font-mono-num text-[#FAFAFA] placeholder:text-[#71717A] outline-none"
            />
            <button
              type="button"
              onClick={runCustomQuery}
              disabled={qLoading}
              className="px-3 py-1.5 rounded bg-[#E10600] hover:bg-[#FF1E17] border border-[#E10600] text-[#FAFAFA] text-xs font-mono-num font-semibold transition-colors disabled:opacity-50"
            >
              {qLoading ? "Running..." : "Run Query"}
            </button>
          </div>
        </div>
        {qErr && (
          <div className="apex-well p-3 border-[#FF3333]/40 bg-[#141418] text-xs text-[#FF3333]">{qErr}</div>
        )}
        {qResult && (
          <div className="apex-well bg-[#141418] border-[#26262E] p-3 text-xs font-mono-num space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[#FAFAFA]">
                Sample size: <strong className="text-[#C084FC]">{(qResult.summary?.sample_size ?? 0).toLocaleString()}</strong>
                {qResult.summary?.conversion_rate != null
                  ? ` · Conversion: ${(qResult.summary.conversion_rate * 100).toFixed(1)}%`
                  : ""}
                {qResult.summary?.genuine_count != null
                  ? ` · Genuine: ${qResult.summary.genuine_count}`
                  : ""}
              </div>
              <button
                type="button"
                onClick={() => {
                  const blob = new Blob([JSON.stringify(qResult, null, 2)], { type: "application/json" });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `apex_research_${qDataset}_${season || "all"}.json`;
                  a.click();
                  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                }}
                className="px-2 py-0.5 rounded bg-[#1A1A20] border border-[#26262E] hover:border-[#E10600] text-[11px] text-[#FAFAFA] transition-colors"
              >
                Export Reproducible JSON
              </button>
            </div>
            {(qResult.rows || []).length > 0 ? (
              <div className="max-h-56 overflow-auto apex-scrollbar border border-[#26262E] rounded">
                <table className="w-full text-[11px]">
                  <thead className="bg-[#09090B] text-[#71717A] uppercase">
                    <tr>
                      <th className="px-2.5 py-1.5 text-left">Race</th>
                      <th className="px-2.5 py-1.5 text-left">Driver(s)</th>
                      <th className="px-2.5 py-1.5 text-left">Lap</th>
                      <th className="px-2.5 py-1.5 text-left">Class / Type</th>
                      <th className="px-2.5 py-1.5 text-right">Conf</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#26262E]">
                    {qResult.rows.slice(0, 25).map((row: any, idx: number) => (
                      <tr key={row.encounter_id || row.overtake_id || row.incident_id || idx} className="hover:bg-[#1A1A20]">
                        <td className="px-2.5 py-1.5 text-[#A1A1AA] whitespace-nowrap">
                          {row.season} R{String(row.round_number).padStart(2, "0")} {row.race_name || ""}
                        </td>
                        <td className="px-2.5 py-1.5">
                          {row.attacker && row.defender ? (
                            <span>
                              <span style={{ color: getTeamColor(row.attacker_constructor, row.attacker) }} className="font-semibold">
                                {row.attacker}
                              </span>
                              <span className="text-[#71717A] mx-1">vs</span>
                              <span style={{ color: getTeamColor(row.defender_constructor, row.defender) }} className="font-semibold">
                                {row.defender}
                              </span>
                            </span>
                          ) : (
                            <span style={{ color: getTeamColor(row.constructor_id, row.driver_code) }} className="font-semibold">
                              {row.driver_code || "--"}
                            </span>
                          )}
                        </td>
                        <td className="px-2.5 py-1.5 text-[#A1A1AA]">
                          {row.lap_start != null ? `L${row.lap_start}–${row.lap_end ?? row.lap_start}` : row.lap_number != null ? `L${row.lap_number}` : "--"}
                        </td>
                        <td className="px-2.5 py-1.5 text-[#FAFAFA]">{row.event_class || row.incident_type || "--"}</td>
                        <td className="px-2.5 py-1.5 text-right text-[#A1A1AA]">
                          {row.confidence != null ? `${(Number(row.confidence) * 100).toFixed(0)}%` : "--"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="text-[#A1A1AA]">No matching records for the selected filters.</div>
            )}
            <div className="text-[#71717A]">{formatHumanText(qResult.limitations)}</div>
          </div>
        )}
      </div>
    </div>
  );
};
