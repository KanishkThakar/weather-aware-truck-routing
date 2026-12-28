export type Place = { label: string; lat: number; lon: number };
export type Level = 0 | 1 | 2 | 3 | 4;

export type Checkpoint = {
  mile: number;
  lat: number;
  lon: number;
  eta: string;
  timezone: string;
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  level: Level;
  cause: "" | "wind" | "rain" | "snow";
  load_rule: boolean;
};

export type Route = {
  id: number;
  rank: number;
  name: string;
  truck_profile: boolean;
  miles: number;
  hours: number;
  arrival: string;
  average_risk: number;
  worst_level: Level;
  can_travel: boolean;
  miles_by_level: number[];
  line: [number, number][]; // lon, lat
  checkpoints: Checkpoint[];
};

export type Plan = {
  departure: string;
  load_lb: number;
  every_miles: number;
  recommended: number | null;
  least_risky: number;
  reason: string;
  routes: Route[];
};

export type Metric = "risk" | "wind" | "rain" | "snow";
export type Cell = { lat: number; lon: number } & Record<Metric, number[]>;
export type Heatmap = {
  departure: string;
  hours: number;
  step_miles: number;
  bounds: Record<Exclude<Metric, "risk">, number[]>;
  cells: Cell[];
};

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api/${path}`, init);
  } catch (e) {
    if (init?.signal?.aborted) throw e;
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  const data = await reply.json().catch(() => null);
  if (!reply.ok || !data) {
    throw new Error(data?.error ?? "The server took too long. Please try again.");
  }
  return data;
}

const post = (body: unknown, signal: AbortSignal): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
  signal,
});

export const findPlaces = (text: string, signal?: AbortSignal) =>
  send<{ places: Place[] }>(`places?q=${encodeURIComponent(text)}`, { signal }).then((d) => d.places);

export type TripRequest = {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  every_miles: number;
};

export const planTrip = (trip: TripRequest, signal: AbortSignal) => send<Plan>("plan", post(trip, signal));

/** The grid only needs the rough shape of each route, so send at most 150 points of each. */
export const loadHeatmap = (plan: Plan, signal: AbortSignal) =>
  send<Heatmap>(
    "heatmap",
    post(
      {
        departure: plan.departure,
        load_lb: plan.load_lb,
        lines: plan.routes.map((r) => {
          const every = Math.ceil(r.line.length / 150);
          return r.line.filter((_, i) => i % every === 0 || i === r.line.length - 1);
        }),
      },
      signal,
    ),
  );
