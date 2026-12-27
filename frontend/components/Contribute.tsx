"use client";
import { useState } from "react";
import { request, path, api, Investigation } from "./client";
import { Button } from "./ui/button";
import { metadata, PermissionFields } from "../app/admin/Review";
import "../app/admin/review.css";

export default function Contribute({ s }: { s: Investigation }) {
  const [message, set] = useState("");
  const [busy, work] = useState(false);
  const [sent, add] = useState<string[]>([]);
  const choices = s.media.filter(
    (m) => m.contributable && !sent.includes(m.key),
  );
  const route = path + "/" + s.investigation_id;
  async function submit(data: FormData) {
    work(true);
    const key = String(data.get("media_key"));
    try {
      await request(route + "/contribute", {
        metadata: metadata(data),
        consent: data.has("consent"),
        media_key: key,
      });
      add([...sent, key]);
      set("Foto encaminhada para revisão.");
    } catch (e) {
      set(e instanceof Error ? e.message : "Falha no envio.");
    } finally {
      work(false);
    }
  }
  return (
    <details>
      <summary>Contribuir com uma foto · opcional</summary>
      <p>
        Apenas a foto selecionada será copiada para revisão. Esta cópia fica
        separada da investigação, inclusive após a exclusão da busca. Envie
        somente originais autorizados, sem pessoas, placas de veículos ou dados
        pessoais.
      </p>
      {message && <p role="status">{message}</p>}
      {choices.length > 0 && (
        <div
          className="admin-shell"
          style={{ minHeight: 0, background: "transparent" }}
        >
          <form
            className="admin-form"
            onSubmit={(event) => {
              event.preventDefault();
              submit(new FormData(event.currentTarget));
            }}
          >
            <div className="flex flex-wrap gap-3">
              {choices.map((item, i) => (
                <label key={item.key} className="consent">
                  <input
                    type="radio"
                    name="media_key"
                    required
                    value={item.key}
                  />
                  <img
                    width="96"
                    src={api + route + "/media/" + item.key}
                    alt={"Foto " + (i + 1)}
                  />
                </label>
              ))}
            </div>
            <PermissionFields />
            <Button disabled={busy}>
              {busy ? "Enviando…" : "Autorizar e enviar para revisão"}
            </Button>
          </form>
        </div>
      )}
    </details>
  );
}
