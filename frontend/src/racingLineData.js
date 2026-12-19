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
    const previous = samples.at(-1);
    if (previous && (d <= previous.d || t <= previous.t)) continue;
    const sample = {d, t, x, y, speed, throttle, brake: typeof brake === 'boolean' ? Number(brake) : null, source};
    const interval = previous ? t-previous.t : null;
    sample.acceleration = connected(previous,sample) && interval>=.10 && finite(speed) && finite(previous.speed)
      ? (speed-previous.speed)/3.6/interval : null;
    samples.push(sample);
  }
  return {...trace, samples};
}

function lowerBound(samples, distance) {
  let low = 0;
  let high = samples.length;
  while (low < high) {
    const middle = (low+high) >>> 1;
    if (samples[middle].d < distance) low=middle+1;
    else high=middle;
  }
  return low;
}

export function elapsedAt(samples, distance) {
  const index = lowerBound(samples,distance);
  if (index === samples.length) return null;
  const right = samples[index];
  if (right.d === distance) return right.t;
  const left = samples[index - 1];
  return connected(left, right)
    ? left.t + (right.t - left.t) * (distance - left.d) / (right.d - left.d)
    : null;
}

export function nearest(samples, distance, tolerance = Infinity) {
  const index = lowerBound(samples,distance);
  const left = samples[index-1];
  const right = samples[index];
  const result = !left ? right : !right || distance-left.d<=right.d-distance ? left : right;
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
