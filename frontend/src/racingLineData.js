export const finite = Number.isFinite;
export const connected = (a, b) => a && b && b.t > a.t && b.t - a.t <= 1.5
  && b.d > a.d && b.d - a.d <= 130;

export function prepareTrace(trace) {
  const first = trace.rows.find(row => finite(row[0]) && finite(row[1]));
  const samples = [];
  if (first) for (const [time, distance, x, y, speed, throttle, brake, source] of trace.rows) {
    if (!finite(time) || !finite(distance)) continue;
    const d = distance - first[1];
    const t = time - first[0];
    if (samples.length && (d <= samples.at(-1).d || t <= samples.at(-1).t)) continue;
    samples.push({d, t, x, y, speed, throttle, brake: typeof brake === 'boolean' ? Number(brake) : null, source});
  }
  return {...trace, samples};
}

export function elapsedAt(samples, distance) {
  const index = samples.findIndex(point => point.d >= distance);
  if (index < 0) return null;
  const right = samples[index];
  if (right.d === distance) return right.t;
  const left = samples[index - 1];
  return connected(left, right)
    ? left.t + (right.t - left.t) * (distance - left.d) / (right.d - left.d)
    : null;
}

export function nearest(samples, distance, tolerance = Infinity) {
  const result = samples.reduce((best, point) =>
    !best || Math.abs(point.d - distance) < Math.abs(best.d - distance) ? point : best, null);
  return result && Math.abs(result.d - distance) <= tolerance ? result : null;
}

export function summarize(samples, from, to, anchor = null) {
  const points = samples.filter(point => point.d >= from && point.d <= to);
  const speed = points.filter(point => finite(point.speed));
  const brake = points.find((point, index) =>
    point.brake === 1 && points[index - 1]?.brake === 0 && connected(points[index - 1], point));
  const previousBrake = brake ? points[points.indexOf(brake) - 1] : null;
  const start = elapsedAt(samples, from);
  const end = elapsedAt(samples, to);
  const contiguous = points.length > 0 && points.every((point, index) => !index || connected(points[index - 1], point));
  return {
    count: points.length,
    entry: nearest(speed, from, 70)?.speed,
    apex: anchor === null ? null : nearest(speed, anchor, 70)?.speed,
    minimum: speed.length ? Math.min(...speed.map(point => point.speed)) : null,
    exit: nearest(speed, to, 70)?.speed,
    brake: brake ? [previousBrake.d, brake.d] : null,
    time: contiguous && start !== null && end !== null ? end - start : null,
  };
}
