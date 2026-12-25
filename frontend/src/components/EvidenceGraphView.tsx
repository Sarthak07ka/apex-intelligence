import React, { useMemo, useState } from "react";
import { InfoTooltip } from "../components/InfoTooltip";

interface GraphNode {
  id: string;
  type: string;
  label: string;
  meta?: Record<string, any>;
}

interface GraphEdge {
  source: string;
  target: string;
  relation: string;
}

const NODE_COLORS: Record<string, string> = {
  RESEARCH_FINDING: "#E10600",
  RACE: "#2D9CDB",
  ENCOUNTER: "#F5C518",
  OVERTAKE: "#00D67D",
  DRIVER: "#F4F4F5",
  SOURCE_PROVENANCE: "#C084FC",
};

const TYPE_LABELS: Record<string, string> = {
  RESEARCH_FINDING: "Finding",
  RACE: "Race",
  ENCOUNTER: "Encounter",
  OVERTAKE: "Overtake",
  DRIVER: "Driver",
  SOURCE_PROVENANCE: "Source",
};

function formatMetaValue(val: unknown): string {
  if (val == null) return "—";
  if (typeof val === "number") return Number.isInteger(val) ? val.toLocaleString() : val.toFixed(3);
  if (typeof val === "boolean") return val ? "Yes" : "No";
  if (typeof val === "object") return JSON.stringify(val);
  return String(val);
}

export const EvidenceGraphView: React.FC<{ nodes: GraphNode[]; edges: GraphEdge[] }> = ({ nodes, edges }) => {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  const layout = useMemo(() => {
    if (!nodes || nodes.length === 0) return null;
    const layers = ["RESEARCH_FINDING", "RACE", "ENCOUNTER", "OVERTAKE", "DRIVER", "SOURCE_PROVENANCE"];
    const grouped: Record<string, GraphNode[]> = {};
    for (const n of nodes) {
      (grouped[n.type] ||= []).push(n);
    }
    const activeLayers = layers.filter((l) => (grouped[l] || []).length > 0);
    // Include any unexpected node types gracefully.
    for (const t of Object.keys(grouped)) {
      if (!activeLayers.includes(t)) activeLayers.push(t);
    }

    const nodeW = 166;
    const nodeH = 44;
    const colGap = 28;
    const rowGap = 40;
    const padX = 24;
    const padY = 22;
    const maxPerLayer = Math.max(1, ...activeLayers.map((l) => (grouped[l] || []).length));
    const W = Math.max(760, maxPerLayer * (nodeW + colGap) - colGap + padX * 2);
    const H = Math.max(240, activeLayers.length * (nodeH + rowGap) - rowGap + padY * 2);

    const pos = new Map<string, { x: number; y: number }>();
    activeLayers.forEach((layer, li) => {
      const arr = grouped[layer] || [];
      const y = padY + li * (nodeH + rowGap) + nodeH / 2;
      const totalRowW = arr.length * nodeW + Math.max(0, arr.length - 1) * colGap;
      const startX = (W - totalRowW) / 2;
      arr.forEach((node, ni) => {
        const x = startX + ni * (nodeW + colGap) + nodeW / 2;
        pos.set(node.id, { x, y });
      });
    });

    return { W, H, nodeW, nodeH, pos };
  }, [nodes]);

  const connectedIds = useMemo(() => {
    if (!hoveredId) return null;
    const set = new Set<string>([hoveredId]);
    for (const e of edges) {
      if (e.source === hoveredId) set.add(e.target);
      if (e.target === hoveredId) set.add(e.source);
    }
    return set;
  }, [hoveredId, edges]);

  if (!layout || !nodes || nodes.length === 0) return null;

  const { W, H, nodeW, nodeH, pos } = layout;

  return (
    <div className="apex-well bg-[#09090B] border-[#26262E] p-3 overflow-x-auto apex-scrollbar">
      <div className="relative mx-auto" style={{ width: W, height: H }}>
        {/* Edge SVG Layer */}
        <svg
          width={W}
          height={H}
          viewBox={`0 0 ${W} ${H}`}
          className="absolute inset-0 pointer-events-none"
        >
          {edges.map((e, i) => {
            const s = pos.get(e.source);
            const t = pos.get(e.target);
            if (!s || !t) return null;
            const isHighlighted = hoveredId != null && (e.source === hoveredId || e.target === hoveredId);
            const isDimmed = hoveredId != null && !isHighlighted;
            const srcNode = nodes.find((n) => n.id === e.source);
            const strokeColor = isHighlighted ? (NODE_COLORS[srcNode?.type || ""] || "#FAFAFA") : "#26262E";
            const midY = (s.y + t.y) / 2;
            const d = `M ${s.x} ${s.y + nodeH / 2} C ${s.x} ${midY}, ${t.x} ${midY}, ${t.x} ${t.y - nodeH / 2}`;
            return (
              <path
                key={`${e.source}-${e.target}-${i}`}
                d={d}
                fill="none"
                stroke={strokeColor}
                strokeWidth={isHighlighted ? 2 : 1.2}
                strokeOpacity={isDimmed ? 0.25 : isHighlighted ? 0.95 : 0.85}
                style={{ transition: "stroke 180ms ease, stroke-opacity 180ms ease, stroke-width 180ms ease" }}
              />
            );
          })}
        </svg>

        {/* Interactive Node Cards with InfoTooltip */}
        {nodes.map((n) => {
          const p = pos.get(n.id);
          if (!p) return null;
          const col = NODE_COLORS[n.type] || "#A1A1AA";
          const safeLabel = String(n.label ?? "");
          const shortLbl = safeLabel.length > 21 ? `${safeLabel.slice(0, 19)}…` : safeLabel;
          const isHovered = hoveredId === n.id;
          const isDimmed = connectedIds != null && !connectedIds.has(n.id);
          const metaEntries = Object.entries(n.meta || {}).filter(([, v]) => v !== undefined && v !== null && v !== "");
          const tooltipBody = [
            safeLabel,
            ...(metaEntries.length > 0 ? metaEntries.map(([k, v]) => `${k.replace(/_/g, " ")}: ${formatMetaValue(v)}`) : []),
          ].join(" · ");

          return (
            <div
              key={n.id}
              style={{
                position: "absolute",
                left: p.x - nodeW / 2,
                top: p.y - nodeH / 2,
                width: nodeW,
                height: nodeH,
                opacity: isDimmed ? 0.35 : 1,
                transition: "opacity 180ms ease, transform 180ms ease",
                transform: isHovered ? "translateY(-1px)" : "translateY(0)",
              }}
              onMouseEnter={() => setHoveredId(n.id)}
              onMouseLeave={() => setHoveredId(null)}
            >
              <InfoTooltip
                title={`${TYPE_LABELS[n.type] || n.type.replace(/_/g, " ")}`}
                content={tooltipBody}
                side="top"
              >
                <div
                  className="w-full h-full rounded bg-[#141418] px-2.5 py-1.5 flex flex-col justify-center cursor-default overflow-hidden"
                  style={{
                    border: `1px solid ${isHovered ? col : "#26262E"}`,
                    borderTop: `2px solid ${col}`,
                    boxShadow: isHovered ? `0 0 0 1px ${col}40, 0 6px 18px rgba(0,0,0,0.45)` : "0 2px 6px rgba(0,0,0,0.3)",
                    transition: "border-color 180ms ease, box-shadow 180ms ease",
                  }}
                >
                  <div
                    className="text-[8.5px] font-mono-num font-semibold uppercase tracking-wider leading-tight truncate"
                    style={{ color: col }}
                  >
                    {TYPE_LABELS[n.type] || n.type.replace(/_/g, " ")}
                  </div>
                  <div className="text-[11px] font-medium text-[#FAFAFA] leading-tight truncate mt-0.5">
                    {shortLbl}
                  </div>
                </div>
              </InfoTooltip>
            </div>
          );
        })}
      </div>
    </div>
  );
};
