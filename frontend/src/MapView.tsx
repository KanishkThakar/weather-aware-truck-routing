import * as maplibregl from "maplibre-gl";
import type { CanvasSource, GeoJSONSource, Map as MapLibre } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Checkpoint, Heatmap, Metric, Plan } from "./api";
import { formatDayClock } from "./format";
import { HeatPainter } from "./heat";
import { RoutePath, stretches } from "./path";
import { label } from "./Results";
import { LEVELS, levelColor, reasonFor } from "./risk";

maplibregl.setWorkerUrl(workerUrl);

const STYLE = "https://tiles.openfreemap.org/styles/positron";
const EMPTY = { type: "FeatureCollection" as const, features: [] };

type Props = {
  plan: Plan | null;
  heat: Heatmap | null;
  selected: number;
  onSelect: (id: number) => void;
  hour: number;
  metric: Metric;
};

export function MapView({ plan, heat, selected, onSelect, hour, metric }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibre | null>(null);
  const [failed, setFailed] = useState(false);
  const select = useRef(onSelect);
  select.current = onSelect;

  useEffect(() => {
    let created: MapLibre;
    try {
      created = new maplibregl.Map({ container: box.current!, style: STYLE, center: [-96, 39.5], zoom: 3.6, attributionControl: { compact: true } });
    } catch {
      setFailed(true); // no WebGL; the route cards still work
      return;
    }
    created.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    created.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "top-right");
    created.once("load", () => {
      addLayers(created, (id) => select.current(id));
      setMap(created);
    });
    return () => {
      setMap(null);
      created.remove();
    };
  }, []);

  useRoutes(map, plan, selected);
  useHeat(map, heat, metric, hour);
  useTrucks(map, plan, selected, hour);

  return (
    <div className="map" ref={box} role="region" aria-label="Map of the routes and weather">
      {failed && <p className="error">This browser could not start the map.</p>}
    </div>
  );
}

function addLayers(map: MapLibre, onSelect: (id: number) => void) {
  map.addSource("roads", { type: "geojson", data: EMPTY });
  map.addSource("checkpoints", { type: "geojson", data: EMPTY });
  const firstText = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
  const round = { "line-cap": "round", "line-join": "round" } as const;
  const picked = ["get", "picked"] as unknown as maplibregl.ExpressionSpecification;
  map.addLayer(
    { id: "casing", type: "line", source: "roads", layout: { ...round, "line-sort-key": ["to-number", picked] },
      paint: { "line-color": ["case", picked, "#14202b", "#ffffff"], "line-width": ["case", picked, 9, 6] } },
    firstText,
  );
  map.addLayer(
    { id: "roads", type: "line", source: "roads", layout: { ...round, "line-sort-key": ["to-number", picked] },
      paint: { "line-color": ["get", "color"], "line-width": ["case", picked, 5.5, 3.5], "line-opacity": ["case", picked, 1, 0.8] } },
    firstText,
  );
  map.addLayer({
    id: "checkpoints", type: "circle", source: "checkpoints",
    layout: { "circle-sort-key": ["to-number", picked] },
    paint: {
      "circle-color": ["get", "color"],
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, ["case", picked, 4, 2.5], 8, ["case", picked, 8, 5.5]],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": ["case", picked, 1.8, 1],
    },
  });

  const popup = new maplibregl.Popup({ closeButton: false, maxWidth: "260px", offset: 10 });
  map.on("mousemove", "checkpoints", (e) => {
    const { route, index } = e.features![0].properties;
    const checkpoint = shown.get(map)?.routes.find((r) => r.id === route)?.checkpoints[index];
    if (!checkpoint) return;
    map.getCanvas().style.cursor = "pointer";
    popup.setLngLat([checkpoint.lon, checkpoint.lat]).setDOMContent(describe(route, checkpoint)).addTo(map);
  });
  map.on("mouseleave", "checkpoints", () => {
    map.getCanvas().style.cursor = "";
    popup.remove();
  });
  map.on("mouseenter", "casing", () => (map.getCanvas().style.cursor = "pointer"));
  map.on("mouseleave", "casing", () => (map.getCanvas().style.cursor = ""));
  map.on("click", (e) => {
    const [hit] = map.queryRenderedFeatures(e.point, { layers: ["checkpoints", "casing"] });
    if (hit) onSelect(hit.properties.route);
  });
}

/** The plan on screen, so map event handlers added once can find the current checkpoints. */
const shown = new WeakMap<MapLibre, Plan>();

function describe(route: number, c: Checkpoint) {
  const box = document.createElement("div");
  box.className = "tip";
  const line = (tag: string, text: string) => box.appendChild(Object.assign(document.createElement(tag), { textContent: text }));
  line("strong", `Route ${label(route)}, mile ${Math.round(c.mile)}`);
  line("span", `ETA ${formatDayClock(c.eta)} ${c.timezone}`);
  line("span", `Wind ${c.wind_mph} mph, gusts ${c.gust_mph}`);
  line("span", `Rain ${c.rain_in_hr} in/hr, snow ${c.snow_in_hr} in/hr`);
  const level = line("b", `${LEVELS[c.level].name}: ${reasonFor(c)}`);
  level.style.borderColor = levelColor(c.level);
  return box;
}

function useRoutes(map: MapLibre | null, plan: Plan | null, selected: number) {
  const roads = useMemo(() => plan?.routes.map((r) => ({ route: r, parts: stretches(r) })) ?? [], [plan]);

  useEffect(() => {
    if (!map || !plan) return;
    shown.set(map, plan);
    (map.getSource("roads") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: roads.flatMap(({ route, parts }) =>
        parts.map((part) => ({
          type: "Feature" as const,
          geometry: { type: "LineString" as const, coordinates: part.line },
          properties: { route: route.id, color: levelColor(part.level), picked: route.id === selected },
        })),
      ),
    });
    (map.getSource("checkpoints") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: plan.routes.flatMap((route) =>
        route.checkpoints.map((c, index) => ({
          type: "Feature" as const,
          geometry: { type: "Point" as const, coordinates: [c.lon, c.lat] },
          properties: { route: route.id, index, color: levelColor(c.level), picked: route.id === selected },
        })),
      ),
    });
  }, [map, plan, roads, selected]);

  useEffect(() => {
    if (!map || !plan) return;
    const bounds = new maplibregl.LngLatBounds();
    for (const r of plan.routes) for (const p of r.line) bounds.extend(p);
    // Keep the routes clear of the timeline panel that floats over the bottom of the map.
    const panel = document.querySelector<HTMLElement>(".timeline")?.offsetHeight ?? 0;
    map.fitBounds(bounds, { padding: { top: 50, left: 50, right: 60, bottom: panel + 50 }, duration: 800 });
  }, [map, plan]);
}

function useHeat(map: MapLibre | null, heat: Heatmap | null, metric: Metric, hour: number) {
  const layer = useRef<{ painter: HeatPainter; context: CanvasRenderingContext2D; image: ImageData } | null>(null);

  useEffect(() => {
    if (!map || !heat) return;
    const painter = new HeatPainter(heat);
    const canvas = Object.assign(document.createElement("canvas"), { width: painter.width, height: painter.height });
    const context = canvas.getContext("2d")!;
    layer.current = { painter, context, image: context.createImageData(canvas.width, canvas.height) };
    map.addSource("heat", { type: "canvas", canvas, coordinates: painter.corners, animate: false });
    map.addLayer({ id: "heat", type: "raster", source: "heat", paint: { "raster-fade-duration": 0 } }, "casing");
    return () => {
      layer.current = null;
      if (!map.style) return; // the map itself has gone
      map.removeLayer("heat");
      map.removeSource("heat");
    };
  }, [map, heat]);

  useEffect(() => {
    if (!map || !layer.current) return;
    const { painter, context, image } = layer.current;
    painter.paint(image.data, metric, hour);
    context.putImageData(image, 0, 0);
    const source = map.getSource("heat") as CanvasSource;
    source.play(); // play then pause uploads the canvas once, without redrawing the map forever
    source.pause();
    map.triggerRepaint();
  }, [map, heat, metric, hour]);
}

/** One marker per route, showing where the truck would be at the slider's time. */
function useTrucks(map: MapLibre | null, plan: Plan | null, selected: number, hour: number) {
  const trucks = useRef<{ id: number; path: RoutePath; marker: maplibregl.Marker }[]>([]);

  useEffect(() => {
    if (!map || !plan) return;
    trucks.current = plan.routes.map((route) => {
      const element = Object.assign(document.createElement("div"), { className: "truck", textContent: label(route.id) });
      const path = new RoutePath(route);
      return { id: route.id, path, marker: new maplibregl.Marker({ element }).setLngLat(path.at(0)).addTo(map) };
    });
    return () => trucks.current.forEach((t) => t.marker.remove());
  }, [map, plan]);

  useEffect(() => {
    if (!plan) return;
    for (const { id, path, marker } of trucks.current) {
      marker.setLngLat(path.atHours(hour, plan.departure));
      marker.getElement().classList.toggle("picked", id === selected);
    }
  }, [map, plan, selected, hour]);
}
