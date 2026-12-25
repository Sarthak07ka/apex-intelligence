import { describe, expect, it } from "vitest";
import { parseStrategyInputs } from "./StrategyPitWall";

const base = {
  fromLap: "18",
  pitLap1: "22",
  pitLap2: "",
  pitLoss: "21.5",
  scProb: "0.018",
  degMult: "1.0",
};

describe("StrategyPitWall parseStrategyInputs", () => {
  it("rounds fractional lap inputs to integers and clamps numeric bounds", () => {
    const res = parseStrategyInputs({
      fromLap: "18.4",
      pitLap1: "22.5",
      pitLap2: "41.6",
      pitLoss: "60",
      scProb: "-0.1",
      degMult: "5.0",
    });
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.value).toEqual({
        fromLap: 18,
        pitLap1: 23,
        pitLap2: 42,
        pitLoss: 45,
        scProb: 0,
        degMult: 3.0,
      });
    }
  });

  it("rejects empty required inputs instead of coercing to zero", () => {
    expect(parseStrategyInputs({ ...base, fromLap: "" }).ok).toBe(false);
    expect(parseStrategyInputs({ ...base, pitLap1: "   " }).ok).toBe(false);
    expect(parseStrategyInputs({ ...base, pitLoss: "" }).ok).toBe(false);
  });

  it("drops optional Stop 2 when equal to Stop 1 after rounding and rejects invalid values", () => {
    const same = parseStrategyInputs({ ...base, pitLap1: "22", pitLap2: "22.2" });
    expect(same.ok).toBe(true);
    if (same.ok) expect(same.value.pitLap2).toBeNull();

    expect(parseStrategyInputs({ ...base, pitLap2: "abc" }).ok).toBe(false);
    expect(parseStrategyInputs({ ...base, pitLap2: "150" }).ok).toBe(false);
  });
});
