import { useEffect, useState } from "react";
import { Activity, ChevronRight } from "lucide-react";
import { apiGet } from "../api/client";

interface CornerEvidence {
  corner_number: number;
  name: string | null;
  assigned_overtakes: number | null;
  sampled_sessions: number;
  sampled_passages: number;
  overtakes_per_1000_passages: number | null;
}

interface Study {
  corners: CornerEvidence[];
  sampled_sessions: number;
  unassigned_overtakes: number;
}

export function CornerOvertakeStudy({ circuitId, seasons, selectedCorner, onSelect }: {
  circuitId: string;
  seasons: number[];
  selectedCorner: number | null;
  onSelect: (corner: number) => void;
}) {
  const [season, setSeason] = useState("");
  const [result, setResult] = useState<Study | null>(null);
  const [error, setError] = useState(false);
  const [sort, setSort] = useState<"track" | "passes">("track");

  useEffect(() => {
    const controller = new AbortController();
    setResult(null);
    setError(false);
    const suffix = season ? `?season=${season}` : "";
    apiGet<Study>(`/circuits/${encodeURIComponent(circuitId)}/overtake-study${suffix}`, controller.signal)
      .then((data) => { if (!controller.signal.aborted) setResult(data); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [circuitId, season]);

  const corners = result?.corners ?? [];
  const ordered = sort === "track" ? corners : [...corners].sort(
    (a, b) => (b.assigned_overtakes ?? -1) - (a.assigned_overtakes ?? -1),
  );
  const maximum = Math.max(1, ...corners.map((corner) => corner.assigned_overtakes ?? 0));

  return (
    <section className="apex-panel apex-evidence" aria-labelledby="corner-evidence-title">
      <header className="apex-evidence-header">
        <div>
          <h2 id="corner-evidence-title"><Activity size={17} /> Overtakes by corner</h2>
          <p>Genuine passes counted at the attributed completion corner.</p>
        </div>
        <div className="apex-evidence-controls">
          <select aria-label="Corner study season" value={season} onChange={(event) => setSeason(event.target.value)}>
            <option value="">All seasons</option>
            {seasons.map((year) => <option key={year} value={year}>{year}</option>)}
          </select>
          <select aria-label="Sort corners" value={sort} onChange={(event) => setSort(event.target.value === "passes" ? "passes" : "track")}>
            <option value="track">Track order</option>
            <option value="passes">Most passes</option>
          </select>
        </div>
      </header>
      {error && <p className="apex-evidence-note" role="alert">Could not load corner evidence.</p>}
      {!result && !error && <p className="apex-evidence-note" role="status">Loading corner evidence…</p>}
      {result && (
        <>
          <div className="apex-evidence-summary">
            <span><strong>{result.sampled_sessions}</strong> sessions with sampled passages</span>
            <span><strong>{result.unassigned_overtakes}</strong> recorded passes without a corner assignment</span>
          </div>
          {ordered.length > 0 ? (
            <div className="apex-evidence-rows">
              {ordered.map((corner) => (
                <button
                  key={corner.corner_number}
                  type="button"
                  aria-pressed={selectedCorner === corner.corner_number}
                  onClick={() => onSelect(corner.corner_number)}
                  className="apex-evidence-row"
                >
                  <span className="apex-evidence-label"><strong>{corner.name ?? `Turn ${corner.corner_number}`}</strong>{corner.name && <small>T{corner.corner_number}</small>}</span>
                  <span className="apex-evidence-meter" aria-hidden="true">
                    <span style={{ transform: `scaleX(${(corner.assigned_overtakes ?? 0) / maximum})` }} />
                  </span>
                  <span className="apex-evidence-count">{corner.assigned_overtakes === null ? "No evidence" : `${corner.assigned_overtakes} ${corner.assigned_overtakes === 1 ? "pass" : "passes"}`}</span>
                  <span className="apex-evidence-rate">
                    {corner.overtakes_per_1000_passages === null
                      ? "No sampled passages"
                      : `${corner.overtakes_per_1000_passages.toLocaleString()} per 1,000 · ${corner.sampled_passages.toLocaleString()} sampled`}
                  </span>
                  <ChevronRight size={14} aria-hidden="true" />
                </button>
              ))}
            </div>
          ) : <p className="apex-evidence-note">Corner evidence is unavailable for this layout.</p>}
          <p className="apex-evidence-note">
            Rates use passes and driver-lap passages from the same sampled sessions. Zero means no assigned passes in the available sample. Nearest-corner assignments may include adjacent straights.
          </p>
        </>
      )}
    </section>
  );
}
