import React, { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export const ObservatoryCoverage: React.FC = () => {
  const { season, roundNumber, selectedDriver, selectedCircuitId, selectRace, setSelectedDriver, setSelectedCircuitId } = useApex();
  const [status, setStatus] = useState<any>(null);
  const [coverage, setCoverage] = useState<any[]>([]);
  const [workspaces, setWorkspaces] = useState<any[]>([]);
  const [wsName, setWsName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [retrySeq, setRetrySeq] = useState(0);
  const wsLoadCtrlRef = useRef<AbortController | null>(null);
  const wsSaveCtrlRef = useRef<AbortController | null>(null);

  const loadWorkspaces = useCallback(() => {
    wsLoadCtrlRef.current?.abort();
    const ctrl = new AbortController();
    wsLoadCtrlRef.current = ctrl;
    apiGet("/observatory/workspaces", ctrl.signal)
      .then((r) => {
        if (!ctrl.signal.aborted) setWorkspaces(r.workspaces || []);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") setError(e?.message || "Failed to load saved workspaces");
      });
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    setError(null);
    apiGet("/observatory/status", ctrl.signal)
      .then((r) => {
        if (!ctrl.signal.aborted) setStatus(r);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") setError(e?.message || "Failed to load observatory status");
      });
    apiGet("/observatory/coverage", ctrl.signal)
      .then((r) => {
        if (!ctrl.signal.aborted) setCoverage(r.coverage || []);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") setError(e?.message || "Failed to load data coverage");
      });
    loadWorkspaces();
    return () => {
      ctrl.abort();
      wsLoadCtrlRef.current?.abort();
      wsSaveCtrlRef.current?.abort();
    };
  }, [loadWorkspaces, retrySeq]);

  const saveCurrentWorkspace = () => {
    const name =
      wsName.trim() ||
      (season != null && roundNumber != null
        ? `${season} R${roundNumber} (${selectedDriver})`
        : `Snapshot (${selectedDriver || "ALL"})`);
    const wid = `ws-${Date.now()}`;
    wsSaveCtrlRef.current?.abort();
    const ctrl = new AbortController();
    wsSaveCtrlRef.current = ctrl;
    setSaving(true);
    setError(null);
    apiPost(
      "/observatory/workspaces",
      {
        workspace_id: wid,
        name,
        description: `Saved context for ${season ?? "All"} R${roundNumber ?? "--"}`,
        config: { season, roundNumber, selectedDriver, selectedCircuitId },
      },
      ctrl.signal
    )
      .then(() => {
        if (ctrl.signal.aborted) return;
        setWsName("");
        loadWorkspaces();
      })
      .catch((e) => {
        if (e?.name !== "AbortError" && !ctrl.signal.aborted) {
          setError(e?.message || "Failed to save workspace bookmark");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setSaving(false);
      });
  };

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4">
        <span className="apex-label">OPERATIONAL TELEMETRY, WORKERS & DATA INTEGRITY</span>
        <h1 className="text-base font-semibold text-[#EDF2F7]">Research Observatory & Data Coverage Matrix</h1>
      </div>

      {error && (
        <div role="alert" className="apex-panel p-3 border-[#EF4444]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#F87171]">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetrySeq((n) => n + 1)}
            className="px-2.5 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
          >
            Retry
          </button>
        </div>
      )}

      {status && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="apex-panel p-3.5">
            <div className="apex-label">MANIFEST TASKS</div>
            <div className="text-xl font-mono-num font-bold mt-1">
              {status.manifest_summary?.completed} / {status.manifest_summary?.total_tasks}
            </div>
            <div className="text-[11px] text-[#64748B]">Failed: {status.manifest_summary?.failed}</div>
          </div>
          <div className="apex-panel p-3.5">
            <div className="apex-label">ANALYTICAL STORAGE</div>
            <div className="text-xl font-mono-num font-bold text-[#00D2BE] mt-1">{status.storage?.total_mb} MB</div>
            <div className="text-[11px] text-[#64748B]">{status.storage?.parquet_files} ZSTD Parquet files</div>
          </div>
          <div className="apex-panel p-3.5">
            <div className="apex-label">REGISTERED MODELS</div>
            <div className="text-xl font-mono-num font-bold mt-1">{status.models_count}</div>
          </div>
          <div className="apex-panel p-3.5">
            <div className="apex-label">RESEARCH PUBLICATIONS</div>
            <div className="text-xl font-mono-num font-bold mt-1">{status.research_count}</div>
          </div>
        </div>
      )}

      {/* Workers Heartbeat Table */}
      <div className="apex-panel p-4 space-y-2">
        <div className="apex-label">WORKER HEARTBEATS & PIPELINE CHECKPOINTS</div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
          {(status?.workers || []).map((w: any) => (
            <div key={w.worker_id} className="apex-well p-3 text-xs font-mono-num">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#EDF2F7]">{w.worker_id}</span>
                <StatusBadge status={w.status === "RUNNING" ? "OPERATIONAL" : "VALIDATED"} label={w.status} />
              </div>
              <div className="text-[#94A3B8] mt-1">Type: {w.worker_type}</div>
              <div className="text-[#64748B] truncate">Task: {w.current_task || "Idle"}</div>
              <div className="text-[#64748B] text-[10px] mt-1">Heartbeat: {w.last_heartbeat}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Saved Investigation Workspaces */}
      <div className="apex-panel p-4 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="apex-label">SAVED INVESTIGATION CONFIGURATIONS</span>
          <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto min-w-0">
            <input
              value={wsName}
              onChange={(e) => setWsName(e.target.value)}
              aria-label="Workspace bookmark name"
              placeholder="Bookmark name..."
              className="min-w-0 flex-1 sm:flex-initial sm:w-48 max-w-full bg-[#080A0D] border border-[#1E2631] rounded px-2.5 py-1 text-xs text-[#EDF2F7]"
            />
            <button
              type="button"
              onClick={saveCurrentWorkspace}
              disabled={saving}
              className="shrink-0 px-2.5 py-1 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/40 text-[#00D2BE] text-xs font-mono-num disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save Current Context"}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {workspaces.map((ws) => (
            <button
              key={ws.workspace_id}
              type="button"
              onClick={() => {
                const cfg = ws.config || {};
                const nextS = cfg.season != null ? cfg.season : season;
                const nextR = cfg.roundNumber != null ? cfg.roundNumber : roundNumber;
                if (cfg.season != null || cfg.roundNumber != null) {
                  selectRace(nextS, nextR, cfg.selectedCircuitId || undefined);
                } else if (cfg.selectedCircuitId) {
                  setSelectedCircuitId(cfg.selectedCircuitId);
                }
                if (cfg.selectedDriver) setSelectedDriver(cfg.selectedDriver);
              }}
              className="apex-well px-2.5 py-1.5 text-xs font-mono-num hover:border-[#00D2BE] text-left"
            >
              <div className="text-[#EDF2F7] font-semibold">{ws.name}</div>
              <div className="text-[10px] text-[#64748B]">
                {ws.config?.season ?? "All"} R{ws.config?.roundNumber ?? "--"} · {ws.config?.selectedDriver || "--"}
              </div>
            </button>
          ))}
          {workspaces.length === 0 && <div className="text-xs text-[#64748B]">No saved workspace bookmarks yet.</div>}
        </div>
      </div>

      {/* Data Coverage Matrix */}
      <div className="apex-panel overflow-hidden">
        <div className="px-4 py-2.5 border-b border-[#1E2631] flex items-center justify-between">
          <span className="apex-label">CHANNEL-LEVEL DATA COVERAGE REGISTRY ({coverage.length} ENTRIES)</span>
        </div>
        <div className="max-h-[420px] overflow-y-auto apex-scrollbar">
          <table className="w-full text-xs font-mono-num">
            <thead className="bg-[#080A0D] text-[10px] text-[#64748B] uppercase">
              <tr>
                <th className="px-3 py-2 text-left">Race</th>
                <th className="px-3 py-2 text-left">Session / Channel</th>
                <th className="px-3 py-2 text-right">Records</th>
                <th className="px-3 py-2 text-right">Drivers</th>
                <th className="px-3 py-2 text-left">Provenance</th>
                <th className="px-3 py-2 text-left">Readiness</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1E2631]/60">
              {coverage.slice(0, 120).map((c) => (
                <tr key={c.coverage_key} className="hover:bg-[#141920]/60">
                  <td className="px-3 py-1.5 text-[#EDF2F7]">
                    {c.season} R{String(c.round_number).padStart(2, "0")} {c.race_name}
                  </td>
                  <td className="px-3 py-1.5 text-[#00D2BE]">{c.session_code} / {c.channel}</td>
                  <td className="px-3 py-1.5 text-right">{c.record_count != null ? Number(c.record_count).toLocaleString() : "--"}</td>
                  <td className="px-3 py-1.5 text-right">{c.covered_drivers}/{c.expected_drivers}</td>
                  <td className="px-3 py-1.5 text-[#94A3B8]">{c.provenance}</td>
                  <td className="px-3 py-1.5"><StatusBadge status={c.readiness_tier} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
