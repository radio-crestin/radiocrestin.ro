// The maths of the day's dial, apart from what draws it.

export interface IPoint {
  x: number;
  y: number;
}

/** Round values up a scale that starts at 0 and ends just above `max`: [500, 1000, 1500]. */
export const scaleSteps = (max: number, count = 3): number[] => {
  if (!(max > 0)) return [1];
  const rough = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rough)!);
  return Array.from({ length: Math.ceil(max / step) }, (_, i) => (i + 1) * step);
};

/**
 * An SVG path through the points, smooth and never above or below two
 * neighbours (monotone cubic, Fritsch–Carlson), so the curve shows no peak
 * that wasn't counted.
 */
export const smoothPath = (points: IPoint[]): string => {
  if (points.length < 2) return "";
  const slopes = points.slice(1).map((p, i) => (p.y - points[i].y) / (p.x - points[i].x));
  const tangents = points.map((_, i) => {
    const before = slopes[i - 1];
    const after = slopes[i];
    if (before === undefined) return after;
    if (after === undefined) return before;
    if (before * after <= 0) return 0;
    const mean = (before + after) / 2;
    return Math.sign(mean) * Math.min(Math.abs(mean), 3 * Math.abs(before), 3 * Math.abs(after));
  });
  const at = (n: number) => Number(n.toFixed(2));
  return points.slice(1).reduce((path, p, i) => {
    const from = points[i];
    const third = (p.x - from.x) / 3;
    return `${path}C${at(from.x + third)},${at(from.y + third * tangents[i])} ${at(p.x - third)},${at(
      p.y - third * tangents[i + 1],
    )} ${at(p.x)},${at(p.y)}`;
  }, `M${at(points[0].x)},${at(points[0].y)}`);
};

const ROMANIAN_CLOCK = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/Bucharest",
});

/** The time of day in Romania, in hours: 18.5 at half past six in the evening. */
export const romanianHour = (moment: Date): number => {
  const [hour, minute] = ROMANIAN_CLOCK.format(moment).split(":").map(Number);
  return (hour % 24) + minute / 60;
};

export const formatNumber = (n: number): string => n.toLocaleString("ro-RO");
