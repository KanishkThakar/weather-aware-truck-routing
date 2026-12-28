import { useCallback, useRef, useState } from "react";
import { type Heatmap, loadHeatmap, type Metric, type Plan, planTrip, type TripRequest } from "./api";
import { MapView } from "./MapView";
import { Results } from "./Results";
import { Timeline } from "./Timeline";
import { TripForm } from "./TripForm";

type HeatState = { status: "off" | "loading" } | { status: "ready"; heat: Heatmap } | { status: "failed"; message: string };

export function App() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [heat, setHeat] = useState<HeatState>({ status: "off" });
  const [selected, setSelected] = useState(0);
  const [hour, setHour] = useState(0);
  const [metric, setMetric] = useState<Metric>("risk");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const running = useRef<AbortController | null>(null);

  // The routes come first and the heatmap follows, so the answer is not held up by the picture.
  const submit = useCallback(async (trip: TripRequest) => {
    running.current?.abort();
    const { signal } = (running.current = new AbortController());
    setBusy(true);
    setError("");
    try {
      const found = await planTrip(trip, signal);
      setPlan(found);
      setSelected(found.least_risky);
      setHour(0);
      setBusy(false);
      setHeat({ status: "loading" });
      try {
        setHeat({ status: "ready", heat: await loadHeatmap(found, signal) });
      } catch (e) {
        if (!signal.aborted) setHeat({ status: "failed", message: (e as Error).message });
      }
    } catch (e) {
      if (signal.aborted) return;
      setError((e as Error).message);
      setBusy(false);
    }
  }, []);

  return (
    <div className="app">
      <aside className="panel">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p>Three routes, scored by the weather you will actually meet on each one.</p>
        </header>
        <TripForm busy={busy} onSubmit={submit} />
        <div aria-live="polite">
          {error && <p className="error" role="alert">{error}</p>}
          {busy && <p className="working">Finding truck routes and checking the weather along them…</p>}
        </div>
        {plan && <Results plan={plan} selected={selected} onSelect={setSelected} stale={busy} />}
      </aside>
      <main className="stage">
        <MapView
          plan={plan}
          heat={heat.status === "ready" ? heat.heat : null}
          selected={selected}
          onSelect={setSelected}
          hour={hour}
          metric={metric}
        />
        {plan && (
          <Timeline
            departure={plan.departure}
            hour={hour}
            onHour={setHour}
            metric={metric}
            onMetric={setMetric}
            status={heat.status}
            message={heat.status === "failed" ? heat.message : ""}
          />
        )}
      </main>
    </div>
  );
}
