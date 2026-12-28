import type { Heatmap, Metric } from "./api";
import { LEVELS } from "./risk";

/**
 * Turns the weather grid into a picture, fast enough to follow a dragged slider.
 *
 * Which grid points affect which pixel never changes, so those weights are worked out once.
 * Drawing any hour is then one weighted sum per pixel, plus a colour lookup.
 */
const NEIGHBOURS = 6;
const LONG_SIDE = 180; // pixels; the map smooths it when it is stretched

const mercatorY = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
const latitude = (y: number) => (Math.atan(Math.exp(y)) * 360) / Math.PI - 90;

export class HeatPainter {
  readonly width: number;
  readonly height: number;
  /** Corners in the order MapLibre wants: top left, top right, bottom right, bottom left. */
  readonly corners: [[number, number], [number, number], [number, number], [number, number]];
  private readonly cells: Int16Array;
  private readonly weights: Float32Array;
  private readonly alpha: Float32Array;

  constructor(private readonly heat: Heatmap) {
    const lons = heat.cells.map((c) => c.lon);
    const lats = heat.cells.map((c) => c.lat);
    const pad = heat.step_miles / 69;
    const [west, east] = [Math.min(...lons) - pad, Math.max(...lons) + pad];
    const [south, north] = [Math.min(...lats) - pad, Math.max(...lats) + pad];
    const [top, bottom] = [mercatorY(north), mercatorY(south)];
    const wide = ((east - west) * Math.PI) / 180;
    const scale = LONG_SIDE / Math.max(wide, top - bottom);
    this.width = Math.max(Math.round(wide * scale), 2);
    this.height = Math.max(Math.round((top - bottom) * scale), 2);
    this.corners = [[west, north], [east, north], [east, south], [west, south]];

    const pixels = this.width * this.height;
    this.cells = new Int16Array(pixels * NEIGHBOURS).fill(-1);
    this.weights = new Float32Array(pixels * NEIGHBOURS);
    this.alpha = new Float32Array(pixels);

    const nearest = new Float64Array(NEIGHBOURS);
    for (let row = 0; row < this.height; row++) {
      const lat = latitude(top - ((row + 0.5) / this.height) * (top - bottom));
      const milesPerLon = 69.17 * Math.cos((lat * Math.PI) / 180);
      for (let col = 0; col < this.width; col++) {
        const lon = west + ((col + 0.5) / this.width) * (east - west);
        const pixel = row * this.width + col;
        const slot = pixel * NEIGHBOURS;
        nearest.fill(Infinity);
        for (let c = 0; c < lons.length; c++) {
          const x = (lons[c] - lon) * milesPerLon;
          const y = (lats[c] - lat) * 69.17;
          const d = (x * x + y * y) / heat.step_miles ** 2; // squared, in grid steps
          if (d >= nearest[NEIGHBOURS - 1]) continue;
          let at = NEIGHBOURS - 1;
          for (; at > 0 && nearest[at - 1] > d; at--) {
            nearest[at] = nearest[at - 1];
            this.cells[slot + at] = this.cells[slot + at - 1];
          }
          nearest[at] = d;
          this.cells[slot + at] = c;
        }
        let total = 0;
        for (let n = 0; n < NEIGHBOURS; n++) {
          if (this.cells[slot + n] >= 0) total += this.weights[slot + n] = Math.exp(-nearest[n] * 2.5) + 1e-9;
        }
        for (let n = 0; n < NEIGHBOURS; n++) this.weights[slot + n] /= total;
        // Solid inside the corridor, fading out where there is no data to show.
        this.alpha[pixel] = Math.min(Math.max((1.15 - Math.sqrt(nearest[0])) / 0.6, 0), 1);
      }
    }
  }

  /** The level (0 to 4, with fractions) of each grid point at an hour, which may be between two. */
  private levels(metric: Metric, hour: number): Float32Array {
    const before = Math.min(Math.floor(hour), this.heat.hours);
    const after = Math.min(before + 1, this.heat.hours);
    const t = hour - before;
    const bounds = metric === "risk" ? null : this.heat.bounds[metric];
    return Float32Array.from(this.heat.cells, (cell) => {
      const value = cell[metric][before] * (1 - t) + cell[metric][after] * t;
      return bounds ? toLevel(value, bounds) : value;
    });
  }

  paint(image: Uint8ClampedArray, metric: Metric, hour: number) {
    const levels = this.levels(metric, hour);
    const { cells, weights, alpha } = this;
    for (let p = 0; p < alpha.length; p++) {
      if (!alpha[p]) {
        image[p * 4 + 3] = 0;
        continue;
      }
      let level = 0;
      for (let s = p * NEIGHBOURS, end = s + NEIGHBOURS; s < end; s++) {
        if (cells[s] >= 0) level += levels[cells[s]] * weights[s];
      }
      const c = Math.min(Math.round(level * 64), 256) * 4;
      image[p * 4] = PALETTE[c];
      image[p * 4 + 1] = PALETTE[c + 1];
      image[p * 4 + 2] = PALETTE[c + 2];
      image[p * 4 + 3] = PALETTE[c + 3] * alpha[p];
    }
  }
}

/** Where a reading sits on the 0 to 4 scale, using the same boundaries as the risk table. */
export function toLevel(value: number, bounds: number[]): number {
  let low = 0;
  for (let i = 0; i < bounds.length; i++) {
    if (value < bounds[i]) return i + (value - low) / (bounds[i] - low);
    low = bounds[i];
  }
  return bounds.length;
}

/** 257 colours covering levels 0 to 4. Clear weather is nearly see-through; danger is not. */
export const PALETTE = (() => {
  const stops = [
    [0, LEVELS[0].color, 0.12],
    [0.85, LEVELS[0].color, 0.5],
    [1.3, LEVELS[1].color, 0.66],
    [2.3, LEVELS[2].color, 0.74],
    [3.3, LEVELS[3].color, 0.8],
    [4, LEVELS[4].color, 0.86],
  ] as const;
  const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const out = new Uint8ClampedArray(257 * 4);
  for (let i = 0; i <= 256; i++) {
    const level = i / 64;
    const next = Math.max(stops.findIndex((s) => s[0] >= level), 1);
    const [a, b] = [stops[next - 1], stops[next]];
    const t = (level - a[0]) / (b[0] - a[0]);
    const [from, to] = [rgb(a[1]), rgb(b[1])];
    from.forEach((v, k) => (out[i * 4 + k] = v + (to[k] - v) * t));
    out[i * 4 + 3] = 255 * (a[2] + (b[2] - a[2]) * t);
  }
  return out;
})();
