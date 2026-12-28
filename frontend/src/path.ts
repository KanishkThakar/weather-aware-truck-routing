import type { Checkpoint, Route } from "./api";

type LonLat = [number, number];

const RAD = Math.PI / 180;
function gap([lon1, lat1]: LonLat, [lon2, lat2]: LonLat) {
  const x = (lon2 - lon1) * Math.cos(((lat1 + lat2) / 2) * RAD);
  return Math.hypot(x, lat2 - lat1);
}

/** A route's line with the road mile at each point, so miles and hours can be turned into places. */
export class RoutePath {
  private readonly miles: number[] = [0];

  constructor(private readonly route: Route) {
    const { line } = route;
    for (let i = 1; i < line.length; i++) this.miles.push(this.miles[i - 1] + gap(line[i - 1], line[i]));
    const scale = route.miles / this.miles[this.miles.length - 1];
    this.miles = this.miles.map((m) => m * scale);
  }

  at(mile: number): LonLat {
    const { line } = this.route;
    const i = Math.min(Math.max(this.indexAfter(mile), 1), line.length - 1);
    const [a, b] = [this.miles[i - 1], this.miles[i]];
    const t = b > a ? Math.min(Math.max((mile - a) / (b - a), 0), 1) : 0;
    return [line[i - 1][0] + (line[i][0] - line[i - 1][0]) * t, line[i - 1][1] + (line[i][1] - line[i - 1][1]) * t];
  }

  between(from: number, to: number): LonLat[] {
    const inside = this.route.line.slice(this.indexAfter(from), this.indexAfter(to));
    return [this.at(from), ...inside, this.at(to)];
  }

  /** Where the truck is, some hours after departure. */
  atHours(hours: number, departure: string): LonLat {
    return this.at(mileAtHours(this.route.checkpoints, hours, departure));
  }

  private indexAfter(mile: number) {
    let low = 0;
    let high = this.miles.length;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (this.miles[mid] <= mile) low = mid + 1;
      else high = mid;
    }
    return low;
  }
}

export function mileAtHours(checkpoints: Checkpoint[], hours: number, departure: string): number {
  const now = Date.parse(departure) + hours * 3_600_000;
  const next = checkpoints.findIndex((c) => Date.parse(c.eta) >= now);
  if (next === -1) return checkpoints[checkpoints.length - 1].mile;
  if (next === 0) return checkpoints[0].mile;
  const [a, b] = [checkpoints[next - 1], checkpoints[next]];
  const [ta, tb] = [Date.parse(a.eta), Date.parse(b.eta)];
  return a.mile + (b.mile - a.mile) * ((now - ta) / (tb - ta));
}

/** The road each checkpoint speaks for: up to halfway to its neighbours, as in the risk totals. */
export function stretches(route: Route) {
  const path = new RoutePath(route);
  const marks = route.checkpoints.map((c) => c.mile);
  return route.checkpoints.map((c, i) => ({
    level: c.level,
    line: path.between(
      i ? (marks[i - 1] + marks[i]) / 2 : 0,
      i < marks.length - 1 ? (marks[i] + marks[i + 1]) / 2 : route.miles,
    ),
  }));
}
