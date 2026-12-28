import { useEffect, useRef, useState } from "react";
import type { Metric } from "./api";
import { addHours, formatDayClock } from "./format";
import { LEVELS } from "./risk";

const HOURS = 48;
const HOURS_PER_SECOND = 4;
const METRICS: [Metric, string][] = [["risk", "Overall risk"], ["wind", "Wind"], ["rain", "Rain"], ["snow", "Snow"]];
/** The table's own numbers, so the colours can be read as weather. */
const SCALES: Record<Metric, string[]> = {
  risk: LEVELS.map((l) => l.name),
  wind: ["Under 25 mph", "25", "35", "45", "55 +"],
  rain: ["Under 0.10 in/hr", "0.10", "0.25", "0.50", "over 1.00"],
  snow: ["Under 0.5 in/hr", "0.5", "1.0", "2.0", "over 3.0"],
};

type Props = {
  departure: string;
  hour: number;
  onHour: (hour: number) => void;
  metric: Metric;
  onMetric: (metric: Metric) => void;
  status: "off" | "loading" | "ready" | "failed";
  message: string;
};

export function Timeline({ departure, hour, onHour, metric, onMetric, status, message }: Props) {
  const [playing, setPlaying] = useState(false);
  const now = useRef(hour);
  now.current = hour;

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function step(time) {
      const next = now.current + ((time - last) / 1000) * HOURS_PER_SECOND;
      last = time;
      onHour(Math.min(next, HOURS));
      if (next >= HOURS) setPlaying(false);
      else frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, onHour]);

  const when = formatDayClock(addHours(departure, hour));
  return (
    <section className="timeline" aria-label="Forecast timeline">
      <div className="row">
        <button
          type="button"
          className="play"
          aria-label={playing ? "Pause" : "Play the forecast"}
          onClick={() => {
            if (!playing && hour >= HOURS) onHour(0);
            setPlaying(!playing);
          }}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <div className="when">
          <b>{when}</b>
          <span>{hour < 0.05 ? "At departure" : `${hour.toFixed(hour % 1 < 0.05 ? 0 : 1)} h after departure`}, origin time</span>
        </div>
        <div className="metrics" role="group" aria-label="Heatmap shows">
          {METRICS.map(([key, name]) => (
            <button type="button" key={key} aria-pressed={metric === key} onClick={() => onMetric(key)}>{name}</button>
          ))}
        </div>
      </div>
      <input
        type="range"
        min={0}
        max={HOURS}
        step={0.25}
        value={hour}
        aria-label="Hours after departure"
        aria-valuetext={when}
        onChange={(e) => {
          setPlaying(false);
          onHour(Number(e.target.value));
        }}
      />
      <div className="ticks" aria-hidden="true">{[0, 12, 24, 36, 48].map((h) => <span key={h}>{h ? `+${h} h` : "0"}</span>)}</div>
      <div className="scale">
        {LEVELS.map((level, i) => <span key={level.name}><i style={{ background: level.color }} />{SCALES[metric][i]}</span>)}
      </div>
      {status === "loading" && <p className="note">Loading the weather heatmap…</p>}
      {status === "failed" && <p className="error">Heatmap: {message}</p>}
    </section>
  );
}
