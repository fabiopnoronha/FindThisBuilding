export const api = "/api/v1";
export const path = "/investigations";
export async function request<T>(
  route: string,
  body?: unknown,
  method?: string,
): Promise<T> {
  const upload = body instanceof FormData;
  const response = await fetch(api + route, {
    method: method ?? (body ? "POST" : "GET"),
    body: upload ? body : JSON.stringify(body),
    headers: upload ? {} : { "Content-Type": "application/json" },
    cache: "no-store",
  });
  if (response.status === 401) throw new Error("Informe sua chave de acesso.");
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Verifique as pistas e os arquivos enviados.",
    );
  }
  return response.json();
}
export interface Clue {
  field: string;
  value: string;
  quote: string;
  source: string;
  inferred: boolean;
}
export interface Candidate {
  building_id: string;
  building_name: string;
  address: {
    street: string;
    number: string;
    neighborhood?: string;
    city: string;
    state?: string;
    postal_code?: string;
    latitude?: number;
    longitude?: number;
  };
  evidence: (Clue & {
    status: string;
    label: string;
    observed: string | number | null;
  })[];
  sources: string[];
  confidence_score: number;
  evidence_coverage: number;
  verification_status: string;
  google_maps_url: string;
  street_view_url?: string;
  photo?: string;
  image_credit?: string;
}
export interface Investigation {
  messages: string[];
  investigation_id: string;
  date: string;
  status: string;
  mode: string;
  stage: string;
  text: string;
  urls: string[];
  radius: number;
  question: string;
  warnings: string[];
  clues: Clue[];
  confirmed?: string;
  result: Candidate | null;
  candidates: Candidate[];
  media: { key: string; ocr: string; contributable?: boolean }[];
  queries: { provider: string; query: string; results: number }[];
  processing_time_seconds: number;
  research_cost: number;
  usage: Record<string, number>;
}
export interface Recent {
  investigation_id: string;
  title: string;
  date: string;
  status: string;
}
export const modes = [
  ["quick", "Busca rápida", "15–30 s"],
  ["deep", "Busca profunda", "1–3 min"],
  ["advanced", "Investigação avançada", "até 10 min"],
];
export const imageTypes =
  "image/jpeg,image/png,image/webp,image/heic,image/heif,application/pdf,.heic";
export const videoTypes = "video/mp4,video/quicktime,.mov";
export function busy(s: Investigation | null) {
  return !!s && ["queued", "running"].includes(s.status);
}
export function address(c: Candidate) {
  const a = c.address;
  return [
    a.street + ", " + a.number,
    a.neighborhood,
    [a.city, a.state].filter(Boolean).join(" – "),
    a.postal_code,
  ]
    .filter(Boolean)
    .join(" · ");
}
