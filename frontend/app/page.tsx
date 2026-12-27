"use client";
import { useState, useRef, useEffect, useCallback } from "react";
import {
  MapPin,
  ChevronDown,
  History,
  CircleHelp,
  Link2,
  ImagePlus,
  Video,
  Plus,
  Minus,
  Zap,
  ScanSearch,
  X,
  ArrowLeft,
  ChevronRight,
  FileText,
  LoaderCircle,
  Trash2,
  Check,
  Search,
  RotateCw,
  Layers,
  Compass,
  Send,
  Building2,
} from "lucide-react";
import { Button } from "../components/ui/button";
import {
  request,
  path,
  Recent,
  Investigation,
  busy,
  modes,
  imageTypes,
  videoTypes,
} from "../components/client";
import Report from "../components/Report";
import Skyline from "../components/Skyline";
const placeholder = "Cole o link de um imóvel ou descreva o edifício";
const currentId = (s: Investigation) => path + "/" + s.investigation_id;
type Values = Record<string, string | null>;
export default function Home() {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [values, setValues] = useState<Values>({});
  const [more, setMore] = useState(false);
  const [mode, setMode] = useState("quick");
  const [radius, setRadius] = useState(600);
  const [menu, setMenu] = useState(false);
  const [recent, setRecent] = useState<Recent[]>([]);
  const [modal, setModal] = useState("");
  const [s, setCase] = useState<Investigation | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [pasteHint, hint] = useState(false);
  const [city, setCity] = useState("São Paulo");
  const input = useRef<HTMLTextAreaElement>(null);
  const photos = useRef<HTMLInputElement>(null);
  const videos = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const handle = useCallback((e: unknown) => {
    const msg = e instanceof Error ? e.message : "Falha na pesquisa.";
    if (msg.includes("chave de acesso")) setModal("Acesso");
    setError(
      msg === "Failed to fetch"
        ? "Serviço indisponível. Verifique sua conexão."
        : msg,
    );
  }, []);
  const refresh = useCallback(() => {
    request<Recent[]>(path).then(setRecent).catch(handle);
    request<Record<string, string>>("/fields").then(setFields).catch(handle);
  }, [handle]);
  const open = useCallback(
    async (id: string) => {
      try {
        const data = await request<Investigation>(path + "/" + id);
        setCase(data);
        setMode(data.mode);
        setRadius(data.radius);
        setMore(false);
        setText("");
        setValues({});
        setFiles([]);
        setModal("");
        setError("");
        window.history.replaceState(null, "", "/#" + id);
        window.scrollTo(0, 0);
      } catch (e) {
        handle(e);
      }
    },
    [handle],
  );
  useEffect(() => {
    refresh();
    const params = new URLSearchParams(window.location.search);
    const share = [params.get("text"), params.get("url")]
      .filter(Boolean)
      .join("\n");
    if (share) {
      setText(share);
      window.history.replaceState(null, "", "/");
    } else if (location.hash) open(location.hash.slice(1));
    if ("serviceWorker" in navigator && process.env.NODE_ENV === "production")
      navigator.serviceWorker.register("/sw.js").catch(() => {});
  }, [refresh, open]);
  useEffect(() => {
    if (modal) dialog.current?.showModal();
    else dialog.current?.close();
  }, [modal]);
  useEffect(() => {
    if (!s || !busy(s)) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const next = await request<Investigation>(currentId(s));
        if (active) {
          setCase(next);
          if (!busy(next)) refresh();
        }
      } catch (e) {
        handle(e);
      }
    }, 550);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [s, refresh, handle]);
  function reset() {
    setCase(null);
    setText("");
    setFiles([]);
    setMore(false);
    setValues({});
    setError("");
    setRadius(600);
    setMenu(false);
    setModal("");
    refresh();
    window.history.replaceState(null, "", "/");
    window.scrollTo(0, 0);
  }
  async function paste() {
    try {
      const value = await navigator.clipboard.readText();
      if (!value) throw Error();
      setText((t) => [t, value].filter(Boolean).join("\n"));
      hint(false);
    } catch {
      hint(true);
    }
    input.current?.focus();
  }
  function attach(list: FileList | null) {
    if (!list) return;
    setFiles((prev) =>
      [...prev, ...Array.from(list)].filter(
        (f, i, arr) =>
          arr.findIndex((x) => x.name === f.name && x.size === f.size) === i,
      ),
    );
    setError("");
  }
  function edit(key: string, v: string | null) {
    setValues((prev) => ({ ...prev, [key]: v }));
  }
  async function act(route = "", body?: object) {
    if (working || busy(s)) return;
    setWorking(true);
    setError("");
    setMenu(false);
    let draft = "";
    try {
      let next = s;
      if (s && body)
        next = await request<Investigation>(currentId(s) + route, body);
      else {
        if (
          !s &&
          !text.trim() &&
          !files.length &&
          !Object.values(values).some(Boolean)
        ) {
          input.current?.focus();
          throw Error(
            "Adicione um link, uma descrição, um arquivo ou uma pista.",
          );
        }
        const clues = { ...values };
        if (!s && city !== "São Paulo" && !clues.city) clues.city = city;
        const payload = { text, clues, mode, radius };
        if (!s)
          next = await request<Investigation>(path, {
            ...payload,
            defer: !!files.length,
          });
        if (!next) return;
        if (!s && files.length) draft = currentId(next);
        for (const file of files) {
          const form = new FormData();
          form.append("file", file);
          await request(currentId(next) + "/evidence?defer=true", form);
        }
        if (s || files.length)
          next = await request<Investigation>(
            currentId(next) + (route || "/clues"),
            s ? payload : {},
          );
      }
      if (next) {
        setCase(next);
        window.history.replaceState(null, "", "/#" + next.investigation_id);
      }
      setValues({});
      setText("");
      setFiles([]);
      setMore(false);
      hint(false);
      window.scrollTo(0, 0);
    } catch (e) {
      if (draft) await request(draft, undefined, "DELETE").catch(() => {});
      handle(e);
    } finally {
      setWorking(false);
    }
  }
  async function remove(id: string) {
    if (
      !window.confirm("Excluir esta investigação e todos os arquivos enviados?")
    )
      return;
    try {
      await request(path + "/" + id, undefined, "DELETE");
      if (s?.investigation_id === id) reset();
      else refresh();
    } catch (e) {
      handle(e);
    }
  }
  const inProgress = busy(s);
  const ModeIcon = mode === "quick" ? Zap : mode === "deep" ? Layers : Compass;
  const historyList = (rows: Recent[]) => (
    <div>
      {rows.map((r) => (
        <div className="flex items-center gap-2" key={r.investigation_id}>
          <button className="row" onClick={() => open(r.investigation_id)}>
            <Building2 />
            <span className="truncate flex-1">{r.title}</span>
            <small>
              {new Date(r.date).toLocaleDateString("pt-BR", {
                day: "2-digit",
                month: "short",
              })}
            </small>
            <ChevronRight />
          </button>
          <Button
            variant="ghost"
            aria-label="Excluir pesquisa"
            onClick={() => remove(r.investigation_id)}
          >
            <Trash2 size={15} />
          </Button>
        </div>
      ))}
    </div>
  );
  return (
    <>
      <header>
        {s ? (
          <Button variant="ghost" onClick={reset}>
            <ArrowLeft />
            Nova pesquisa
          </Button>
        ) : (
          <Button variant="ghost" onClick={() => setModal("Localização")}>
            <MapPin className="text-brand" />
            {city}
            {city === "São Paulo" ? ", SP" : ""}
            <ChevronDown size={14} />
          </Button>
        )}
        <nav>
          <Button
            variant="ghost"
            aria-label="Histórico"
            onClick={() => setModal("Histórico")}
          >
            <History />
            <span>Histórico</span>
          </Button>
          <span className="divider" />
          <Button
            variant="ghost"
            onClick={() => setModal("Como funciona")}
            aria-label="Como funciona"
          >
            <CircleHelp />
            <span>Como funciona</span>
          </Button>
        </nav>
      </header>
      <main className={s ? "investigation" : "home"}>
        {!s ? (
          <div className="hero">
            <Skyline />
            <h1>
              FindThis<span>Building</span>
            </h1>
            <p>
              Descubra o nome e o endereço de um edifício a partir de pistas.
            </p>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-3 mb-4">
              <h1 className="compact">
                FindThis<span>Building</span>
              </h1>
              <Button
                variant="ghost"
                onClick={() => remove(s.investigation_id)}
              >
                <Trash2 />
                Excluir
              </Button>
            </div>
            {inProgress ? (
              <div className="panel" role="status">
                <h3 className="flex items-center gap-3">
                  <LoaderCircle className="animate-spin text-brand" />
                  {s.stage}
                </h3>
                {s.clues.length > 0 && (
                  <p className="mt-3">
                    {s.clues.map((c) => c.value).join(" · ")}
                  </p>
                )}
                {s.candidates.length > 0 && (
                  <p>
                    Candidatos em análise:{" "}
                    {s.candidates.map((c) => c.building_name).join(", ")}
                  </p>
                )}
              </div>
            ) : (
              <Report key={s.date} s={s} action={act} />
            )}
            {s.warnings.map((w) => (
              <p className="notice" key={w}>
                {w}
              </p>
            ))}
            {!inProgress && (
              <details className="panel" open={more}>
                <summary>Revisar pistas ({s.clues.length})</summary>
                {s.clues
                  .filter(
                    (c, i) =>
                      s.clues.findIndex((d) => d.field === c.field) === i,
                  )
                  .map((c, i) => (
                    <div className="edit" key={i}>
                      <label>
                        {fields[c.field]}
                        {c.inferred ? " · inferida" : ""}
                        <input
                          value={
                            c.field in values
                              ? (values[c.field] ?? "")
                              : s.clues
                                  .filter((d) => d.field === c.field)
                                  .map((d) => d.value)
                                  .join("; ")
                          }
                          onChange={(e) =>
                            edit(c.field, e.target.value || null)
                          }
                        />
                        <small>
                          {s.clues
                            .filter((d) => d.field === c.field)
                            .map((d) => d.quote)
                            .join(" · ")}
                        </small>
                      </label>
                      <Button
                        variant="ghost"
                        aria-label={"Remover " + fields[c.field]}
                        onClick={() => edit(c.field, null)}
                      >
                        <X />
                      </Button>
                    </div>
                  ))}
                <Button className="mt-4" onClick={() => act()}>
                  Aplicar alterações
                </Button>
              </details>
            )}
            {!inProgress && (
              <details className="panel">
                <summary>Detalhes da pesquisa</summary>
                <p>
                  {s.processing_time_seconds} s · Custo estimado US${" "}
                  {Number(s.research_cost || 0).toFixed(4)} ·{" "}
                  {s.usage?.images || 0} imagens · {s.usage?.web_requests || 0}{" "}
                  buscas
                </p>
                {s.queries.map((q, i) => (
                  <p key={i}>
                    {q.provider} · {q.query} ({q.results})
                  </p>
                ))}
                {s.messages?.map((msg: string, i: number) => (
                  <p className="message" key={i}>
                    {msg}
                  </p>
                ))}
              </details>
            )}
          </>
        )}
        {!inProgress && (
          <>
            {s && (
              <h3 className="mb-3 mt-7">
                {s.question || "Acrescentar novas pistas"}
              </h3>
            )}
            <section
              className="composer"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                attach(e.dataTransfer.files);
              }}
            >
              <div className="entry">
                {!s && <Search className="search-icon" strokeWidth={1.8} />}
                <textarea
                  ref={input}
                  rows={2}
                  value={text}
                  aria-label={s ? "Adicionar pistas" : placeholder}
                  placeholder={
                    s
                      ? "Adicione uma pista, um link ou uma correção…"
                      : placeholder
                  }
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      act();
                    }
                  }}
                  onPaste={(e) => {
                    if (e.clipboardData.files.length)
                      attach(e.clipboardData.files);
                  }}
                />
              </div>
              {pasteHint && (
                <small className="block px-5">
                  Use Ctrl+V ou toque e segure o campo para colar.
                </small>
              )}
              {files.length > 0 && (
                <div className="actions px-5 pb-2">
                  {files.map((file, i) => (
                    <Button
                      key={i}
                      variant="outline"
                      className="max-w-full"
                      onClick={() => setFiles(files.filter((_, j) => j !== i))}
                    >
                      <FileText />
                      <span className="truncate">{file.name}</span>
                      <X />
                    </Button>
                  ))}
                </div>
              )}
              <input
                hidden
                type="file"
                accept={imageTypes}
                multiple
                ref={photos}
                onChange={(e) => {
                  attach(e.target.files);
                  e.target.value = "";
                }}
              />
              <input
                hidden
                type="file"
                accept={videoTypes}
                multiple
                ref={videos}
                onChange={(e) => {
                  attach(e.target.files);
                  e.target.value = "";
                }}
              />
              <div className="methods">
                <Button variant="outline" onClick={paste}>
                  <Link2 />
                  Colar link
                </Button>
                <Button
                  variant="outline"
                  onClick={() => photos.current?.click()}
                  title="Enviar fotos ou PDF"
                >
                  <ImagePlus />
                  Fotos
                </Button>
                <Button
                  variant="outline"
                  onClick={() => videos.current?.click()}
                >
                  <Video />
                  Vídeo
                </Button>
                <Button
                  variant="ghost"
                  className="add"
                  onClick={() => setMore(!more)}
                  aria-expanded={more}
                >
                  {more ? <Minus /> : <Plus />}Adicionar pistas
                </Button>
              </div>
              {more && (
                <div className="fields">
                  {Object.entries(fields).map(([k, label]) => (
                    <label key={k}>
                      {label}
                      <input
                        value={values[k] || ""}
                        onChange={(e) => edit(k, e.target.value || null)}
                        placeholder={
                          k === "location"
                            ? "Latitude, longitude"
                            : k === "city"
                              ? city
                              : ""
                        }
                      />
                    </label>
                  ))}
                  <label>
                    Raio de busca (m)
                    <input
                      type="number"
                      min={50}
                      max={25000}
                      value={radius}
                      onChange={(e) => setRadius(Number(e.target.value))}
                    />
                  </label>
                </div>
              )}
              <div className="toolbar">
                <div className="relative">
                  <Button
                    className="mode"
                    variant="ghost"
                    aria-expanded={menu}
                    onClick={() => setMenu(!menu)}
                  >
                    <ModeIcon className="text-brand" />
                    {modes.find((m) => m[0] === mode)?.[1]}
                    <ChevronDown size={15} />
                  </Button>
                  {menu && (
                    <>
                      <button
                        className="fixed inset-0 z-10"
                        aria-label="Fechar"
                        onClick={() => setMenu(false)}
                      />
                      <div className="modes">
                        {modes.map(([id, name, duration]) => (
                          <button
                            key={id}
                            onClick={() => {
                              setMode(id);
                              setMenu(false);
                            }}
                          >
                            <span>
                              {name}
                              <small className="block">{duration}</small>
                            </span>
                            {mode === id && <Check />}
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                </div>
                {s && (
                  <Button
                    className="ml-auto"
                    variant="ghost"
                    onClick={() => act("/retry")}
                  >
                    <RotateCw />
                    Pesquisar mais
                  </Button>
                )}
                <Button
                  disabled={working}
                  className="submit"
                  onClick={() => act()}
                >
                  {working ? (
                    <LoaderCircle className="animate-spin" />
                  ) : s ? (
                    <Send />
                  ) : (
                    <ScanSearch />
                  )}
                  {s ? "Atualizar busca" : "Identificar edifício"}
                </Button>
              </div>
            </section>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        {!s && recent.length > 0 && (
          <section className="recent">
            <h3>Investigações recentes</h3>
            {historyList(recent.slice(0, 3))}
          </section>
        )}
      </main>
      <dialog
        ref={dialog}
        onCancel={() => setModal("")}
        onClick={(e) => {
          if (e.target === e.currentTarget) setModal("");
        }}
      >
        <section>
          <div className="flex items-center justify-between mb-4">
            <h3>{modal}</h3>
            <Button
              aria-label="Fechar"
              variant="ghost"
              onClick={() => setModal("")}
            >
              <X />
            </Button>
          </div>
          {modal === "Histórico" &&
            (recent.length ? (
              historyList(recent)
            ) : (
              <p>Suas investigações aparecerão aqui.</p>
            ))}
          {modal === "Como funciona" && (
            <div className="help">
              <p>
                <b>Reúna as pistas</b>Combine links e textos com fotos, vídeos
                ou um PDF. Se o link for restrito, envie uma captura de tela ou
                cole a legenda.
              </p>
              <p>
                <b>Escolha a busca</b>A busca rápida prioriza pistas diretas. Os
                modos profundo e avançado ampliam o tempo, os quadros de vídeo e
                as consultas disponíveis.
              </p>
              <p>
                <b>Confira as evidências</b>O catálogo local cobre parte de São
                Paulo. As fontes disponíveis dependem da configuração. Revise
                cada pista antes de confirmar o edifício.
              </p>
              <p>
                Envie só conteúdo autorizado, sem dados de moradores. Dependendo
                da configuração, provedores externos podem receber textos,
                imagens e áudio. Você pode excluir as pesquisas no histórico.
              </p>
              <a className="link" href="/admin">
                <Building2 /> Acervo de referência · Acesso interno
              </a>
            </div>
          )}
          {modal === "Localização" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setCity(
                  String(new FormData(e.currentTarget).get("city")).trim() ||
                    "São Paulo",
                );
                setModal("");
              }}
            >
              <label>
                Cidade de busca
                <input name="city" defaultValue={city} />
              </label>
              <Button className="mt-4">Salvar</Button>
            </form>
          )}
          {modal === "Acesso" && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                try {
                  await request("/session", {
                    token: new FormData(e.currentTarget).get("token"),
                  });
                  setModal("");
                  setError("");
                  refresh();
                } catch (e) {
                  handle(e);
                }
              }}
            >
              <label>
                Chave de acesso
                <input name="token" type="password" />
              </label>
              <p>{error}</p>
              <Button>Entrar</Button>
            </form>
          )}
        </section>
      </dialog>
    </>
  );
}
