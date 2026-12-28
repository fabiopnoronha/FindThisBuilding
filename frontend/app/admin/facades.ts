import { root, AccessError } from "./catalog";

export type Totals = Record<string, number>;
export type Site = {
  task_id: string;
  building_id: string;
  name: string;
  address: string;
  area: string;
  checked: boolean;
  flags: string[];
  revision: number;
  complete: boolean;
  latitude: number;
  longitude: number;
  suppliers: number;
  perspectives: number;
  accepted: number;
  missing: { field: number; archive: number };
};
export type Intake = {
  totals: Totals;
  by_area: Record<string, Totals>;
  sites: Site[];
  views: number;
  trial_goals: Totals;
  full_goals: Totals;
  expansion_ready: boolean;
  trial_preview: null | {
    sites: number;
    target_photos: number;
    needs_review: number;
    by_area: Record<string, { sites: number; gap: number }>;
  };
  budget_cents: number;
  cents_per_accepted: number | null;
};
export type Item = {
  id: string;
  revision: number;
  building_revision: number;
  status: string;
  detail: string | null;
  provider: string;
  contract: string;
  reviewable: boolean;
  credit: string;
  license: string;
  derivative: string;
  camera: {
    latitude: number;
    longitude: number;
    heading: number | null;
    accuracy_m: number;
  } | null;
  distance_m: number | null;
  alternatives: string[];
  evidence: string;
  angle: string;
  flags: string[];
  done: string[];
  share_alike: boolean;
  captured_on: string;
  history: { action: string; reason: string; actor: string; time: number }[];
};
export const flagLabels: Record<string, string> = {
  boundary: "Limite do bairro",
  review_postal_code: "Conferir CEP",
  camera_unknown: "Câmera sem posição",
  heading_unknown: "Direção desconhecida",
  check_neighbors: "Vizinhos visíveis",
  check_tower: "Conferir torre",
  check_sightline: "Conferir direção",
  short_edge: "Lado menor abaixo de 1.080 px",
  low_resolution: "Baixa resolução",
  blur: "Desfoque",
  dark: "Escura",
  bright: "Muito clara",
  check_mask: "Conferir máscaras",
};
export const actionLabels: Record<string, string> = {
  privacy: "Conferir privacidade",
  identity: "Confirmar fachada e entrada",
  rights: "Validar licença",
  reject: "Recusar imagem",
  duplicate: "Confirmar cópia",
  distinct: "Confirmar original distinto",
};
export const stageLabels: Record<string, string> = {
  leads: "Pistas",
  authorized: "Autorizadas",
  downloaded: "Recebidas",
  blocked: "Bloqueadas",
  queued: "Na fila",
  pending: "Em revisão",
  duplicate: "Cópias ou suspeitas",
  rejected: "Recusadas",
  expired: "Sem licença vigente",
  failed: "Falhas",
  withdrawn: "Retiradas",
  accepted: "Aceitas",
  evaluation_only: "Somente avaliação",
  live: "Uso na busca",
  indexed: "Indexadas",
  processing: "Em processamento",
  held: "Suspeita de cópia",
  purged: "Excluída",
  retry: "Nova tentativa",
};
export const observations: Record<string, string> = {
  front: "Frontal",
  left: "Oblíqua esquerda",
  right: "Oblíqua direita",
  wide: "Ampla",
  detail_with_facade: "Detalhe com fachada",
  number: "Número da entrada",
  job_record: "Registro da visita",
  sign: "Placa",
  frontage: "Alinhamento do lote",
};
export const money = (value: number) =>
  (value / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
export async function authenticated(path: string, key: string, body?: unknown) {
  const res = await fetch(root + "/facades" + path, {
    cache: "no-store",
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json", "X-Facade-Key": key },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const info = await res.json().catch(() => null);
    throw new AccessError(
      res.status,
      typeof info?.detail === "string"
        ? info.detail
        : "Confira os dados da revisão.",
    );
  }
  return res;
}

export const holdReasons: Record<string, string> = {
  unchecked_site: "Confira o cadastro da entrada.",
  expired_or_unproven: "Autorização ausente ou vencida.",
  incomplete_authority: "Faltam permissões de uso.",
  insufficient_file_grant: "Licença do arquivo insuficiente.",
  source_mismatch: "Fonte divergente.",
  excess_purpose: "Finalidade fora do contrato.",
  license_review_required: "Confira a licença.",
  entrance_mismatch: "Endereço ou entrada divergente.",
  tower_mismatch: "Torre divergente.",
  camera_too_far: "Câmera distante do edifício.",
  invalid_file: "Arquivo inválido.",
  hash_mismatch: "O conteúdo não corresponde ao manifesto.",
  contract_revoked: "Contrato revogado.",
  duplicate_original: "Original já recebido.",
  copy_review: "Possível cópia. Confira a origem.",
  license_drift: "A licença foi alterada.",
  origin_conflict: "Origens conflitantes.",
  source_disabled: "Fonte desativada.",
  privacy_conflict: "Máscaras divergentes. Nova revisão obrigatória.",
  missing_credentials: "Credenciais ausentes.",
  grant_changed: "A autorização mudou.",
  reviewed_reject: "Recusada pela equipe.",
  reviewed_duplicate: "Cópia confirmada pela equipe.",
  identity_changed: "O cadastro mudou. Confira novamente.",
  unavailable_file: "Arquivo indisponível.",
  provider_unavailable: "Fornecedor indisponível.",
  storage_or_network: "Falha no armazenamento ou na rede.",
  attempt_limit: "Limite de tentativas atingido.",
};
