import type { Checkpoint, Level } from "./api";

export const LEVELS = [
  { name: "Low", color: "#2f9e6e" },
  { name: "Moderate", color: "#e0b400" },
  { name: "High", color: "#ee7a1a" },
  { name: "Severe", color: "#cf2f2f" },
  { name: "No Travel", color: "#5a1a70" },
] as const;

export const levelColor = (level: Level) => LEVELS[level].color;

/** Why a checkpoint has its level, in words. */
export function reasonFor(c: Checkpoint): string {
  if (!c.cause) return "All conditions are low";
  const what = { wind: `${c.wind_mph} mph wind`, rain: `${c.rain_in_hr} in/hr rain`, snow: `${c.snow_in_hr} in/hr snow` };
  return what[c.cause] + (c.load_rule ? ", raised by the load rule" : "");
}
