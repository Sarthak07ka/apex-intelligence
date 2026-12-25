import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Flag,
  Gauge,
  MapPin,
  Pause,
  Play,
  Radio,
  RefreshCw,
  ShieldAlert,
  SkipForward,
  WifiOff,
} from "lucide-react";
import { ApiError, apiGet, apiPost, getLiveWsUrl } from "../api/client";
import { CircuitMapCanvas, type MapCarMarker } from "../components/CircuitMapCanvas";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import "./LivePitWall.css";

type WsStatus = "DISCONNECTED" | "RECONNECTING" | "CONNECTED" | "ERROR";

export function getReconnectDelayMs(attempt: number): number {
  const safeAttempt = Number.isFinite(attempt) ? Math.max(0, Math.floor(attempt)) : 0;
  return Math.min(8000, 1000 * Math.pow(2, safeAttempt));
}

export function isStreamActive(s: any): boolean {
  return Boolean(s && (s.active || (s.mode && s.mode !== "IDLE")));
}

interface ParsedError {
  message: string;
  code: string | null;
  status: number | null;
}

interface TimingDriver {
  driver_code: string;
  driver_number?: number | null;
  constructor_id?: string | null;
  position?: number | null;
  lap_number?: number | null;
  last_lap_ms?: number | null;
  prev_lap_ms?: number | null;
  interval_s?: number | null;
  prev_interval_s?: number | null;
  gap_to_leader_s?: number | null;
  compound?: string | null;
  tyre_life?: number | null;
  stint?: number | null;
  in_pit?: boolean;
  track_status?: string | null;
  speed_kmh?: number | null;
  gear?: number | null;
  throttle_pct?: number | null;
  brake?: number | boolean | null;
  x?: number | null;
  y?: number | null;
  causal_corner?: number | null;
  causal_phase?: string | null;
  provenance?: string;
}

export function formatLapTimeMs(ms: number | null | undefined): string | null {
  if (ms == null || typeof ms !== "number" || !Number.isFinite(ms) || ms <= 0) return null;
  const totalMs = Math.round(ms);
  const mins = Math.floor(totalMs / 60000);
  const remMs = totalMs % 60000;
  const secs = Math.floor(remMs / 1000);
  const millis = remMs % 1000;
  return `${mins}:${String(secs).padStart(2, "0")}.${String(millis).padStart(3, "0")}`;
}

export function formatGapSeconds(s: number | null | undefined, isLeader = false): string | null {
  if (s != null && typeof s === "number" && Number.isFinite(s)) {
    if (s === 0 && isLeader) return "LEADER";
    return `+${s.toFixed(2)}s`;
  }
  if (isLeader) return "LEADER";
  return null;
}

export function formatSpeedKmh(spd: number | null | undefined): string | null {
  if (spd == null || typeof spd !== "number" || !Number.isFinite(spd) || spd < 0) return null;
  return `${Math.round(spd)}`;
}

export function formatGear(gear: number | string | null | undefined): string | null {
  if (gear == null || gear === "" || typeof gear === "boolean") return null;
  const n = typeof gear === "number" ? gear : Number(gear);
  if (!Number.isFinite(n) || n < 0 || n > 9) return null;
  return n === 0 ? "N" : `G${Math.trunc(n)}`;
}

export function formatThrottlePct(throttle: number | null | undefined): number | null {
  if (throttle == null || typeof throttle !== "number" || !Number.isFinite(throttle)) return null;
  return Math.max(0, Math.min(100, throttle));
}

export function formatBrakeActive(brake: number | boolean | null | undefined): boolean | null {
  if (brake == null) return null;
  if (typeof brake === "boolean") return brake;
  if (typeof brake === "number" && Number.isFinite(brake)) return brake > 0;
  return null;
}

export function formatLocation(car: {
  causal_corner?: number | null;
  causal_phase?: string | null;
  x?: number | null;
  y?: number | null;
}): string | null {
  if (car.causal_corner != null && Number.isFinite(car.causal_corner)) {
    const phase = car.causal_phase ? ` ${String(car.causal_phase).toUpperCase()}` : "";
    return `T${car.causal_corner}${phase}`;
  }
  if (
    car.x != null &&
    car.y != null &&
    typeof car.x === "number" &&
    typeof car.y === "number" &&
    Number.isFinite(car.x) &&
    Number.isFinite(car.y)
  ) {
    return `${Math.round(car.x)}, ${Math.round(car.y)}`;
  }
  return null;
}

export function formatFreshness(s: number | null | undefined): string | null {
  if (s == null || typeof s !== "number" || !Number.isFinite(s) || s < 0) return null;
  return `${s.toFixed(1)}s`;
}

export function parseApiErrorMessage(err: unknown, fallback: string): ParsedError {
  const status = err instanceof ApiError ? err.status : null;
  const raw = err instanceof Error ? err.message : typeof err === "string" ? err : "";
  if (!raw) return { message: fallback, code: null, status };

  try {
    const parsed = JSON.parse(raw);
    const detail = parsed?.detail ?? parsed;
    if (typeof detail === "string" && detail.trim()) {
      return { message: detail.trim(), code: null, status };
    }
    if (detail && typeof detail === "object") {
      const msg = typeof detail.message === "string" && detail.message.trim() ? detail.message.trim() : fallback;
      const code = typeof detail.code === "string" ? detail.code : null;
      return { message: msg, code, status };
    }
  } catch {
    // Plain text error body
  }
  return { message: raw, code: null, status };
}

export function deriveStreamStatus(liveState: any, wsStatus: WsStatus) {
  if (!liveState || liveState.mode === "IDLE") {
    return {
      isEmulated: false,
      isLiveNow: false,
      modeBadge: "STANDBY",
      healthBadge: "BASELINE" as const,
      healthLabel: "IDLE",
      dotClass: "lpw-live-dot--idle",
      reason: "No live or emulated stream active.",
    };
  }

  const isEmulated = liveState.mode === "HISTORICAL_EMULATOR" || Boolean(liveState.provider_health?.is_emulated);
  const connHealth: string = liveState.connection_health || "UNKNOWN";
  const phase: string | null = liveState.provider_health?.session_phase ?? null;
  const paused = Boolean(liveState.provider_health?.paused);

  let healthBadge: string = "BASELINE";
  let dotClass = "lpw-live-dot--warn";

  if (connHealth === "HEALTHY") {
    healthBadge = isEmulated ? "SIMULATED" : "OPERATIONAL";
    dotClass = isEmulated ? "lpw-live-dot--replay" : "lpw-live-dot--active";
  } else if (connHealth === "AWAITING_DATA" || connHealth === "DEGRADED" || connHealth === "DEGRADED_RECOVERED") {
    healthBadge = "INTERPOLATED";
    dotClass = "lpw-live-dot--warn";
  } else if (connHealth === "STALE" || connHealth === "DISCONNECTED" || connHealth === "INACTIVE") {
    healthBadge = "UNAVAILABLE";
    dotClass = "lpw-live-dot--down";
  }

  const isLiveNow =
    !isEmulated &&
    wsStatus !== "ERROR" &&
    (connHealth === "HEALTHY" || connHealth === "DEGRADED" || connHealth === "DEGRADED_RECOVERED") &&
    phase !== "ENDED" &&
    phase !== "UPCOMING" &&
    phase !== "NO_SESSION";

  // Strictly pulse green only for actively streaming live sessions (never ENDED/REPLAY/IDLE).
  if (!isLiveNow && dotClass === "lpw-live-dot--active") {
    dotClass = "lpw-live-dot--idle";
  }

  const modeBadge = isEmulated ? "REPLAY · EMULATOR" : isLiveNow ? "LIVE · OPENF1" : "OPENF1 · NOT LIVE";
  const healthLabel = paused && isEmulated ? `${connHealth} · PAUSED` : connHealth.replace(/_/g, " ");
  const reason: string | null =
    liveState.connection_reason || liveState.provider_health?.session_detail || liveState.provider_health?.last_error || null;

  return {
    isEmulated,
    isLiveNow,
    modeBadge,
    healthBadge,
    healthLabel,
    dotClass,
    reason,
  };
}

const TimingTowerPanel = memo<{
  tower: TimingDriver[];
  selectedDriver: string | null;
  onSelectDriver: (driverCode: string) => void;
  weather: any;
}>(({ tower, selectedDriver, onSelectDriver, weather }) => {
  return (
    <div className="xl:col-span-6 apex-panel overflow-hidden lpw-panel-enter">
      <div className="px-3.5 py-2.5 border-b border-[#1E2631] flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="apex-label text-[#EDF2F7]">TIMING TOWER</span>
          <span className="text-[10px] font-mono-num text-[#64748B]">{tower.length} CARS</span>
        </div>
        <div className="flex items-center gap-3 text-[10px] font-mono-num text-[#94A3B8]">
          {weather?.track_temp_c != null && <span>TRK {Number(weather.track_temp_c).toFixed(1)}°C</span>}
          {weather?.air_temp_c != null && <span>AIR {Number(weather.air_temp_c).toFixed(1)}°C</span>}
          {weather?.rainfall === true && <span className="text-[#38BDF8] font-semibold">WET</span>}
        </div>
      </div>

      <div className="max-h-[470px] overflow-auto apex-scrollbar">
        <table className="w-full text-xs font-mono-num tabular border-collapse">
          <thead className="sticky top-0 z-10 bg-[#080A0D] text-[10px] text-[#64748B] uppercase border-b border-[#1E2631]">
            <tr>
              <th className="px-2.5 py-1.5 text-left">P</th>
              <th className="px-2 py-1.5 text-left">Driver</th>
              <th className="px-2 py-1.5 text-right">Lap</th>
              <th className="px-2 py-1.5 text-right">Last</th>
              <th className="px-2 py-1.5 text-right">Int</th>
              <th className="px-2 py-1.5 text-left">Tyre</th>
              <th className="px-2 py-1.5 text-right">Spd</th>
              <th className="px-2 py-1.5 text-center">Gear</th>
              <th className="px-2.5 py-1.5 text-right">Loc</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1E2631]/60">
            {tower.map((d) => {
              const isLeader = d.position === 1;
              const lastLap = formatLapTimeMs(d.last_lap_ms);
              const intLabel = formatGapSeconds(d.interval_s, isLeader);
              const spdLabel = formatSpeedKmh(d.speed_kmh);
              const gearLabel = formatGear(d.gear);
              const locLabel = formatLocation(d);
              const isSelected = selectedDriver === d.driver_code;

              return (
                <tr
                  key={d.driver_code}
                  data-selected={isSelected ? "true" : "false"}
                  onClick={() => onSelectDriver(d.driver_code)}
                  className="lpw-row"
                >
                  <td className="px-2.5 py-1.5 text-[#94A3B8]">{d.position ?? "—"}</td>
                  <td className="px-2 py-1.5">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-[#EDF2F7]">{d.driver_code}</span>
                      {d.in_pit && (
                        <span className="px-1 py-0.2 rounded bg-[#F59E0B]/15 border border-[#F59E0B]/40 text-[9px] text-[#F59E0B]">
                          PIT
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-2 py-1.5 text-right text-[#94A3B8]">{d.lap_number ?? "—"}</td>
                  <td className="px-2 py-1.5 text-right text-[#EDF2F7]">{lastLap ?? "—"}</td>
                  <td className={`px-2 py-1.5 text-right ${isLeader ? "text-[#00D2BE]" : "text-[#94A3B8]"}`}>
                    {intLabel ?? "—"}
                  </td>
                  <td className="px-2 py-1.5">
                    <TyrePill compound={d.compound} age={d.tyre_life} />
                  </td>
                  <td className="px-2 py-1.5 text-right text-[#00D2BE]">{spdLabel ?? "—"}</td>
                  <td className="px-2 py-1.5 text-center text-[#EDF2F7]">{gearLabel ?? "—"}</td>
                  <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">{locLabel ?? "—"}</td>
                </tr>
              );
            })}
            {tower.length === 0 && (
              <tr>
                <td colSpan={9} className="px-4 py-8 text-center text-xs text-[#64748B]">
                  Awaiting timing tower events from stream...
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
});

const SelectedCarStrip = memo<{ car: TimingDriver | null }>(({ car }) => {
  if (!car) return null;
  const spd = formatSpeedKmh(car.speed_kmh);
  const gear = formatGear(car.gear);
  const throttle = formatThrottlePct(car.throttle_pct);
  const brake = formatBrakeActive(car.brake);
  const loc = formatLocation(car);
  const lastLap = formatLapTimeMs(car.last_lap_ms);
  const gap = formatGapSeconds(car.gap_to_leader_s, car.position === 1);

  return (
    <div className="apex-panel p-3 lpw-panel-enter">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
        <div className="flex items-center gap-2">
          <Gauge className="w-3.5 h-3.5 text-[#00D2BE]" />
          <span className="apex-label text-[#EDF2F7]">CAR TELEMETRY · {car.driver_code}</span>
          {car.position != null && (
            <span className="text-[11px] font-mono-num text-[#94A3B8]">P{car.position}</span>
          )}
          {car.provenance && <StatusBadge status={car.provenance} />}
        </div>
        <div className="flex items-center gap-3 text-[11px] font-mono-num text-[#94A3B8]">
          <span>Last: <strong className="text-[#EDF2F7]">{lastLap ?? "—"}</strong></span>
          <span>Gap: <strong className="text-[#EDF2F7]">{gap ?? "—"}</strong></span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 font-mono-num text-xs">
        <div className="apex-well px-2.5 py-2">
          <div className="text-[10px] text-[#64748B] uppercase">Speed</div>
          <div className="text-sm font-semibold text-[#00D2BE] mt-0.5">{spd ? `${spd} km/h` : "—"}</div>
        </div>
        <div className="apex-well px-2.5 py-2">
          <div className="text-[10px] text-[#64748B] uppercase">Gear</div>
          <div className="text-sm font-semibold text-[#EDF2F7] mt-0.5">{gear ?? "—"}</div>
        </div>
        <div className="apex-well px-2.5 py-2">
          <div className="text-[10px] text-[#64748B] uppercase flex items-center justify-between">
            <span>Throttle / Brake</span>
            {brake !== null && (
              <span className={brake ? "text-[#EF4444] font-semibold" : "text-[#64748B]"}>
                {brake ? "BRK" : "OFF"}
              </span>
            )}
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <div className="lpw-telemetry-track flex-1">
              <div
                className="lpw-telemetry-fill bg-[#10B981]"
                style={{ transform: `scaleX(${throttle != null ? throttle / 100 : 0})` }}
              />
            </div>
            <span className="text-[11px] text-[#94A3B8] w-9 text-right">
              {throttle != null ? `${Math.round(throttle)}%` : "—"}
            </span>
          </div>
        </div>
        <div className="apex-well px-2.5 py-2">
          <div className="text-[10px] text-[#64748B] uppercase flex items-center gap-1">
            <MapPin className="w-3 h-3" /> Track Loc
          </div>
          <div className="text-sm font-semibold text-[#EDF2F7] mt-0.5 truncate">{loc ?? "—"}</div>
        </div>
      </div>
    </div>
  );
});

const OvertakeRadarPanel = memo<{ forecasts: any[] }>(({ forecasts }) => (
  <div className="apex-panel p-3.5 space-y-2 lpw-panel-enter">
    <div className="flex items-center justify-between">
      <span className="apex-label">OVERTAKE RADAR (3-LAP MODEL)</span>
      <StatusBadge status="OPERATIONAL" />
    </div>
    <div className="space-y-1.5 max-h-40 overflow-y-auto apex-scrollbar">
      {forecasts.slice(0, 6).map((f, i) => (
        <div
          key={`${f.attacker}-${f.defender}-${i}`}
          className="apex-well px-2.5 py-1.5 flex items-center justify-between text-xs font-mono-num"
        >
          <span>
            <strong className="text-[#00D2BE]">{f.attacker}</strong> &gt; {f.defender}{" "}
            <span className="text-[#94A3B8]">
              ({f.interval_s != null && Number.isFinite(Number(f.interval_s)) ? `${Number(f.interval_s).toFixed(2)}s` : "—"})
            </span>
          </span>
          <span className={`font-bold ${(f.predicted_prob ?? 0) >= 0.52 ? "text-[#10B981]" : "text-[#94A3B8]"}`}>
            {f.predicted_prob != null && Number.isFinite(Number(f.predicted_prob))
              ? `${(Number(f.predicted_prob) * 100).toFixed(1)}%`
              : "—"}
          </span>
        </div>
      ))}
      {forecasts.length === 0 && (
        <div className="text-xs text-[#64748B]">Waiting for eligible green-flag &lt;3.0s encounters.</div>
      )}
    </div>
  </div>
));

const AlertsAndRaceControlPanel = memo<{ alerts: any[]; raceControl: any[] }>(({ alerts, raceControl }) => {
  const [tab, setTab] = useState<"alerts" | "rc">("alerts");

  return (
    <div className="apex-panel p-3.5 space-y-2 lpw-panel-enter">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setTab("alerts")}
            className={`lpw-btn px-2 py-0.5 rounded text-[10px] font-mono-num uppercase tracking-wider border ${
              tab === "alerts"
                ? "bg-[#141920] border-[#2C3746] text-[#EDF2F7]"
                : "border-transparent text-[#64748B] hover:text-[#94A3B8]"
            }`}
          >
            Alerts ({alerts.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("rc")}
            className={`lpw-btn px-2 py-0.5 rounded text-[10px] font-mono-num uppercase tracking-wider border ${
              tab === "rc"
                ? "bg-[#141920] border-[#2C3746] text-[#EDF2F7]"
                : "border-transparent text-[#64748B] hover:text-[#94A3B8]"
            }`}
          >
            Race Control ({raceControl.length})
          </button>
        </div>
        {tab === "alerts" ? (
          <AlertTriangle className="w-3.5 h-3.5 text-[#F59E0B]" />
        ) : (
          <Flag className="w-3.5 h-3.5 text-[#38BDF8]" />
        )}
      </div>

      <div className="space-y-1.5 max-h-40 overflow-y-auto apex-scrollbar">
        {tab === "alerts" ? (
          alerts.length > 0 ? (
            alerts.map((a) => (
              <div key={a.alert_id} className="apex-well p-2 text-xs border-l-2 border-l-[#F59E0B]">
                <div className="font-semibold text-[#EDF2F7]">{a.title}</div>
                <div className="text-[11px] text-[#94A3B8] mt-0.5">{a.message}</div>
              </div>
            ))
          ) : (
            <div className="text-xs text-[#64748B]">No deduplicated threshold alerts triggered yet.</div>
          )
        ) : raceControl.length > 0 ? (
          raceControl.slice(0, 10).map((rc, i) => (
            <div key={`${rc.lap_number ?? "x"}-${i}`} className="apex-well p-2 text-xs border-l-2 border-l-[#38BDF8]">
              <div className="flex items-center justify-between text-[10px] font-mono-num text-[#94A3B8]">
                <span>{rc.category || "RACE CONTROL"}</span>
                <span>{rc.lap_number != null ? `LAP ${rc.lap_number}` : "—"}</span>
              </div>
              <div className="text-[11px] text-[#EDF2F7] mt-0.5">{rc.message || "—"}</div>
            </div>
          ))
        ) : (
          <div className="text-xs text-[#64748B]">No race control messages received.</div>
        )}
      </div>
    </div>
  );
});

export const LivePitWall: React.FC = () => {
  const { telemetryRaces, races } = useApex();
  const [detectInfo, setDetectInfo] = useState<any>(null);
  const [checkingOnline, setCheckingOnline] = useState(false);
  const [liveState, setLiveState] = useState<any>(null);
  const [emulRace, setEmulRace] = useState<string>("");
  const [speedMult, setSpeedMult] = useState<number>(25);
  const [seekLapInput, setSeekLapInput] = useState<string>("");
  const [selectedDriver, setSelectedDriver] = useState<string | null>(null);
  const [faultOutage, setFaultOutage] = useState(false);
  const [faultDup, setFaultDup] = useState(false);
  const [error, setError] = useState<ParsedError | null>(null);
  const [wsStatus, setWsStatus] = useState<WsStatus>("DISCONNECTED");
  const [connecting, setConnecting] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const connectionRequestRef = useRef<AbortController | null>(null);
  const controlAbortRef = useRef<AbortController | null>(null);
  const controlReqIdRef = useRef(0);
  const detectAbortRef = useRef<AbortController | null>(null);
  const detectReqIdRef = useRef(0);
  const reconnectTimerRef = useRef<number | null>(null);
  const reconnectAttemptRef = useRef(0);
  const unmountedRef = useRef(false);
  const hasActiveStreamRef = useRef(false);

  const clearReconnectTimer = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
  }, []);

  const syncFaultsFromState = useCallback((s: any) => {
    const fi = s?.provider_health?.fault_injection;
    if (s?.provider_health?.outage_simulated !== undefined) {
      setFaultOutage(Boolean(s.provider_health.outage_simulated));
    }
    if (fi) {
      setFaultDup((fi.duplicate_rate || 0) > 0 || (fi.out_of_order_rate || 0) > 0);
    }
    const serverSpeed = s?.provider_health?.speed_multiplier ?? s?.session?.speed_multiplier;
    if (typeof serverSpeed === "number" && Number.isFinite(serverSpeed)) {
      setSpeedMult(serverSpeed);
    }
  }, []);

  const closeCurrentWs = useCallback(() => {
    clearReconnectTimer();
    const previous = wsRef.current;
    wsRef.current = null;
    previous?.close();
  }, [clearReconnectTimer]);

  const connectWs = useCallback(() => {
    if (unmountedRef.current) return;
    closeCurrentWs();
    setWsStatus((prev) => (prev === "RECONNECTING" ? prev : "DISCONNECTED"));
    try {
      const ws = new WebSocket(getLiveWsUrl());
      wsRef.current = ws;
      ws.onopen = () => {
        if (wsRef.current !== ws || unmountedRef.current) return;
        reconnectAttemptRef.current = 0;
        clearReconnectTimer();
        setWsStatus("CONNECTED");
        setError(null);
      };
      ws.onmessage = (ev) => {
        if (wsRef.current !== ws || unmountedRef.current) return;
        try {
          const msg = JSON.parse(ev.data);
          if (isStreamActive(msg)) {
            hasActiveStreamRef.current = true;
            setLiveState(msg);
            syncFaultsFromState(msg);
          } else if (msg?.mode === "IDLE") {
            hasActiveStreamRef.current = false;
            clearReconnectTimer();
            setLiveState(null);
          }
        } catch {
          // Ignore malformed frame
        }
      };
      ws.onerror = () => {
        if (wsRef.current !== ws || unmountedRef.current) return;
        setWsStatus("ERROR");
        setError({ message: "Live WebSocket connection error. Stream updates paused.", code: "ws_error", status: null });
      };
      ws.onclose = () => {
        if (wsRef.current !== ws) return;
        wsRef.current = null;
        if (unmountedRef.current || !hasActiveStreamRef.current) {
          setWsStatus((prev) => (prev === "ERROR" ? prev : "DISCONNECTED"));
          return;
        }
        const delay = getReconnectDelayMs(reconnectAttemptRef.current);
        reconnectAttemptRef.current += 1;
        setWsStatus("RECONNECTING");
        clearReconnectTimer();
        reconnectTimerRef.current = window.setTimeout(() => {
          reconnectTimerRef.current = null;
          if (!unmountedRef.current && hasActiveStreamRef.current) {
            connectWs();
          }
        }, delay);
      };
    } catch (e: any) {
      setWsStatus("ERROR");
      setError({ message: e?.message || "Unable to open WebSocket stream", code: "ws_init", status: null });
    }
  }, [clearReconnectTimer, closeCurrentWs, syncFaultsFromState]);

  const handleManualReconnect = useCallback(() => {
    reconnectAttemptRef.current = 0;
    setError(null);
    connectWs();
  }, [connectWs]);

  useEffect(() => {
    unmountedRef.current = false;
    const ctrl = new AbortController();
    apiGet("/live/detect", ctrl.signal).then(setDetectInfo).catch(() => {});
    apiGet("/live/state?tick=false", ctrl.signal)
      .then((s) => {
        if (ctrl.signal.aborted || unmountedRef.current) return;
        if (isStreamActive(s)) {
          hasActiveStreamRef.current = true;
          setLiveState(s);
          syncFaultsFromState(s);
          connectWs();
        }
      })
      .catch(() => {});
    return () => {
      unmountedRef.current = true;
      ctrl.abort();
      connectionRequestRef.current?.abort();
      controlAbortRef.current?.abort();
      detectAbortRef.current?.abort();
      closeCurrentWs();
    };
  }, [closeCurrentWs, connectWs, syncFaultsFromState]);

  const candidates = useMemo(
    () => (telemetryRaces.length > 0 ? telemetryRaces : races.filter((r) => r.lap_rows > 0)),
    [telemetryRaces, races],
  );

  useEffect(() => {
    if (candidates.length > 0 && !emulRace) {
      setEmulRace(`${candidates[0].season}:${candidates[0].round_number}`);
    }
  }, [candidates, emulRace]);

  const startStream = useCallback(
    (path: string, payload: unknown, failureMessage: string) => {
      connectionRequestRef.current?.abort();
      controlAbortRef.current?.abort();
      closeCurrentWs();
      reconnectAttemptRef.current = 0;
      setWsStatus("DISCONNECTED");
      const ctrl = new AbortController();
      connectionRequestRef.current = ctrl;
      setError(null);
      setConnecting(true);
      apiPost(path, payload, ctrl.signal)
        .then((st) => {
          if (ctrl.signal.aborted || unmountedRef.current) return;
          hasActiveStreamRef.current = isStreamActive(st);
          setLiveState(st);
          syncFaultsFromState(st);
          connectWs();
        })
        .catch((e) => {
          if (!ctrl.signal.aborted && !unmountedRef.current) {
            setError(parseApiErrorMessage(e, failureMessage));
          }
        })
        .finally(() => {
          if (!ctrl.signal.aborted && !unmountedRef.current) setConnecting(false);
        });
    },
    [closeCurrentWs, connectWs, syncFaultsFromState],
  );

  const checkOnlineSessions = useCallback(() => {
    detectAbortRef.current?.abort();
    const ctrl = new AbortController();
    detectAbortRef.current = ctrl;
    const reqId = ++detectReqIdRef.current;
    setCheckingOnline(true);
    setError(null);
    apiGet("/live/detect?check_online=true", ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted || reqId !== detectReqIdRef.current || unmountedRef.current) return;
        setDetectInfo(res);
      })
      .catch((e) => {
        if (ctrl.signal.aborted || reqId !== detectReqIdRef.current || unmountedRef.current || e?.name === "AbortError") {
          return;
        }
        setError(parseApiErrorMessage(e, "Failed to check OpenF1 session availability"));
      })
      .finally(() => {
        if (reqId === detectReqIdRef.current && !unmountedRef.current) setCheckingOnline(false);
      });
  }, []);

  const startEmulator = useCallback(() => {
    const [s, r] = emulRace.split(":").map(Number);
    if (!s || !r) {
      setError({ message: "Select a processed race before starting the emulator.", code: null, status: null });
      return;
    }
    setSelectedDriver(null);
    startStream(
      "/live/emulator/start",
      { season: s, round_number: r, speed_multiplier: speedMult },
      "Failed to start historical stream emulator",
    );
  }, [emulRace, speedMult, startStream]);

  const controlEmulator = useCallback(
    (payload: Record<string, unknown>) => {
      controlAbortRef.current?.abort();
      const ctrl = new AbortController();
      controlAbortRef.current = ctrl;
      const reqId = ++controlReqIdRef.current;
      setError(null);
      apiPost("/live/emulator/control", payload, ctrl.signal)
        .then((st) => {
          if (ctrl.signal.aborted || reqId !== controlReqIdRef.current || unmountedRef.current) return;
          if (st && st.active !== false) {
            hasActiveStreamRef.current = isStreamActive(st);
            setLiveState(st);
            syncFaultsFromState(st);
          } else if (st?.reason) {
            setError({ message: st.reason, code: null, status: null });
          }
        })
        .catch((e) => {
          if (ctrl.signal.aborted || reqId !== controlReqIdRef.current || unmountedRef.current || e?.name === "AbortError") {
            return;
          }
          setError(parseApiErrorMessage(e, "Emulator control request failed"));
        });
    },
    [syncFaultsFromState],
  );

  const connectOpenF1Live = useCallback(() => {
    setSelectedDriver(null);
    const detectedKey = detectInfo?.live_session?.is_currently_live
      ? String(detectInfo.live_session.session_key)
      : "latest";
    startStream(
      `/live/openf1/connect?session_key=${encodeURIComponent(detectedKey)}`,
      {},
      "Failed to connect to OpenF1 live feed",
    );
  }, [detectInfo, startStream]);

  const handleSelectDriver = useCallback((driverCode: string) => {
    setSelectedDriver((prev) => (prev === driverCode ? null : driverCode));
  }, []);

  const streamStatus = useMemo(() => deriveStreamStatus(liveState, wsStatus), [liveState, wsStatus]);
  const tower: TimingDriver[] = useMemo(() => liveState?.timing_tower || [], [liveState?.timing_tower]);
  const forecasts: any[] = useMemo(() => liveState?.overtake_forecasts || [], [liveState?.overtake_forecasts]);
  const alerts: any[] = useMemo(() => liveState?.alerts || [], [liveState?.alerts]);
  const raceControl: any[] = useMemo(() => liveState?.race_control || [], [liveState?.race_control]);

  const selectedCar = useMemo(
    () => (selectedDriver ? tower.find((d) => d.driver_code === selectedDriver) || null : null),
    [tower, selectedDriver],
  );

  const mapCars: MapCarMarker[] = useMemo(
    () =>
      tower.map((d) => ({
        driver_code: d.driver_code,
        x: d.x ?? null,
        y: d.y ?? null,
        position: d.position,
        compound: d.compound,
        speed_kmh: d.speed_kmh,
        provenance: d.provenance,
      })),
    [tower],
  );

  const highlightDrivers = useMemo(() => (selectedDriver ? [selectedDriver] : []), [selectedDriver]);
  const hasAnyCarCoordinates = useMemo(
    () => tower.some((d) => d.x != null && d.y != null && Number.isFinite(d.x) && Number.isFinite(d.y)),
    [tower],
  );

  const freshnessLabel = formatFreshness(liveState?.staleness?.freshness_s ?? liveState?.freshness_s);
  const channelErrors: Array<[string, string]> = useMemo(
    () => Object.entries(liveState?.provider_health?.channel_errors || {}),
    [liveState?.provider_health?.channel_errors],
  );

  const regulations = liveState ? liveState.regulations : detectInfo?.regulations;
  const showDiagnosticBanner =
    Boolean(liveState) &&
    (streamStatus.healthBadge === "UNAVAILABLE" ||
      streamStatus.healthBadge === "INTERPOLATED" ||
      channelErrors.length > 0);

  return (
    <div className="lpw-root space-y-4">
      {/* Top Operator Control Strip */}
      <div className="apex-panel p-4 flex flex-col xl:flex-row xl:items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`lpw-live-dot ${streamStatus.dotClass}`} />
            <Radio className="w-3.5 h-3.5 text-[#94A3B8]" />
            <span className="apex-label text-[#EDF2F7]">PIT WALL TELEMETRY</span>
            <StatusBadge
              status={streamStatus.isEmulated ? "SIMULATED" : streamStatus.isLiveNow ? "OPERATIONAL" : "BASELINE"}
              label={streamStatus.modeBadge}
            />
            {liveState && <StatusBadge status={streamStatus.healthBadge} label={streamStatus.healthLabel} />}
            {wsStatus === "CONNECTED" && <StatusBadge status="VALIDATED" label="WS" />}
            {liveState && wsStatus === "RECONNECTING" && <StatusBadge status="INTERPOLATED" label="RECONNECTING" />}
            {liveState && wsStatus === "DISCONNECTED" && <StatusBadge status="UNAVAILABLE" label="DISCONNECTED" />}
            {wsStatus === "ERROR" && <StatusBadge status="UNAVAILABLE" label="WS ERROR" />}
            {liveState && wsStatus !== "CONNECTED" && (
              <button
                type="button"
                onClick={handleManualReconnect}
                className="lpw-btn px-2 py-0.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[10px] font-mono-num text-[#00D2BE] inline-flex items-center gap-1"
              >
                <RefreshCw className="w-2.5 h-2.5" />
                Reconnect
              </button>
            )}
          </div>

          <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-[#EDF2F7] mt-2">
            {liveState?.session?.race_name
              ? `${liveState.session.season ?? ""} ${liveState.session.race_name}`
              : liveState?.session?.session_name
                ? `${liveState.session.country_name || ""} ${liveState.session.session_name}`
                : "Pit Wall Stream & Historical Race Emulator"}
          </h1>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] font-mono-num text-[#94A3B8] mt-0.5">
            {regulations && <span>{regulations.era} · {regulations.overtaking_assistance === "DRS" ? "DRS" : "Active aero"}</span>}
            {liveState?.session?.progress_pct != null && <span>Replay {liveState.session.progress_pct}%</span>}
            {detectInfo?.live_session && (
              <span className={detectInfo.live_session.is_currently_live ? "text-[#10B981]" : "text-[#94A3B8]"}>
                OpenF1: {detectInfo.live_session.session_phase || "UNKNOWN"}
                {detectInfo.live_session.circuit_short_name ? ` (${detectInfo.live_session.circuit_short_name})` : ""}
              </span>
            )}
            {detectInfo?.online_error && (
              <span className="text-[#F59E0B]">OpenF1 check: {detectInfo.online_error}</span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <select
            aria-label="Emulator race"
            value={emulRace}
            disabled={candidates.length === 0 || connecting}
            onChange={(e) => setEmulRace(e.target.value)}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1.5 text-xs font-mono-num max-w-[220px] disabled:opacity-60"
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
              if (streamStatus.isEmulated) {
                controlEmulator({ action: "set_speed", speed_multiplier: sp });
              } else {
                setSpeedMult(sp);
              }
            }}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1.5 text-xs font-mono-num"
          >
            <option value={1}>1x</option>
            <option value={10}>10x</option>
            <option value={25}>25x</option>
            <option value={60}>60x</option>
          </select>
          <button
            type="button"
            onClick={startEmulator}
            disabled={!emulRace || connecting}
            className="lpw-btn px-3 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/50 hover:bg-[#00D2BE]/25 text-[#00D2BE] text-xs font-mono-num font-semibold disabled:opacity-50"
          >
            Start Emulator
          </button>
          <button
            type="button"
            onClick={checkOnlineSessions}
            disabled={checkingOnline}
            title="Probe OpenF1 for active live sessions"
            className="lpw-btn px-2.5 py-1.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#38BDF8] text-xs font-mono-num text-[#94A3B8] hover:text-[#EDF2F7] inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <RefreshCw className="w-3 h-3" />
            Check OpenF1
          </button>
          <button
            type="button"
            onClick={connectOpenF1Live}
            disabled={connecting}
            className="lpw-btn px-3 py-1.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#10B981] text-xs font-mono-num text-[#EDF2F7] disabled:opacity-50"
          >
            Connect OpenF1
          </button>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#EF4444]/40 text-xs text-[#F87171] flex items-center justify-between gap-3 lpw-panel-enter">
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="w-4 h-4 shrink-0 text-[#EF4444]" />
            <span className="truncate">{error.message}</span>
          </div>
          {(error.status || error.code) && (
            <span className="text-[10px] font-mono-num px-1.5 py-0.5 rounded bg-[#EF4444]/15 border border-[#EF4444]/30 shrink-0">
              {error.status ? `HTTP ${error.status}` : ""}
              {error.status && error.code ? " · " : ""}
              {error.code || ""}
            </span>
          )}
        </div>
      )}

      {/* Honest Stream / Staleness / Channel Diagnostic Banner */}
      {showDiagnosticBanner && streamStatus.reason && (
        <div className="apex-panel px-3.5 py-2.5 border-[#F59E0B]/40 text-xs flex flex-col gap-1 lpw-panel-enter">
          <div className="flex items-center gap-2 text-[#F59E0B] font-medium">
            <Activity className="w-3.5 h-3.5 shrink-0" />
            <span>{streamStatus.reason}</span>
          </div>
          {channelErrors.length > 0 && (
            <div className="text-[11px] font-mono-num text-[#94A3B8] pl-5">
              Channel issues: {channelErrors.map(([ch, msg]) => `${ch} (${msg})`).join(" · ")}
            </div>
          )}
        </div>
      )}

      {/* Stream Metrics & Emulator Controls */}
      {liveState && (
        <div className="apex-panel p-3 flex flex-wrap items-center justify-between gap-3 text-xs font-mono-num">
          {streamStatus.isEmulated ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => controlEmulator({ action: liveState.provider_health?.paused ? "resume" : "pause" })}
                className="lpw-btn px-2.5 py-1 rounded bg-[#141920] border border-[#1E2631] hover:border-[#2C3746] inline-flex items-center gap-1"
              >
                {liveState.provider_health?.paused ? (
                  <Play className="w-3 h-3 text-[#10B981]" />
                ) : (
                  <Pause className="w-3 h-3 text-[#F59E0B]" />
                )}
                {liveState.provider_health?.paused ? "Resume" : "Pause"}
              </button>
              <button
                type="button"
                onClick={() => controlEmulator({ action: "step", step_seconds: 30 })}
                className="lpw-btn px-2.5 py-1 rounded bg-[#141920] border border-[#1E2631] hover:border-[#2C3746] inline-flex items-center gap-1"
              >
                <SkipForward className="w-3 h-3 text-[#94A3B8]" /> +30s
              </button>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const lap = Number(seekLapInput);
                  if (Number.isInteger(lap) && lap >= 1) {
                    controlEmulator({ action: "seek_lap", lap_number: lap });
                  }
                }}
                className="inline-flex items-center gap-1"
              >
                <input
                  type="number"
                  min={1}
                  max={90}
                  placeholder="Lap"
                  aria-label="Seek to lap"
                  value={seekLapInput}
                  onChange={(e) => setSeekLapInput(e.target.value)}
                  className="w-14 bg-[#080A0D] border border-[#1E2631] rounded px-1.5 py-1 text-xs"
                />
                <button
                  type="submit"
                  disabled={faultOutage || !seekLapInput}
                  className="lpw-btn px-2 py-1 rounded bg-[#141920] border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7] disabled:opacity-40"
                >
                  Seek
                </button>
              </form>
              <button
                type="button"
                onClick={() => {
                  const next = !faultOutage;
                  controlEmulator({ action: "fault_inject", outage_active: next });
                }}
                className={`lpw-btn px-2.5 py-1 rounded border inline-flex items-center gap-1 ${
                  faultOutage
                    ? "bg-[#EF4444]/20 border-[#EF4444] text-[#F87171]"
                    : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"
                }`}
              >
                <WifiOff className="w-3 h-3" /> {faultOutage ? "End Outage" : "Outage Sim"}
              </button>
              <button
                type="button"
                onClick={() => {
                  const next = !faultDup;
                  controlEmulator({
                    action: "fault_inject",
                    duplicate_rate: next ? 0.25 : 0.0,
                    out_of_order_rate: next ? 0.2 : 0.0,
                  });
                }}
                className={`lpw-btn px-2.5 py-1 rounded border inline-flex items-center gap-1 ${
                  faultDup
                    ? "bg-[#F59E0B]/20 border-[#F59E0B] text-[#F59E0B]"
                    : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"
                }`}
              >
                <ShieldAlert className="w-3 h-3" /> {faultDup ? "Faults Active" : "Dup/OOO Sim"}
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-3 text-[11px] text-[#94A3B8]">
              <span>
                Session Key: <strong className="text-[#EDF2F7]">{liveState.provider_health?.active_session_key ?? "—"}</strong>
              </span>
              <span>
                Phase: <strong className="text-[#EDF2F7]">{liveState.provider_health?.session_phase ?? "—"}</strong>
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-4 text-[11px] text-[#94A3B8]">
            <span>
              Events: <strong className="text-[#EDF2F7]">{liveState.stats?.events_processed ?? 0}</strong>
            </span>
            <span>
              Dedup: <strong className="text-[#F59E0B]">{liveState.stats?.duplicates_dropped ?? 0}</strong>
            </span>
            <span>
              OOO: <strong className="text-[#F59E0B]">{liveState.stats?.out_of_order_dropped ?? 0}</strong>
            </span>
            <span>
              Proc:{" "}
              <strong className="text-[#00D2BE]">
                {liveState.stats?.last_process_latency_ms != null
                  ? `${liveState.stats.last_process_latency_ms} ms`
                  : "—"}
              </strong>
            </span>
            <span>
              Freshness:{" "}
              <strong className={liveState.staleness?.is_stale ? "text-[#EF4444]" : "text-[#EDF2F7]"}>
                {freshnessLabel ?? "Awaiting"}
              </strong>
            </span>
          </div>
        </div>
      )}

      {/* Main Pit Wall Grid */}
      {liveState ? (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          <TimingTowerPanel
            tower={tower}
            selectedDriver={selectedDriver}
            onSelectDriver={handleSelectDriver}
            weather={liveState.weather}
          />

          <div className="xl:col-span-6 space-y-4">
            <SelectedCarStrip car={selectedCar} />

            <div className="apex-panel p-3 lpw-panel-enter">
              <div className="flex items-center justify-between mb-2">
                <span className="apex-label">CIRCUIT POSITION MAP</span>
                <span className="text-[10px] font-mono-num text-[#64748B]">
                  {hasAnyCarCoordinates
                    ? selectedDriver
                      ? `Focused: ${selectedDriver}`
                      : "Click a driver row to highlight"
                    : "GPS coordinates not in current stream"}
                </span>
              </div>
              <CircuitMapCanvas
                circuit={liveState.session?.circuit || null}
                cars={mapCars}
                highlightDrivers={highlightDrivers}
                showSpeedHeat={false}
                showNetwork={false}
                carMotionMs={0}
                tweenMs={900}
                height={285}
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <OvertakeRadarPanel forecasts={forecasts} />
              <AlertsAndRaceControlPanel alerts={alerts} raceControl={raceControl} />
            </div>
          </div>
        </div>
      ) : (
        <div className="apex-panel p-10 text-center space-y-2 lpw-panel-enter">
          <div className="text-sm font-semibold text-[#EDF2F7]">Pit Wall Telemetry Standby</div>
          <p className="text-xs text-[#94A3B8] max-w-lg mx-auto">
            Start the <strong>Historical Stream Emulator</strong> to replay a processed Grand Prix through real-time
            ingestion, deduplication, and overtake forecasting — or click <strong>Check OpenF1</strong> /{" "}
            <strong>Connect OpenF1</strong> during an active live session.
          </p>
        </div>
      )}
    </div>
  );
};
