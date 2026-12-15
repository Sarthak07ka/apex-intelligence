"""Projection onto an observed racing line, with conservative abstention."""
from dataclasses import dataclass
import math

MONACO_LAYOUT = {
    "id": "monaco-2024-race-v1",
    "circuit_id": "monaco",
    "season": 2024,
    "round": 8,
    "official_length_m": 3337,
    "official_corner_numbers": list(range(1, 20)),
    "reference": "https://www.fia.com/sites/default/files/decision-document/2024%20Monaco%20Event%20-%20Circuit%20Map%20-%20Monaco%202024.pdf",
    "reference_version": "2, issued 2024-05-18",
    "registered_corners": [],
    "pit_lane_geometry": None,
}


@dataclass(frozen=True)
class Segment:
    x: float
    y: float
    dx: float
    dy: float
    length: float
    start: float


class RacingLine:
    """Sampled 2D path in native coordinates, ordered in direction of travel."""

    def __init__(self, points):
        coordinates = [(p["X"], p["Y"]) for p in points]
        if len(coordinates) < 3 or not all(
            math.isfinite(value) for pair in coordinates for value in pair
        ):
            raise ValueError("A racing line needs at least three finite points")
        self.segments = []
        self.length = 0.0
        for (x, y), (end_x, end_y) in zip(coordinates, coordinates[1:]):
            dx, dy = end_x - x, end_y - y
            length = math.hypot(dx, dy)
            if length:
                self.segments.append(Segment(x, y, dx, dy, length, self.length))
                self.length += length
        if len(self.segments) < 2:
            raise ValueError("Too few distinct points")
        self.closure_gap = math.dist(coordinates[0], coordinates[-1])

    def match(self, x, y, *, pit=None, max_residual=150.0,
              ambiguity_margin=30.0, min_separation=400.0):
        """Return along-line coordinate or abstain for pit/off-line/ambiguous samples.

        Thresholds use source units and are provisional. Pit context must be
        supplied independently. This matcher cannot distinguish parallel pit
        and track geometry from proximity alone.
        """
        if pit is True:
            return {"status": "pit_excluded", "corner": None}
        if pit is not False:
            return {"status": "pit_context_unknown", "corner": None}
        if not (math.isfinite(x) and math.isfinite(y)):
            return {"status": "invalid_location", "corner": None}
        distances = []
        for segment in self.segments:
            offset = ((x - segment.x) * segment.dx + (y - segment.y) * segment.dy)
            fraction = min(1.0, max(0.0, offset / (segment.length ** 2)))
            residual = math.hypot(x - segment.x - fraction * segment.dx,
                                  y - segment.y - fraction * segment.dy)
            distances.append((residual, segment.start + fraction * segment.length))
        best, progress = min(distances)
        if best > max_residual:
            return {"status": "off_reference", "residual": best, "corner": None}
        for residual, candidate in distances:
            separation = abs(candidate - progress)
            if self.closure_gap <= max_residual:
                separation = min(separation, self.length - separation)
            if separation >= min_separation and residual <= best + ambiguity_margin:
                return {"status": "ambiguous", "residual": best, "corner": None}
        return {"status": "estimated", "residual": best, "progress": progress,
                "lap_fraction": progress / self.length, "corner": None}


def layout_geometry(slice_data):
    """Get a local source-coordinate geometry response for the Monaco slice."""
    geometry = slice_data.get("geometry") or {}
    points = geometry.get("points", [])
    if not points:
        return {**MONACO_LAYOUT, "geometry": None}
    line = RacingLine(points)
    return {**MONACO_LAYOUT, "geometry": {
        "type": "observed_racing_line", "points": points, "units": "source_coordinate_units",
        "driver": geometry.get("driver"), "lap": geometry.get("lap"),
        "path_length": line.length, "closure_gap": line.closure_gap,
        "direction": "point_order", "source": slice_data.get("source_url"),
    }}


if __name__ == "__main__":
    import json
    from pathlib import Path
    import tempfile
    import os

    data = Path(__file__).resolve().parent / "data"
    source = data / "2024_8.json"
    output = data / "2024_8_layout.json"
    payload = layout_geometry(json.loads(source.read_text(encoding="utf-8")))
    with tempfile.NamedTemporaryFile(mode="w", dir=data, encoding="utf-8", delete=False) as fp:
        temp_path = fp.name
        json.dump(payload, fp, allow_nan=False, separators=(",", ":"))
    os.replace(temp_path, output)
    print(output)
