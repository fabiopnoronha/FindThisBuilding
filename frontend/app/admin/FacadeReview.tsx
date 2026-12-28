"use client";
import { useState, useEffect, type FormEvent } from "react";
import { Button } from "../../components/ui/button";
import { call, date, message } from "./catalog";
import { ErrorNote, Loading } from "./Controls";
import {
  type Item,
  type Site,
  actionLabels,
  stageLabels,
  observations,
  flagLabels,
  holdReasons,
  authenticated,
} from "./facades";

export function SignOff({
  path,
  attest,
  body,
  saved,
  label,
}: {
  path: string;
  attest: string;
  body: Record<string, unknown>;
  saved: () => void;
  label: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function sign(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    const data = new FormData(form);
    setError("");
    setBusy(true);
    try {
      const result = await authenticated(
        path,
        String(data.get("key")),
        path === "/plan"
          ? {}
          : { ...body, reason: data.get("reason"), attested: true },
      );
      await result.json();
      form.reset();
      saved();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="facade-auth" onSubmit={sign}>
      {path !== "/plan" && (
        <label>
          Justificativa e evidência
          <textarea
            rows={2}
            name="reason"
            minLength={8}
            maxLength={400}
            required
            placeholder="Descreva o que foi conferido, sem dados pessoais."
          />
        </label>
      )}
      <label>
        Chave individual
        <input
          type="password"
          name="key"
          autoComplete="off"
          required
          minLength={32}
          maxLength={256}
        />
      </label>
      <label className="facade-consent">
        <input type="checkbox" required />
        {attest}
      </label>
      <ErrorNote error={error} />
      <Button disabled={busy}>{busy ? "Registrando…" : label}</Button>
    </form>
  );
}

const consent: Record<string, string> = {
  privacy:
    "Revisei as máscaras, rostos, placas e interiores. A imagem está segura para a equipe autorizada.",
  identity:
    "Conferi a fachada real, a entrada, o endereço e os vizinhos. Esta captura é independente.",
  rights:
    "Verifiquei o contrato, a autoria, os usos permitidos e a vigência para este arquivo.",
  distinct: "Conferi as possíveis cópias e confirmei uma captura independente.",
  reject: "Entendo que a foto será excluída da busca e poderá ser eliminada.",
  duplicate: "Identifiquei a captura original e confirmei esta cópia.",
};

function ReviewImage({
  item,
  open,
  saved,
}: {
  item: Item;
  open: (id: string) => void;
  saved: () => void;
}) {
  const [url, setUrl] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const next = !item.done.includes("privacy")
    ? "privacy"
    : item.status === "held"
      ? "distinct"
      : item.done.includes("identity")
        ? "rights"
        : "identity";
  const [action, choose] = useState(next);
  useEffect(() => {
    if (!url) return;
    const id = window.setTimeout(() => setUrl(""), 120000);
    return () => {
      window.clearTimeout(id);
      URL.revokeObjectURL(url);
    };
  }, [url]);
  const role =
    action === "privacy" || action === "rights" ? action : "identity";
  async function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const key = String(new FormData(form).get("key"));
    form.reset();
    setPending(true);
    setError("");
    try {
      const response = await authenticated(
        "/items/" + item.id + "/preview?role=" + role,
        key,
      );
      const blob = await response.blob();
      const digest = Array.from(
        new Uint8Array(
          await crypto.subtle.digest("SHA-256", await blob.arrayBuffer()),
        ),
      )
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
      if (digest !== item.derivative)
        throw new Error("A imagem mudou. Atualize a revisão.");
      setUrl(URL.createObjectURL(blob));
    } catch (e) {
      setError(message(e));
    } finally {
      setPending(false);
    }
  }
  return (
    <>
      <small>
        {item.credit} · {item.license}
        {item.share_alike ? " · Compartilhamento pela mesma licença" : ""}
      </small>
      <p>
        {item.captured_on} · {observations[item.angle]} ·{" "}
        {observations[item.evidence]}
      </p>
      <small>
        {item.camera
          ? "Câmera em " +
            item.camera.latitude.toFixed(5) +
            ", " +
            item.camera.longitude.toFixed(5) +
            " · precisão de " +
            item.camera.accuracy_m +
            " m · " +
            (item.camera.heading == null
              ? "sem direção"
              : item.camera.heading + "°") +
            " · distância ao alvo de " +
            item.distance_m +
            " m"
          : "Local da câmera desconhecido"}
      </small>
      <div className="facade-tags">
        {Array.from(new Set(item.flags)).map((f) => (
          <span key={f}>{flagLabels[f] || "Conferência necessária"}</span>
        ))}
      </div>
      {item.alternatives.map((id, i) => (
        <button key={id} className="text-link" onClick={() => open(id)}>
          Conferir vizinho {i + 1}
        </button>
      ))}
      <label>
        Decisão
        <select
          value={action}
          disabled={pending}
          onChange={(e) => {
            choose(e.target.value);
            setUrl("");
            setError("");
          }}
        >
          {Array.from(
            new Set([
              next,
              ...(next === "identity" && !item.done.includes("rights")
                ? ["rights"]
                : []),
              ...(item.done.includes("privacy") ? ["duplicate"] : []),
              "reject",
            ]),
          ).map((k) => (
            <option key={k} value={k}>
              {actionLabels[k]}
            </option>
          ))}
        </select>
      </label>
      {url ? (
        <img
          className="facade-photo"
          src={url}
          alt="Prévia protegida da fachada"
        />
      ) : (
        action !== "reject" && (
          <form className="facade-auth" onSubmit={preview}>
            <label>
              Chave individual para ver a prévia
              <input
                type="password"
                name="key"
                autoComplete="off"
                minLength={32}
                required
              />
            </label>
            <Button variant="outline" disabled={pending}>
              Abrir prévia protegida
            </Button>
          </form>
        )
      )}
      <ErrorNote error={error} />
      {(url || action === "reject") && (
        <SignOff
          key={action}
          path={"/items/" + item.id + "/decision"}
          label={actionLabels[action]}
          saved={saved}
          attest={consent[action]}
          body={{
            action,
            revision: item.revision,
            building_revision: item.building_revision,
            derivative: item.derivative,
          }}
        />
      )}
    </>
  );
}

export function SiteReview({
  site,
  open,
  saved,
}: {
  site: Site;
  open: (id: string) => void;
  saved: () => void;
}) {
  const [result, set] = useState<{ items: Item[]; more: boolean }>();
  const [offset, page] = useState(0);
  const [error, err] = useState("");
  useEffect(() => {
    let live = true;
    set(undefined);
    err("");
    call<{ items: Item[]; more: boolean }>(
      "/facades/items?task=" + site.task_id + "&offset=" + offset,
    )
      .then((r) => {
        if (live) set(r);
      })
      .catch((e) => {
        if (live) err(message(e));
      });
    return () => {
      live = false;
    };
  }, [site.task_id, offset]);
  return (
    <section className="facade-details">
      <div className="admin-flex">
        <small>
          {site.area} · {site.latitude.toFixed(5)}, {site.longitude.toFixed(5)}
        </small>
        <button
          className="text-link"
          type="button"
          onClick={() => open(site.building_id)}
        >
          Ver cadastro e mapa
        </button>
      </div>
      <div className="facade-tags">
        {site.flags.map((f) => (
          <span key={f}>{flagLabels[f] || "Conferir cadastro"}</span>
        ))}
      </div>
      {!site.checked ? (
        <SignOff
          path={"/sites/" + site.task_id + "/check"}
          body={{ revision: site.revision }}
          label="Registrar conferência"
          attest="Conferi a entrada, o número, o bairro e as pendências com evidência independente."
          saved={saved}
        />
      ) : (
        <p>
          Faltam {site.missing.archive} fotos de acervo e {site.missing.field}{" "}
          de campo. Já há {site.suppliers} fornecedores e {site.perspectives}{" "}
          ângulos representados.
        </p>
      )}
      <ErrorNote error={error} />
      {!result && !error ? (
        <Loading />
      ) : (
        result?.items.map((item) => (
          <article className="facade-delivery" key={item.id}>
            <h3>
              {item.provider} · {stageLabels[item.status] || "Conferir"}
            </h3>
            <details className="facade-summary">
              <summary>Dados da entrega</summary>
              <small>
                Item {item.id} · revisão {item.revision}
              </small>
              <small>Contrato {item.contract}</small>
            </details>
            {item.detail && (
              <p>
                {holdReasons[item.detail] ||
                  "Confira a entrega e as permissões de uso."}
              </p>
            )}
            {item.history.map((h, i) => (
              <small key={i}>
                {date(h.time)} · {actionLabels[h.action] || "Nova revisão"} ·{" "}
                {h.actor} · {h.reason}
              </small>
            ))}
            {item.reviewable && (
              <ReviewImage item={item} open={open} saved={saved} />
            )}
          </article>
        ))
      )}
      {offset > 0 && (
        <button className="text-link" onClick={() => page(offset - 50)}>
          Anteriores
        </button>
      )}
      {result?.more && (
        <button className="text-link" onClick={() => page(offset + 50)}>
          Próximas
        </button>
      )}
    </section>
  );
}
