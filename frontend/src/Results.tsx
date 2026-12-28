import type { Plan, Route } from "./api";
import { formatClock, formatDayClock, formatDuration, formatMiles } from "./format";
import { LEVELS, levelColor, reasonFor } from "./risk";

type Props = { plan: Plan; selected: number; onSelect: (id: number) => void; stale: boolean };

export function Results({ plan, selected, onSelect, stale }: Props) {
  const route = plan.routes.find((r) => r.id === selected) ?? plan.routes[0];
  return (
    <div className={stale ? "results stale" : "results"}>
      <section className={plan.recommended === null ? "verdict stop" : "verdict"} aria-live="polite">
        <h2>{plan.recommended === null ? "Do not travel" : `Take route ${label(plan.recommended)}`}</h2>
        <p>{plan.reason}</p>
      </section>
      <ul className="routes">
        {plan.routes.map((r) => (
          <li key={r.id}>
            <RouteCard route={r} recommended={r.id === plan.recommended} selected={r.id === route.id} onSelect={() => onSelect(r.id)} />
          </li>
        ))}
      </ul>
      {plan.routes.length < 3 && <p className="note">Only {plan.routes.length} sensible truck route{plan.routes.length > 1 ? "s exist" : " exists"} for this trip.</p>}
      {plan.routes.some((r) => !r.truck_profile) && (
        <p className="note">The truck router was busy, so some roads come from a general router. Check them for truck restrictions.</p>
      )}
      <Checkpoints route={route} />
      <p className="note">
        Times are driving time only and do not include rest stops. Risk uses sustained wind; gusts are listed for
        information. Weather: Open-Meteo. Routing: Valhalla.
      </p>
    </div>
  );
}

export const label = (id: number) => "ABC"[id];

function RouteCard({ route, recommended, selected, onSelect }: { route: Route; recommended: boolean; selected: boolean; onSelect: () => void }) {
  return (
    <button type="button" className="card" aria-pressed={selected} onClick={onSelect}>
      <span className="badge">{label(route.id)}</span>
      <span className="title">
        {route.name}
        {recommended && <em>Recommended</em>}
      </span>
      <span className="figures">
        <b>{formatDuration(route.hours)}</b> {formatMiles(route.miles)}
        <span>Arrives {formatDayClock(route.arrival)}</span>
      </span>
      <RiskBar miles={route.miles_by_level} />
      <span className="legendline">
        {LEVELS.map((level, i) =>
          route.miles_by_level[i] > 0 ? (
            <span key={level.name}><i style={{ background: level.color }} />{level.name} {formatMiles(route.miles_by_level[i])}</span>
          ) : null,
        )}
        <span className="average">Average risk {route.average_risk.toFixed(2)} of 4</span>
      </span>
    </button>
  );
}

function RiskBar({ miles }: { miles: number[] }) {
  return (
    <span className="bar" aria-hidden="true">
      {miles.map((m, i) => (m > 0 ? <i key={i} style={{ flexGrow: m, background: LEVELS[i].color }} /> : null))}
    </span>
  );
}

function Checkpoints({ route }: { route: Route }) {
  return (
    <details className="checkpoints">
      <summary>Route {label(route.id)}: all {route.checkpoints.length} checkpoints</summary>
      <table>
        <thead>
          <tr><th>Mile</th><th>ETA</th><th>Wind (gust)</th><th>Rain</th><th>Snow</th><th>Risk</th></tr>
        </thead>
        <tbody>
          {route.checkpoints.map((c) => (
            <tr key={c.mile} title={reasonFor(c)}>
              <td>{Math.round(c.mile)}</td>
              <td>{formatClock(c.eta)} <small>{c.timezone}</small></td>
              <td>{Math.round(c.wind_mph)} ({Math.round(c.gust_mph)})</td>
              <td>{c.rain_in_hr.toFixed(2)}</td>
              <td>{c.snow_in_hr.toFixed(1)}</td>
              <td><i style={{ background: levelColor(c.level) }} />{LEVELS[c.level].name}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
