"use client";
import { useCallback, useEffect, useState } from "react";
import {
  Building2,
  Camera,
  ChartNoAxesColumn,
  BookOpenCheck,
  ScanSearch,
  LogOut,
  ArrowLeft,
  KeyRound,
  CheckCircle2,
  ShieldCheck,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { api } from "../../components/client";
import {
  AccessError,
  call,
  Detail as RecordDetail,
  Stats,
  Source,
  Filters,
  message,
} from "./catalog";
import { Directory, Loading, Queue, ErrorNote, Visual } from "./Controls";
import Detail from "./Detail";
import Coverage from "./Coverage";
import Facades from "./Facades";
import "./review.css";

const tabs = [
  { label: "Cobertura", icon: ChartNoAxesColumn, key: "cobertura" },
  { label: "Edifícios", icon: Building2, key: "edificios" },
  { label: "Revisão", icon: BookOpenCheck, key: "revisao" },
  { label: "Fachadas", icon: Camera, key: "fachadas" },
  { label: "Busca visual", icon: ScanSearch, key: "busca" },
];
function Brand() {
  return (
    <a className="admin-brand" href="/" aria-label="FindThisBuilding">
      <span>
        <Building2 />
      </span>
      FindThisBuilding
    </a>
  );
}
function Login({ onLogin, hint }: { onLogin: () => void; hint: string }) {
  const [error, err] = useState("");
  const [busy, work] = useState(false);
  const [access, requireAccess] = useState(hint.includes("chave de acesso"));
  async function submit(d: FormData) {
    work(true);
    err("");
    try {
      if (d.get("access")) {
        const response = await fetch(api + "/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: d.get("access") }),
        });
        if (!response.ok) throw new Error("Chave do aplicativo inválida.");
      }
      await call("/session", { token: d.get("token") });
      onLogin();
    } catch (e) {
      if (message(e).includes("chave de acesso")) requireAccess(true);
      err(message(e));
    } finally {
      work(false);
    }
  }
  return (
    <div className="admin-login">
      <Brand />
      <div className="admin-card padded">
        <ShieldCheck />
        <h1>Acervo de edifícios</h1>
        <p>
          Área interna para conferir endereços, fontes e imagens de referência.
        </p>
        <form
          className="admin-form"
          onSubmit={(e) => {
            e.preventDefault();
            submit(new FormData(e.currentTarget));
          }}
        >
          {access && (
            <label>
              Chave do aplicativo
              <input
                type="password"
                name="access"
                required
                autoComplete="off"
              />
            </label>
          )}
          <label>
            Chave de revisão
            <input
              type="password"
              name="token"
              required
              autoComplete="current-password"
            />
          </label>
          <ErrorNote
            error={error || (!hint.includes("chave de") ? hint : "")}
          />
          <Button disabled={busy}>
            <KeyRound />
            {busy ? "Verificando…" : "Acessar acervo"}
          </Button>
        </form>
      </div>
      <a className="text-link" href="/">
        <ArrowLeft />
        Voltar à busca
      </a>
    </div>
  );
}

export default function Admin() {
  const [tab, select] = useState("cobertura");
  const [bid, show] = useState("");
  const [entry, detail] = useState<RecordDetail>();
  const [filters, filter] = useState<Filters>({});
  const [stats, report] = useState<Stats>();
  const [sources, list] = useState<Source[]>([]);
  const [logged, inSession] = useState(false);
  const [pending, start] = useState(true);
  const [error, err] = useState("");
  const [revision, bump] = useState(0);
  const [toast, notify] = useState(false);
  const refresh = useCallback(async () => {
    err("");
    try {
      const src = await call<{ sources: Source[] }>("/sources");
      const summary = await call<Stats>("/coverage");
      list(src.sources);
      report(summary);
      inSession(true);
    } catch (e) {
      if (e instanceof AccessError && [401, 503].includes(e.code))
        inSession(false);
      err(message(e));
    } finally {
      start(false);
    }
  }, []);
  useEffect(() => {
    refresh();
  }, [refresh, revision]);
  useEffect(() => {
    const changed = () => {
      const url = new URL(location.href);
      const page = url.searchParams.get("aba") || "cobertura";
      select(tabs.some((t) => t.key === page) ? page : "cobertura");
      show(url.searchParams.get("edificio") || "");
    };
    changed();
    window.addEventListener("popstate", changed);
    return () => window.removeEventListener("popstate", changed);
  }, []);
  useEffect(() => {
    if (!logged || !bid) return;
    let live = true;
    detail(undefined);
    err("");
    call<RecordDetail>("/buildings/" + encodeURIComponent(bid))
      .then((r) => {
        if (live) detail(r);
      })
      .catch((e) => {
        if (live) {
          err(message(e));
          if (e instanceof AccessError && e.code === 401) inSession(false);
        }
      });
    return () => {
      live = false;
    };
  }, [bid, logged, revision]);
  useEffect(() => {
    if (toast) {
      const id = setTimeout(() => notify(false), 3200);
      return () => clearTimeout(id);
    }
  }, [toast]);
  function go(next: string, id = "", replace = false) {
    const url = new URL(location.href);
    url.search = "";
    url.searchParams.set("aba", next);
    if (id) url.searchParams.set("edificio", id);
    if (replace) history.replaceState(null, "", url);
    else history.pushState(null, "", url);
    err("");
    select(next);
    show(id);
    if (id !== bid) detail(undefined);
    window.scrollTo({ top: 0 });
  }
  function open(id: string) {
    go(tab, id);
  }
  const view = (f: Filters) => {
    filter(f);
    go("edificios");
  };
  async function logout() {
    try {
      await call("/session", undefined, "DELETE");
    } catch (e) {
      err(message(e));
      return;
    }
    inSession(false);
    report(undefined);
    detail(undefined);
    list([]);
    filter({});
    go("cobertura", "", true);
  }
  const controls = stats ? { stats, sources, filters, set: filter } : null;
  return (
    <div className="admin-shell">
      {pending ? (
        <Loading />
      ) : !logged || !stats || !controls ? (
        <Login
          hint={error}
          onLogin={() => {
            start(true);
            refresh();
          }}
        />
      ) : (
        <>
          <div className="admin-bar">
            <div className="bar-inner">
              <div className="brand-lock">
                <Brand />
                <span>Acervo</span>
              </div>
              <nav aria-label="Seções do acervo">
                {tabs.map((t) => (
                  <button
                    key={t.key}
                    aria-current={tab === t.key ? "page" : undefined}
                    onClick={() => go(t.key)}
                  >
                    <t.icon />
                    {t.label}
                  </button>
                ))}
              </nav>
              <button className="logout" onClick={logout} aria-label="Sair">
                <LogOut />
                <span>Sair</span>
              </button>
            </div>
          </div>
          <main className="admin-main">
            <ErrorNote error={error} />
            {bid ? (
              entry ? (
                <Detail
                  b={entry}
                  open={open}
                  back={() => go(tab)}
                  sources={sources}
                  changed={() => {
                    bump((v) => v + 1);
                    notify(true);
                  }}
                />
              ) : error ? (
                <Button variant="outline" onClick={() => go(tab)}>
                  Voltar
                </Button>
              ) : (
                <Loading />
              )
            ) : tab === "edificios" ? (
              <Directory filter={controls} open={open} />
            ) : tab === "revisao" ? (
              <Queue stats={stats} open={open} />
            ) : tab === "fachadas" ? (
              <Facades open={open} />
            ) : tab === "busca" ? (
              <Visual filter={controls} open={open} />
            ) : (
              <Coverage
                filter={controls}
                view={view}
                open={open}
                queue={() => go("revisao")}
              />
            )}
            <footer>
              <span>FindThisBuilding · Acervo de referência</span>
              <span>São Paulo, Brasil</span>
            </footer>
          </main>
          {toast && (
            <div className="saved-toast" role="status">
              <CheckCircle2 />
              Alteração registrada
            </div>
          )}
        </>
      )}
    </div>
  );
}
