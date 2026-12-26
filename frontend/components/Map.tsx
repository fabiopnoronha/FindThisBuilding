"use client";
import { useEffect, useRef } from "react";
import type { Candidate } from "./client";
import { api } from "./client";
export default function MapPanel({ candidate }: { candidate: Candidate }) {
  const box = useRef<HTMLDivElement>(null);
  const { latitude, longitude } = candidate.address;
  useEffect(() => {
    let closed = false;
    let dispose = () => {};
    async function build() {
      if (latitude == null || longitude == null) return;
      const lib = await import("maplibre-gl");
      const lines: number[][][] = await (await fetch(api + "/parcels")).json();
      if (!box.current || closed) return;
      const center: [number, number] = [longitude, latitude];
      const style = process.env.NEXT_PUBLIC_MAP_STYLE;
      const map = new lib.Map({
        container: box.current,
        center,
        zoom: 16.5,
        style: style || {
          version: 8,
          sources: {
            lots: {
              type: "geojson",
              attribution: "Prefeitura de São Paulo · GeoSampa",
              data: {
                type: "FeatureCollection",
                features: lines.map((ring) => ({
                  type: "Feature",
                  geometry: { type: "Polygon", coordinates: [ring] },
                  properties: {},
                })),
              },
            },
          },
          layers: [
            {
              id: "base",
              type: "background",
              paint: { "background-color": "#faf9f3" },
            },
            {
              id: "buildings",
              type: "fill",
              source: "lots",
              paint: {
                "fill-color": "#d6e3dc",
                "fill-outline-color": "#a5bdb3",
              },
            },
          ],
        },
      });
      map.addControl(new lib.NavigationControl({ showCompass: false }));
      new lib.Marker({ color: "#116954" }).setLngLat(center).addTo(map);
      dispose = () => map.remove();
    }
    build().catch(() => {
      if (box.current)
        box.current.textContent = "Abra o endereço no Google Maps.";
    });
    return () => {
      closed = true;
      dispose();
    };
  }, [latitude, longitude]);
  return <div className="map" aria-label="Mapa do edifício" ref={box} />;
}
