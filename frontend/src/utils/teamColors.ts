/** Official Formula 1 constructor livery colors (2022–2026+) for F1 TV-style timing strips & charts. */
export const TEAM_COLORS: Record<string, string> = {
  red_bull: "#3671C6",
  red_bull_racing: "#3671C6",
  ferrari: "#E8002D",
  mercedes: "#27F4D2",
  mclaren: "#FF8000",
  aston_martin: "#229971",
  alpine: "#FF87BC",
  williams: "#64C4FF",
  alphatauri: "#5E8FAA",
  rb: "#6692FF",
  racing_bulls: "#6692FF",
  alfa: "#C92D4B",
  alfa_romeo: "#C92D4B",
  sauber: "#52E252",
  kick_sauber: "#52E252",
  haas: "#B6BABD",
  cadillac: "#D4AF37",
  audi: "#FF2D16",
};

/** Official driver -> 2022–2026 primary constructor color fallback when constructor_id is omitted. */
const DRIVER_TEAM_FALLBACK: Record<string, string> = {
  VER: "#3671C6", PER: "#3671C6", LAW: "#6692FF",
  LEC: "#E8002D", SAI: "#E8002D", BEA: "#B6BABD",
  HAM: "#27F4D2", RUS: "#27F4D2", ANT: "#27F4D2",
  NOR: "#FF8000", PIA: "#FF8000", RIC: "#FF8000",
  ALO: "#229971", STR: "#229971", VET: "#229971",
  GAS: "#FF87BC", OCO: "#FF87BC", DOO: "#FF87BC",
  ALB: "#64C4FF", SAR: "#64C4FF", COL: "#64C4FF", LAT: "#64C4FF", DEV: "#64C4FF",
  TSU: "#6692FF",
  BOT: "#52E252", ZHO: "#52E252", BOR: "#52E252",
  MAG: "#B6BABD", HUL: "#B6BABD", MSC: "#B6BABD",
};

export function getTeamColor(constructorId?: string | null, driverCode?: string | null): string {
  if (constructorId) {
    const key = constructorId.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    if (TEAM_COLORS[key]) return TEAM_COLORS[key];
    for (const [k, color] of Object.entries(TEAM_COLORS)) {
      if (key.includes(k)) return color;
    }
  }
  if (driverCode) {
    const code = driverCode.toUpperCase();
    if (DRIVER_TEAM_FALLBACK[code]) return DRIVER_TEAM_FALLBACK[code];
  }
  return "#A1A1AA";
}

/** Pirelli tyre compound ring colors per official F1 broadcast graphics. */
export function getCompoundColor(compound?: string | null): string {
  const c = (compound || "").toUpperCase();
  if (c.startsWith("S")) return "#FF3333";
  if (c.startsWith("M")) return "#F5C518";
  if (c.startsWith("H")) return "#F4F4F5";
  if (c.startsWith("I")) return "#00D67D";
  if (c.startsWith("W")) return "#2D9CDB";
  return "#71717A";
}
