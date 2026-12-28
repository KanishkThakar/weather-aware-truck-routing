/**
 * The API sends times like 2026-12-29T14:05:00-06:00: the clock on the wall at that place, plus its
 * offset. These helpers show that wall clock, not the time zone of whoever is looking at the page.
 */
const wallClock = (iso: string) => new Date(iso.slice(0, 19) + "Z");

const clock = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", hour: "numeric", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "short", month: "short", day: "numeric" });

export const formatClock = (iso: string) => clock.format(wallClock(iso));
export const formatDayClock = (iso: string) => `${day.format(wallClock(iso))}, ${formatClock(iso)}`;

/** The same place's clock, some hours later. */
export function addHours(iso: string, hours: number): string {
  const later = new Date(wallClock(iso).getTime() + hours * 3_600_000);
  return later.toISOString().slice(0, 19) + iso.slice(iso.search(/([+-]\d\d:\d\d|Z)$/));
}

export function formatDuration(hours: number): string {
  const minutes = Math.round(hours * 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

export const formatMiles = (miles: number) => `${Math.round(miles).toLocaleString("en-US")} mi`;
