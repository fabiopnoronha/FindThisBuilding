"use client";
import { useState } from "react";
import dynamic from "next/dynamic";
const Contribute = dynamic(() => import("./Contribute"));
import {
  Check,
  ChevronRight,
  Copy,
  MapPin,
  PersonStanding,
  ExternalLink,
  Minus,
  X,
  Download,
  CheckCircle2,
  AlertTriangle,
} from "lucide-react";
import { Button } from "./ui/button";
import { Candidate, Investigation, api, path, address } from "./client";
import MapPanel from "./Map";
const labels: Record<string, string> = {
  match: "Confirmada",
  partial: "Parcial",
  contradiction: "Divergente",
  unknown: "Sem confirmação",
};
function confidence(n: number) {
  return n >= 95
    ? "Confiança muito alta"
    : n >= 80
      ? "Confiança alta"
      : n >= 60
        ? "Identificação provável"
        : "Inconclusivo";
}
function sourceName(link: string) {
  if (link.includes("cem-usp")) return "Cadastro IPTU · São Paulo";
  if (link.includes("gtvsantos")) return "GeoSampa · Lotes fiscais";
  return new URL(link).hostname;
}
export default function Report({
  s,
  action,
}: {
  s: Investigation;
  action: (route: string, body: object) => void;
}) {
  const [selected, select] = useState("");
  const [copied, copy] = useState(false);
  const c = s.candidates.find((b) => b.building_id === selected) || s.result;
  if (!c)
    return (
      <div className="panel">
        <h2>Identificação inconclusiva</h2>
        <p>
          Ainda não há pistas suficientes para localizar um edifício. Acrescente
          uma rua, um nome ou uma foto da entrada.
        </p>
      </div>
    );
  const a = c.address;
  const images = s.media.map(
    (m) => api + path + "/" + s.investigation_id + "/media/" + m.key,
  );
  async function copyAddress(candidate: Candidate) {
    try {
      await navigator.clipboard.writeText(address(candidate));
      copy(true);
      setTimeout(() => copy(false), 1800);
    } catch {
      window.prompt("Copie o endereço", address(candidate));
    }
  }
  return (
    <>
      <article className="panel result">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="eyebrow">
            {s.confirmed === c.building_id
              ? "Confirmado por você"
              : c.verification_status === "verified"
                ? "Edifício identificado"
                : c.confidence_score >= 60
                  ? "Possível identificação"
                  : "Pista inconclusiva"}
          </span>
          <small>{new Date(s.date).toLocaleDateString("pt-BR")}</small>
        </div>
        <h2>{c.building_name}</h2>
        <p className="address">
          {a.street}, {a.number} ·{" "}
          {[a.neighborhood, a.city, a.state].filter(Boolean).join(" – ")}
          {a.postal_code && " · CEP " + a.postal_code}
        </p>
        <div className="scores">
          {[
            [confidence(c.confidence_score), c.confidence_score],
            ["Cobertura de evidências", c.evidence_coverage],
          ].map(([k, v]) => (
            <div key={k}>
              <div className="flex justify-between gap-3">
                <span>{k}</span>
                <b>{v}%</b>
              </div>
              <div className="meter">
                <div style={{ width: v + "%" }} />
              </div>
            </div>
          ))}
        </div>
        <small>
          Índices heurísticos. A cobertura considera as categorias de pistas
          comparadas.
        </small>
        <div className="mediaGrid">
          {images.length > 0 && (
            <a href={images[0]} target="_blank" rel="noreferrer">
              <img src={images[0]} alt="Imagem enviada como pista" />
              <small>Imagem da investigação</small>
            </a>
          )}
          {c.photo && (
            <figure>
              <img src={c.photo} alt={c.building_name} />
              <figcaption>
                <small>Foto de referência · {c.image_credit}</small>
              </figcaption>
            </figure>
          )}
          {a.latitude != null && a.longitude != null && (
            <div>
              <MapPanel candidate={c} />
              <small>
                {a.latitude.toFixed(6)}, {a.longitude.toFixed(6)} · Localização
                aproximada
              </small>
            </div>
          )}
        </div>
        <div className="actions">
          <Button asChild variant="outline">
            <a href={c.google_maps_url} target="_blank" rel="noreferrer">
              <MapPin />
              Google Maps
            </a>
          </Button>
          {c.street_view_url && (
            <Button asChild variant="outline">
              <a href={c.street_view_url} target="_blank" rel="noreferrer">
                <PersonStanding />
                Street View
              </a>
            </Button>
          )}
          <Button variant="outline" onClick={() => copyAddress(c)}>
            <Copy />
            {copied ? "Copiado" : "Copiar endereço"}
          </Button>
        </div>
        <details open>
          <summary>Evidências</summary>
          {c.evidence.map((e, i) => (
            <div className={"finding " + e.status} key={i}>
              {e.status === "match" ? (
                <CheckCircle2 />
              ) : e.status === "contradiction" ? (
                <AlertTriangle />
              ) : (
                <Minus />
              )}
              <div>
                <b>{e.label}</b> · {e.value}
                {e.observed != null && String(e.observed) !== e.value && (
                  <small className="block">Encontrado: {e.observed}</small>
                )}
              </div>
              <small>{labels[e.status]}</small>
            </div>
          ))}
        </details>
        <details open>
          <summary>Fontes</summary>
          <div className="actions">
            {c.sources.map((link) => (
              <a
                className="link"
                key={link}
                href={link}
                target="_blank"
                rel="noreferrer"
              >
                {sourceName(link)} <ExternalLink size={14} />
              </a>
            ))}
          </div>
        </details>
        <div className="actions mt-5">
          {s.confirmed !== c.building_id && (
            <Button
              onClick={() => action("/confirm", { building_id: c.building_id })}
            >
              <Check />
              Confirmar edifício
            </Button>
          )}
          <Button
            variant="ghost"
            onClick={() => {
              select("");
              action("/reject", { building_id: c.building_id });
            }}
          >
            <X />
            Descartar
          </Button>
          <Button variant="ghost" asChild>
            <a href={api + path + "/" + s.investigation_id + "/export"}>
              <Download />
              Exportar JSON
            </a>
          </Button>
        </div>
        {s.confirmed === c.building_id &&
          s.media.some((m) => m.contributable) && <Contribute s={s} />}
      </article>
      {s.candidates.length > 1 && (
        <section className="panel">
          <h3>Outros candidatos</h3>
          {s.candidates
            .filter((item) => item.building_id !== c.building_id)
            .map((item) => (
              <button
                className="row"
                key={item.building_id}
                onClick={() => {
                  select(item.building_id);
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
              >
                <span>
                  {item.building_name}
                  <small className="block">{address(item)}</small>
                </span>
                <span className="flex items-center gap-2">
                  {item.confidence_score}% <ChevronRight />
                </span>
              </button>
            ))}
        </section>
      )}
    </>
  );
}
