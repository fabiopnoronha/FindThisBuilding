"""Public, unauthenticated resources only. Validate every redirect and actual DNS result."""

import asyncio
import ipaddress
import json
import re
import socket
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import aiohttp
from bs4 import BeautifulSoup

from .config import MAX_BYTES

AGENT = "FindThisBuilding"


def public(ip):
    addr = ipaddress.ip_address(ip.split("%")[0])
    if (
        not addr.is_global
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_loopback
        or addr.is_link_local
        or getattr(addr, "ipv4_mapped", None)
    ):
        raise ValueError("Destino privado ou reservado.")


def normalize(url):
    if len(url) > 3000 or re.search(r"[\s\\\x00-\x1f]", url):
        raise ValueError("URL inválida.")
    p = urlsplit(url)
    host = (p.hostname or "").lower().rstrip(".").encode("idna").decode()
    if (
        p.scheme not in ("http", "https")
        or not host
        or p.username is not None
        or p.port not in (None, 80, 443)
        or "." not in host
        or not re.fullmatch(r"[a-z0-9.-]+", host)
        or host.endswith((".local", ".localhost", ".internal", ".arpa"))
    ):
        raise ValueError("Use um link público HTTP ou HTTPS.")
    try:
        socket.inet_aton(host)
    except OSError:
        if host.rsplit(".", 1)[-1].isdigit():
            raise ValueError("URL inválida.")
    else:
        public(host)
    if host in ("m.instagram.com", "www.instagram.com", "instagram.com"):
        host = "www.instagram.com"
        if re.match(r"^/(p|reel|stories)/", p.path):
            return "https://" + host + p.path.rstrip("/") + "/"
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(p.query)
            if not k.startswith("utm_") and k not in ("igsh", "fbclid")
        ]
    )
    return urlunsplit((p.scheme, host, p.path or "/", query, ""))


class PublicResolver(aiohttp.resolver.ThreadedResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        answers = await super().resolve(host, port, family)
        for result in answers:
            public(result["host"])
        return answers


def urls(text):
    return list(
        dict.fromkeys(
            normalize(u.rstrip(".,;)"))
            for u in re.findall(r'https?://[^\s<>"\']+', text)
        )
    )[:12]


def platform(url):
    h = urlsplit(url).hostname or ""
    for domain, kind in {
        "instagram.com": "Instagram",
        "youtu.be": "YouTube",
        "youtube.com": "YouTube",
        "tiktok.com": "TikTok",
        "quintoandar.com.br": "QuintoAndar",
        "zapimoveis.com.br": "ZAP",
        "vivareal.com.br": "VivaReal",
        "loft.com.br": "Loft",
        "imovelweb.com.br": "Imovelweb",
        "orulo.com.br": "Órulo",
        "myside.com.br": "MySide",
        "google.com": "Google Maps",
        "google.com.br": "Google Maps",
        "maps.app.goo.gl": "Google Maps",
    }.items():
        if h == domain or h.endswith("." + domain):
            return kind
    return h


class Web:
    def __init__(self):
        self.robots = {}
        self.sem = asyncio.Semaphore(4)

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(resolver=PublicResolver(), limit_per_host=2),
            timeout=aiohttp.ClientTimeout(total=9),
            headers={"User-Agent": AGENT + "/1.0"},
            cookie_jar=aiohttp.DummyCookieJar(),
            auto_decompress=False,
            skip_auto_headers={"Accept-Encoding"},
        )
        return self

    async def __aexit__(self, *args):
        await self.session.close()

    async def permitted(self, url):
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self.robots:
            async with self.session.get(
                base + "/robots.txt", allow_redirects=False
            ) as res:
                if res.status in (404, 410):
                    self.robots[base] = None
                elif res.status == 200 and not res.headers.get("Content-Encoding"):
                    parser = RobotFileParser()
                    raw = (
                        await res.content.readexactly(res.content_length)
                        if res.content_length and res.content_length <= 500000
                        else b"".join([chunk async for chunk in bounded(res, 500000)])
                    )
                    parser.parse(raw.decode(errors="ignore").splitlines())
                    self.robots[base] = parser
                else:
                    raise ValueError("Acesso automático restrito.")
        rules = self.robots[base]
        if rules and not rules.can_fetch(AGENT, url):
            raise ValueError("Acesso automático restrito.")

    async def get(self, url):
        async with self.sem, asyncio.timeout(14):
            for _ in range(5):
                url = normalize(url)
                await self.permitted(url)
                async with self.session.get(url, allow_redirects=False) as r:
                    if r.status in (301, 302, 303, 307, 308):
                        url = urljoin(url, r.headers["Location"])
                        continue
                    if r.status != 200 or r.headers.get("Content-Encoding"):
                        raise ValueError("Fonte indisponível.")
                    cap = 3000000 if "html" in r.content_type else MAX_BYTES
                    body = b"".join([part async for part in bounded(r, cap)])
                    return url, r.content_type, body
        raise ValueError("Redirecionamentos em excesso.")


async def bounded(r, limit):
    async for data in r.content.iter_chunked(65536):
        limit -= len(data)
        if limit < 0:
            raise ValueError("Conteúdo grande demais.")
        yield data


def parse_page(url, html):
    if isinstance(html, bytes):
        try:
            html = html.decode("utf8")
        except UnicodeDecodeError:
            pass
    soup = BeautifulSoup(html, "html.parser")
    meta = {
        m.get("property", m.get("name")): m.get("content", "")[:12000]
        for m in soup.find_all("meta")
        if m.get("property") or m.get("name")
    }
    title = meta.get("og:title") or (
        soup.title.get_text(" ", strip=True) if soup.title else ""
    )
    caption = meta.get("og:description") or meta.get("description", "")
    images = []
    videos = []
    details = []

    def add(target, path):
        if isinstance(path, str) and path and not path.startswith("data:"):
            try:
                target.append(normalize(urljoin(url, path)))
            except ValueError:
                pass

    def visit(obj):
        if isinstance(obj, list):
            for item in obj:
                visit(item)
        if not isinstance(obj, dict):
            return
        for k, v in obj.items():
            if k in (
                "image",
                "photo",
                "thumbnailUrl",
                "display_url",
                "contentUrl",
                "video_url",
            ):
                for item in v if isinstance(v, list) else [v]:
                    link = item.get("url") if isinstance(item, dict) else item
                    add(
                        videos
                        if k == "video_url"
                        or "Video" in str(obj.get("@type"))
                        and k == "contentUrl"
                        else images,
                        link,
                    )
            if k in (
                "name",
                "description",
                "address",
                "identifier",
                "floorSize",
                "numberOfRooms",
                "location",
                "caption",
                "seller",
                "broker",
                "numberOfBedrooms",
                "amenityFeature",
                "headline",
                "streetAddress",
                "postalCode",
                "addressLocality",
            ) and isinstance(v, (str, int, float)):
                details.append(str(v))
            if isinstance(v, (list, dict)):
                visit(v)

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            visit(json.loads(script.get_text()))
        except (ValueError, RecursionError):
            continue
    add(images, meta.get("og:image"))
    add(videos, meta.get("og:video:secure_url") or meta.get("og:video"))
    for tag in soup.select("img,video,video source"):
        add(
            images if tag.name == "img" else videos,
            tag.get("data-src") or tag.get("src"),
        )
    for tag in soup.select("nav,footer,style,script,form,noscript"):
        tag.decompose()
    body = (soup.find("main") or soup).get_text(" ", strip=True)
    if re.search(
        r"captcha|access denied|just a moment|login • instagram|checkpoint|entrar • instagram",
        title,
        re.I,
    ):
        raise ValueError("Conteúdo restrito.")
    if platform(url) == "Instagram" and not caption and not details and not videos:
        raise ValueError("Conteúdo restrito.")
    text = "\n".join(dict.fromkeys([title, caption, *details, body]))[:48000]
    return dict(
        url=url,
        platform=platform(url),
        title=title[:300],
        caption=caption,
        text=text,
        images=list(dict.fromkeys(images)),
        videos=list(dict.fromkeys(videos)),
        hashtags=re.findall(r"#\w+", text)[:50],
        location=meta.get("place:location:latitude") or meta.get("geo.placename"),
    )


def map_text(url):
    if platform(url) != "Google Maps":
        return ""
    p = urlsplit(url)
    return (
        unquote(p.path).replace("+", " ").replace("/", " ")
        + " "
        + " ".join(
            v for k, v in parse_qsl(p.query) if k in ("q", "query", "destination", "ll")
        )
    )
