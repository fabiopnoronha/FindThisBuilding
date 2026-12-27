"use client";
import StreetView from "./StreetView";
import { useState, useMemo } from "react";
import {
  ArrowLeft,
  CheckCheck,
  Pencil,
  ExternalLink,
  Plus,
  MapPin,
  Camera,
  ImagePlus,
  Check,
  X,
  History,
  Copy,
  ChevronRight,
  Split,
  Combine,
  FilePlus2,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import {
  categories,
  Detail as Building,
  Source,
  Marker,
  OpenBuilding,
  date,
  fmt,
  Review,
  fields,
  show,
  issue,
  statuses,
  actions,
  photo,
} from "./catalog";
import { Modal, Results, Status } from "./Controls";
import { ReviewModal, Upload, Task } from "./Review";
import Atlas from "./Atlas";

const attributes = [
  "building_type",
  "year",
  "decade",
  "developer",
  "builder",
  "architect",
  "floors",
  "units",
  "units_per_floor",
  "tower_count",
  "architecture",
  "facade_colors",
  "facade_materials",
  "balcony_type",
  "window_design",
  "entrance_features",
  "visual_landmarks",
  "sizes",
  "area_min",
  "area_max",
  "floor_plans",
  "bedrooms",
  "suites",
  "parking",
  "duplex",
  "penthouse",
  "amenities",
  "distinctive_features",
];
const kinds: Record<string, string> = {
  main: "Principal",
  garage: "Garagem",
  pedestrian: "Pedestres",
  service: "Serviço",
  other: "Outra",
};
const geo: Record<string, string> = {
  cadastral: "Cadastro municipal",
  administrative: "Distrito oficial",
  postal: "Bairro postal",
  advertised: "Bairro anunciado",
  project: "Área de projeto",
};
const warnings: Record<string, string> = {
  low_resolution: "Baixa resolução",
  dark: "Escura",
  bright: "Clara demais",
  blur: "Pouca nitidez",
  check_mask: "Conferir máscara",
  check_category: "Conferir categoria",
};
const reason: Record<string, string> = {
  municipal_census: "Cadastro municipal e CNEFE",
  municipal_postal_census: "Cadastro municipal, CEP e CNEFE",
  human: "Revisão humana",
  source: "Relato da fonte",
  "geosampa-ortho": "Ortofoto GeoSampa",
  "geosampa-irgb": "Ortofoto infravermelha GeoSampa",
  operator: "Acervo autorizado",
  feed: "Base licenciada",
};
function SourceLink({ url, children }: { url?: string; children: string }) {
  return url ? (
    <a className="text-link" rel="noreferrer" target="_blank" href={url}>
      {children}
      <ExternalLink />
    </a>
  ) : (
    <span>{children}</span>
  );
}
export default function Detail({
  b,
  open,
  back,
  changed,
  sources,
}: {
  b: Building;
  open: OpenBuilding;
  back: () => void;
  changed: () => void;
  sources: Source[];
}) {
  const [task, choose] = useState<Task>();
  const [upload, add] = useState(false);
  const [enlarge, view] = useState("");
  const [copy, copied] = useState(false);
  const title = b.name || "Nome em revisão";
  const points = useMemo<Marker[]>(
    () =>
      b.longitude != null && b.latitude != null
        ? [
            [
              b.longitude,
              b.latitude,
              b.id,
              b.status,
              b.name || null,
              b.street || null,
              b.number || null,
              b.images.length,
            ],
          ]
        : [],
    [b],
  );
  const name = (id: string) =>
    sources.find((s) => s.id === id)?.name || "Acervo";
  const done = () => {
    add(false);
    choose(undefined);
    changed();
  };
  const inspect = (r: Review) => {
    if (r.kind === "image") {
      document
        .getElementById(r.details.image_id || "gallery")
        ?.scrollIntoView({ block: "center" });
      return;
    }
    choose({
      action: r.kind === "duplicate_candidate" ? "merge" : "resolve",
      review: r,
    });
  };
  const panorama = b.links.find(
    (s) => s.source_id === "street-view" && s.kind === "panorama_link",
  );
  const [viewPanorama, setPanorama] = useState(false);
  if (viewPanorama && b.street_view_enabled && panorama)
    return (
      <StreetView b={b} url={panorama.url} back={() => setPanorama(false)} />
    );
  return (
    <>
      <button className="text-link back" onClick={back}>
        <ArrowLeft />
        Voltar ao acervo
      </button>
      <div className="heading admin-flex">
        <div>
          <Status value={b.status} />
          <h1>{title}</h1>
          <p>{b.address || "Endereço a verificar"}</p>
        </div>
        <div className="actions-wrap">
          <Button
            variant="outline"
            onClick={() => choose({ action: "correct" })}
          >
            <Pencil />
            Corrigir dados
          </Button>
          <Button onClick={() => choose({ action: "verify" })}>
            <CheckCheck />
            Verificar identidade
          </Button>
        </div>
      </div>
      <div className="detail-grid">
        <div className="stack">
          <div className="admin-card detail-map">
            {points.length > 0 && <Atlas compact open={open} points={points} />}
            <div className="padded">
              <div className="admin-flex">
                <h2>Localização</h2>
                {b.address_status && <Status value={b.address_status} />}
              </div>
              <div className="coordinates">
                {b.latitude != null && b.longitude != null ? (
                  <>
                    <MapPin />
                    {b.latitude.toFixed(6)}, {b.longitude.toFixed(6)} ·{" "}
                    {show(b.precision)}
                  </>
                ) : (
                  <>Coordenadas pendentes</>
                )}
              </div>
              {panorama && (
                <>
                  {b.street_view_enabled ? (
                    <button
                      className="text-link"
                      onClick={() => setPanorama(true)}
                    >
                      Ver panorama do Google <ExternalLink />
                    </button>
                  ) : (
                    <SourceLink url={panorama.url}>
                      Abrir Street View
                    </SourceLink>
                  )}
                  <small>
                    Disponibilidade do panorama a conferir no Google Maps.
                  </small>
                </>
              )}
              {b.memberships.map((m, i) => (
                <div key={i} className="line-item">
                  <span>
                    {geo[m.kind]}
                    {m.zone === "buffer" ? " · faixa externa" : ""}
                    <small>
                      {name(m.source_id)}
                      {m.uncertain ? " · conferir limites" : ""}
                    </small>
                  </span>
                  <b>{m.label}</b>
                </div>
              ))}
            </div>
          </div>
          <div className="admin-card padded">
            <h2>Endereços e entradas</h2>
            {b.addresses
              .filter((a) => a.status !== "superseded")
              .map((a) => (
                <div key={a.id} className="detail-item">
                  <strong>{a.normalized}</strong>
                  <small>
                    {a.main ? "Endereço principal" : "Acesso alternativo"} ·{" "}
                    {statuses[a.status]}
                  </small>
                  {a.original !== a.normalized && (
                    <small>Original · {a.original}</small>
                  )}
                  {a.codlog && <small>CODLOG {a.codlog}</small>}
                  {b.entrances
                    .filter((e) => e.address_id === a.id)
                    .map((e, i) => (
                      <small key={i}>Entrada · {kinds[e.kind] || e.kind}</small>
                    ))}
                </div>
              ))}
            <button
              className="text-link"
              onClick={() => choose({ action: "add_entrance" })}
            >
              <Plus />
              Adicionar entrada
            </button>
          </div>
          <div className="admin-card padded">
            <h2>Identidade e arquitetura</h2>
            <small>
              {reason[b.verification_method || ""] ||
                "Aguardando verificação independente"}
            </small>
            {b.aliases.length > 0 && (
              <div className="line-item">
                <span>Outros nomes</span>
                <b>{b.aliases.map((a) => a.name).join(", ")}</b>
              </div>
            )}
            {b.towers.length > 0 && (
              <div className="line-item">
                <span>Torres</span>
                <b>{b.towers.map((t) => t.name).join(", ")}</b>
              </div>
            )}
            {attributes.map(
              (k) =>
                b.facts[k] != null && (
                  <div className="line-item" key={k}>
                    <span>{fields[k]}</span>
                    <b>{show(b.facts[k])}</b>
                  </div>
                ),
            )}
            {!b.facts.amenities && <small>Áreas comuns sem confirmação.</small>}
            <button
              className="text-link"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(b.id);
                  copied(true);
                } catch {
                  window.prompt("ID do edifício", b.id);
                }
              }}
            >
              <Copy />
              {copy ? "ID copiado" : "Copiar ID do edifício"}
            </button>
          </div>
          <div className="admin-card padded">
            <h2>Registros associados</h2>
            <p>
              As unificações conservam os identificadores e as evidências de
              origem.
            </p>
            {b.merged.map((target) => (
              <div className="admin-flex" key={target.id}>
                <span>
                  {target.name || target.id}
                  <small>{target.address}</small>
                </span>
                <button
                  className="text-link"
                  onClick={() => choose({ action: "split", target })}
                >
                  <Split />
                  Separar
                </button>
              </div>
            ))}
            <Button
              variant="outline"
              onClick={() => choose({ action: "merge" })}
            >
              <Combine />
              Unificar registros
            </Button>
          </div>
        </div>
        <div className="stack">
          {b.reviews.length > 0 && (
            <div className="admin-card padded">
              <div className="admin-flex">
                <h2>Pendências</h2>
                <b>{b.reviews.length}</b>
              </div>
              {b.reviews.map((r) => (
                <div className="line-item" key={r.id}>
                  <span>
                    {issue(r.kind)}
                    {r.details.incoming != null && (
                      <small>{show(r.details.incoming)}</small>
                    )}
                    {r.details.link && (
                      <SourceLink url={r.details.link}>Ver página</SourceLink>
                    )}
                  </span>
                  <div className="actions-wrap">
                    {r.kind === "duplicate_candidate" && (
                      <button
                        className="text-link"
                        onClick={() => choose({ action: "resolve", review: r })}
                      >
                        Manter separados
                      </button>
                    )}
                    <button className="text-link" onClick={() => inspect(r)}>
                      {r.kind === "duplicate_candidate"
                        ? "Comparar"
                        : r.kind === "image"
                          ? "Ver foto"
                          : "Resolver"}
                      <ChevronRight />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="admin-card padded" id="gallery">
            <div className="admin-flex">
              <h2>Imagens de referência</h2>
              <Button variant="outline" onClick={() => add(true)}>
                <ImagePlus />
                Adicionar foto
              </Button>
            </div>
            {!b.images.length && (
              <p className="notice">
                <Camera />
                Nenhuma imagem associada.
              </p>
            )}
            {b.images.map((image) => (
              <div className="image-sheet" id={image.id} key={image.id}>
                <div className="admin-flex">
                  <strong>{categories[image.category]}</strong>
                  <Status value={image.status} />
                </div>
                {image.display && (
                  <button
                    className="reference-image"
                    onClick={() => view(image.id)}
                    aria-label="Ampliar foto"
                  >
                    <img
                      alt={categories[image.category]}
                      src={photo(image.id)}
                    />
                  </button>
                )}
                <small>
                  {image.captured_on || "Data não informada"} ·{" "}
                  {fmt(image.width)} × {fmt(image.height)} px ·{" "}
                  {image.indexed ? "Vetor disponível" : "Sem vetor ativo"}
                </small>
                <div className="source-credit">
                  {image.credit} · {image.license} ·{" "}
                  <SourceLink url={image.page_url}>
                    {name(image.source_id)}
                  </SourceLink>
                </div>
                {image.category === "aerial_view" && (
                  <p>
                    Uma vista aérea serve apenas como contexto geográfico.
                    {image.source_id === "geosampa-irgb" &&
                      " Imagem infravermelha em cores artificiais, com posição estimada pela quadrícula municipal."}
                  </p>
                )}
                {!!image.quality.flags.length && (
                  <p>
                    {image.quality.flags.map((f) => warnings[f]).join(" · ")}
                  </p>
                )}
                {image.building_id === b.id && image.status !== "rejected" && (
                  <div className="actions-wrap">
                    {image.status === "pending" && image.display && (
                      <Button
                        onClick={() =>
                          choose({ action: "approve_image", image })
                        }
                      >
                        <Check />
                        Aprovar
                      </Button>
                    )}
                    {!["geosampa-ortho", "geosampa-irgb"].includes(
                      image.source_id,
                    ) &&
                      image.display && (
                        <>
                          <Button
                            variant="outline"
                            onClick={() =>
                              choose({ action: "recategorize", image })
                            }
                          >
                            Categoria
                          </Button>
                          <Button
                            variant="outline"
                            onClick={() =>
                              choose({ action: "move_image", image })
                            }
                          >
                            Reassociar
                          </Button>
                        </>
                      )}
                    <Button
                      variant="danger"
                      onClick={() => choose({ action: "reject_image", image })}
                    >
                      <X />
                      Recusar
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
          <div className="admin-card padded">
            <div className="admin-flex">
              <h2>Evidências e fontes</h2>
              <Button
                variant="outline"
                onClick={() => choose({ action: "add_evidence" })}
              >
                <FilePlus2 />
                Nova evidência
              </Button>
            </div>
            <p>Cada informação conserva a fonte e seu estado de verificação.</p>
            <div className="source-chips">
              {[...new Set([...b.attributes.map((a) => a.source)])].map((k) => (
                <SourceLink
                  key={k}
                  url={b.attributes.find((a) => a.source === k)?.url}
                >
                  {name(k)}
                </SourceLink>
              ))}
            </div>
            <details>
              <summary>Conferir {b.attributes.length} observações</summary>
              {b.attributes.map((a) => (
                <div className="evidence-line" key={a.id}>
                  <div>
                    <b>{fields[a.field] || "Observação da fonte"}</b>
                    <small>
                      <SourceLink url={a.url}>{name(a.source)}</SourceLink>
                    </small>
                  </div>
                  <span>{show(a.value)}</span>
                  <Status value={a.status} />
                </div>
              ))}
            </details>
            {b.links
              .filter((r) => r !== panorama)
              .map((r) => (
                <div key={r.url}>
                  <SourceLink url={r.url}>{name(r.source_id)}</SourceLink>
                </div>
              ))}
            <button
              className="text-link"
              onClick={() => choose({ action: "link" })}
            >
              <Plus />
              Adicionar link
            </button>
          </div>
          {b.similar.candidates.length > 0 && (
            <details className="admin-card padded">
              <summary>Edifícios visualmente próximos</summary>
              <Results result={b.similar} open={open} />
            </details>
          )}
          <details className="admin-card padded" open>
            <summary>Histórico de verificação</summary>
            {b.history.map((h, i) => (
              <div className="audit-event" key={i}>
                <History />
                <div>
                  <strong>{actions[h.action] || "Atualização"}</strong>
                  <small>
                    {date(h.created_at)} ·{" "}
                    {h.actor === "ingestion"
                      ? "Importação"
                      : h.actor === "maintenance"
                        ? "Manutenção"
                        : "Revisor"}
                  </small>
                  <p>
                    {reason[h.reason] ||
                      (h.actor === "ingestion"
                        ? "Cruzamento de fontes"
                        : h.reason)}
                  </p>
                </div>
              </div>
            ))}
          </details>
        </div>
      </div>
      {task && (
        <ReviewModal
          task={task}
          b={b}
          close={() => choose(undefined)}
          done={done}
        />
      )}
      {upload && <Upload b={b} close={() => add(false)} done={done} />}
      {enlarge && (
        <Modal title="Imagem de referência" close={() => view("")}>
          <img
            className="modal-photo"
            src={photo(enlarge, true)}
            alt="Referência ampliada"
          />
          <small>{b.images.find((m) => m.id === enlarge)?.credit}</small>
        </Modal>
      )}
    </>
  );
}
