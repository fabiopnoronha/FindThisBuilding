"use client";
import { useEffect, useRef, useState, ReactNode } from "react";
import {
  ChevronLeft,
  ChevronRight,
  LoaderCircle,
  SlidersHorizontal,
  X,
  Camera,
  Search,
  MapPin,
  Filter,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import {
  Stats,
  Source,
  Filters,
  quality,
  categories,
  statuses,
  fmt,
  Building,
  photo,
  Result,
  issue,
  OpenBuilding,
  call,
  message,
  params,
  Review,
  Page,
  date,
} from "./catalog";
export function Status({ value }: { value: string }) {
  return (
    <span className={"status " + value}>{statuses[value] || "Em análise"}</span>
  );
}
export function Loading() {
  return (
    <div className="notice">
      <LoaderCircle className="animate-spin" />
      Carregando…
    </div>
  );
}
export function ErrorNote({ error }: { error: string }) {
  return error ? (
    <div className="error-note" role="alert">
      {error}
    </div>
  ) : null;
}
export function Modal({
  close,
  title,
  children,
}: {
  close: () => void;
  title: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="admin-modal"
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div className="modal-body">
        <div className="admin-flex">
          <h2>{title}</h2>
          <Button
            variant="ghost"
            type="button"
            aria-label="Fechar"
            onClick={close}
          >
            <X />
          </Button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function Pages({
  offset,
  total,
  size,
  set,
}: {
  offset: number;
  total: number;
  size: number;
  set: (n: number) => void;
}) {
  return (
    <div className="pages">
      <small>
        {fmt(Math.min(offset + 1, total))}–{fmt(Math.min(offset + size, total))}{" "}
        de {fmt(total)}
      </small>
      <Button
        aria-label="Página anterior"
        variant="outline"
        disabled={!offset}
        onClick={() => set(Math.max(0, offset - size))}
      >
        <ChevronLeft />
      </Button>
      <Button
        aria-label="Próxima página"
        variant="outline"
        disabled={offset + size >= total}
        onClick={() => set(offset + size)}
      >
        <ChevronRight />
      </Button>
    </div>
  );
}
export function Options({ map }: { map: Record<string, string> }) {
  return (
    <>
      {Object.entries(map).map(([id, value]) => (
        <option key={id} value={id}>
          {value}
        </option>
      ))}
    </>
  );
}
export type FilterProps = {
  stats: Stats;
  sources: Source[];
  filters: Filters;
  set: (f: Filters) => void;
};
export function FilterBar({ stats, sources, filters, set }: FilterProps) {
  const [expanded, toggle] = useState(false);
  const [err, error] = useState("");
  const choices = Object.values(filters).filter(Boolean).length;
  return (
    <div className="filterbar">
      <Button variant="outline" onClick={() => toggle(true)}>
        <SlidersHorizontal />
        Filtros{choices > 0 ? " · " + choices : ""}
      </Button>
      {choices > 0 && (
        <button className="text-link" onClick={() => set({})}>
          Limpar
        </button>
      )}
      {expanded && (
        <Modal title="Filtrar edifícios" close={() => toggle(false)}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = Object.fromEntries(
                new FormData(e.currentTarget),
              ) as Filters;
              if (
                [f.latitude, f.longitude, f.radius_m].filter(Boolean).length %
                  3 !==
                0
              ) {
                error("Preencha as duas coordenadas e o raio.");
                return;
              }
              if (
                f.has_images === "false" &&
                (Number(f.min_images) > 0 || f.category)
              ) {
                error("Remova o mínimo de fotos e a categoria.");
                return;
              }
              set(f);
              toggle(false);
            }}
            className="admin-form"
          >
            <label>
              Nome, endereço ou identificador
              <input
                name="q"
                defaultValue={filters.q}
                placeholder="Buscar no acervo"
              />
            </label>
            <div className="pair">
              <label>
                Bairro
                <select name="neighborhood" defaultValue={filters.neighborhood}>
                  <option value="">Todos os bairros</option>
                  {stats.neighborhoods.map((a) => (
                    <option key={a.name}>{a.name}</option>
                  ))}
                </select>
              </label>
              <label>
                Área
                <select name="zone" defaultValue={filters.zone}>
                  <option value="">Bairro e faixa externa</option>
                  <option value="inside">Dentro do bairro</option>
                  <option value="buffer">Faixa de 250 m</option>
                </select>
              </label>
              <label>
                Verificação
                <select name="status" defaultValue={filters.status}>
                  <option value="">Todas</option>
                  {["verified", "reported", "inferred", "conflicting"].map(
                    (s) => (
                      <option key={s} value={s}>
                        {statuses[s]}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <label>
                Qualidade
                <select name="quality" defaultValue={filters.quality}>
                  <option value="">Todas</option>
                  <Options map={quality} />
                </select>
              </label>
              <label>
                Década de construção
                <input
                  type="number"
                  min="1000"
                  max="3000"
                  step="10"
                  placeholder="1990"
                  name="decade"
                  defaultValue={filters.decade}
                />
              </label>
              <label>
                Fonte
                <select name="source" defaultValue={filters.source}>
                  <option value="">Todas</option>
                  {sources.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Logradouro
              <input
                list="street-options"
                name="street"
                defaultValue={filters.street}
                placeholder="Todas as vias"
              />
              <datalist id="street-options">
                {stats.streets.map((s) => (
                  <option key={s.street} value={s.street} />
                ))}
              </datalist>
            </label>
            <div className="pair">
              <label>
                Imagens
                <select name="has_images" defaultValue={filters.has_images}>
                  <option value="">Qualquer</option>
                  <option value="true">Com imagens</option>
                  <option value="false">Sem imagens</option>
                </select>
              </label>
              <label>
                Mínimo de fotos
                <input
                  name="min_images"
                  type="number"
                  min="0"
                  defaultValue={filters.min_images}
                  placeholder="0"
                />
              </label>
            </div>
            <label>
              Categoria
              <select name="category" defaultValue={filters.category}>
                <option value="">Todas</option>
                <Options map={categories} />
              </select>
            </label>
            <fieldset>
              <legend>
                <MapPin /> Raio de busca
              </legend>
              <div className="triple">
                <label>
                  Latitude
                  <input
                    name="latitude"
                    type="number"
                    step="any"
                    min={-90}
                    max={90}
                    defaultValue={filters.latitude}
                    placeholder="-23,57"
                  />
                </label>
                <label>
                  Longitude
                  <input
                    name="longitude"
                    type="number"
                    step="any"
                    min={-180}
                    max={180}
                    defaultValue={filters.longitude}
                    placeholder="-46,66"
                  />
                </label>
                <label>
                  Raio (m)
                  <input
                    name="radius_m"
                    type="number"
                    min={1}
                    max={100000}
                    defaultValue={filters.radius_m}
                    placeholder="500"
                  />
                </label>
              </div>
            </fieldset>
            <ErrorNote error={err} />
            <div className="admin-flex">
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  set({});
                  toggle(false);
                }}
              >
                Limpar filtros
              </Button>
              <Button>
                <Filter />
                Aplicar
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
export function BuildingRow({
  b,
  open,
  subtitle,
}: {
  b: Building;
  open: OpenBuilding;
  subtitle?: string;
}) {
  return (
    <button onClick={() => open(b.id)} className="building-row">
      {b.thumbnail_id ? (
        <img className="row-photo" alt="" src={photo(b.thumbnail_id)} />
      ) : (
        <span className="row-photo">
          <MapPin />
        </span>
      )}
      <span className="row-copy">
        <b>{b.name || "Nome em revisão"}</b>
        <small>{b.address || "Endereço a verificar"}</small>
        {subtitle && <span className="review-tag">{subtitle}</span>}
      </span>
      <Status value={b.status} />
      {b.image_count != null && (
        <span className="row-photos">
          <Camera />
          {b.image_count}
        </span>
      )}
      <ChevronRight />
    </button>
  );
}
export function Directory({
  filter,
  open,
}: {
  filter: FilterProps;
  open: OpenBuilding;
}) {
  const [page, setPage] = useState<Page<Building>>();
  const [offset, setOffset] = useState(0);
  const [error, err] = useState("");
  const { filters, set } = filter;
  const [query, change] = useState(filters.q || "");
  const [ways, lines] = useState<
    { attributes: Record<string, string>; source_key: string }[]
  >([]);
  const [segments, roads] = useState<
    {
      cep: string;
      postal_segment?: string;
      postal_neighborhood?: string;
      codlogs: string[];
      variants: string[];
      points: [number, number][];
      municipal?: {
        raw: string;
        codlog?: string;
        source_file: string;
        distinct_numbers: number;
        parcel_located_numbers: number;
        inside: string[];
        buffer: string[];
        odd?: [number, number];
        even?: [number, number];
      }[];
    }[]
  >([]);
  useEffect(() => {
    change(filters.q || "");
    setOffset(0);
  }, [filters]);
  useEffect(() => {
    let alive = true;
    roads([]);
    lines([]);
    if (filters.street)
      call<{ segments: typeof segments; ways: typeof ways }[]>(
        "/streets" + params({ street: filters.street }),
      )
        .then((r) => {
          if (alive) {
            roads(r.flatMap((t) => t.segments));
            lines(r.flatMap((t) => t.ways));
          }
        })
        .catch((e) => err(message(e)));
    return () => {
      alive = false;
    };
  }, [filters.street]);
  useEffect(() => {
    let live = true;
    setPage(undefined);
    err("");
    call<Page<Building>>(
      "/buildings" +
        params({ ...filters, offset: String(offset), limit: "15" }),
    )
      .then((r) => {
        if (live) setPage(r);
      })
      .catch((e) => {
        if (live) err(message(e));
      });
    return () => {
      live = false;
    };
  }, [filters, offset]);
  return (
    <>
      <div className="admin-flex heading">
        <div>
          <h1>Edifícios</h1>
          <p>
            {page
              ? fmt(page.total) + " registros encontrados"
              : "Consulta ao acervo"}
          </p>
        </div>
        <FilterBar {...filter} />
      </div>
      <form
        className="catalog-search"
        onSubmit={(e) => {
          e.preventDefault();
          set({ ...filters, q: query });
        }}
      >
        <Search />
        <input
          type="search"
          aria-label="Buscar no acervo"
          placeholder="Nome, rua, CEP ou identificador"
          value={query}
          onChange={(e) => change(e.target.value)}
        />
        <Button>Buscar</Button>
      </form>
      {filters.street && (
        <details className="admin-card segments" open>
          <summary>
            {filters.street} · {segments.length} segmentos postais ·{" "}
            {ways.length} trechos no mapa
          </summary>
          {segments.map((s, i) => (
            <p key={i}>
              {s.cep?.replace(/^(\d{5})(\d{3})$/, "$1-$2") || "Sem CEP"} ·{" "}
              {s.postal_segment || filters.street}
              {s.postal_neighborhood && " · " + s.postal_neighborhood}
              {s.codlogs.length > 0 && " · CODLOG " + s.codlogs.join(", ")}
            </p>
          ))}
          {segments.some((s) => s.municipal?.length) && (
            <details>
              <summary>
                Numeração observada · Prefeitura de São Paulo, 2022
              </summary>
              <small>
                Os intervalos resumem números publicados em cada trecho. Podem
                ter lacunas e não definem os limites oficiais.
              </small>
              {segments.flatMap((s, i) =>
                s.municipal?.map((m, j) => (
                  <div key={i + "-" + j} className="road-record">
                    <strong>{m.raw}</strong>
                    {s.cep && (
                      <span>
                        {" "}
                        · CEP {s.cep.replace(/^(\d{5})(\d{3})$/, "$1-$2")}
                      </span>
                    )}
                    {m.codlog && <span> · CODLOG {m.codlog}</span>}
                    <p>
                      {m.distinct_numbers} números distintos ·{" "}
                      {m.parcel_located_numbers} localizados por lote
                    </p>
                    {(m.odd || m.even) && (
                      <p>
                        {[
                          m.odd && "Ímpares " + m.odd.join("–"),
                          m.even && "Pares " + m.even.join("–"),
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    )}
                    {m.inside.length > 0 && (
                      <small>Área de projeto · {m.inside.join(", ")}</small>
                    )}
                    {m.buffer.length > 0 && (
                      <small>Faixa externa · {m.buffer.join(", ")}</small>
                    )}
                  </div>
                )),
              )}
            </details>
          )}
          {ways.length > 0 && (
            <details>
              <summary>Detalhes dos trechos · OpenStreetMap</summary>
              {ways.map((w) => (
                <p key={w.source_key}>
                  <a
                    className="text-link"
                    target="_blank"
                    rel="noreferrer"
                    href={"https://www.openstreetmap.org/way/" + w.source_key}
                  >
                    {w.attributes.name}
                  </a>
                  {[
                    w.attributes.alternative_name,
                    w.attributes.alternative_name_2,
                    w.attributes.alternative_name_3,
                    w.attributes.reference,
                  ]
                    .filter(Boolean)
                    .map((v, i) => (
                      <span key={i}> · {v}</span>
                    ))}
                  {w.attributes.maxspeed &&
                    " · Velocidade " + w.attributes.maxspeed}
                  {w.attributes.maxspeed_hgv &&
                    " · Pesados " + w.attributes.maxspeed_hgv}
                  {w.attributes.bridge === "yes" && " · Elevada"}
                  {w.attributes.oneway === "yes" && " · Mão única"}
                  {w.attributes.lanes && " · Faixas " + w.attributes.lanes}
                  {w.attributes.length_m &&
                    " · " + w.attributes.length_m + " m"}
                </p>
              ))}
            </details>
          )}
        </details>
      )}
      <ErrorNote error={error} />
      <div className="admin-card row-list">
        {page ? (
          <>
            {page.items.length === 0 && (
              <p className="notice">Nenhum edifício para estes filtros.</p>
            )}
            {page.items.map((b) => (
              <BuildingRow key={b.id} b={b} open={open} />
            ))}
            <Pages
              total={page.total}
              offset={offset}
              set={setOffset}
              size={15}
            />
          </>
        ) : (
          !error && <Loading />
        )}
      </div>
    </>
  );
}
export function Queue({ stats, open }: { stats: Stats; open: OpenBuilding }) {
  const [kind, select] = useState("");
  const [neighborhood, choose] = useState("");
  const [data, page] = useState<
    Page<Review> & { kinds: Record<string, number> }
  >();
  const [error, err] = useState("");
  const [offset, setOffset] = useState(0);
  useEffect(() => {
    let alive = true;
    call<Page<Review> & { kinds: Record<string, number> }>(
      "/reviews" +
        params({ kind, neighborhood, offset: String(offset), limit: "15" }),
    )
      .then((r) => {
        if (alive) page(r);
      })
      .catch((e) => err(message(e)));
    return () => {
      alive = false;
    };
  }, [kind, neighborhood, offset]);
  return (
    <>
      <div className="admin-flex heading">
        <div>
          <h1>Fila de revisão</h1>
          <p>
            {fmt(data?.total ?? stats.open_reviews)} pendências · um edifício
            pode ter mais de uma.
          </p>
        </div>
      </div>
      <div className="queue-select">
        <select
          aria-label="Tipo de pendência"
          value={kind}
          onChange={(e) => {
            select(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">Todas as pendências</option>
          {Object.entries(data?.kinds || {}).map(([k, n]) => (
            <option key={k} value={k}>
              {issue(k)} ({fmt(n)})
            </option>
          ))}
        </select>
        <select
          aria-label="Bairro"
          value={neighborhood}
          onChange={(e) => {
            choose(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">Todos os bairros e faixa externa</option>
          {stats.neighborhoods.map((a) => (
            <option key={a.name}>{a.name}</option>
          ))}
        </select>
      </div>
      <ErrorNote error={error} />
      <div className="admin-card row-list">
        {data ? (
          <>
            {data.items.length === 0 && (
              <p className="notice">Nenhuma pendência para estes filtros.</p>
            )}
            {data.items.map((r) => (
              <BuildingRow
                key={r.id}
                b={r.building}
                open={open}
                subtitle={issue(r.kind) + " · " + date(r.created_at)}
              />
            ))}
            <Pages
              total={data.total}
              offset={offset}
              size={15}
              set={setOffset}
            />
          </>
        ) : (
          !error && <Loading />
        )}
      </div>
    </>
  );
}
const reasons: Record<string, string> = {
  no_index: "O acervo ainda não tem vetores publicados.",
  no_eligible_reference:
    "Nenhuma referência autorizada nesta categoria ou região.",
  incompatible_model: "A versão do modelo mudou. Atualize o índice.",
  encoder_unavailable: "Modelo indisponível no servidor.",
  ambiguous: "Há candidatos com pontuações próximas.",
  context_only:
    "Esta categoria fornece contexto e não confirma a identidade do edifício.",
  unverified_identity: "O cadastro mais próximo ainda precisa de verificação.",
  weak_similarity: "A semelhança não é suficiente para uma identificação.",
};
export function Results({
  result,
  open,
}: {
  result: Result;
  open: OpenBuilding;
}) {
  return (
    <div className="retrieval-results">
      <h3>
        {result.status === "candidate"
          ? "Candidatos para conferir"
          : "Evidência insuficiente"}
      </h3>
      <p>
        {result.reason
          ? reasons[result.reason]
          : "Confirme o nome e o endereço em uma fonte independente."}
      </p>
      {result.candidates.length > 0 && (
        <p>
          A similaridade por cosseno varia de −1 a 1. Não indica probabilidade
          de acerto.
        </p>
      )}
      {result.candidates.map((b) => (
        <div key={b.id} className="match-item">
          <BuildingRow
            open={open}
            b={b}
            subtitle={
              "Similaridade " +
              b.visual_similarity.toLocaleString("pt-BR", {
                minimumFractionDigits: 3,
                maximumFractionDigits: 3,
              })
            }
          />
          {b.support.map((im) => (
            <div className="match-credit" key={im.id}>
              {im.display && (
                <img alt={categories[im.category]} src={photo(im.id)} />
              )}
              <span>
                {categories[im.category]} · {im.credit} · {im.license}
                {im.url && (
                  <a href={im.url} target="_blank" rel="noreferrer">
                    {" "}
                    · Fonte
                  </a>
                )}
              </span>
            </div>
          ))}
          {b.contradictions.map((k) => (
            <p key={k}>{issue(k)}</p>
          ))}
        </div>
      ))}
    </div>
  );
}
export function Visual({
  filter,
  open,
}: {
  filter: FilterProps;
  open: OpenBuilding;
}) {
  const [result, update] = useState<Result>();
  const [error, err] = useState("");
  const [busy, work] = useState(false);
  const [files, choose] = useState<File[]>([]);
  const [urls, preview] = useState<string[]>([]);
  useEffect(() => {
    const thumbs = files.map((f) => URL.createObjectURL(f));
    preview(thumbs);
    return () => thumbs.forEach((url) => URL.revokeObjectURL(url));
  }, [files]);
  useEffect(() => {
    update(undefined);
  }, [filter.filters, files]);
  const submit = async () => {
    work(true);
    err("");
    update(undefined);
    const payload = new FormData();
    for (const file of files) payload.append("files", file);
    payload.append(
      "filters",
      JSON.stringify(
        Object.fromEntries(Object.entries(filter.filters).filter(([, v]) => v)),
      ),
    );
    try {
      update(await call<Result>("/search", payload));
    } catch (e) {
      err(message(e));
    } finally {
      work(false);
    }
  };
  return (
    <>
      <div className="admin-flex heading">
        <div>
          <h1>Busca visual</h1>
          <p>
            Compare até 12 imagens autorizadas. As consultas não são arquivadas.
          </p>
        </div>
        <FilterBar {...filter} />
      </div>
      <div className="visual-grid">
        <div className="admin-card padded">
          <label className="drop-area">
            <Camera />
            <b>Escolher fotos</b>
            <small>JPEG, PNG, WebP ou HEIC</small>
            <input
              type="file"
              aria-label="Escolher fotos"
              multiple
              accept="image/jpeg,image/png,image/webp,image/heic"
              onChange={(e) => choose(Array.from(e.target.files || []))}
            />
          </label>
          {!!urls.length && (
            <div className="query-images">
              {urls.map((url) => (
                <img key={url} src={url} alt="Foto da consulta" />
              ))}
            </div>
          )}
          <label>
            Comparar com
            <select
              value={filter.filters.category || ""}
              onChange={(e) =>
                filter.set({ ...filter.filters, category: e.target.value })
              }
            >
              <option value="">Edifício e áreas comuns</option>
              <Options map={categories} />
            </select>
          </label>
          <p>
            Use apenas uma imagem de cada vídeo. Compare vistas aéreas ou do
            entorno na categoria correspondente.
          </p>
          <Button
            onClick={submit}
            disabled={busy || !files.length || files.length > 12}
          >
            <Search />
            {busy ? "Comparando…" : "Comparar fotos"}
          </Button>
          <ErrorNote error={error} />
        </div>
        <div className="admin-card padded">
          {result ? (
            <Results result={result} open={open} />
          ) : busy ? (
            <Loading />
          ) : (
            <>
              <h2>Imagens por categoria</h2>
              <p>
                {fmt(filter.stats.with_embeddings)} edifícios com vetores
                publicados.
              </p>
              {Object.entries(filter.stats.image_categories)
                .filter(([, n]) => n)
                .map(([k, n]) => (
                  <div className="line-item" key={k}>
                    <span>{categories[k]}</span>
                    <b>{fmt(n)}</b>
                  </div>
                ))}
            </>
          )}
        </div>
      </div>
    </>
  );
}
