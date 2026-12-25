import { describe, expect, it } from "vitest";
import { getReconnectDelayMs, isStreamActive } from "./LivePitWall";

describe("LivePitWall stream helpers", () => {
  it("computes exponential reconnect backoff capped at 8s", () => {
    expect(getReconnectDelayMs(0)).toBe(1000);
    expect(getReconnectDelayMs(1)).toBe(2000);
    expect(getReconnectDelayMs(2)).toBe(4000);
    expect(getReconnectDelayMs(3)).toBe(8000);
    expect(getReconnectDelayMs(4)).toBe(8000);
    expect(getReconnectDelayMs(12)).toBe(8000);
    expect(getReconnectDelayMs(-3)).toBe(1000);
    expect(getReconnectDelayMs(Number.NaN)).toBe(1000);
  });

  it("detects active non-IDLE streams for auto-reconnect on mount", () => {
    expect(isStreamActive(null)).toBe(false);
    expect(isStreamActive({ mode: "IDLE" })).toBe(false);
    expect(isStreamActive({ active: false, mode: "IDLE" })).toBe(false);
    expect(isStreamActive({ active: true, mode: "IDLE" })).toBe(true);
    expect(isStreamActive({ active: false, mode: "HISTORICAL_EMULATOR" })).toBe(true);
    expect(isStreamActive({ mode: "OPENF1_LIVE" })).toBe(true);
  });
});
