import * as THREE from 'three';

/**
 * Normalize circuit survey coordinates onto a unified meters-proportional
 * flat X-Z ground plane centered at (0, 0, 0). Preserves exact provider X:Y ratio.
 */
export function buildTrackSpace(points = [], targetSpan = 340) {
  const valid = (points || []).filter(
    (p) => Number.isFinite(Number(p?.x ?? p?.X)) && Number.isFinite(Number(p?.y ?? p?.Y)),
  );
  if (valid.length < 2) return null;

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const p of valid) {
    const px = Number(p.x ?? p.X);
    const py = Number(p.y ?? p.Y);
    if (px < minX) minX = px;
    if (px > maxX) maxX = px;
    if (py < minY) minY = py;
    if (py > maxY) maxY = py;
  }

  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  const span = Math.max(maxX - minX, maxY - minY, 1);
  const scale = targetSpan / span;

  const mapXY = (x, y, height = 0) => new THREE.Vector3((Number(x) - cx) * scale, height, (Number(y) - cy) * scale);
  const mapPoint = (pt, height = 0) => mapXY(pt.x ?? pt.X, pt.y ?? pt.Y, height);

  const worldPts = valid.map((p) => mapPoint(p, 0));
  const curve = new THREE.CatmullRomCurve3(worldPts, true, 'centripetal', 0.35);

  return {
    cx,
    cy,
    scale,
    spanWorld: targetSpan,
    points: valid,
    worldPts,
    curve,
    mapXY,
    mapPoint,
  };
}

/**
 * Sample track centerline curve with curvature & lateral normals for accurate
 * track boundary stripes, kerbs inside high-curvature corners, and speed coloring.
 */
export function sampleTrackProfile(trackSpace, sourcePoints = [], numSamples = 900) {
  const { curve } = trackSpace;
  const n = Math.max(240, numSamples);
  const pts = [];
  const tangents = [];
  const normals = [];
  const curvatures = [];
  const speeds = [];

  const hasSpeed = sourcePoints.some((p) => Number(p?.speed) > 0);
  const totalSrc = Math.max(1, sourcePoints.length);

  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const p = curve.getPointAt(t);
    const v = curve.getTangentAt(t).normalize();
    const norm = new THREE.Vector3(-v.z, 0, v.x).normalize();

    // Estimate signed discrete curvature via small +-dt tangent turning angle
    const dt = 0.004;
    const vPrev = curve.getTangentAt((t - dt + 1) % 1).normalize();
    const vNext = curve.getTangentAt((t + dt) % 1).normalize();
    const crossY = vPrev.x * vNext.z - vPrev.z * vNext.x;
    const dot = Math.min(1, Math.max(-1, vPrev.dot(vNext)));
    const kappa = Math.atan2(crossY, dot);

    let spd = null;
    if (hasSpeed && totalSrc > 1) {
      const fIdx = t * (totalSrc - 1);
      const i0 = Math.floor(fIdx);
      const i1 = Math.min(totalSrc - 1, i0 + 1);
      const a = fIdx - i0;
      const s0 = Number(sourcePoints[i0]?.speed);
      const s1 = Number(sourcePoints[i1]?.speed);
      if (Number.isFinite(s0) && Number.isFinite(s1)) spd = s0 + (s1 - s0) * a;
      else if (Number.isFinite(s0)) spd = s0;
    }

    pts.push(p);
    tangents.push(v);
    normals.push(norm);
    curvatures.push(kappa);
    speeds.push(spd);
  }

  return { n, pts, tangents, normals, curvatures, speeds, hasSpeed };
}

/** Smooth motorsport speed/intensity colormap returning RGB [0..1] */
export function speedToRgb(speedKmh, minSpd = 70, maxSpd = 335) {
  if (!Number.isFinite(speedKmh)) return [0.16, 0.21, 0.27];
  const t = Math.min(1, Math.max(0, (speedKmh - minSpd) / Math.max(1, maxSpd - minSpd)));
  // Deep Braking Red (#F22D40) -> Amber Apex (#F59E0B) -> Cool Cyan/Teal Straight (#22D3EE)
  if (t < 0.45) {
    const u = t / 0.45;
    return [0.95 - 0.02 * u, 0.18 + 0.44 * u, 0.25 - 0.19 * u];
  }
  const u = (t - 0.45) / 0.55;
  return [0.93 - 0.79 * u, 0.62 + 0.21 * u, 0.06 + 0.87 * u];
}
