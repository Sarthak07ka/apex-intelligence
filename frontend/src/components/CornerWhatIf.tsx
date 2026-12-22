import { useEffect, useRef, useState } from "react";
import { FlaskConical } from "lucide-react";
import { apiGet } from "../api/client";

interface Result {
  supported: boolean;
  abstention?: { message: string };
  baseline?: { lap_number: number };
  alternate?: { donor_lap_number: number };
  whole_lap?: { observed_lap_time_s: number; counterfactual_lap_time_s: number; delta_s: number };
  matching?: { matched_donor_count: number };
  uncertainty?: { combined_sensitivity_range_s: [number, number]; sign_robust: boolean };
  fixed_assumptions?: string[];
}

const signedSeconds = (value: number) => `${value > 0 ? "+" : ""}${value.toFixed(3)} s`;

export function CornerWhatIf({ number, distance, length }: {
  number: number;
  distance: number;
  length: number;
}) {
  const [driver, setDriver] = useState("LEC");
  const [lap, setLap] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  const query = () => {
    request.current?.abort();
    const ctrl = new AbortController();
    request.current = ctrl;
    setResult(null);
    setError(false);
    setLoading(true);
    const params = new URLSearchParams({
      driver: driver.toUpperCase(),
      corner_number: String(number),
      start_fraction: String(Math.max(0, (distance - 120) / length)),
      end_fraction: String(Math.min(1, (distance + 120) / length)),
    });
    if (lap) params.set("baseline_lap", lap);
    apiGet<Result>(`/telemetry/counterfactual?${params}`, ctrl.signal)
      .then((data) => { if (!ctrl.signal.aborted) setResult(data); })
      .catch(() => { if (!ctrl.signal.aborted) setError(true); })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
  };

  const comparison = result?.whole_lap;
  const range = result?.uncertainty?.combined_sensitivity_range_s;

  return (
    <section className="apex-panel apex-evidence" aria-labelledby="corner-what-if">
      <header className="apex-evidence-header">
        <div>
          <h2 id="corner-what-if"><FlaskConical size={17} /> Lap-time what-if</h2>
          <p>2022 British Grand Prix · Turn {number} · observed same-driver comparison</p>
        </div>
      </header>
      <form className="apex-evidence-controls apex-what-if-controls" onSubmit={(event) => { event.preventDefault(); query(); }}>
        <label>Driver code<input value={driver} onChange={(event) => setDriver(event.target.value.toUpperCase())}
          pattern="[A-Z]{3}" maxLength={3} required /></label>
        <label>Baseline lap<input type="number" value={lap} onChange={(event) => setLap(event.target.value)}
          min={1} max={100} placeholder="Auto" /></label>
        <button type="submit" className="apex-action apex-action-primary" disabled={loading}>
          {loading ? "Matching laps…" : "Compare approaches"}
        </button>
      </form>
      {error && <p className="apex-evidence-note" role="alert">Could not load the telemetry comparison.</p>}
      {result && !result.supported && <p className="apex-evidence-note" role="status">{result.abstention?.message ?? "Too little matched evidence for an estimate."}</p>}
      {result?.supported && comparison && (
        <>
          <div className="apex-evidence-summary" aria-live="polite">
            <span><strong>{comparison.observed_lap_time_s.toFixed(3)} s</strong> observed</span>
            <span><strong>{comparison.counterfactual_lap_time_s.toFixed(3)} s</strong> estimated</span>
            <span><strong>{signedSeconds(comparison.delta_s)}</strong> lap delta</span>
          </div>
          <p className="apex-evidence-note">
            Observed lap {result.baseline?.lap_number} with the fastest matched segment from lap {result.alternate?.donor_lap_number}.
            The rest of the lap stays fixed. {result.matching?.matched_donor_count} matched laps.
          </p>
          {range?.every(Number.isFinite) && (
            <p className="apex-evidence-note">
              Sensitivity range {signedSeconds(range[0])} to {signedSeconds(range[1])}.
              {!result.uncertainty?.sign_robust && " The evidence does not establish a consistent gain."}
            </p>
          )}
        </>
      )}
      <details className="apex-evidence-note">
        <summary>Method and limits</summary>
        <p>Matches speeds at the ends of a roughly 240 m window. A faster segment does not establish what caused the difference or whether a driver could repeat it.</p>
        {result?.fixed_assumptions?.length ? <ul className="list-disc pl-5">{result.fixed_assumptions.map((value) => <li key={value}>{value}</li>)}</ul> : null}
      </details>
    </section>
  );
}
