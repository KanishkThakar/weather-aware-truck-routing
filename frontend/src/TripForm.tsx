import { type FormEvent, useState } from "react";
import { findPlaces, type Place, type TripRequest } from "./api";
import { PlaceInput } from "./PlaceInput";

const SAMPLE_MILES = [10, 25, 50];
const EXAMPLE = {
  from: { label: "Chicago, Illinois, US", lat: 41.87556, lon: -87.62442 },
  to: { label: "Denver, Colorado, US", lat: 39.73924, lon: -104.98486 },
};

/** A value for <input type="datetime-local">, some days from now. */
function localDay(days: number, hour?: number) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  if (hour !== undefined) d.setHours(hour, 0);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

type Typed = { text: string; place: Place | null };
const picked = (place: Place): Typed => ({ text: place.label, place });

async function resolve({ text, place }: Typed, name: string): Promise<Place> {
  if (place) return place;
  if (!text.trim()) throw new Error(`Enter ${name}.`);
  const [first] = await findPlaces(text);
  if (!first) throw new Error(`No place found for "${text}".`);
  return first;
}

type Props = { busy: boolean; onSubmit: (trip: TripRequest) => void };

export function TripForm({ busy, onSubmit }: Props) {
  const [from, setFrom] = useState<Typed>(picked(EXAMPLE.from));
  const [to, setTo] = useState<Typed>(picked(EXAMPLE.to));
  const [departure, setDeparture] = useState(() => localDay(1, 8));
  const [load, setLoad] = useState("42000");
  const [every, setEvery] = useState(25);
  const [problem, setProblem] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProblem("");
    try {
      const [origin, destination] = await Promise.all([resolve(from, "an origin"), resolve(to, "a destination")]);
      setFrom(picked(origin));
      setTo(picked(destination));
      onSubmit({ origin, destination, departure, load_lb: Number(load), every_miles: every });
    } catch (err) {
      setProblem((err as Error).message);
    }
  }

  return (
    <form className="trip" onSubmit={submit}>
      <PlaceInput label="Origin" text={from.text} onType={(text) => setFrom({ text, place: null })} onPick={(p) => setFrom(picked(p))} />
      <PlaceInput label="Destination" text={to.text} onType={(text) => setTo({ text, place: null })} onPick={(p) => setTo(picked(p))} />
      <div className="pair">
        <label>
          <span>Departure <small>origin's local time</small></span>
          <input type="datetime-local" required value={departure} min={localDay(-1)} max={localDay(12)} onChange={(e) => setDeparture(e.target.value)} />
        </label>
        <label>
          <span>Load <small>lb</small></span>
          <input type="number" required min={0} max={60000} step={1} value={load} onChange={(e) => setLoad(e.target.value)} />
        </label>
      </div>
      <fieldset>
        <legend>Check the weather every</legend>
        {SAMPLE_MILES.map((miles) => (
          <label key={miles} className="chip">
            <input type="radio" name="every" checked={every === miles} onChange={() => setEvery(miles)} />
            <span>{miles} mi</span>
          </label>
        ))}
      </fieldset>
      {problem && <p className="error" role="alert">{problem}</p>}
      <button className="primary" disabled={busy}>{busy ? "Planning…" : "Compare routes"}</button>
    </form>
  );
}
