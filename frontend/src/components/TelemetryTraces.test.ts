import { describe, expect, it } from "vitest";
import { buildSegmentedPath } from "./TelemetryTraces";

describe("TelemetryTraces buildSegmentedPath", () => {
  it("breaks SVG path across null and non-finite samples instead of plotting zeros", () => {
    const path = buildSegmentedPath(
      [0, 100, 200, 300, 400],
      [250, 260, null, 280, Number.NaN],
      (d) => d,
      (v) => v
    );
    expect(path).toBe("M0.0,250.0 L100.0,260.0 M300.0,280.0");
  });

  it("returns empty string when all values are missing", () => {
    const path = buildSegmentedPath(
      [0, 100, 200],
      [null, null, null],
      (d) => d,
      (v) => v
    );
    expect(path).toBe("");
  });

  it("safely returns empty string for nullish trace arrays and breaks on non-finite coordinates", () => {
    expect(buildSegmentedPath(null, [1, 2], (d) => d, (v) => v)).toBe("");
    expect(buildSegmentedPath([0, 100], null, (d) => d, (v) => v)).toBe("");
    const path = buildSegmentedPath(
      [0, 100, 200],
      [10, 20, 30],
      (d) => (d === 100 ? Number.NaN : d),
      (v) => v
    );
    expect(path).toBe("M0.0,10.0 M200.0,30.0");
  });
});
