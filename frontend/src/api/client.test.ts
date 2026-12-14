import { describe, expect, it } from "vitest";
import { COMPOUND_COLORS } from "../components/StatusBadge";
import { getLiveWsUrl } from "./client";

describe("APEX Frontend Core Helpers", () => {
  it("builds valid WebSocket URL for live stream", () => {
    const url = getLiveWsUrl();
    expect(url).toMatch(/^wss?:\/\/.+\/api\/v1\/live\/ws$/);
  });

  it("maps standard Pirelli compound colors", () => {
    expect(COMPOUND_COLORS.SOFT).toBe("#E8002D");
    expect(COMPOUND_COLORS.MEDIUM).toBe("#FACC15");
    expect(COMPOUND_COLORS.HARD).toBe("#E2E8F0");
  });
});
