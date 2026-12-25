from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from apex.v2_interfaces import HMMCircuitMapMatcher, v2_registry


class GeospatialMapMatcher:
    """Associates (X, Y) or track-distance observations with numbered circuit corners and segments."""

    def __init__(self, circuit: Dict[str, Any]) -> None:
        self.circuit = circuit
        self.corners: List[Dict[str, Any]] = sorted(
            circuit.get("corners", []), key=lambda c: float(c["distance_m"])
        )
        self.length_m: float = float(circuit.get("length_m") or 5000.0)
        self.geometry: List[Dict[str, Any]] = circuit.get("geometry", [])
        if self.corners:
            self._corner_xy = np.array([[c["x"], c["y"]] for c in self.corners], dtype=np.float64)
            self._corner_dist = np.array([c["distance_m"] for c in self.corners], dtype=np.float64)
            self._corner_nums = [int(c["number"]) for c in self.corners]
        else:
            self._corner_xy = np.empty((0, 2))
            self._corner_dist = np.empty((0,))
            self._corner_nums = []

        if self.geometry:
            self._geom_xy = np.array([[g["x"], g["y"]] for g in self.geometry], dtype=np.float64)
            self._geom_d = np.array([g["d"] for g in self.geometry], dtype=np.float64)
        else:
            self._geom_xy = np.empty((0, 2))
            self._geom_d = np.empty((0,))

    def match_point(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        lap_distance_m: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Returns matched corner number, phase (ENTRY/APEX/EXIT/STRAIGHT), distance_m, and uncertainty."""
        if not self.corners:
            return {"corner_number": None, "phase": "UNKNOWN", "distance_m": lap_distance_m, "uncertainty_m": None}

        # Prefer lap_distance_m when available; cross-check with XY for closely positioned segments/hairpins
        dist = lap_distance_m
        uncertainty_m = float(self.circuit.get("registration_uncertainty_m") or 12.0)

        if dist is None and x is not None and y is not None and len(self._geom_xy) > 0:
            pt = np.array([x, y], dtype=np.float64)
            dists = np.linalg.norm(self._geom_xy - pt, axis=1)
            idx = int(np.argmin(dists))
            dist = float(self._geom_d[idx])
            uncertainty_m = round(max(uncertainty_m, float(dists[idx]) / 10.0), 1)  # FastF1 XY is in 1/10m units

        if dist is None:
            return {"corner_number": None, "phase": "UNKNOWN", "distance_m": None, "uncertainty_m": None}

        track_len = max(float(self.length_m), 1.0)
        dist_mod = dist % track_len
        diffs = self._corner_dist - dist_mod
        # Wrap-around distance
        abs_diffs = np.minimum(np.abs(diffs), track_len - np.abs(diffs))
        nearest_idx = int(np.argmin(abs_diffs))
        cnum = self._corner_nums[nearest_idx]
        signed_delta = self._shortest_signed_delta(dist_mod - self._corner_dist[nearest_idx], track_len)

        # If XY is also given and nearest corner by distance is >150m away in XY, check XY-nearest
        if x is not None and y is not None and len(self._corner_xy) > 0:
            xy_dists = np.linalg.norm(self._corner_xy - np.array([x, y]), axis=1)
            xy_idx = int(np.argmin(xy_dists))
            if abs_diffs[nearest_idx] > 180.0 and xy_dists[xy_idx] < 600.0:
                cnum = self._corner_nums[xy_idx]
                signed_delta = self._shortest_signed_delta(dist_mod - self._corner_dist[xy_idx], track_len)

        if -120.0 <= signed_delta < -25.0:
            phase = "CORNER_ENTRY"
        elif -25.0 <= signed_delta <= 25.0:
            phase = "APEX"
        elif 25.0 < signed_delta <= 130.0:
            phase = "CORNER_EXIT"
        else:
            phase = "STRAIGHT"

        return {
            "corner_number": cnum if phase != "STRAIGHT" or abs_diffs[nearest_idx] < 260.0 else None,
            "nearest_corner": cnum,
            "phase": phase,
            "distance_m": round(dist_mod, 1),
            "uncertainty_m": uncertainty_m,
        }

    @staticmethod
    def _shortest_signed_delta(delta: float, track_len: float) -> float:
        """Wraps a signed distance along a closed circuit into [-L/2, L/2)."""
        half = track_len / 2.0
        return float((delta + half) % track_len - half)

    def match_trajectory_hmm(self, xs: Sequence[float], ys: Sequence[float]) -> List[Dict[str, Any]]:
        """Runs Viterbi HMM trajectory matching via modular v2_interfaces slot."""
        cls = v2_registry.get("map_matcher") or HMMCircuitMapMatcher
        hmm = cls(self.circuit)
        return hmm.match_trajectory(xs, ys)

    def preceding_corners(self, corner_number: int, k: int = 2) -> List[int]:
        if not self._corner_nums or corner_number not in self._corner_nums:
            return []
        idx = self._corner_nums.index(corner_number)
        n = len(self._corner_nums)
        return [self._corner_nums[(idx - i) % n] for i in range(1, min(k + 1, n))]
