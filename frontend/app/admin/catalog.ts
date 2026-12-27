import { api } from "../../components/client";
export const root = api + "/reference";
export class AccessError extends Error {
  constructor(
    public code: number,
    message: string,
  ) {
    super(message);
  }
}
export async function call<T>(
  path: string,
  body?: unknown,
  method?: string,
): Promise<T> {
  const multipart = body instanceof FormData;
  const result = await fetch(root + path, {
    cache: "no-store",
    method: method || (body ? "POST" : "GET"),
    headers: multipart ? {} : { "Content-Type": "application/json" },
    body: multipart ? body : JSON.stringify(body),
  });
  const data = await result.json().catch(() => null);
  if (!result.ok)
    throw new AccessError(
      result.status,
      typeof data?.detail === "string"
        ? data.detail
        : "Revise os dados antes de continuar.",
    );
  return data;
}
export const fmt = (n: number) => n.toLocaleString("pt-BR");
export const date = (n: number) =>
  new Date(n * 1000).toLocaleString("pt-BR", {
    dateStyle: "short",
    timeStyle: "short",
  });
export const message = (e: unknown) =>
  e instanceof Error ? e.message : "Não foi possível abrir o acervo.";
export const photo = (id: string, large = false) =>
  root + "/images/" + id + (large ? "?size=model" : "");
export type Filters = Record<string, string>;
export function params(filters: Filters) {
  const data = new URLSearchParams();
  for (const [name, value] of Object.entries(filters))
    if (value.trim()) data.set(name, value.trim());
  return "?" + data.toString();
}
export const statuses: Record<string, string> = {
  verified: "Verificado",
  reported: "Informado",
  inferred: "Inferido",
  conflicting: "Divergente",
  merged: "Unificado",
  unknown: "Desconhecido",
  approved: "Aprovada",
  pending: "Em revisão",
  rejected: "Recusada",
  georeferenced: "Georreferenciada",
  superseded: "Substituído",
  unverified: "Sem verificação",
  availability_unknown: "Disponibilidade desconhecida",
};
export const quality: Record<string, string> = {
  complete: "Completo",
  review: "Para revisar",
  incomplete: "Incompleto",
  conflict: "Divergência",
};
export const categories: Record<string, string> = {
  exterior_facade: "Fachada",
  exterior_side: "Lateral",
  exterior_rear: "Fundos",
  building_entrance: "Entrada principal",
  condominium_sign: "Placa do condomínio",
  street_number: "Número predial",
  pedestrian_entrance: "Entrada de pedestres",
  garage_entrance: "Garagem",
  lobby: "Saguão",
  elevator_hall: "Hall do elevador",
  balcony: "Varanda",
  window: "Janela",
  swimming_pool: "Piscina",
  gym: "Academia",
  garden: "Jardim",
  rooftop: "Cobertura",
  common_area: "Área comum",
  aerial_view: "Vista aérea",
  surrounding_street: "Via do entorno",
  surrounding_landmark: "Ponto de referência",
  view_from_apartment: "Vista a partir do edifício",
  floor_plan: "Planta",
  architectural_render: "Perspectiva artística",
  historical_photo: "Foto histórica",
  other: "A classificar",
};
export const fields: Record<string, string> = {
  name: "Nome",
  official_name: "Nome oficial",
  street: "Logradouro",
  original_street: "Logradouro original",
  number: "Número",
  postal_code: "CEP",
  codlog: "CODLOG",
  neighborhood: "Bairro",
  postal_neighborhood: "Bairro postal",
  official_district: "Distrito oficial",
  advertised_neighborhood: "Bairro anunciado",
  municipal_label: "Bairro cadastral",
  latitude: "Latitude",
  longitude: "Longitude",
  precision: "Precisão",
  year: "Ano de construção",
  decade: "Década",
  condominium_name: "Condomínio",
  development_name: "Empreendimento",
  tower_name: "Torre",
  building_type: "Tipo de edifício",
  builder: "Construtora",
  architect: "Arquiteto",
  developer: "Incorporadora",
  floors: "Andares",
  units: "Unidades",
  tower_count: "Torres",
  units_per_floor: "Unidades por andar",
  architecture: "Arquitetura",
  facade_colors: "Cores",
  facade_materials: "Materiais da fachada",
  balcony_type: "Varanda",
  window_design: "Janelas",
  entrance_features: "Entrada",
  visual_landmarks: "Detalhes visuais",
  sizes: "Metragens (m²)",
  area_min: "Área mínima (m²)",
  area_max: "Área máxima (m²)",
  floor_plans: "Plantas",
  bedrooms: "Dormitórios",
  suites: "Suítes",
  parking: "Vagas",
  amenities: "Comodidades",
  distinctive_features: "Diferenciais",
  pool: "Piscina",
  indoor_pool: "Piscina coberta",
  gym: "Academia",
  tennis_court: "Quadra de tênis",
  sports_court: "Quadra",
  playground: "Playground",
  party_room: "Salão de festas",
  gourmet_area: "Área gourmet",
  garden: "Jardim",
  sauna: "Sauna",
  rooftop: "Cobertura",
  concierge: "Portaria",
  duplex: "Duplex",
  penthouse: "Cobertura residencial",
  addresses: "Endereços",
  aliases: "Outros nomes",
  cadastral_names: "Nomes no cadastro",
  use_classes: "Usos",
  census_apartment_count: "Apartamentos no CNEFE",
  residential_record_count: "Registros residenciais",
  vertical_records_2024: "Registros verticais em 2024",
  blocks: "Blocos",
  address_key: "Chave do endereço",
  corroboration: "Fontes cruzadas",
  city: "Município",
  state: "Estado",
  country: "País",
  towers: "Torres",
  entrance: "Entrada",
  cadastral_references: "Referências municipais",
  historical_names: "Nomes históricos",
  commercial_names: "Nomes comerciais",
  estimated_height_m: "Altura estimada (m)",
  footprint: "Contorno inferido",
  footprint_candidate: "Possível contorno",
  containment: "Fração dentro do lote",
  parcel_share: "Fração do lote",
  osm_way: "Código da via OSM",
  historical_streets: "Nomes anteriores da via",
};
export const issues: Record<string, string> = {
  ambiguous_footprint: "Conferir contornos no lote",
  missing_name: "Falta o nome",
  buffer_only: "Apenas na faixa externa",
  review_postal_code: "Conferir CEP",
  check_name: "Conferir nome",
  boundary: "Próximo à divisa",
  census_only: "Somente no censo",
  duplicate_candidate: "Possível duplicidade",
  name_conflict: "Nomes divergentes",
  multiple_addresses: "Múltiplos endereços",
  possible_truncation: "Nome possivelmente abreviado",
  coordinate_conflict: "Coordenadas divergentes",
  missing_address: "Falta o endereço",
  postal_conflict: "CEP divergente",
  check_towers: "Conferir torres",
  check_current_use: "Conferir uso atual",
  possible_street_alias: "Variação do logradouro",
  legacy_name_conflict: "Divergência no catálogo anterior",
  check_source: "Conferir fonte",
  feedback: "Confirmação em uma busca",
  image: "Fotografia recebida",
  nearby_photo: "Foto próxima no Wikimedia Commons",
  missing_coordinates: "Faltam coordenadas",
  merged_input: "Nova fonte para cadastro unificado",
  outside_scope: "Fora da área",
  conflict_district: "Distrito divergente",
};
export function issue(k: string) {
  return (
    issues[k] ||
    "Conferir " +
      (fields[k.replace(/^conflict_/, "")]?.toLowerCase() || "evidência")
  );
}
export const actions: Record<string, string> = {
  verify: "Verificar identidade",
  correct: "Corrigir dados",
  resolve: "Resolver pendência",
  add_evidence: "Adicionar evidência",
  approve_image: "Aprovar foto",
  reject_image: "Recusar foto",
  recategorize: "Alterar categoria",
  move_image: "Associar a outro edifício",
  merge: "Unificar registros",
  split: "Separar registros",
  add_entrance: "Adicionar entrada",
  link: "Adicionar link",
  discover: "Descoberta",
  link_footprint: "Contorno associado por interseção",
  enrich: "Atualização de fontes",
  add_image: "Foto recebida",
  withdraw_image: "Remoção de foto",
  receive_image: "Associação de foto",
};
const values: Record<string, string> = {
  residential: "Residencial",
  mixed_use: "Uso misto",
  mixed: "Uso misto",
  parcel_centroid: "Centroide do lote",
  building_centroid: "Centroide do edifício",
  census_median: "Mediana censitária",
  municipal_lot_point: "Ponto cadastral",
  municipal_approximate: "Ponto aproximado",
  entrance: "Entrada",
  approximate: "Aproximada",
  geocoded: "Geocodificação",
  surveyed: "Levantamento",
  residential_tower: "Torre residencial",
  apartments: "Apartamentos",
  condominium: "Condomínio",
};
export function show(value: unknown): string {
  if (value === true) return "Sim";
  if (value === false) return "Não";
  if (value == null || value === "") return "—";
  if (Array.isArray(value)) return value.map(show).join(" · ");
  if (typeof value === "object") {
    const x = value as Record<string, unknown>;
    if (x.name) return show(x.name);
    if (x.street) return [x.street, x.number].filter(Boolean).join(", ");
    return (
      Object.entries(x)
        .filter(([k]) => fields[k])
        .map(([k, v]) => fields[k] + " " + show(v))
        .join(" · ") || "Ver fonte"
    );
  }
  return values[String(value)] || String(value);
}
export type Sum = {
  buildings: number;
  verified: number;
  manually_verified: number;
  exact: number;
  with_images: number;
  with_embeddings: number;
  images: number;
};
export type Area = Sum & {
  name: string;
  buffer: number;
  buffer_verified: number;
};
export type Stats = Sum & {
  inside: Sum;
  buffer_only: Sum;
  pending: number;
  coordinates: number;
  external_links: number;
  with_footprint: number;
  with_parcel: number;
  street_ways: number;
  unnamed_street_ways: number;
  duplicate_candidates: number;
  conflicting: number;
  open_reviews: number;
  observations: number;
  neighborhoods: Area[];
  streets: (Sum & { street: string; segments: number })[];
  image_categories: Record<string, number>;
  images_per_building: Record<string, number>;
  model: string | null;
};
export type Source = {
  id: string;
  name: string;
  url?: string;
  license: string;
  version: string;
  attribution?: string;
  permissions?: Record<string, unknown>;
};
export type Building = {
  id: string;
  name?: string;
  address?: string;
  exact_address?: string;
  street?: string;
  number?: string;
  neighborhood?: string;
  latitude: number | null;
  longitude: number | null;
  precision?: string;
  status: string;
  address_status: string;
  quality: string;
  revision: number;
  thumbnail_id?: string;
  image_count: number;
  verification_method?: string;
  project_neighborhoods: string[];
};
export type Page<T> = { items: T[]; total: number };
export type Review = {
  id: string;
  building_id: string;
  kind: string;
  status: string;
  details: {
    image_id?: string;
    candidates?: string[];
    incoming?: unknown;
    link?: string;
  };
  created_at: number;
  building: Building;
};
export type RefImage = {
  id: string;
  category: string;
  display: boolean;
  status: string;
  license: string;
  credit: string;
  source_id: string;
  page_url?: string;
  captured_on?: string;
  created_at: number;
  width: number;
  height: number;
  indexed: boolean;
  building_id: string;
  quality: { flags: string[] };
  family_id: string;
};
export type Result = {
  status: string;
  reason: string | null;
  metric: string;
  candidates: (Building & {
    visual_similarity: number;
    support: {
      id: string;
      category: string;
      source: string;
      display: boolean;
      credit: string;
      license: string;
      url?: string;
    }[];
    contradictions: string[];
    matching_attributes: Record<string, unknown>;
  })[];
};
export type Detail = Building & {
  street_view_enabled: boolean;
  facts: Record<string, unknown>;
  attributes: {
    id: string;
    field: string;
    status: string;
    value: unknown;
    source: string;
    url?: string;
    method: string;
  }[];
  memberships: {
    kind: string;
    zone: string;
    label: string;
    uncertain: boolean;
    distance_m: number;
    source_id: string;
  }[];
  addresses: {
    id: string;
    normalized: string;
    original: string;
    main: boolean;
    codlog: string;
    postal_code?: string;
    status: string;
  }[];
  entrances: { kind: string; address_id: string }[];
  towers: { id: string; name: string }[];
  aliases: { name: string; kind: string }[];
  images: RefImage[];
  links: { url: string; source_id: string; status: string; kind: string }[];
  reviews: Review[];
  history: {
    action: string;
    actor: string;
    reason: string;
    created_at: number;
  }[];
  merged: Building[];
  similar: Result;
};
export type Marker = [
  number,
  number,
  string,
  string,
  string | null,
  string | null,
  string | null,
  number,
];
export type OpenBuilding = (id: string) => void;
