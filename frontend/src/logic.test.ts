import { describe, expect, it } from "vitest";
import type { Checkpoint, Heatmap, Level, Route } from "./api";
import { addHours, formatDayClock, formatDuration } from "./format";
import { HeatPainter, PALETTE, toLevel } from "./heat";
import { mileAtHours, RoutePath, stretches } from "./path";

const LEAVES = "2026-12-29T08:00:00-06:00";
const stop = (mile: number, eta: string, level: Level = 0) => ({ mile, eta, level }) as Checkpoint;
// 100 miles due east: 1 hour for the first half, 3 for the second.
const route = {
  miles: 100,
  line: [[-100, 40], [-99, 40], [-98, 40]],
  checkpoints: [stop(0, LEAVES), stop(50, "2026-12-29T09:00:00-06:00", 2), stop(100, "2026-12-29T11:00:00-07:00", 3)],
} as unknown as Route;

describe("times", () => {
  it("shows the clock at the place, whatever zone the viewer is in", () => {
    expect(formatDayClock("2026-12-29T14:05:59.681000-06:00")).toMatch(/^Tue, Dec 29, 2:05\sPM$/);
  });
  it("moves that clock forward, across midnight", () => {
    expect(addHours(LEAVES, 17.5)).toBe("2026-12-30T01:30:00-06:00");
  });
  it("formats driving time", () => {
    expect([formatDuration(0.5), formatDuration(2.999), formatDuration(15.867)]).toEqual(["30 min", "3 h 00 min", "15 h 52 min"]);
  });
});

describe("truck position", () => {
  it("follows the ETAs, including a change of time zone", () => {
    const miles = [-1, 0, 0.5, 1, 2.5, 4, 48].map((h) => mileAtHours(route.checkpoints, h, LEAVES));
    expect(miles).toEqual([0, 0, 25, 50, 75, 100, 100]);
  });
  it("lies on the drawn line", () => {
    expect(new RoutePath(route).at(25)[0]).toBeCloseTo(-99.5);
  });
});

describe("coloured stretches", () => {
  it("meet halfway between checkpoints and cover the whole road", () => {
    const parts = stretches(route);
    expect(parts.map((p) => p.level)).toEqual([0, 2, 3]);
    expect(parts[0].line.at(-1)).toEqual(parts[1].line[0]);
    expect(parts[1].line[0][0]).toBeCloseTo(-99.5);
    expect(parts[2].line.at(-1)).toEqual([-98, 40]);
  });
});

describe("heatmap", () => {
  const cell = (lon: number, risk: number[]) => ({ lat: 40, lon, risk, wind: [], rain: [], snow: [] });
  const heat: Heatmap = {
    departure: LEAVES, hours: 1, step_miles: 53, bounds: { wind: [25, 35, 45, 55], rain: [], snow: [] },
    cells: [cell(-100, [0, 4]), cell(-99, [0, 4])],
  };
  const middle = (hour: number) => {
    const painter = new HeatPainter(heat);
    const image = new Uint8ClampedArray(painter.width * painter.height * 4);
    painter.paint(image, "risk", hour);
    const at = (Math.floor(painter.height / 2) * painter.width + Math.floor(painter.width / 2)) * 4;
    return { centre: [...image.slice(at, at + 3)], corner: image[3] };
  };
  const colour = (level: number) => [...PALETTE.slice(level * 64 * 4, level * 64 * 4 + 3)];

  it("moves smoothly between hours", () => {
    expect(middle(0).centre).toEqual(colour(0));
    expect(middle(0.5).centre).toEqual(colour(2));
    expect(middle(1).centre).toEqual(colour(4));
  });
  it("is empty where there is no data", () => {
    expect(middle(1).corner).toBe(0);
  });
  it("uses the risk table's boundaries", () => {
    expect([0, 12.5, 25, 40, 55, 80].map((v) => toLevel(v, [25, 35, 45, 55]))).toEqual([0, 0.5, 1, 2.5, 4, 4]);
  });
});
