import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Pause, Play, Radio, ShieldAlert, WifiOff } from "lucide-react";
import { apiGet, apiPost, getLiveWsUrl } from "../api/client";
import { CircuitMapCanvas } from "../components/CircuitMapCanvas";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export const LivePitWall: React.FC = () => {
  const { telemetryRaces, races } = useApex();
  const [detectInfo, setDetectInfo] = useState<any>(null);
  const [liveState, setLiveState] = useState<any>(null);
  const [emulRace, setEmulRace] = useState<string>("");
  const [speedMult, setSpeedMult] = useState<number>(25);
  const [faultOutage, setFaultOutage] = useState(false);
  const [faultDup, setFaultDup] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wsStatus, setWsStatus] = useState<"DISCONNECTED" | "CONNECTED" | "ERROR">("DISCONNECTED");
  const wsRef = useRef<WebSocket | null>(null);
  const connectionRequestRef = useRef<AbortController | null>(null);

  const syncFaultsFromState = (s: any) => {
    const fi = s?.provider_health?.fault_injection;
    if (s?.provider_health?.outage_simulated !== undefined) {
      setFaultOutage(Boolean(s.provider_health.outage_simulated));
    }
    if (fi) {
      setFaultDup((fi.duplicate_rate || 0) > 0 || (fi.out_of_order_rate || 0) > 0);
    }
  };

  useEffect(() => {
    const ctrl = new AbortController();
    apiGet("/live/detect", ctrl.signal).then(setDetectInfo).catch(() => {});
    apiGet("/live/state?tick=false", ctrl.signal)
      .then((s) => {
        if (s && s.mode !== "IDLE") {
          setLiveState(s);
          syncFaultsFromState(s);
        }
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, []);

  useEffect(() => {
    const candidates = telemetryRaces.length > 0 ? telemetryRaces : races.filter((r) => r.lap_rows > 0);
    if (candidates.length > 0 && !emulRace) {
      setEmulRace(`${candidates[0].season}:${candidates[0].round_number}`);
    }
  }, [telemetryRaces.length, races.length, emulRace]);

  const connectWs = () => {
    const previous = wsRef.current;
    wsRef.current = null;
    previous?.close();
    setWsStatus("DISCONNECTED");
    try {
      const ws = new WebSocket(getLiveWsUrl());
      wsRef.current = ws;
      ws.onopen = () => {
        if (wsRef.current !== ws) return;
        setWsStatus("CONNECTED");
        setError(null);
      };
      ws.onmessage = (ev) => {
        if (wsRef.current !== ws) return;
        try {
          const msg = JSON.parse(ev.data);
          if (msg.active) {
            setLiveState(msg);
            syncFaultsFromState(msg);
          }
        } catch {}
      };
      ws.onerror = () => {
        if (wsRef.current !== ws) return;
        setWsStatus("ERROR");
        setError("Live WebSocket connection error. Stream updates paused.");
      };
      ws.onclose = () => {
        if (wsRef.current !== ws) return;
        wsRef.current = null;
        setWsStatus((prev) => (prev === "ERROR" ? prev : "DISCONNECTED"));
      };
    } catch (e: any) {
      setWsStatus("ERROR");
      setError(e?.message || "Unable to open WebSocket stream");
    }
  };

  useEffect(() => {
    return () => {
      connectionRequestRef.current?.abort();
      const socket = wsRef.current;
      wsRef.current = null;
      socket?.close();
    };
  }, []);

  const startStream = (path: string, payload: unknown, failureMessage: string) => {
    connectionRequestRef.current?.abort();
    const ctrl = new AbortController();
    connectionRequestRef.current = ctrl;
    setError(null);
    apiPost(path, payload, ctrl.signal)
      .then((st) => {
        if (ctrl.signal.aborted) return;
        setLiveState(st);
        syncFaultsFromState(st);
        connectWs();
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) setError(e?.message || failureMessage);
      });
  };

  const startEmulator = () => {
    const [s, r] = emulRace.split(":").map(Number);
    if (!s || !r) {
      setError("Select a processed race before starting the emulator.");
      return;
    }
    startStream(
      "/live/emulator/start",
      { season: s, round_number: r, speed_multiplier: speedMult },
      "Failed to start historical stream emulator",
    );
  };

  const controlEmulator = (payload: any) => {
    setError(null);
    apiPost("/live/emulator/control", payload)
      .then((st) => {
        if (st && st.active !== false) {
          setLiveState(st);
          syncFaultsFromState(st);
        } else if (st?.reason) {
          setError(st.reason);
        }
      })
      .catch((e) => setError(e?.message || "Emulator control request failed"));
  };

  const connectOpenF1Live = () => {
    startStream("/live/openf1/connect?session_key=latest", {}, "Failed to connect to OpenF1 live feed");
  };

  const candidates = telemetryRaces.length > 0 ? telemetryRaces : races.filter((r) => r.lap_rows > 0);
  const tower: any[] = liveState?.timing_tower || [];
  const forecasts: any[] = liveState?.overtake_forecasts || [];
  const alerts: any[] = liveState?.alerts || [];

  return (
    <div className="space-y-4">
      {/* Live / Emulator Control Strip */}
      <div className="apex-panel p-4 flex flex-col xl:flex-row xl:items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Radio className="w-4 h-4 text-[#EF4444]" />
            <span className="apex-label text-[#F87171]">LIVE TELEMETRY & 2027-READY STREAMING PIT WALL</span>
            {liveState?.mode && <StatusBadge status={liveState.connection_health === "HEALTHY" ? "OPERATIONAL" : "RESEARCH_ONLY"} label={`${liveState.mode} · ${liveState.connection_health}`} />}
            {wsStatus === "CONNECTED" && <StatusBadge status="VALIDATED" label="WS LIVE" />}
            {wsStatus === "ERROR" && <StatusBadge status="UNAVAILABLE" label="WS ERROR" />}
          </div>
          <h1 className="text-base font-semibold text-[#EDF2F7] mt-0.5">
            {liveState?.session?.race_name
              ? `${liveState.session.season} ${liveState.session.race_name} (t=${liveState.session.sim_t_s ?? 0}s · ${liveState.session.progress_pct ?? 0}%)`
              : "Virtual Live Pit Wall & Historical Stream Emulator"}
          </h1>
          {detectInfo?.regulations && (
            <div className="text-[11px] font-mono-num text-[#94A3B8] mt-0.5">
              Regulations: {detectInfo.regulations.era} · Assistance: {detectInfo.regulations.overtaking_assistance}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Emulator race"
            value={emulRace}
            disabled={candidates.length === 0}
            onChange={(e) => setEmulRace(e.target.value)}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num max-w-[220px] disabled:opacity-60"
          >
            {candidates.length === 0 && <option value="">No processed races</option>}
            {candidates.map((r) => (
              <option key={`${r.season}-${r.round_number}`} value={`${r.season}:${r.round_number}`}>
                {r.season} R{String(r.round_number).padStart(2, "0")} {r.race_name}
              </option>
            ))}
          </select>
          <select
            aria-label="Emulator speed"
            value={speedMult}
            onChange={(e) => {
              const sp = Number(e.target.value);
              setSpeedMult(sp);
              if (liveState) controlEmulator({ action: "set_speed", speed_multiplier: sp });
            }}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num"
          >
            <option value={1}>1x Real-Time</option>
            <option value={10}>10x</option>
            <option value={25}>25x</option>
            <option value={60}>60x</option>
          </select>
          <button
            onClick={startEmulator}
            disabled={!emulRace}
            className="px-3 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/50 text-[#00D2BE] text-xs font-mono-num font-semibold disabled:opacity-50"
          >
            Start Stream Emulator
          </button>
          <button
            onClick={connectOpenF1Live}
            className="px-3 py-1.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#EF4444] text-xs font-mono-num text-[#EDF2F7]"
          >
            Connect OpenF1 Live
          </button>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#EF4444]/40 text-xs text-[#F87171]">{error}</div>
      )}

      {/* Emulator Playback & Fault Injection Bar */}
      {liveState && (
        <div className="apex-panel p-3 flex flex-wrap items-center justify-between gap-3 text-xs font-mono-num">
          <div className="flex items-center gap-2">
            <button
              onClick={() => controlEmulator({ action: liveState.provider_health?.paused ? "resume" : "pause" })}
              className="px-2.5 py-1 rounded bg-[#141920] border border-[#1E2631] inline-flex items-center gap-1"
            >
              {liveState.provider_health?.paused ? <Play className="w-3 h-3 text-[#10B981]" /> : <Pause className="w-3 h-3 text-[#F59E0B]" />}
              {liveState.provider_health?.paused ? "Resume" : "Pause"}
            </button>
            <button onClick={() => controlEmulator({ action: "step", step_seconds: 30 })} className="px-2.5 py-1 rounded bg-[#141920] border border-[#1E2631]">
              +30s Step
            </button>
            <button
              onClick={() => {
                const next = !faultOutage;
                setFaultOutage(next);
                controlEmulator({ action: "fault_inject", outage_active: next });
              }}
              className={`px-2.5 py-1 rounded border inline-flex items-center gap-1 ${faultOutage ? "bg-[#EF4444]/20 border-[#EF4444] text-[#F87171]" : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"}`}
            >
              <WifiOff className="w-3 h-3" /> {faultOutage ? "End Outage" : "Simulate Outage"}
            </button>
            <button
              onClick={() => {
                const next = !faultDup;
                setFaultDup(next);
                controlEmulator({ action: "fault_inject", duplicate_rate: next ? 0.25 : 0.0, out_of_order_rate: next ? 0.2 : 0.0 });
              }}
              className={`px-2.5 py-1 rounded border inline-flex items-center gap-1 ${faultDup ? "bg-[#F59E0B]/20 border-[#F59E0B] text-[#F59E0B]" : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"}`}
            >
              <ShieldAlert className="w-3 h-3" /> {faultDup ? "Faults Active" : "Inject Dup/OOO Faults"}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-[11px] text-[#94A3B8]">
            <span>Events: <strong className="text-[#EDF2F7]">{liveState.stats?.events_processed ?? 0}</strong></span>
            <span>Dedup Dropped: <strong className="text-[#F59E0B]">{liveState.stats?.duplicates_dropped ?? 0}</strong></span>
            <span>OOO Dropped: <strong className="text-[#F59E0B]">{liveState.stats?.out_of_order_dropped ?? 0}</strong></span>
            <span>Proc Latency: <strong className="text-[#00D2BE]">{liveState.stats?.last_process_latency_ms ?? 0} ms</strong></span>
            <span>Freshness: <strong>{liveState.freshness_s}s</strong></span>
          </div>
        </div>
      )}

      {liveState ? (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          {/* Live Timing Tower */}
          <div className="xl:col-span-5 apex-panel overflow-hidden">
            <div className="px-3 py-2 border-b border-[#1E2631] flex items-center justify-between">
              <span className="apex-label">LIVE TIMING TOWER ({tower.length} CARS)</span>
              <span className="text-[10px] font-mono-num text-[#64748B]">
                {liveState.weather?.track_temp_c ? `Track ${liveState.weather.track_temp_c}°C` : ""}
              </span>
            </div>
            <div className="max-h-[460px] overflow-y-auto apex-scrollbar">
              <table className="w-full text-xs font-mono-num">
                <thead className="bg-[#080A0D] text-[10px] text-[#64748B] uppercase">
                  <tr>
                    <th className="px-2.5 py-1.5 text-left">P</th>
                    <th className="px-2.5 py-1.5 text-left">Driver</th>
                    <th className="px-2.5 py-1.5 text-right">Lap</th>
                    <th className="px-2.5 py-1.5 text-right">Int</th>
                    <th className="px-2.5 py-1.5 text-left">Tyre</th>
                    <th className="px-2.5 py-1.5 text-right">Spd</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E2631]/60">
                  {tower.map((d) => (
                    <tr key={d.driver_code} className="hover:bg-[#141920]">
                      <td className="px-2.5 py-1.5 text-[#94A3B8]">{d.position ?? "--"}</td>
                      <td className="px-2.5 py-1.5 font-semibold text-[#EDF2F7]">{d.driver_code}</td>
                      <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">{d.lap_number ?? "--"}</td>
                      <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">
                        {d.interval_s !== null && d.interval_s !== undefined ? `+${Number(d.interval_s).toFixed(2)}` : "--"}
                      </td>
                      <td className="px-2.5 py-1.5"><TyrePill compound={d.compound} age={d.tyre_life} /></td>
                      <td className="px-2.5 py-1.5 text-right text-[#00D2BE]">{d.speed_kmh ? `${d.speed_kmh.toFixed(0)}` : "--"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Live Circuit Map + Overtake Radar + Alerts */}
          <div className="xl:col-span-7 space-y-4">
            <div className="apex-panel p-3">
              <CircuitMapCanvas
                circuit={liveState.session?.circuit || null}
                cars={tower.map((d) => ({
                  driver_code: d.driver_code,
                  x: d.x ?? null,
                  y: d.y ?? null,
                  position: d.position,
                  compound: d.compound,
                  speed_kmh: d.speed_kmh,
                  provenance: d.provenance,
                }))}
                showSpeedHeat={false}
                showNetwork={false}
                height={290}
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Live Overtake Radar */}
              <div className="apex-panel p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="apex-label">LIVE OVERTAKE RADAR (3-LAP MODEL)</span>
                  <StatusBadge status="OPERATIONAL" />
                </div>
                <div className="space-y-1.5 max-h-40 overflow-y-auto apex-scrollbar">
                  {forecasts.slice(0, 6).map((f, i) => (
                    <div key={i} className="apex-well px-2.5 py-1.5 flex items-center justify-between text-xs font-mono-num">
                      <span>
                        <strong className="text-[#00D2BE]">{f.attacker}</strong> &gt; {f.defender} ({f.interval_s != null ? `${Number(f.interval_s).toFixed(2)}s` : "--"})
                      </span>
                      <span className={`font-bold ${(f.predicted_prob ?? 0) >= 0.52 ? "text-[#10B981]" : "text-[#94A3B8]"}`}>
                        {f.predicted_prob != null ? `${(f.predicted_prob * 100).toFixed(1)}%` : "--"}
                      </span>
                    </div>
                  ))}
                  {forecasts.length === 0 && (
                    <div className="text-xs text-[#64748B]">Waiting for eligible green-flag &lt;3.0s encounters...</div>
                  )}
                </div>
              </div>

              {/* Evidence-Based Live Alerts */}
              <div className="apex-panel p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="apex-label">EVIDENCE-BASED LIVE ALERTS</span>
                  <AlertTriangle className="w-3.5 h-3.5 text-[#F59E0B]" />
                </div>
                <div className="space-y-1.5 max-h-40 overflow-y-auto apex-scrollbar">
                  {alerts.map((a) => (
                    <div key={a.alert_id} className="apex-well p-2 text-xs border-l-2 border-l-[#F59E0B]">
                      <div className="font-semibold text-[#EDF2F7]">{a.title}</div>
                      <div className="text-[11px] text-[#94A3B8] mt-0.5">{a.message}</div>
                    </div>
                  ))}
                  {alerts.length === 0 && (
                    <div className="text-xs text-[#64748B]">No deduplicated threshold alerts triggered yet.</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="apex-panel p-10 text-center space-y-2">
          <div className="text-sm font-semibold text-[#EDF2F7]">Live Stream & Historical Emulator Ready</div>
          <p className="text-xs text-[#94A3B8] max-w-lg mx-auto">
            Click <strong>Start Stream Emulator</strong> to replay a verified historical Grand Prix through the real-time
            ingestion, deduplication, prospective forecast logging, and live alert pipeline — or connect to an active OpenF1 session.
          </p>
        </div>
      )}
    </div>
  );
};
