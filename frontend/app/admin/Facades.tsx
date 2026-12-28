"use client";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  Building2,
  Camera,
  Check,
  ChevronDown,
  FileCheck2,
  FolderLock,
  MapPinCheck,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { call, message, fmt } from "./catalog";
import { ErrorNote, Loading } from "./Controls";
import { SignOff, SiteReview } from "./FacadeReview";
import { type Intake, stageLabels, money } from "./facades";
import "./facades.css";

const normalize = (value: string) =>
  value
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
export default function Facades({ open }: { open: (id: string) => void }) {
  const [data, set] = useState<Intake>();
  const [error, err] = useState("");
  const [busy, loading] = useState(false);
  const [area, filter] = useState("");
  const [focus, show] = useState("");
  const [query, search] = useState("");
  const [notice, notify] = useState("");
  const refresh = useCallback(async () => {
    err("");
    loading(true);
    show("");
    try {
      set(await call<Intake>("/facades/coverage"));
    } catch (e) {
      err(message(e));
    } finally {
      loading(false);
    }
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const saved = () => {
    notify("Conferência registrada. Os dados foram atualizados.");
    void refresh();
  };
  if (!data) return error ? <ErrorNote error={error} /> : <Loading />;
  const preview = data.trial_preview;
  const selected = data.sites.filter(
    (s) =>
      (!area || s.area === area) &&
      normalize(s.name + " " + s.address).includes(normalize(query.trim())),
  );
  const t = data.totals;
  const details = area ? data.by_area[area] : t;
  const total = preview ? preview.sites : t.sites;
  const target = total * data.views;
  const metrics = [
    {
      label: preview ? "Edifícios previstos" : "Edifícios",
      count: total,
      sub: preview
        ? "Simulação do piloto"
        : fmt(t.complete) + " com coleta completa",
      Icon: Building2,
    },
    {
      label: "Entradas conferidas",
      count: t.checked,
      sub: fmt(total - t.checked) + " a conferir",
      Icon: MapPinCheck,
    },
    {
      label: "Fotos aceitas",
      count: t.accepted,
      sub: "Meta de " + fmt(target) + " originais",
      Icon: Camera,
    },
    {
      label: "Em revisão",
      count: t.pending,
      sub: fmt(t.evaluation_only) + " só para avaliação",
      Icon: FileCheck2,
    },
  ];
  return (
    <section className="facade-page">
      <div className="heading">
        <div>
          <h1>Fachadas</h1>
          <p>
            Confira as entradas e acompanhe a coleta de fotografias
            independentes.
          </p>
        </div>
        <div className="facade-refresh">
          <span>
            <FolderLock /> {preview ? "Simulação" : "Coleta privada"}
          </span>
          <button
            aria-label="Atualizar coleta"
            disabled={busy}
            onClick={refresh}
          >
            <RefreshCw />
          </button>
        </div>
      </div>
      <ErrorNote error={error} />
      {notice && (
        <p role="status" className="facade-notice">
          <Check />
          {notice}
        </p>
      )}
      <div className="metrics admin-card">
        {metrics.map(({ Icon, label, count, sub }) => (
          <div className="metric" key={label}>
            <div className="metric-icon">
              <Icon />
            </div>
            <div>
              <span className="metric-label">{label}</span>
              <strong className="facade-number">{fmt(count)}</strong>
              <small>{sub}</small>
            </div>
          </div>
        ))}
      </div>
      <div className="facade-grid">
        <aside>
          <section className="admin-card padded">
            <h2>Por bairro</h2>
            <small>
              {preview
                ? "Seleção prevista"
                : "Entradas conferidas por edifício"}
            </small>
            <div className="facade-areas">
              {["", ...Object.keys(data.trial_goals)].map((name) => {
                const n = name
                  ? preview
                    ? preview.by_area[name].sites
                    : data.by_area[name].sites
                  : total;
                const ok = name ? data.by_area[name].checked : t.checked;
                return (
                  <button
                    key={name}
                    aria-pressed={area === name}
                    onClick={() => {
                      filter(name);
                      show("");
                      search("");
                    }}
                  >
                    <span>{name || "Todos os bairros"}</span>
                    <b>{preview ? fmt(n) : fmt(ok) + " / " + fmt(n)}</b>
                  </button>
                );
              })}
            </div>
            <details className="facade-summary">
              <summary>Etapas da coleta</summary>
              {Object.entries(stageLabels)
                .filter(([k]) => details[k] != null)
                .map(([k, v]) => (
                  <div key={k}>
                    <span>{v}</span>
                    <b>{fmt(details[k])}</b>
                  </div>
                ))}
            </details>
          </section>
          <section className="admin-card padded facade-cost">
            <h2>Orçamento</h2>
            <small>Limite autorizado da coleta</small>
            <strong>{money(data.budget_cents)}</strong>
            <p>{money(t.reserved_cents)} reservados</p>
            {area && <p>{money(details.reserved_cents)} no bairro</p>}
            <p>
              {data.cents_per_accepted == null
                ? "Custo por foto ainda indisponível"
                : money(data.cents_per_accepted) + " por foto aceita"}
            </p>
          </section>
        </aside>
        <div className="admin-card facade-list">
          {preview ? (
            <div className="padded">
              <h2>Preparar o piloto</h2>
              <p>
                A seleção encontrou {fmt(preview.sites)} edifícios em{" "}
                {
                  Object.values(preview.by_area).filter((a) => a.sites > 0)
                    .length
                }{" "}
                bairros. Há {preview.needs_review} entradas com alertas de
                limite ou CEP.
              </p>
              <div className="facade-guide">
                <ShieldCheck />
                <p>
                  O planejamento cria uma lista interna. Nenhuma compra,
                  mensagem ou busca externa será feita.
                </p>
              </div>
              {Object.entries(preview.by_area)
                .filter(([, info]) => info.gap > 0)
                .map(([name, info]) => (
                  <small key={name}>
                    {name} · {info.gap} vagas sem endereço elegível
                  </small>
                ))}
              {preview.sites > 0 && (
                <SignOff
                  path="/plan"
                  body={{}}
                  label="Criar lista do piloto"
                  attest="Autorizo a criação da lista de conferência interna."
                  saved={saved}
                />
              )}
            </div>
          ) : (
            <>
              <div className="card-title admin-flex">
                <div>
                  <h2>{area || "Lista de conferência"}</h2>
                  <small>
                    {fmt(selected.length)}{" "}
                    {selected.length === 1 ? "edifício" : "edifícios"} ·{" "}
                    {data.views} fotos por endereço
                  </small>
                </div>
                <span className="facade-count">
                  {fmt(details.remaining)} fotos restantes
                </span>
              </div>
              <div className="catalog-search">
                <Search />
                <input
                  value={query}
                  aria-label="Buscar endereço na coleta"
                  placeholder="Pesquisar edifício, rua ou número"
                  onChange={(e) => {
                    search(e.target.value);
                    show("");
                  }}
                />
              </div>
              <div className="facade-guide">
                <ShieldCheck />
                <p>
                  {data.expansion_ready
                    ? "Etapa inicial concluída. A ampliação exige uma nova autorização."
                    : "Confira cada entrada antes de solicitar fotos. Imagens aéreas ficam fora da meta."}
                </p>
              </div>
              {selected.map((site) => (
                <div className="facade-site" key={site.task_id}>
                  <button
                    aria-expanded={focus === site.task_id}
                    onClick={() =>
                      show(focus === site.task_id ? "" : site.task_id)
                    }
                  >
                    <div>
                      <b>{site.name}</b>
                      <small>{site.address}</small>
                    </div>
                    <span className={site.checked ? "checked" : ""}>
                      {site.complete
                        ? "Coleta completa"
                        : site.checked
                          ? "Conferida"
                          : "Conferir entrada"}
                    </span>
                    <small>
                      <Camera />
                      {site.accepted} / {data.views}
                    </small>
                    {focus === site.task_id ? <ChevronDown /> : <ArrowRight />}
                  </button>
                  {focus === site.task_id && (
                    <SiteReview open={open} saved={saved} site={site} />
                  )}
                </div>
              ))}
              {!selected.length && (
                <p className="padded">
                  Nenhum endereço encontrado com esses filtros.
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
