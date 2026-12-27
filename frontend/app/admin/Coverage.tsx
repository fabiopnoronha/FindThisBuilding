"use client";
import { useEffect, useState } from "react";
import {
  Activity,
  Building2,
  CheckCircle2,
  ChevronRight,
  Camera,
  MapPinned,
  Search,
  ShieldCheck,
  ArrowUpRight,
  Layers3,
  ExternalLink,
  Download,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import {
  call,
  root,
  fmt,
  Filters,
  Marker,
  OpenBuilding,
  Source,
  Stats,
  categories,
  params,
  message,
} from "./catalog";
import { ErrorNote, FilterBar, FilterProps, Pages } from "./Controls";
import Atlas from "./Atlas";

function Metrics({ stats }: { stats: Stats }) {
  const items = [
    {
      icon: Building2,
      label: "Edifícios no acervo",
      value: stats.buildings,
      note: fmt(stats.inside.buildings) + " dentro dos bairros",
    },
    {
      icon: ShieldCheck,
      label: "Identidades verificadas",
      value: stats.verified,
      note: fmt(stats.manually_verified) + " com revisão humana",
    },
    {
      icon: MapPinned,
      label: "Endereços confirmados",
      value: stats.exact,
      note: fmt(stats.coordinates) + " registros com coordenadas",
    },
    {
      icon: Camera,
      label: "Imagens de referência",
      value: stats.images,
      note: fmt(stats.with_embeddings) + " edifícios com vetores",
    },
  ];
  return (
    <div className="metrics admin-card">
      {items.map((x) => (
        <div className="metric" key={x.label}>
          <span className="metric-icon">
            <x.icon />
          </span>
          <div>
            <div className="metric-label">{x.label}</div>
            <strong>{fmt(x.value)}</strong>
            <small>{x.note}</small>
          </div>
        </div>
      ))}
    </div>
  );
}
function Streets({
  stats,
  view,
}: {
  stats: Stats;
  view: (f: Filters) => void;
}) {
  const [offset, set] = useState(0);
  const [q, change] = useState("");
  const fold = (v: string) =>
    v
      .normalize("NFD")
      .replace(/\p{Diacritic}/gu, "")
      .toLocaleLowerCase();
  const data = stats.streets.filter((item) =>
    fold(item.street).includes(fold(q.trim())),
  );
  return (
    <div className="admin-card street-box">
      <div className="admin-flex card-title">
        <h2>Por logradouro</h2>
        <small>{fmt(stats.streets.length)} vias</small>
      </div>
      <div className="inline-search">
        <Search />
        <input
          type="search"
          value={q}
          onChange={(e) => {
            change(e.target.value);
            set(0);
          }}
          aria-label="Buscar logradouro"
          placeholder="Buscar logradouro"
        />
      </div>
      <div className="street-line captions">
        <span>Via</span>
        <span>Edifícios</span>
        <span>Verif.</span>
        <span>Fotos</span>
        <span />
      </div>
      {data.slice(offset, offset + 7).map((s) => (
        <button
          className="street-line"
          key={s.street}
          onClick={() => view({ street: s.street })}
        >
          <span>{s.street}</span>
          <span>{fmt(s.buildings)}</span>
          <span>{fmt(s.verified)}</span>
          <span>{fmt(s.images)}</span>
          <ChevronRight />
        </button>
      ))}
      <Pages total={data.length} offset={offset} set={set} size={7} />
      <div className="street-downloads">
        <div>
          <Download size={15} /> Todas as vias
        </div>
        {["json", "geojson", "csv"].map((ext) => (
          <a
            key={ext}
            href={root + "/streets/export?format=" + ext}
            className="text-link"
            download
            aria-label={"Baixar todas as vias em " + ext.toUpperCase()}
          >
            {ext.toUpperCase()}
          </a>
        ))}
      </div>
    </div>
  );
}
function SourceList({ sources }: { sources: Source[] }) {
  return (
    <details className="admin-card source-list">
      <summary>Fontes e permissões</summary>
      <p>
        A inclusão de imagens exige uma autorização para cada arquivo. Os
        limites de uso gerais aparecem abaixo.
      </p>
      {sources.map((s) => (
        <div key={s.id} className="source-row">
          <div>
            <strong>{s.name}</strong>
            <small>
              {s.attribution || s.license} · {s.version.slice(0, 10)}
            </small>
          </div>
          <span>
            {s.permissions?.revoked_at
              ? "Suspensa"
              : s.permissions?.store_image
                ? "Imagens com licença"
                : s.permissions?.store_metadata
                  ? "Dados e links"
                  : "Restrita"}
          </span>
          {s.url ? (
            <a
              href={s.url}
              aria-label={"Fonte " + s.name}
              rel="noreferrer"
              target="_blank"
            >
              <ExternalLink />
            </a>
          ) : (
            <span />
          )}
        </div>
      ))}
    </details>
  );
}
export default function Coverage({
  filter,
  open,
  view,
  queue,
}: {
  filter: FilterProps;
  open: OpenBuilding;
  view: (f: Filters) => void;
  queue: () => void;
}) {
  const { stats, sources, filters, set } = filter;
  const [points, update] = useState<Marker[]>([]);
  const [error, err] = useState("");
  const [loading, load] = useState(true);
  useEffect(() => {
    let alive = true;
    load(true);
    err("");
    call<{ points: Marker[] }>("/map" + params(filters))
      .then((r) => {
        if (alive) update(r.points);
      })
      .catch((e) => {
        if (alive) err(message(e));
      })
      .finally(() => {
        if (alive) load(false);
      });
    return () => {
      alive = false;
    };
  }, [filters]);
  return (
    <>
      <div className="admin-flex heading">
        <div>
          <h1>Cobertura do acervo</h1>
          <p>
            São Paulo, SP <span className="mid">·</span>{" "}
            {stats.neighborhoods.length} bairros <span className="mid">·</span>{" "}
            {fmt(stats.streets.length)} logradouros
          </p>
        </div>
        <Button variant="outline" onClick={queue}>
          <Activity />
          Fila de revisão
          <ArrowUpRight />
        </Button>
      </div>
      <Metrics stats={stats} />
      <div className="atlas-grid">
        <div className="admin-card atlas-box">
          <div className="admin-flex card-title">
            <div>
              <h2>Mapa de edifícios</h2>
              <small aria-live="polite">
                {loading ? "Buscando locais…" : fmt(points.length) + " pontos"}
                {filters.neighborhood
                  ? " · " + filters.neighborhood
                  : filters.street
                    ? " · " + filters.street
                    : ""}
              </small>
            </div>
            <FilterBar {...filter} />
          </div>
          <ErrorNote error={error} />
          <Atlas points={points} open={open} />
          <div className="map-key">
            {Object.entries({
              verified: "Verificado",
              reported: "Informado",
              inferred: "Inferido",
              conflicting: "Divergente",
            }).map(([id, name]) => (
              <span key={id}>
                <i className={id} />
                {name}
              </span>
            ))}
            <button className="text-link" onClick={() => view(filters)}>
              Ver lista <ChevronRight />
            </button>
          </div>
        </div>
        <div className="admin-card area-box">
          <div className="admin-flex card-title">
            <div>
              <h2>Por bairro</h2>
              <small>Identidades verificadas / cadastros</small>
            </div>
            <Layers3 />
          </div>
          <div className="area-rows">
            {stats.neighborhoods.map((a) => (
              <button
                key={a.name}
                className={
                  "area-row" +
                  (filters.neighborhood === a.name ? " selected" : "")
                }
                onClick={() =>
                  set(
                    filters.neighborhood === a.name
                      ? {}
                      : { neighborhood: a.name, zone: "inside" },
                  )
                }
              >
                <div className="admin-flex">
                  <strong>{a.name}</strong>
                  <span>
                    <b>{fmt(a.verified)}</b> / {fmt(a.buildings)}
                  </span>
                </div>
                <div className="area-track">
                  <i
                    style={{
                      width:
                        (a.buildings ? (a.verified / a.buildings) * 100 : 0) +
                        "%",
                    }}
                  />
                </div>
              </button>
            ))}
          </div>
          <button
            className="area-buffer"
            onClick={() => view({ zone: "buffer" })}
          >
            <div>
              <b>Faixa externa de 250 m</b>
              <small>
                {fmt(stats.buffer_only.buildings)} cadastros fora dos cinco
                bairros
              </small>
            </div>
            <ChevronRight />
          </button>
        </div>
      </div>
      <p className="data-note">
        Os polígonos de projeto seguem a divisão postal reconstruída. Um
        edifício pode pertencer a mais de um bairro. A faixa externa aparece
        separadamente.
      </p>
      <div className="atlas-grid lower">
        <Streets stats={stats} view={view} />
        <div className="stack">
          <div className="admin-card padded">
            <div className="admin-flex">
              <h2>Qualidade dos dados</h2>
              <CheckCircle2 />
            </div>
            {[
              ["Aguardam verificação", stats.pending],
              ["Com divergências", stats.conflicting],
              ["Possíveis duplicidades", stats.duplicate_candidates],
              ["Com geometria do lote", stats.with_parcel],
              ["Com contorno de edificação", stats.with_footprint],
              ["Trechos de vias", stats.street_ways],
              ["Trechos sem nome", stats.unnamed_street_ways],
              ["Evidências de atributos", stats.observations],
            ].map(([key, count]) => (
              <div className="line-item" key={key}>
                <span>{key}</span>
                <b>{fmt(Number(count))}</b>
              </div>
            ))}
            <button className="text-link" onClick={queue}>
              Abrir pendências <ArrowUpRight />
            </button>
          </div>
          <div className="admin-card padded">
            <div className="admin-flex">
              <h2>Acervo visual</h2>
              <Camera />
            </div>
            <button
              className="line-item"
              onClick={() => view({ has_images: "true" })}
            >
              <span>Com imagens</span>
              <b>{fmt(stats.with_images)}</b>
            </button>
            {Object.entries(stats.image_categories)
              .filter(([, n]) => n)
              .map(([k, n]) => (
                <button
                  className="line-item"
                  key={k}
                  onClick={() => view({ category: k })}
                >
                  <span>{categories[k]}</span>
                  <b>{fmt(n)}</b>
                </button>
              ))}
            <details>
              <summary>Distribuição por edifício</summary>
              {Object.entries(stats.images_per_building).map(([k, n]) => (
                <div className="line-item" key={k}>
                  <span>
                    {k} {k === "1" ? "imagem" : "imagens"}
                  </span>
                  <b>{fmt(n)}</b>
                </div>
              ))}
            </details>
            <details>
              <summary>Todas as categorias</summary>
              {Object.entries(stats.image_categories).map(([k, n]) => (
                <div className="line-item" key={k}>
                  <span>{categories[k]}</span>
                  <b>{fmt(n)}</b>
                </div>
              ))}
            </details>
          </div>
        </div>
      </div>
      <SourceList sources={sources} />
      <p className="data-note">
        A verificação documental cruza o cadastro municipal com os endereços do
        censo. Ela não substitui uma vistoria. Imagens aéreas fornecem contexto
        geográfico.
      </p>
    </>
  );
}
