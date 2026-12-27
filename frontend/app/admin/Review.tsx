"use client";
import { useEffect, useState } from "react";
import { Camera, Check, Search, X, Info } from "lucide-react";
import { Button } from "../../components/ui/button";
import {
  Detail,
  Review,
  RefImage,
  call,
  categories,
  issue,
  message,
  actions,
  fields,
  Building,
  Page,
  params,
  photo,
} from "./catalog";
import { ErrorNote, Modal, Options } from "./Controls";

export type Task = {
  action: string;
  image?: RefImage;
  target?: Building;
  review?: Review;
};
const edit = [
  "name",
  "street",
  "number",
  "postal_code",
  "postal_neighborhood",
  "advertised_neighborhood",
  "official_district",
  "latitude",
  "longitude",
  "year",
  "developer",
  "builder",
  "architect",
  "floors",
  "architecture",
  "amenities",
  "facade_colors",
  "facade_materials",
  "entrance_features",
  "balcony_type",
  "window_design",
  "units",
  "units_per_floor",
  "bedrooms",
  "suites",
  "parking",
  "tower_count",
  "area_min",
  "area_max",
  "distinctive_features",
  "official_name",
  "development_name",
  "tower_name",
  "condominium_name",
  "visual_landmarks",
];
const numeric = [
  "year",
  "floors",
  "units",
  "units_per_floor",
  "bedrooms",
  "suites",
  "parking",
  "tower_count",
  "area_min",
  "area_max",
  "latitude",
  "longitude",
];
const get = (data: FormData, key: string) => String(data.get(key) || "").trim();

export function ReviewModal({
  task,
  b,
  close,
  done,
}: {
  task: Task;
  b: Detail;
  close: () => void;
  done: () => void;
}) {
  const { action, image, review } = task;
  const [target, targetAs] = useState(task.target);
  const [q, query] = useState("");
  const [hits, update] = useState<Building[]>([]);
  const [busy, work] = useState(false);
  const [error, err] = useState("");
  const suggestions = (review?.details.candidates || []).join(",");
  useEffect(() => {
    if (!["merge", "move_image"].includes(action) || target) return;
    let alive = true;
    const handle = setTimeout(() => {
      if (!q && suggestions) {
        Promise.all(
          suggestions
            .split(",")
            .slice(0, 5)
            .map((id) => call<Building>("/buildings/" + id).catch(() => null)),
        ).then((list) => {
          if (alive)
            update(
              list.filter((v): v is Building => v !== null && v.id !== b.id),
            );
        });
        return;
      }
      if (!q) {
        update([]);
        return;
      }
      call<Page<Building>>("/buildings" + params({ q, limit: "6" }))
        .then((p) => {
          if (alive) update(p.items.filter((x) => x.id !== b.id));
        })
        .catch((e) => err(message(e)));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(handle);
    };
  }, [q, b.id, target, suggestions, action]);
  async function submit(data: FormData) {
    err("");
    work(true);
    try {
      const body: Record<string, unknown> = {
        action,
        revision: b.revision,
        reason: get(data, "reason"),
      };
      if (target) {
        body.target_id = target.id;
        body.target_revision = target.revision;
      }
      if (review) body.review_id = review.id;
      if (image) body.image_id = image.id;
      if (action === "recategorize") body.category = get(data, "category");
      if (get(data, "url")) body.url = get(data, "url");
      if (action === "link") body.source_id = get(data, "source_id");
      if (action === "add_entrance") {
        body.entrance = {
          kind: get(data, "kind"),
          street: get(data, "street"),
          number: get(data, "number"),
          postal_code: get(data, "postal_code") || undefined,
        };
      }
      if (["verify", "add_evidence", "correct"].includes(action)) {
        const updates: Record<string, string | number> = {};
        for (const k of edit) {
          const value = get(data, k);
          if (
            value &&
            (action === "add_evidence" || value !== String(b.facts[k] ?? ""))
          )
            updates[k] = numeric.includes(k) ? Number(value) : value;
        }
        if ("latitude" in updates || "longitude" in updates) {
          if (!get(data, "latitude") || !get(data, "longitude"))
            throw new Error("Informe as duas coordenadas.");
          updates.latitude = Number(get(data, "latitude"));
          updates.longitude = Number(get(data, "longitude"));
          updates.precision = get(data, "precision");
        }
        if (action !== "verify" && !Object.keys(updates).length)
          throw new Error("Preencha ao menos um novo dado.");
        body.fields = updates;
      }
      await call("/buildings/" + b.id + "/review", body);
      done();
    } catch (e) {
      err(message(e));
    } finally {
      work(false);
    }
  }
  const input = (k: string) => (
    <label key={k}>
      {fields[k]}
      <input
        name={k}
        type={numeric.includes(k) ? "number" : "text"}
        step="any"
        defaultValue={action === "add_evidence" ? "" : String(b.facts[k] ?? "")}
        required={
          action === "verify" && ["name", "street", "number"].includes(k)
        }
      />
    </label>
  );
  return (
    <Modal title={actions[action]} close={close}>
      <form
        className="admin-form"
        onSubmit={(e) => {
          e.preventDefault();
          submit(new FormData(e.currentTarget));
        }}
      >
        <p>
          {b.name || "Nome em revisão"} · {b.address || "Sem endereço"}
        </p>
        {review && <strong>{issue(review.kind)}</strong>}
        {image && image.display && (
          <img
            src={photo(image.id, true)}
            alt={categories[image.category]}
            className="modal-photo"
          />
        )}
        {action === "recategorize" && (
          <label>
            Categoria
            <select name="category" defaultValue={image?.category}>
              <Options map={categories} />
            </select>
          </label>
        )}
        {action === "merge" && (
          <div className="admin-info">
            <Info />
            Este cadastro será mantido. O registro selecionado passará a apontar
            para ele. É possível desfazer a unificação.
          </div>
        )}
        {action === "split" && (
          <p>
            O registro abaixo voltará a ter seu próprio cadastro e suas imagens
            originais.
          </p>
        )}
        {target ? (
          <div className="admin-info">
            <span>
              <b>{target.name || "Nome em revisão"}</b>
              <br />
              {target.address}
            </span>
            {action !== "split" && (
              <Button
                type="button"
                variant="ghost"
                aria-label="Remover seleção"
                onClick={() => targetAs(undefined)}
              >
                <X />
              </Button>
            )}
          </div>
        ) : (
          ["merge", "move_image"].includes(action) && (
            <>
              <div className="inline-search">
                <Search />
                <input
                  aria-label="Encontrar outro edifício"
                  placeholder="Buscar outro nome, endereço ou ID"
                  value={q}
                  onChange={(e) => query(e.target.value)}
                />
              </div>
              <div className="match-options">
                {hits.map((row) => (
                  <button
                    key={row.id}
                    type="button"
                    onClick={() => targetAs(row)}
                  >
                    <b>{row.name || "Nome em revisão"}</b>
                    <small>{row.address}</small>
                  </button>
                ))}
              </div>
            </>
          )
        )}
        {["correct", "verify", "add_evidence"].includes(action) && (
          <>
            {action === "verify" && (
              <p>
                Confirme o nome e o endereço com uma fonte independente. A
                decisão ficará registrada na ficha.
              </p>
            )}
            {action === "add_evidence" && (
              <p>
                Os valores ficam registrados com a fonte. Para mudar o cadastro,
                use “Corrigir dados”.
              </p>
            )}
            {input("name")}
            {input("street")}
            <div className="pair">
              {input("number")}
              {input("postal_code")}
            </div>
            <details>
              <summary>Localização, arquitetura e características</summary>
              <div className="pair">{edit.slice(4).map(input)}</div>
              <label>
                Precisão das coordenadas
                <select name="precision" defaultValue="approximate">
                  <option value="approximate">Aproximada</option>
                  <option value="entrance">Entrada</option>
                  <option value="building_centroid">
                    Centroide do edifício
                  </option>
                  <option value="parcel_centroid">Centroide do lote</option>
                  <option value="surveyed">Levantamento</option>
                </select>
              </label>
            </details>
          </>
        )}
        {action === "add_entrance" && (
          <>
            <label>
              Logradouro
              <input name="street" defaultValue={b.street} required />
            </label>
            <div className="pair">
              <label>
                Número
                <input name="number" required />
              </label>
              <label>
                CEP
                <input name="postal_code" />
              </label>
            </div>
            <label>
              Tipo
              <select name="kind">
                <option value="pedestrian">Pedestres</option>
                <option value="garage">Garagem</option>
                <option value="service">Serviço</option>
                <option value="main">Principal</option>
                <option value="other">Outra</option>
              </select>
            </label>
          </>
        )}
        {action === "link" && (
          <label>
            Origem
            <select name="source_id">
              <option value="developer">Incorporadora</option>
              <option value="condominium">Condomínio</option>
              <option value="street-view">Google Street View</option>
              <option value="mapillary">Mapillary</option>
              <option value="operator">Acervo autorizado</option>
            </select>
          </label>
        )}
        {["link", "add_evidence", "verify", "correct", "add_entrance"].includes(
          action,
        ) && (
          <label>
            Link da fonte
            <input
              type="url"
              name="url"
              required={["link", "add_evidence"].includes(action)}
              placeholder="https://…"
            />
          </label>
        )}
        <label>
          Justificativa
          <textarea
            required
            minLength={5}
            maxLength={500}
            rows={3}
            name="reason"
            placeholder="Como você conferiu a informação?"
          />
        </label>
        <ErrorNote error={error} />
        <div className="admin-flex">
          <Button type="button" variant="ghost" onClick={close}>
            Cancelar
          </Button>
          <Button
            disabled={
              busy || (["merge", "move_image"].includes(action) && !target)
            }
          >
            <Check />
            {busy ? "Salvando…" : "Registrar decisão"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export function PermissionFields() {
  return (
    <>
      <label>
        Categoria
        <select required name="category" defaultValue="">
          <option disabled value="">
            Escolher categoria
          </option>
          <Options map={categories} />
        </select>
      </label>
      <label>
        Crédito do fotógrafo ou instituição
        <input name="credit" required minLength={2} maxLength={300} />
      </label>
      <label>
        Licença ou autorização
        <input
          name="license"
          required
          minLength={2}
          placeholder="Tipo de licença ou termo de uso"
        />
      </label>
      <label>
        Comprovação da autorização
        <textarea
          name="evidence"
          required
          minLength={5}
          maxLength={500}
          rows={2}
          placeholder="Link ou identificação do termo de autorização"
        />
      </label>
      <label className="consent">
        <input type="checkbox" name="consent" required />
        Tenho autorização para armazenar o original, gerar cópias e exibi-las no
        acervo interno.
      </label>
      <label className="consent">
        <input type="checkbox" name="machine_learning" />A autorização permite
        extrair vetores e comparar imagens com IA.
      </label>
      <label className="consent">
        <input type="checkbox" name="commercial" />A autorização permite uso
        comercial.
      </label>
    </>
  );
}
export function metadata(d: FormData) {
  return {
    category: get(d, "category"),
    rights: {
      credit: get(d, "credit"),
      license: get(d, "license"),
      evidence: get(d, "evidence"),
      store_image: d.has("consent"),
      derivatives: d.has("consent"),
      display: d.has("consent"),
      machine_learning: d.has("machine_learning"),
      commercial: d.has("commercial"),
    },
  };
}
export function Upload({
  b,
  close,
  done,
}: {
  b: Detail;
  close: () => void;
  done: () => void;
}) {
  const [error, err] = useState("");
  const [busy, work] = useState(false);
  async function save(form: FormData) {
    work(true);
    err("");
    try {
      const file = form.get("file") as File;
      const body = new FormData();
      body.append("file", file);
      body.append(
        "metadata",
        JSON.stringify({
          ...metadata(form),
          tower_id: get(form, "tower_id") || undefined,
          page_url: get(form, "page_url") || undefined,
          captured_on: get(form, "captured_on") || undefined,
        }),
      );
      await call("/buildings/" + b.id + "/images", body);
      done();
    } catch (e) {
      err(message(e));
    } finally {
      work(false);
    }
  }
  return (
    <Modal title="Adicionar foto ao acervo" close={close}>
      <form
        className="admin-form"
        onSubmit={(e) => {
          e.preventDefault();
          save(new FormData(e.currentTarget));
        }}
      >
        <p>
          A imagem passará por revisão. Envie apenas originais autorizados, sem
          rostos, placas de veículos ou informações de moradores.
        </p>
        <label>
          Fotografia
          <input
            name="file"
            type="file"
            accept="image/jpeg,image/png,image/webp,image/heic"
            required
          />
        </label>
        {b.towers.length > 0 && (
          <label>
            Torre
            <select name="tower_id">
              <option value="">Não especificada</option>
              {b.towers.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="pair">
          <label>
            Data da foto
            <input type="date" name="captured_on" />
          </label>
          <label>
            Fonte
            <input type="url" name="page_url" placeholder="https://…" />
          </label>
        </div>
        <PermissionFields />
        <ErrorNote error={error} />
        <Button disabled={busy}>
          <Camera />
          {busy ? "Enviando…" : "Enviar para revisão"}
        </Button>
      </form>
    </Modal>
  );
}
