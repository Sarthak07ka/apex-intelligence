import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Send } from "lucide-react";
import { apiGet, apiPost } from "../api/client";
import { EvidenceGraphView } from "../components/EvidenceGraphView";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import type { ResearchFinding } from "../types/apex";

export const ResearchCopilotLab: React.FC = () => {
  const { season, roundNumber, selectedDriver, selectedCircuitId } = useApex();
  const [findings, setFindings] = useState<ResearchFinding[]>([]);
  const [selectedFinding, setSelectedFinding] = useState<ResearchFinding | null>(null);
  const [graph, setGraph] = useState<any>(null);

  // Copilot
  const [question, setQuestion] = useState("Compare VER defensive effectiveness and overtake evidence");
  const [copilotRes, setCopilotRes] = useState<any>(null);
  const [asking, setAsking] = useState(false);

  // Custom Query Builder
  const [qDataset, setQDataset] = useState<"encounters" | "overtakes" | "incidents">("encounters");
  const [qDriver, setQDriver] = useState("");
  const [qResult, setQResult] = useState<any>(null);
  const nav = useNavigate();

  useEffect(() => {
    apiGet("/research/findings")
      .then((res) => {
        const list = (res.findings || []).slice().sort((a: ResearchFinding, b: ResearchFinding) => a.finding_id.localeCompare(b.finding_id));
        setFindings(list);
        if (list.length > 0) setSelectedFinding(list[0]);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedFinding) return;
    apiGet(`/research/findings/${selectedFinding.finding_id}/graph`)
      .then(setGraph)
      .catch(() => setGraph(null));
  }, [selectedFinding?.finding_id]);

  const askCopilot = () => {
    if (!question.trim()) return;
    setAsking(true);
    apiPost("/research/copilot", {
      question,
      context: { season, round_number: roundNumber, driver_code: selectedDriver, circuit_id: selectedCircuitId },
    })
      .then(setCopilotRes)
      .finally(() => setAsking(false));
  };

  const runCustomQuery = () => {
    apiPost("/research/query", {
      dataset: qDataset,
      season: season || null,
      driver: qDriver.trim() || null,
      limit: 50,
    }).then(setQResult);
  };

  return (
    <div className="space-y-5">
      {/* Research Copilot Bar */}
      <div className="apex-panel p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <span className="apex-label">EVIDENCE-GROUNDED MOTORSPORT ASSISTANT</span>
            <h1 className="text-base font-semibold text-[#EDF2F7]">APEX Research Copilot & Publication Library</h1>
          </div>
          <span className="text-[11px] font-mono-num text-[#64748B]">Grounded in DuckDB + SQLite stores</span>
        </div>

        <div className="flex gap-2">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && askCopilot()}
            placeholder="Ask about driver defence, overtake autopsies, constructor weaknesses, or model validation..."
            className="flex-1 bg-[#080A0D] border border-[#1E2631] rounded px-3 py-2 text-xs text-[#EDF2F7] outline-none focus:border-[#00D2BE]"
          />
          <button
            onClick={askCopilot}
            disabled={asking}
            className="px-3.5 py-2 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/50 text-[#00D2BE] text-xs font-medium inline-flex items-center gap-1.5"
          >
            <Send className="w-3.5 h-3.5" /> {asking ? "Querying..." : "Ask Copilot"}
          </button>
        </div>

        {copilotRes && (
          <div className="apex-well p-3.5 space-y-2.5 text-xs">
            <div className="whitespace-pre-line text-[#EDF2F7] leading-relaxed">{copilotRes.answer}</div>
            {copilotRes.citations?.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-2 border-t border-[#1E2631]">
                {copilotRes.citations.map((c: any, i: number) => (
                  <span key={i} className="px-2 py-0.5 rounded bg-[#0E1217] border border-[#1E2631] font-mono-num text-[10px] text-[#94A3B8]">
                    [{c.type}] {c.summary}
                  </span>
                ))}
              </div>
            )}
            {copilotRes.recommended_actions?.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {copilotRes.recommended_actions.map((a: any, i: number) => (
                  <button
                    key={i}
                    onClick={() => nav(a.route)}
                    className="px-2.5 py-1 rounded bg-[#00D2BE]/12 border border-[#00D2BE]/40 text-[#00D2BE] text-[11px]"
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
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-5 apex-panel overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#1E2631]">
            <span className="apex-label">REPRODUCIBLE PUBLICATIONS ({findings.length})</span>
          </div>
          <div className="divide-y divide-[#1E2631]/60 max-h-[520px] overflow-y-auto apex-scrollbar">
            {findings.map((f) => (
              <button
                key={f.finding_id}
                onClick={() => setSelectedFinding(f)}
                className={`w-full text-left p-3.5 hover:bg-[#141920] ${
                  selectedFinding?.finding_id === f.finding_id ? "bg-[#00D2BE]/10 border-l-2 border-l-[#00D2BE]" : ""
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-num text-[11px] text-[#00D2BE]">{f.finding_id} · {f.category}</span>
                  <StatusBadge status={f.validation_status} />
                </div>
                <div className="text-xs font-semibold text-[#EDF2F7] mt-1">{f.title}</div>
                <div className="text-[11px] text-[#94A3B8] mt-0.5">n = {f.sample_size} · {f.dataset_scope}</div>
              </button>
            ))}
          </div>
        </div>

        <div className="xl:col-span-7 space-y-4">
          {selectedFinding && (
            <div className="apex-panel p-4 space-y-3">
              <div className="flex items-start justify-between gap-2 border-b border-[#1E2631] pb-2.5">
                <div>
                  <span className="font-mono-num text-[11px] text-[#00D2BE]">{selectedFinding.finding_id}</span>
                  <h2 className="text-base font-semibold text-[#EDF2F7]">{selectedFinding.title}</h2>
                </div>
                <StatusBadge status={selectedFinding.validation_status} />
              </div>
              <p className="text-xs text-[#EDF2F7]">{selectedFinding.executive_summary}</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                <div className="apex-well p-2.5">
                  <div className="apex-label mb-1">METHODOLOGY</div>
                  <div className="text-[#94A3B8]">{selectedFinding.methodology}</div>
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label mb-1">LIMITATIONS & ALTERNATIVE EXPLANATIONS</div>
                  <div className="text-[#94A3B8]">{selectedFinding.alternative_explanations} {selectedFinding.limitations}</div>
                </div>
              </div>
              {graph?.found && (
                <div>
                  <div className="apex-label mb-1.5">TRACEABLE EVIDENCE GRAPH (FINDING → RACES → EVENTS → SOURCE)</div>
                  <EvidenceGraphView nodes={graph.nodes} edges={graph.edges} />
                </div>
              )}
              <div className="text-[11px] font-mono-num text-[#64748B]">
                Reproduce: <code>{selectedFinding.repro_command}</code>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Custom Research Investigation Builder */}
      <div className="apex-panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="apex-label">CUSTOM INVESTIGATION BUILDER</span>
            <h2 className="text-sm font-semibold text-[#EDF2F7]">Execute Parameterized Analytical Queries</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={qDataset}
              onChange={(e) => setQDataset(e.target.value as any)}
              className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num"
            >
              <option value="encounters">Competitive Encounters</option>
              <option value="overtakes">Classified Overtakes</option>
              <option value="incidents">Incidents</option>
            </select>
            <input
              value={qDriver}
              onChange={(e) => setQDriver(e.target.value)}
              placeholder="Driver code (optional)"
              className="w-36 bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num"
            />
            <button
              onClick={runCustomQuery}
              className="px-3 py-1 rounded bg-[#141920] border border-[#00D2BE]/40 text-[#00D2BE] text-xs font-mono-num"
            >
              Run Query
            </button>
          </div>
        </div>
        {qResult && (
          <div className="apex-well p-3 text-xs font-mono-num space-y-2">
            <div className="flex items-center justify-between">
              <div className="text-[#00D2BE]">
                Sample size: {qResult.summary?.sample_size ?? 0} ·{" "}
                {qResult.summary?.conversion_rate !== undefined && qResult.summary?.conversion_rate !== null
                  ? `Conversion: ${(qResult.summary.conversion_rate * 100).toFixed(1)}%`
                  : ""}
              </div>
              <button
                onClick={() => {
                  const blob = new Blob([JSON.stringify(qResult, null, 2)], { type: "application/json" });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `apex_research_${qDataset}_${season || "all"}.json`;
                  a.click();
                  URL.revokeObjectURL(url);
                }}
                className="px-2 py-0.5 rounded bg-[#0E1217] border border-[#2C3746] hover:border-[#00D2BE] text-[11px] text-[#EDF2F7]"
              >
                Export Reproducible JSON
              </button>
            </div>
            <div className="text-[#64748B]">{qResult.limitations}</div>
          </div>
        )}
      </div>
    </div>
  );
};
