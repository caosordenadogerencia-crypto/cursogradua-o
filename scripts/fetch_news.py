#!/usr/bin/env python3
"""Coleta notícias de pós-graduação em feeds públicos (RSS/Atom) e salva em content/news/*.json.

Princípios:
- Guarda apenas título, o trecho que o próprio feed oferece e o link da matéria original, com a fonte.
  Não copia o texto completo nem imagens das matérias.
- Respeita o robots.txt ao descobrir feeds a partir de páginas.
- Fontes que falham são ignoradas; o script nunca derruba o build.
- Fotos são opcionais: com PEXELS_API_KEY, escolhe fotos do Pexels (licença gratuita) por categoria.

Uso:
  python scripts/fetch_news.py            # coleta e grava
  python scripts/fetch_news.py --dry-run  # só mostra o que seria gravado
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import socket
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEWS_DIR = ROOT / "content" / "news"
SOURCES = ROOT / "news_sources.json"
IMG_CACHE = ROOT / "content" / "news_images_cache.json"
PHOTOS_DIR = ROOT / "static" / "photos"
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
UA = f"PortalPosBot/1.0 (+{SITE.get('domain', '')}; leitor de feeds RSS)"

CATEGORY_RULES = [  # (categoria, termos); a primeira que casar vence. Termos casam como palavra inteira.
    ("editais-selecoes", ["edital", "editais", "chamada publica", "chamada aberta", "chamadas abertas", "inscricoes abertas", "abre inscricoes",
                          "abrem inscricoes", "inscricoes para", "processo seletivo", "selecao de mestrado", "selecao de doutorado", "vagas"]),
    ("bolsas-fomento", ["bolsa", "bolsas", "auxilio", "fomento", "financiamento", "cnpq", "fapesp", "faperj", "fapemig"]),
    ("politica-avaliacao", ["avaliacao quadrienal", "capes", "mec", "ministerio da educacao", "portaria", "orcamento", "politica nacional",
                            "regulamenta", "resolucao", "plano nacional de pos-graduacao"]),
    ("doutorado", ["doutorado", "doutorando", "doutorandos", "doutoranda", "pos-doutorado", "tese"]),
    ("mestrado", ["mestrado", "mestrando", "mestrandos", "mestranda", "dissertacao"]),
    ("carreira", ["carreira", "mercado de trabalho", "empregabilidade", "concurso publico", "docente", "docentes"]),
]
DEFAULT_CATEGORY = "pesquisa-ciencia"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", norm(s)).strip("-")
    return s[:70].rstrip("-")


def http_get(url: str, timeout: int = 25, accept: str = "*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.geturl()


def robots_allows(url: str) -> bool:
    try:
        p = urllib.parse.urlparse(url)
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(f"{p.scheme}://{p.netloc}/robots.txt")
        rp.read()
        return rp.can_fetch(UA, url)
    except Exception:
        return True


def discover_feeds(page_url: str):
    """Procura <link rel=alternate type=rss/atom> na página; tenta também sufixos comuns (Plone/gov.br)."""
    found = []
    if robots_allows(page_url):
        try:
            body, final = http_get(page_url, accept="text/html")
            text = body.decode("utf-8", "ignore")
            for tag in re.findall(r"<link[^>]+>", text, re.I):
                if re.search(r'rel=["\']alternate["\']', tag, re.I) and re.search(r"(rss|atom)\+xml", tag, re.I):
                    m = re.search(r'href=["\']([^"\']+)["\']', tag, re.I)
                    if m:
                        found.append(urllib.parse.urljoin(final, html.unescape(m.group(1))))
        except Exception as e:  # noqa: BLE001
            print(f"  ! não consegui abrir {page_url}: {e}")
    base = page_url.rstrip("/")
    found += [base + "/feed", base + "/RSS"]
    seen, out = set(), []
    for u in found:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def clean_text(raw: str) -> str:
    t = re.sub(r"<[^>]+>", " ", raw or "")
    t = html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"(?i)\b(leia mais|continue lendo|read more)\b.*$", "", t).strip()
    t = re.sub(r"(?i)the post .* appeared first on .*$", "", t).strip()
    return t


def truncate(t: str, n: int = 260) -> str:
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + "…"


def parse_date(s: str):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        d = None
    if d is None:
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc)


def parse_feed(data: bytes):
    root = ET.fromstring(data)
    items = []
    for el in root.iter():
        name = local(el.tag)
        if name not in ("item", "entry"):
            continue
        row = {"title": "", "link": "", "date": "", "desc": ""}
        for ch in el:
            n = local(ch.tag)
            if n == "title":
                row["title"] = clean_text("".join(ch.itertext()))
            elif n == "link":
                if ch.attrib.get("href"):
                    if ch.attrib.get("rel", "alternate") == "alternate":
                        row["link"] = ch.attrib["href"]
                elif (ch.text or "").strip():
                    row["link"] = ch.text.strip()
            elif n in ("pubDate", "published", "updated", "date") and not row["date"]:
                row["date"] = (ch.text or "").strip()
            elif n in ("description", "summary") and not row["desc"]:
                row["desc"] = "".join(ch.itertext())
        if row["title"] and row["link"]:
            items.append(row)
    return items


def has_term(t: str, term: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", t) is not None


def classify(title: str, summary: str = "", hint: str = "") -> str:
    for text in (norm(title), norm(f"{title} {summary}")):  # título tem prioridade
        for cat, terms in CATEGORY_RULES:
            if any(has_term(text, term) for term in terms):
                return cat
    return hint or DEFAULT_CATEGORY


def relevant(text: str, keywords, weak=(), accept_weak=False, negative=(), drop=()) -> bool:
    """Palavras fortes (pós-graduação, mestrado, CAPES...) sempre valem. Palavras fracas (universidade, ciência...)
    só valem em fontes marcadas com accept_weak e se o texto não tiver termos de assunto alheio (negative)."""
    t = norm(text)
    if any(has_term(t, d) for d in drop):
        return False
    if any(has_term(t, k) for k in keywords):
        return True
    if accept_weak and not any(has_term(t, n) for n in negative):
        return any(has_term(t, k) for k in weak)
    return False


def pexels_photo(category: str, seed: str, queries: dict, cache: dict, key: str):
    """Escolhe uma foto do Pexels por categoria (licença gratuita). Retorna dict ou None."""
    q = queries.get(category) or queries.get("default")
    if not q:
        return None
    entry = cache.get(category) or {}
    age_ok = entry.get("at") and (time.time() - entry["at"]) < 14 * 86400
    if not (entry.get("photos") and age_ok):
        try:
            url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
                {"query": q, "per_page": 30, "orientation": "landscape", "locale": "pt-BR"})
            req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.loads(r.read().decode("utf-8"))
            entry = {"at": time.time(), "photos": [{
                "url": p["src"]["large"], "credit": p.get("photographer", ""),
                "credit_url": p.get("photographer_url", ""), "page": p.get("url", ""),
                "alt": p.get("alt", "")} for p in data.get("photos", [])]}
            cache[category] = entry
        except Exception as e:  # noqa: BLE001
            print(f"  ! Pexels falhou ({category}): {e}")
            return None
    photos = entry.get("photos") or []
    if not photos:
        return None
    pick = photos[int(hashlib.sha1(seed.encode()).hexdigest(), 16) % len(photos)]
    return {"url": pick["url"], "credit": pick["credit"], "credit_url": pick["credit_url"],
            "page": pick["page"], "provider": "Pexels", "alt": pick.get("alt", "")}


def pixabay_photo(category: str, seed: str, queries: dict, cache: dict, key: str, download: bool = True):
    """Foto do Pixabay (licença gratuita, uso comercial, sem atribuição obrigatória). A imagem é baixada para o site
    (static/photos), porque o Pixabay não permite hotlink permanente."""
    q = queries.get(category) or queries.get("default")
    if not q:
        return None
    ck = f"pixabay:{category}"
    entry = cache.get(ck) or {}
    fresh = entry.get("at") and (time.time() - entry["at"]) < 14 * 86400
    if not (entry.get("photos") and fresh):
        try:
            url = "https://pixabay.com/api/?" + urllib.parse.urlencode({
                "key": key, "q": q, "image_type": "photo", "orientation": "horizontal", "safesearch": "true",
                "per_page": 12, "min_width": 1000, "order": "popular", "lang": "en"})
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=25) as r:
                data = json.loads(r.read().decode("utf-8"))
            entry = {"at": time.time(), "photos": [{
                "id": h["id"], "image": h["largeImageURL"], "credit": h.get("user", ""),
                "credit_url": f"https://pixabay.com/users/{h.get('user', '')}-{h.get('user_id', '')}/",
                "page": h.get("pageURL", "")} for h in data.get("hits", [])[:12]]}
            cache[ck] = entry
        except Exception as e:  # noqa: BLE001
            print(f"  ! Pixabay falhou ({category}): {e}")
            return None
    photos = entry.get("photos") or []
    if not photos:
        return None
    pick = photos[int(hashlib.sha1(seed.encode()).hexdigest(), 16) % len(photos)]
    local = PHOTOS_DIR / f"pixabay-{pick['id']}.jpg"
    if not local.exists():
        if not download:
            return None
        try:
            PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(pick["image"], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                blob = r.read(4_000_000)
            local.write_bytes(blob)
        except Exception as e:  # noqa: BLE001
            print(f"  ! download da foto falhou: {e}")
            return None
    return {"url": f"/photos/{local.name}", "credit": pick["credit"], "credit_url": pick["credit_url"],
            "page": pick["page"], "provider": "Pixabay", "alt": ""}


def photo_for(category: str, seed: str, queries: dict, cache: dict, keys: dict):
    if keys.get("pexels"):
        return pexels_photo(category, seed, queries, cache, keys["pexels"])
    if keys.get("pixabay"):
        return pixabay_photo(category, seed, queries, cache, keys["pixabay"])
    return None


def main():
    socket.setdefaulttimeout(20)  # robots.txt e feeds nunca devem travar a coleta
    started = time.time()
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sources", default=str(SOURCES))
    ap.add_argument("--reclassify", action="store_true", help="reavalia as notícias já gravadas: remove as fora do tema e reclassifica")
    args = ap.parse_args()

    cfg = json.loads(Path(args.sources).read_text(encoding="utf-8"))
    keywords = [norm(k) for k in cfg.get("keywords", [])]
    weak = [norm(k) for k in cfg.get("weak_keywords", [])]
    negative = [norm(k) for k in cfg.get("negative_keywords", [])]
    drop = [norm(k) for k in cfg.get("drop_keywords", [])]
    now = dt.datetime.now(dt.timezone.utc)
    max_age = dt.timedelta(days=cfg.get("max_age_days", 30))
    if args.reclassify:
        by_name = {x["name"]: x for x in cfg["sources"]}
        kept_n = removed_n = changed_n = 0
        for f in NEWS_DIR.glob("*.json"):
            n = json.loads(f.read_text(encoding="utf-8"))
            src = by_name.get(n["source"])
            if src is None:  # fonte removida da lista: descarta as notícias dela
                f.unlink()
                removed_n += 1
                continue
            if not relevant(f"{n['title']} {n.get('summary', '')}", keywords, weak, src.get("accept_weak", False), negative, drop):
                f.unlink()
                removed_n += 1
                continue
            cat = classify(n["title"], n.get("summary", ""), src.get("category_hint", ""))
            if cat != n["category"]:
                n["category"] = cat
                f.write_text(json.dumps(n, ensure_ascii=False, indent=2), encoding="utf-8")
                changed_n += 1
            kept_n += 1
        print(f"Reavaliação: {kept_n} mantidas ({changed_n} reclassificadas), {removed_n} removidas por fugir do tema")
        return 0
    NEWS_DIR.mkdir(parents=True, exist_ok=True)

    existing = {}
    for f in NEWS_DIR.glob("*.json"):
        try:
            n = json.loads(f.read_text(encoding="utf-8"))
            existing[n["id"]] = (f, n)
        except Exception:
            pass
    seen_titles = {norm(n["title"]) for _, n in existing.values()}

    new_items, report = [], []

    def load_source(src):
        if src.get("feed"):
            feeds = src["feed"] if isinstance(src["feed"], list) else [src["feed"]]
        else:
            feeds = discover_feeds(src["page"])
        for fu in feeds:
            try:
                data, _ = http_get(fu, accept="application/rss+xml, application/atom+xml, application/xml, text/xml")
                found = parse_feed(data)
                if found:
                    return found, fu
            except Exception as e:  # noqa: BLE001
                print(f"  - {src['name']}: {fu} -> {type(e).__name__}: {str(e)[:70]}")
        return [], None

    with ThreadPoolExecutor(max_workers=6) as pool:
        loaded = list(pool.map(load_source, cfg["sources"]))

    for src, (items, used) in zip(cfg["sources"], loaded):
        name = src["name"]
        if not items:
            report.append(f"{name}: SEM FEED UTILIZÁVEL")
            continue
        kept = 0
        for it in items:
            published = parse_date(it["date"]) or now
            if now - published > max_age:
                continue
            url = it["link"].strip()
            nid = hashlib.sha1(url.encode()).hexdigest()[:12]
            if nid in existing or norm(it["title"]) in seen_titles:
                continue
            summary = "" if src.get("title_only") else truncate(clean_text(it["desc"]))
            blob = f"{it['title']} {summary}"
            if src.get("filter", True) and not relevant(blob, keywords, weak, src.get("accept_weak", False), negative, drop):
                continue
            if kept >= src.get("max_per_run", 25):
                break
            category = classify(it["title"], summary, src.get("category_hint", ""))
            new_items.append({
                "id": nid, "slug": f"{slugify(it['title'])}-{nid[:6]}", "title": it["title"], "url": url,
                "source": name, "published": published.isoformat(), "fetched": now.isoformat(),
                "category": category, "summary": summary, "image": None,
                "license": src.get("license", "")})
            seen_titles.add(norm(it["title"]))
            kept += 1
        report.append(f"{name}: {len(items)} itens no feed ({used}) -> {kept} novos relevantes")

    new_items.sort(key=lambda n: n["published"], reverse=True)
    new_items = new_items[: cfg.get("max_new_per_run", 60)]

    keys = {"pexels": os.environ.get("PEXELS_API_KEY", "").strip(), "pixabay": os.environ.get("PIXABAY_API_KEY", "").strip()}
    backfilled = 0
    if keys["pexels"] or keys["pixabay"]:
        queries = SITE.get("news_image_queries", {})
        cache = json.loads(IMG_CACHE.read_text(encoding="utf-8")) if IMG_CACHE.exists() else {}
        for n in new_items:
            n["image"] = photo_for(n["category"], n["id"], queries, cache, keys)
        # notícias já gravadas que ainda não têm foto (por exemplo, coletadas antes de a chave existir)
        for f in sorted(NEWS_DIR.glob("*.json"), reverse=True):
            if backfilled >= 80:
                break
            try:
                n = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if n.get("image"):
                continue
            photo = photo_for(n.get("category", ""), n["id"], queries, cache, keys)
            if photo and not args.dry_run:
                n["image"] = photo
                f.write_text(json.dumps(n, ensure_ascii=False, indent=2), encoding="utf-8")
                backfilled += 1
        if not args.dry_run:
            IMG_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        print(f"Fotos: {backfilled} notícias antigas receberam foto")
    else:
        print("Sem chave de fotos (PEXELS_API_KEY ou PIXABAY_API_KEY): as notícias usam as capas geradas pelo site.")

    print("\n".join(report))
    print(f"Total de notícias novas: {len(new_items)}")
    if args.dry_run:
        for n in new_items[:15]:
            print(f"  [{n['category']}] {n['source']}: {n['title'][:90]}")
        return 0

    for n in new_items:
        (NEWS_DIR / f"{n['published'][:10]}-{n['id']}.json").write_text(
            json.dumps(n, ensure_ascii=False, indent=2), encoding="utf-8")

    # Remove notícias antigas
    keep = dt.timedelta(days=cfg.get("keep_days", 150))
    removed = 0
    for f in NEWS_DIR.glob("*.json"):
        try:
            n = json.loads(f.read_text(encoding="utf-8"))
            if now - dt.datetime.fromisoformat(n["published"]) > keep:
                f.unlink()
                removed += 1
        except Exception:
            pass
    if removed:
        print(f"Removidas por idade: {removed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
