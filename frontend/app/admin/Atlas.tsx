"use client";
import { useEffect, useRef, useState } from "react";
import { Expand, MapPin } from "lucide-react";
import type {
  Map as MapInstance,
  GeoJSONSource,
  GeoJSONSourceSpecification,
} from "maplibre-gl";
import { call, root, Marker, OpenBuilding, statuses } from "./catalog";

type Collection = Exclude<GeoJSONSourceSpecification["data"], string>;
let area: Promise<Collection> | undefined;
let parcels: Promise<Collection> | undefined;
function geography() {
  return (area ||= call<Collection>("/boundaries").catch((e) => {
    area = undefined;
    throw e;
  }));
}
function geometries() {
  return (parcels ||= call<Collection>("/geometries").catch((e) => {
    parcels = undefined;
    throw e;
  }));
}
function features(points: Marker[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: points.map(([x, y, id, status, name, street, number, count]) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [x, y] },
      properties: { id, status, name, street, number, count },
    })),
  };
}
function fit(map: MapInstance, pts: Marker[], animate = false) {
  const options = { duration: animate ? 450 : 0 };
  if (!pts.length) return;
  if (pts.length === 1) {
    map.easeTo({ center: [pts[0][0], pts[0][1]], zoom: 17.4, ...options });
    return;
  }
  const xs = pts.map((p) => p[0]),
    ys = pts.map((p) => p[1]);
  map.fitBounds(
    [
      [Math.min(...xs), Math.min(...ys)],
      [Math.max(...xs), Math.max(...ys)],
    ],
    { ...options, maxZoom: 16, padding: 35 },
  );
}
export default function Atlas({
  points,
  open,
  compact = false,
}: {
  points: Marker[];
  open: OpenBuilding;
  compact?: boolean;
}) {
  const mount = useRef<HTMLDivElement>(null);
  const instance = useRef<MapInstance | null>(null);
  const latest = useRef({ points, open });
  latest.current = { points, open };
  const rendered = useRef<Marker[] | null>(null);
  const [loaded, ready] = useState(false);
  const [failed, fail] = useState(false);
  useEffect(() => {
    let alive = true;
    let observer: ResizeObserver | undefined;
    async function create() {
      const [lib, bounds] = await Promise.all([
        import("maplibre-gl"),
        geography(),
      ]);
      if (!mount.current || !alive) return;
      const initial = latest.current.points;
      rendered.current = initial;
      const map = new lib.Map({
        container: mount.current,
        center: [-46.673, -23.577],
        zoom: 12,
        attributionControl: false,
        maxZoom: 19,
        minZoom: 9,
        fadeDuration: 100,
        dragRotate: false,
        scrollZoom: !compact,
        renderWorldCopies: false,
        style: {
          version: 8,
          sources: {
            districts: { type: "geojson", data: bounds },
            labels: {
              type: "geojson",
              data: {
                type: "FeatureCollection",
                features:
                  bounds.type === "FeatureCollection"
                    ? bounds.features.flatMap((f) =>
                        f.properties?.label_point
                          ? [
                              {
                                type: "Feature" as const,
                                properties: { name: f.properties.name },
                                geometry: {
                                  type: "Point" as const,
                                  coordinates: f.properties.label_point,
                                },
                              },
                            ]
                          : [],
                      )
                    : [],
              },
            },
            lots: {
              type: "geojson",
              data: { type: "FeatureCollection", features: [] },
            },
            base: {
              type: "vector",
              tiles: [window.location.origin + root + "/tiles/{z}/{x}/{y}.pbf"],
              minzoom: 9,
              maxzoom: 15,
            },
            buildings: {
              type: "geojson",
              data: features(latest.current.points),
            },
          },
          layers: [
            {
              id: "paper",
              type: "background",
              paint: { "background-color": "#eff2ee" },
            },
            {
              id: "zones",
              type: "fill",
              source: "districts",
              paint: {
                "fill-color": [
                  "match",
                  ["get", "name"],
                  "Jardim Paulista",
                  "#deebe6",
                  "Itaim Bibi",
                  "#daebe5",
                  "Jardim América",
                  "#e3ebda",
                  "Cerqueira César",
                  "#dfebe9",
                  "#e2eae0",
                ],
                "fill-opacity": 0.9,
              },
            },
            {
              id: "parks",
              type: "fill",
              source: "base",
              "source-layer": "context",
              filter: ["==", ["get", "kind"], "park"],
              paint: { "fill-color": "#c2dbbf", "fill-opacity": 0.88 },
            },
            {
              id: "streets",
              type: "line",
              source: "base",
              "source-layer": "roads",
              paint: {
                "line-color": "#fff",
                "line-width": [
                  "interpolate",
                  ["linear"],
                  ["zoom"],
                  10,
                  0.24,
                  12,
                  0.6,
                  14,
                  1.5,
                  16,
                  6,
                  18,
                  16,
                ],
                "line-opacity": 0.96,
              },
            },
            {
              id: "main-streets",
              type: "line",
              source: "base",
              "source-layer": "roads",
              filter: [
                "in",
                ["get", "road"],
                ["literal", ["motorway", "trunk", "primary", "secondary"]],
              ],
              paint: {
                "line-color": "#fff9e8",
                "line-width": [
                  "interpolate",
                  ["linear"],
                  ["zoom"],
                  10,
                  0.6,
                  12,
                  1.8,
                  15,
                  4.4,
                  17,
                  13,
                ],
              },
            },
            {
              id: "tracks",
              type: "line",
              source: "base",
              "source-layer": "context",
              filter: ["==", ["get", "kind"], "rail"],
              paint: {
                "line-color": "#b0bbca",
                "line-width": 1.5,
                "line-dasharray": [3, 2],
              },
            },
            {
              id: "stations",
              type: "circle",
              source: "base",
              "source-layer": "context",
              filter: ["==", ["get", "kind"], "station"],
              paint: {
                "circle-color": "#8497ad",
                "circle-stroke-color": "#fff",
                "circle-stroke-width": 1,
                "circle-radius": 3.5,
              },
            },
            {
              id: "borders",
              type: "line",
              source: "districts",
              paint: {
                "line-dasharray": [3, 3],
                "line-color": "#759889",
                "line-width": 1.2,
              },
            },
            {
              id: "lots",
              filter: ["==", ["get", "kind"], "parcel"],
              type: "fill",
              source: "lots",
              minzoom: 13.2,
              paint: {
                "fill-color": "#c3d5cc",
                "fill-outline-color": "#9fb8b1",
                "fill-opacity": 0.85,
              },
            },
            {
              id: "outline-footprints",
              type: "fill",
              minzoom: 14.6,
              source: "base",
              "source-layer": "outlines",
              paint: {
                "fill-color": "#abb9b8",
                "fill-opacity": 0.47,
                "fill-outline-color": "#a1b1ad",
              },
            },
            {
              id: "inferred-footprints",
              type: "line",
              minzoom: 15,
              source: "lots",
              filter: ["==", ["get", "kind"], "footprint"],
              paint: { "line-color": "#77978c", "line-width": 1 },
            },
            {
              id: "road-labels",
              type: "symbol",
              source: "base",
              "source-layer": "roads",
              minzoom: 14.4,
              layout: {
                "symbol-placement": "line",
                "symbol-spacing": 300,
                "text-field": ["get", "name"],
                "text-font": ["Inter Variable"],
                "text-size": [
                  "interpolate",
                  ["linear"],
                  ["zoom"],
                  14,
                  10,
                  17,
                  12,
                ],
              },
              paint: {
                "text-color": "#596a70",
                "text-halo-color": "#fff",
                "text-halo-width": 1.6,
              },
            },
            {
              id: "landmark-labels",
              type: "symbol",
              source: "base",
              "source-layer": "context",
              minzoom: 12,
              filter: ["!=", ["get", "kind"], "rail"],
              layout: {
                "text-field": ["get", "name"],
                "text-font": ["Inter Variable"],
                "text-size": 10,
                "text-offset": [0, 1],
              },
              paint: {
                "text-color": "#496962",
                "text-halo-color": "#f3f7f4",
                "text-halo-width": 1.2,
              },
            },
            {
              id: "markers",
              type: "circle",
              source: "buildings",
              paint: {
                "circle-color": [
                  "match",
                  ["get", "status"],
                  "verified",
                  "#087757",
                  "conflicting",
                  "#c37130",
                  "inferred",
                  "#92a1ae",
                  "#44627e",
                ],
                "circle-radius": compact
                  ? 9
                  : [
                      "interpolate",
                      ["linear"],
                      ["zoom"],
                      11,
                      1.45,
                      13,
                      2.5,
                      15,
                      5,
                      17,
                      8,
                    ],
                "circle-stroke-color": "#fff",
                "circle-stroke-width": compact
                  ? 3
                  : [
                      "interpolate",
                      ["linear"],
                      ["zoom"],
                      11,
                      0.2,
                      14,
                      0.65,
                      17,
                      2,
                    ],
                "circle-opacity": 0.96,
              },
            },
            {
              id: "district-labels",
              type: "symbol",
              maxzoom: 14.8,
              source: "labels",
              layout: {
                "text-field": ["get", "name"],
                "text-font": ["Inter Variable"],
                "text-size": 11,
                "text-allow-overlap": false,
                "text-padding": 7,
              },
              paint: {
                "text-color": "#2b4e4b",
                "text-halo-color": "#f9fbf9",
                "text-halo-width": 1.9,
              },
            },
          ],
        },
      });
      instance.current = map;
      map.addControl(
        new lib.NavigationControl({ showCompass: false }),
        "top-right",
      );
      observer = new ResizeObserver(() => map.resize());
      observer.observe(mount.current);
      let requested = false;
      function loadLots() {
        if (map.getZoom() < 13.2 || requested || !alive) return;
        requested = true;
        geometries()
          .then((data) => {
            if (alive) (map.getSource("lots") as GeoJSONSource)?.setData(data);
          })
          .catch(() => {
            requested = false;
          });
      }
      map.once("load", () => {
        if (!alive) return;
        map.on("moveend", loadLots);
        loadLots();
      });
      const firstPaint = () => {
        if (!alive) return;
        if (rendered.current !== latest.current.points) {
          rendered.current = latest.current.points;
          (map.getSource("buildings") as GeoJSONSource).setData(
            features(rendered.current),
          );
          fit(map, rendered.current);
          map.once("idle", firstPaint);
        } else ready(true);
      };
      map.once("idle", firstPaint);
      const pop = new lib.Popup({
        closeButton: false,
        closeOnClick: false,
        offset: 12,
        maxWidth: "240px",
      });
      map.on("mousemove", "markers", (e) => {
        const point = e.features?.[0];
        if (!point || point.geometry.type !== "Point") return;
        map.getCanvas().style.cursor = "pointer";
        const d = point.properties;
        const tag = document.createElement("div");
        const strong = document.createElement("strong");
        strong.textContent = d.name || "Nome em revisão";
        const note = document.createElement("div");
        note.textContent =
          [d.street, d.number].filter(Boolean).join(", ") || "Sem endereço";
        const status = document.createElement("small");
        status.textContent = statuses[d.status] || "Em análise";
        tag.append(strong, note, status);
        pop
          .setLngLat(point.geometry.coordinates as [number, number])
          .setDOMContent(tag)
          .addTo(map);
      });
      map.on("mouseleave", "markers", () => {
        map.getCanvas().style.cursor = "";
        pop.remove();
      });
      map.on("click", "markers", (e) => {
        const id = e.features?.[0].properties.id;
        if (id && !compact) latest.current.open(id);
      });
      fit(map, latest.current.points);
    }
    create().catch(() => {
      if (alive) fail(true);
    });
    return () => {
      alive = false;
      observer?.disconnect();
      instance.current?.remove();
      instance.current = null;
    };
  }, [compact]);
  useEffect(() => {
    const map = instance.current;
    if (!loaded || !map || rendered.current === points) return;
    rendered.current = points;
    const source = map.getSource("buildings") as GeoJSONSource | undefined;
    source?.setData(features(points));
    fit(map, points);
  }, [loaded, points]);
  return (
    <div className={"atlas" + (compact ? " tiny" : "")}>
      <div
        ref={mount}
        className="map-mount"
        role="region"
        aria-label="Mapa interativo de edifícios"
      />
      {failed ? (
        <div className="atlas-status">
          <MapPin />
          Mapa indisponível neste navegador. Consulte os registros na lista.
        </div>
      ) : !loaded ? (
        <div className="atlas-status">Carregando cartografia…</div>
      ) : points.length === 0 ? (
        <div className="atlas-status">Nenhum edifício com coordenadas.</div>
      ) : null}
      {loaded && !compact && (
        <button
          className="atlas-fit"
          title="Enquadrar edifícios"
          aria-label="Enquadrar edifícios"
          onClick={() =>
            instance.current && fit(instance.current, points, true)
          }
        >
          <Expand />
        </button>
      )}
      <small className="map-credit">
        GeoSampa / Bairros SP ·{" "}
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noreferrer"
        >
          © OpenStreetMap
        </a>
      </small>
    </div>
  );
}
