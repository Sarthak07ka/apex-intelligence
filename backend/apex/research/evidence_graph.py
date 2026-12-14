from __future__ import annotations

from typing import Any, Dict, List, Optional

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


class EvidenceGraphEngine:
    """Constructs traceable DAGs linking Research Finding -> Races -> Drivers -> Encounters -> Overtakes -> Source."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def build_finding_graph(self, finding_id: str) -> Dict[str, Any]:
        findings = self.sqlite.list_research_findings()
        f = next((x for x in findings if x["finding_id"] == finding_id), None)
        if not f:
            return {"found": False}

        nodes: List[Dict[str, Any]] = [
            {
                "id": finding_id,
                "type": "RESEARCH_FINDING",
                "label": f["title"],
                "meta": {"status": f["validation_status"], "n": f["sample_size"]},
            }
        ]
        edges: List[Dict[str, Any]] = []
        seen_nodes = {finding_id}

        def _add_node(nid: str, ntype: str, label: str, meta: Optional[Dict[str, Any]] = None) -> None:
            if nid not in seen_nodes:
                seen_nodes.add(nid)
                nodes.append({"id": nid, "type": ntype, "label": label, "meta": meta or {}})

        # Trace supporting evidence rows into DuckDB records
        for ev in f.get("supporting_evidence", [])[:8]:
            season = ev.get("season")
            rnd = ev.get("round_number")
            race_nid = f"RACE-{season}-{rnd}" if season and rnd else None
            if race_nid:
                _add_node(race_nid, "RACE", f"{season} R{int(rnd):02d}", {"season": season, "round": rnd})
                edges.append({"source": finding_id, "target": race_nid, "relation": "OBSERVED_IN"})

            eid = ev.get("encounter_id")
            oid = ev.get("overtake_id")
            drv = ev.get("attacker") or ev.get("driver") or ev.get("driver_code")
            if eid:
                _add_node(eid, "ENCOUNTER", eid, {"converted": ev.get("converted"), "tyre_delta": ev.get("tyre_age_delta")})
                if race_nid:
                    edges.append({"source": race_nid, "target": eid, "relation": "CONTAINS"})
                else:
                    edges.append({"source": finding_id, "target": eid, "relation": "EVIDENCED_BY"})
            if oid:
                _add_node(oid, "OVERTAKE", oid, {"corner": ev.get("completion_corner")})
                if race_nid:
                    edges.append({"source": race_nid, "target": oid, "relation": "CONTAINS"})
                else:
                    edges.append({"source": finding_id, "target": oid, "relation": "EVIDENCED_BY"})
            if drv:
                dnid = f"DRV-{drv}"
                _add_node(dnid, "DRIVER", str(drv))
                parent = eid or oid or race_nid or finding_id
                edges.append({"source": parent, "target": dnid, "relation": "INVOLVES"})

        # Add provenance source node
        src_nid = "SRC-OPENF1-JOLPICA-MV"
        _add_node(src_nid, "SOURCE_PROVENANCE", "OpenF1 + Jolpica + MultiViewer")
        edges.append({"source": finding_id, "target": src_nid, "relation": "DERIVED_FROM"})

        return {"found": True, "finding_id": finding_id, "nodes": nodes, "edges": edges}
