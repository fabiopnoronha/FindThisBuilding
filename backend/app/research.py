"""Incremental pipeline. The cache belongs to one private investigation."""

import asyncio
import hashlib
import os
import re
import time
from datetime import datetime, timezone

from . import media, providers, web
from .clues import LANDMARKS, clue, combine, extract, fold, point
from .config import STORE, limits
from .ranking import identity, merge, rank


def now():
    return datetime.now(timezone.utc).isoformat()


class Research:
    def __init__(self, state, persist):
        self.s = state
        self.persist = persist
        self.folder = STORE / state["investigation_id"]
        self.lim = limits(state["mode"])
        self.cache = state.setdefault("_cache", {})
        self.budget = providers.Budget(state, self.lim.usd)
        self.ai, self.engines = providers.providers(self.budget)
        self.pool = {}
        self.pages = 0
        self.started = time.monotonic()

    def save(self):
        self.s["processing_time_seconds"] = round(time.monotonic() - self.started, 2)
        self.s["research_cost"] = self.budget.usage["estimated_usd"]
        self.s["warnings"] = list(dict.fromkeys(self.s["warnings"]))
        self.persist(self.s)

    def stage(self, label):
        self.s["stage"] = label
        self.s["events"].append({"stage": label, "date": now()})
        self.save()

    async def attempt(self, call, warning, default=None):
        try:
            return await call
        except Exception:
            self.s["warnings"].append(warning)
            return default

    async def analyze(self, text, source, images=None):
        key = "analysis:" + hashlib.sha256((source + text).encode()).hexdigest()
        if key in self.cache:
            return self.cache[key]
        clues = extract(text, source)
        if self.ai and (text or images):
            extra = await self.attempt(
                self.ai.analyze(text, images or [], source),
                "Análise de IA indisponível. Usamos as pistas locais.",
                [],
            )
            clues.extend(extra)
        self.cache[key] = clues
        return clues

    async def process_files(self):
        items = self.s["media"]
        for raw in self.s["_files"]:
            if raw["key"] in self.cache:
                continue
            decoded = await self.attempt(
                asyncio.to_thread(
                    media.decode,
                    self.folder / raw["key"],
                    raw["kind"],
                    self.lim.frames,
                    bool(self.ai),
                ),
                "Não foi possível processar um arquivo.",
            )
            if not decoded:
                continue
            images, text, audio = decoded
            if audio:
                text += "\n" + await self.attempt(
                    self.ai.transcribe(audio), "Áudio indisponível.", ""
                )
            self.cache[raw["key"]] = text
            if raw["kind"] == "video":
                self.budget.usage["frames"] += len(images)
            for blob in images:
                desc = await asyncio.to_thread(media.descriptor, blob)
                if any(media.difference(desc, m) <= 3 for m in items):
                    continue
                key = media.save(self.folder, blob, "jpg")
                items.append(dict(key=key, hash=desc["hash"], origin=raw["key"]))
                self.cache["vector:" + key] = desc["embedding"]
        clues = []
        for raw in self.s["_files"]:
            text = self.cache.get(raw["key"])
            if text:
                clues.extend(await self.analyze(text, "document:" + raw["key"]))
        for item in items:
            key = item["key"]
            blob = (self.folder / key).read_bytes()
            if "ocr" not in item:
                text = await asyncio.to_thread(media.ocr, blob)
                if text is None:
                    self.s["warnings"].append("OCR indisponível.")
                item["ocr"] = text or ""
                self.budget.count("images")
            clues.extend(await self.analyze(item["ocr"], "image:" + key, [blob]))
        return clues

    async def acquire(self, url):
        if url in self.s["documents"]:
            return
        try:
            final, kind, body = await self.web.get(url)
            if "html" in kind:
                doc = await asyncio.to_thread(web.parse_page, final, body)
                if not doc["text"].strip() and not doc["images"]:
                    raise ValueError()
            else:
                self.attach(body)
                doc = dict(
                    url=final,
                    platform=web.platform(final),
                    text="",
                    images=[],
                    videos=[],
                )
            self.s["documents"][url] = doc
        except Exception:
            self.s["warnings"].append(
                f"{web.platform(url)} indisponível. Envie capturas de tela, vídeo, gravação da tela ou cole a legenda e a descrição."
            )
            self.save()

    def attach(self, blob):
        if len(self.s["_files"]) >= 30:
            raise ValueError("Limite de arquivos atingido.")
        kind = media.signature(blob)
        key = media.save(self.folder, blob, "bin")
        if not any(f["key"] == key for f in self.s["_files"]):
            self.s["_files"].append(dict(key=key, kind=kind))

    async def linked_media(self, link):
        if link in self.cache:
            return
        try:
            _, _, blob = await self.web.get(link)
            self.attach(blob)
            self.cache[link] = True
        except Exception:
            self.s["warnings"].append(
                "Mídia externa restrita ou inválida. Anexe os arquivos diretamente."
            )

    async def locate(self, clues):
        fields = {c["field"]: c["value"] for c in clues}
        if (
            "postal_code" in fields
            and not fields.get("street")
            and os.getenv("POSTAL_LOOKUP") == "1"
        ):
            code = fields["postal_code"]
            if code not in self.cache:
                self.cache[code] = await providers.postal(code, self.budget)
            clues.extend(
                clue(k, v, code, "cep", True)
                for k, v in self.cache[code].items()
                if k not in fields and k not in self.s["corrections"]
            )
        for c in clues:
            if c["field"] not in LANDMARKS:
                continue
            value = c["value"]
            city = fields.get("city", "São Paulo")
            key = "geo:" + value + city
            coord = point(value)
            if not coord and key not in self.cache:
                self.cache[key] = await self.attempt(
                    providers.geocode(value + ", " + city, self.budget, True),
                    "Falha ao localizar referência.",
                )
            c["point"] = coord or self.cache.get(key)
            if not c["point"]:
                self.s["warnings"].append("Referência sem coordenadas: " + value)

    def rerank(self):
        self.pool = merge(self.s["_found"])
        for key, score in self.s.get("_visual", {}).items():
            if key in self.pool:
                self.pool[key] = {**self.pool[key], "similarity": score}
        clues = self.s["clues"][:]
        if self.s.get("_visual"):
            clues.append(clue("visual", "Detalhes da imagem", source="visual"))
        radius = self.s["radius"]
        for c in clues:
            if c["field"] == "distance" and re.fullmatch(r"[0-9]{1,5}", c["value"]):
                radius = min(25000, max(radius, int(c["value"]) + 100))
        self.s["candidates"] = rank(
            self.pool, clues, self.s["rejected"], radius, self.lim.candidates
        )

    async def search(self, query, provider):
        key = type(provider).__name__ + ":" + query
        if key in self.cache:
            return self.cache[key]
        results = await self.attempt(
            provider.search(query), "Pesquisa indisponível: " + type(provider).__name__
        )
        self.s["queries"].append(
            dict(
                query=query,
                provider=type(provider).__name__,
                results=len(results or []),
            )
        )
        if results is not None:
            self.cache[key] = results
        return results or []

    async def visit(self, hit):
        try:
            url = web.normalize(hit["url"])
        except (ValueError, KeyError):
            return
        if url in self.cache or self.pages >= self.lim.pages:
            return
        self.pages += 1
        self.cache[url] = True
        text = hit.get("title", "") + "\n" + hit.get("text", "")
        images = []
        try:
            final, kind, body = await self.web.get(url)
            if "html" in kind:
                page = await asyncio.to_thread(web.parse_page, final, body)
                text = page["text"]
                images = page["images"]
                url = final
        except Exception:
            self.s["warnings"].append(
                "Consulta limitada ao resultado de busca: " + web.platform(url)
            )
        city = next(
            (c["value"] for c in self.s["clues"] if c["field"] == "city"), "São Paulo"
        )
        b = providers.candidate(text, url, city)
        if b:
            fingerprint = hashlib.sha256(fold(text[:2000]).encode()).hexdigest()
            if fingerprint in self.cache:
                return
            self.cache[fingerprint] = True
            self.s["_found"].append(b)
            self.cache["pictures:" + identity(b)] = images[:4]

    async def research(self):
        if not self.engines:
            self.s["warnings"].append(
                "Busca web desativada. Consultei o catálogo local."
            )
            return
        remaining = self.lim.queries
        for iteration in range(self.lim.iterations):
            if remaining <= 0 or self.pages >= self.lim.pages:
                break
            targets = self.s["candidates"]
            if targets and targets[0]["verification_status"] == "verified":
                break
            queries = providers.queries(
                self.s["clues"], self.s["text"], targets if iteration else []
            )
            batch = []
            for q in queries:
                engine = self.engines[(len(batch) + iteration) % len(self.engines)]
                if type(engine).__name__ + ":" + q in self.cache:
                    continue
                batch.append(self.search(q, engine))
                if len(batch) >= min(remaining, 4):
                    break
            if not batch:
                break
            remaining -= len(batch)
            groups = await asyncio.gather(*batch)
            hits = [hit for group in groups for hit in group]
            await asyncio.gather(*(self.visit(hit) for hit in hits))
            self.rerank()
            self.save()

    async def visual_match(self):
        if not self.s["media"]:
            return
        for b in self.s["candidates"]:
            key = b["building_id"]
            links = self.cache.get("pictures:" + key, [])
            if not links:
                continue
            for link in links:
                if self.pages >= self.lim.pages:
                    break
                self.pages += 1
                try:
                    _, _, blob = await self.web.get(link)
                    if media.signature(blob) != "image":
                        continue
                    with media.Image.open(media.io.BytesIO(blob)) as im:
                        photo = media.jpeg(im)
                    for item in self.s["media"][: self.lim.frames]:
                        score = await asyncio.to_thread(
                            media.compare,
                            (self.folder / item["key"]).read_bytes(),
                            photo,
                        )
                        if score >= 0.65:
                            self.s["_visual"][key] = max(
                                score, self.s["_visual"].get(key, 0)
                            )
                except Exception:
                    continue
        self.rerank()

    async def run(self):
        self.s.update(status="running", warnings=[], confirmed=None, result=None)
        try:
            async with asyncio.timeout(self.lim.seconds), web.Web() as self.web:
                self.stage("Analisando anúncio")
                await asyncio.gather(*(self.acquire(url) for url in self.s["urls"]))
                self.stage("Extraindo informações")
                items = []
                for message in reversed(self.s["messages"]):
                    text = re.sub(r"https?://\S+", "", message).strip()
                    if text:
                        items.extend(await self.analyze(text, "text"))
                for url in self.s["urls"]:
                    doc = self.s["documents"].get(url, {})
                    text = (
                        web.map_text(doc.get("url", url)) + "\n" + doc.get("text", "")
                    )
                    if text.strip():
                        items.extend(await self.analyze(text, url))
                self.s["clues"] = combine(items, self.s["corrections"])
                self.stage("Analisando imagens")
                for doc in self.s["documents"].values():
                    links = doc["images"] + doc["videos"]
                    links = [link for link in links if link not in self.cache]
                    count = min(
                        30 - len(self.s["_files"]),
                        30 if doc["platform"] == "Instagram" else self.lim.frames,
                    )
                    if len(links) > count:
                        self.s["warnings"].append(
                            "Limite de mídia atingido. Envie outras imagens como anexos."
                        )
                    await asyncio.gather(
                        *(self.linked_media(url) for url in links[:count])
                    )
                if self.s["_files"] and self.s["clues"]:
                    self.rerank()
                    self.save()
                items.extend(await self.process_files())
                self.s["clues"] = combine(items, self.s["corrections"])
                self.stage("Identificando localização")
                await self.locate(self.s["clues"])
                self.rerank()
                self.stage("Pesquisando edifícios")
                if self.s["clues"] or self.s["text"].strip():
                    await self.research()
                self.stage("Comparando candidatos")
                await self.visual_match()
                self.stage("Validando endereço")
                for result in self.s["candidates"]:
                    address = result["address"]
                    if address.get("latitude") is not None:
                        continue
                    query = ", ".join(
                        str(address[k]) for k in ["street", "number", "city"]
                    )
                    coords = await self.attempt(
                        providers.geocode(query, self.budget),
                        "Geocodificação indisponível.",
                    )
                    if coords:
                        for entry in self.s["_found"]:
                            if identity(entry) == result["building_id"]:
                                entry.update(latitude=coords[0], longitude=coords[1])
                self.rerank()
        except TimeoutError:
            self.s["warnings"].append(
                "Tempo de pesquisa esgotado. Exibindo evidências disponíveis."
            )
        self.stage("Preparando resultado")
        candidates = self.s["candidates"]
        self.s["date"] = now()
        self.s["result"] = (
            dict(
                **candidates[0],
                alternative_candidates=candidates[1:],
                investigation_date=self.s["date"],
            )
            if candidates
            else None
        )
        fields = {c["field"] for c in self.s["clues"]}
        questions = [
            ("street", "Você sabe a rua ou o CEP?"),
            ("neighborhood", "Você sabe o bairro?"),
            ("developer", "Você sabe a construtora?"),
            ("number", "Você tem uma foto da entrada ou do número do edifício?"),
        ]
        self.s["question"] = (
            next(
                (q for k, q in questions if k not in fields),
                "Há algum ponto de referência próximo?",
            )
            if not candidates or candidates[0]["confidence_score"] < 80
            else ""
        )
        self.s.update(status="completed", stage="Concluída")
        self.save()
