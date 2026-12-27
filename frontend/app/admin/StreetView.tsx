"use client";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { Button } from "../../components/ui/button";
import { call, type Detail } from "./catalog";

type Settings = { browser_key: string; latitude: number; longitude: number };
let library: Promise<google.maps.StreetViewLibrary> | undefined;
async function getLibrary(key: string) {
  const { setOptions, importLibrary } =
    await import("@googlemaps/js-api-loader");
  setOptions({ key, language: "pt-BR", region: "BR", v: "quarterly" });
  return importLibrary("streetView");
}

function heading(p: google.maps.LatLng, d: Settings) {
  const rad = Math.PI / 180;
  const lat1 = p.lat() * rad,
    lat2 = d.latitude * rad,
    delta = (d.longitude - p.lng()) * rad;
  const a = Math.sin(delta) * Math.cos(lat2);
  const b =
    Math.cos(lat1) * Math.sin(lat2) -
    Math.sin(lat1) * Math.cos(lat2) * Math.cos(delta);
  return (Math.atan2(a, b) / rad + 360) % 360;
}

// The official viewer owns the entire scene. This component never reads image bytes,
// saves returned metadata, or supplies Street View to any visual model.
export default function StreetView({
  b,
  url,
  back,
}: {
  b: Detail;
  url: string;
  back: () => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const [state, setState] = useState("loading");
  useEffect(() => {
    let live = true;
    let panorama: google.maps.StreetViewPanorama | undefined;
    const show = async () => {
      const d = await call<Settings>(
        "/buildings/" + encodeURIComponent(b.id) + "/panorama",
      );
      if (!live) return;
      const { StreetViewService, StreetViewPanorama } = await (library ||=
        getLibrary(d.browser_key));
      if (!live) return;
      const result = await new StreetViewService().getPanorama({
        location: { lat: d.latitude, lng: d.longitude },
        radius: 50,
      });
      if (!live || !container.current) return;
      const p = result.data.location;
      if (!p?.pano || !p.latLng) throw new Error("No panorama");
      panorama = new StreetViewPanorama(container.current, {
        pano: p.pano,
        visible: true,
        pov: { heading: heading(p.latLng, d), pitch: 6 },
      });
      setState("ready");
    };
    show().catch(() => {
      if (live) setState("unavailable");
    });
    return () => {
      live = false;
      panorama?.setVisible(false);
    };
  }, [b.id]);
  return (
    <section className="admin-card padded">
      <div className="admin-flex">
        <Button variant="outline" onClick={back}>
          <ArrowLeft />
          Voltar ao cadastro
        </Button>
        <a href={url} target="_blank" rel="noreferrer" className="text-link">
          Abrir no Google Maps <ExternalLink />
        </a>
      </div>
      <h1>{b.name || "Conferir localização"}</h1>
      <p>{b.address}</p>
      <p role="status">
        {state === "loading"
          ? "Procurando panorama próximo…"
          : state === "ready"
            ? "Confira a entrada e a numeração. O panorama mais próximo pode mostrar outro edifício."
            : "Panorama indisponível. Confira a localização no Google Maps."}
      </p>
      <div
        ref={container}
        aria-label="Panorama do Google Street View"
        style={{ height: state === "unavailable" ? 0 : "62svh", marginTop: 16 }}
      />
    </section>
  );
}
