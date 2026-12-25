import { describe, expect, it } from "vitest";
import {
  clampInitialReplayStart,
  filterMoments,
  formatDelta,
  formatEventTime,
  formatPitCompounds,
  formatPitDuration,
  formatReplayTime,
  isFilteredEmpty,
  motiveLabel,
  type ReplayMoment,
} from "./replayMoments";

const moment = (overrides: Partial<ReplayMoment>): ReplayMoment => ({
  id: "m",
  kind: "pit",
  event_time_s: 100,
  lap_number: 5,
  title: "Moment",
  summary: "Summary",
  facts: {},
  seekable: true,
  seek_time_s: 100,
  ...overrides,
});

describe("replayMoments helpers", () => {
  it("filters overtakes, pits and both flag kinds", () => {
    const list = [
      moment({ id: "o", kind: "overtake" }),
      moment({ id: "p", kind: "pit" }),
      moment({ id: "f", kind: "flag" }),
      moment({ id: "s", kind: "safety_car" }),
    ];
    expect(filterMoments(list, "all").map((m) => m.id)).toEqual(["o", "p", "f", "s"]);
    expect(filterMoments(list, "overtake").map((m) => m.id)).toEqual(["o"]);
    expect(filterMoments(list, "pit").map((m) => m.id)).toEqual(["p"]);
    expect(filterMoments(list, "flag").map((m) => m.id)).toEqual(["f", "s"]);
    expect(isFilteredEmpty(list, filterMoments(list, "overtake"))).toBe(false);
    expect(isFilteredEmpty(list, [])).toBe(true);
  });

  it("formats event times without inventing missing values", () => {
    expect(formatReplayTime(3735.99)).toBe("62:16.0");
    expect(formatReplayTime(258)).toBe("4:18.0");
    expect(formatReplayTime(null)).toBe("--:--");
    expect(formatReplayTime(Number.NaN)).toBe("--:--");
    expect(formatEventTime(null)).toBe("time not recorded");
    expect(formatEventTime(258)).toBe("t=4:18.0");
    expect(formatDelta(-12.4)).toBe("12s before");
    expect(formatDelta(3.25)).toBe("3.3s after");
    expect(formatDelta(0)).toBe("same time");
  });

  it("keeps pit duration honest when missing or non-comparable", () => {
    expect(formatPitDuration({ duration_status: "observed", duration_s: 24 })).toBe("24.0s");
    expect(formatPitDuration({ duration_status: "not_recorded", duration_s: null })).toBe("Not recorded");
    expect(formatPitDuration({ duration_status: "excluded_outlier", duration_s: null })).toBe(
      "Not comparable"
    );
    expect(formatPitDuration(undefined)).toBe("Not recorded");
    expect(formatPitCompounds({ compound: "SOFT", compound_after: "HARD" })).toBe("SOFT → HARD");
    expect(formatPitCompounds({ compound: "SOFT" })).toBe("SOFT → next compound not recorded");
  });

  it("labels motives as unknown, inferred or recorded explicitly", () => {
    expect(motiveLabel({ label: "Unknown", status: "unknown", inferred: false })).toBe(
      "Motive: Unknown (not inferred)"
    );
    expect(motiveLabel({ label: "Undercut", status: "inferred", inferred: true })).toBe("Inferred motive: Undercut");
    expect(motiveLabel({ label: "Recorded penalty", status: "recorded", inferred: false })).toBe(
      "Motive: Recorded penalty (recorded)"
    );
    expect(motiveLabel(null)).toBe("Motive: Unknown (not inferred)");
  });

  it("clamps initial replay start inside [min_time_s, max(min_time_s, max_time_s - 60)]", () => {
    expect(clampInitialReplayStart(100, 5000, 420)).toBe(420);
    expect(clampInitialReplayStart(100, 5000, 10)).toBe(100);
    expect(clampInitialReplayStart(100, 140, 310)).toBe(100);
    expect(clampInitialReplayStart(100, 220, 310)).toBe(160);
    expect(clampInitialReplayStart(null, 100, 210)).toBe(40);
    expect(clampInitialReplayStart(50, null, Number.NaN)).toBe(50);
  });
});
