import React from "react";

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
  RESEARCH_FINDING: "#00D2BE",
  RACE: "#38BDF8",
  ENCOUNTER: "#F59E0B",
  OVERTAKE: "#10B981",
  DRIVER: "#E2E8F0",
  SOURCE_PROVENANCE: "#A855F7",
};

export const EvidenceGraphView: React.FC<{ nodes: GraphNode[]; edges: GraphEdge[] }> = ({ nodes, edges }) => {
  if (!nodes || nodes.length === 0) return null;

  const layers = ["RESEARCH_FINDING", "RACE", "ENCOUNTER", "OVERTAKE", "DRIVER", "SOURCE_PROVENANCE"];
  const grouped: Record<string, GraphNode[]> = {};
  for (const n of nodes) {
    (grouped[n.type] ||= []).push(n);
  }
  const activeLayers = layers.filter((l) => (grouped[l] || []).length > 0);
  const maxPerLayer = Math.max(1, ...activeLayers.map((l) => (grouped[l] || []).length));
  const W = Math.max(760, maxPerLayer * 142 + 40);
  const H = Math.max(240, activeLayers.length * 64 + 20);
  const pos = new Map<string, { x: number; y: number }>();

  activeLayers.forEach((layer, li) => {
    const arr = grouped[layer] || [];
    const y = 34 + li * 62;
    arr.forEach((node, ni) => {
      const x = ((ni + 1) / (arr.length + 1)) * (W - 40) + 20;
      pos.set(node.id, { x, y });
    });
  });

  return (
    <div className="apex-well p-2 overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto min-w-[620px]">
        {edges.map((e, i) => {
          const s = pos.get(e.source);
          const t = pos.get(e.target);
          if (!s || !t) return null;
          return (
            <line
              key={i}
              x1={s.x}
              y1={s.y}
              x2={t.x}
              y2={t.y}
              stroke="#2C3746"
              strokeWidth="1.2"
            />
          );
        })}
        {nodes.map((n) => {
          const p = pos.get(n.id);
          if (!p) return null;
          const col = NODE_COLORS[n.type] || "#94A3B8";
          const safeLabel = String(n.label ?? "");
          const shortLbl = safeLabel.length > 20 ? `${safeLabel.slice(0, 18)}…` : safeLabel;
          return (
            <g key={n.id}>
              <rect
                x={p.x - 62}
                y={p.y - 14}
                width={124}
                height={28}
                rx={4}
                fill="#0E1217"
                stroke={col}
                strokeWidth="1.2"
              />
              <text
                x={p.x}
                y={p.y - 2}
                textAnchor="middle"
                fontSize="8"
                fontFamily="JetBrains Mono, monospace"
                fill={col}
              >
                {n.type}
              </text>
              <text
                x={p.x}
                y={p.y + 9}
                textAnchor="middle"
                fontSize="9"
                fontFamily="Inter, sans-serif"
                fill="#EDF2F7"
              >
                {shortLbl}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
