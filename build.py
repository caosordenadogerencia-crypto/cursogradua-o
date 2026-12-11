#!/usr/bin/env python3
"""Gerador de site estático (afiliados, SEO e GEO) — Proficiência na Pós.

Uso:
  python build.py            # publica só artigos com status=published e data <= hoje
  python build.py --preview  # inclui todos os artigos (rascunhos também), para revisão local

Dependências: pip install markdown pyyaml
"""
import argparse
import hashlib
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

import markdown
import yaml

ROOT = Path(__file__).parent
CONTENT = ROOT / "content" / "articles"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static"
OUT = ROOT / "public"

SHORTCODE = re.compile(r"\[\[produto:([a-z0-9_]+)\|([^\]]+)\]\]")


CLUSTER_EMOJI = {
    "guia": "📘", "estrategia": "🎯", "plano": "🗓️", "edital": "📋", "certificado": "🎓",
    "linguas": "🌎", "cursos": "💡", "area": "🧭", "tecnicas": "🔤", "pos_prova": "🔁",
}
CLUSTER_HUE = {
    "guia": 225, "estrategia": 160, "plano": 270, "edital": 28, "certificado": 335,
    "linguas": 190, "cursos": 42, "area": 100, "tecnicas": 295, "pos_prova": 12,
}

HERO_SVG = """<svg viewBox="0 0 320 260" role="img" aria-label="Ilustração de uma prova com um visto" class="hero-svg">
<rect x="34" y="22" width="196" height="216" rx="18" class="svg-paper"/>
<rect x="58" y="52" width="104" height="12" rx="6" class="svg-title"/>
<rect x="58" y="82" width="148" height="8" rx="4" class="svg-line"/>
<rect x="58" y="102" width="132" height="8" rx="4" class="svg-line"/>
<rect x="58" y="122" width="148" height="8" rx="4" class="svg-line"/>
<rect x="58" y="142" width="96" height="8" rx="4" class="svg-line"/>
<rect x="58" y="172" width="70" height="24" rx="12" class="svg-pill"/>
<circle cx="236" cy="176" r="46" class="svg-badge"/>
<path d="M213 176l16 17 30-36" class="svg-check" fill="none" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="268" cy="52" r="10" class="svg-dot1"/><circle cx="288" cy="86" r="6" class="svg-dot2"/><circle cx="22" cy="196" r="7" class="svg-dot2"/>
</svg>"""


def chip(site: dict, cluster: str) -> str:
    name = site["clusters"].get(cluster, "")
    if not name:
        return ""
    return f'<span class="kicker" style="--h:{CLUSTER_HUE.get(cluster, 225)}">{html.escape(name)}</span>'


def post_card(a: dict, site: dict) -> str:
    return (f'<a class="post-card" href="/{a["slug"]}/">{chip(site, a.get("cluster", ""))}'
            f'<span class="post-card-title">{html.escape(a["title"])}</span>'
            f'<span class="post-card-desc">{html.escape(a["description"])}</span>'
            f'<span class="post-card-meta">{reading_minutes(a["body"])} min de leitura →</span></a>')


def build_toc(md, has_faq: bool) -> str:
    entries = [(t["id"], html.unescape(t["name"])) for t in getattr(md, "toc_tokens", []) if t["level"] == 2]
    if has_faq:
        entries.append(("faq", "Perguntas frequentes"))
    if len(entries) < 3:
        return ""
    li = "".join(f'<li><a href="#{i}">{html.escape(n)}</a></li>' for i, n in entries)
    return f'<nav class="toc" aria-label="Neste artigo"><p class="toc-title">Neste artigo</p><ol>{li}</ol></nav>'


def related_posts(a: dict, live: list, n: int = 3) -> list:
    def score(x):
        same_cluster = 2 if x.get("cluster") == a.get("cluster") else 0
        same_product = 1 if (a.get("cta") and (x.get("cta") or {}).get("produto") == a["cta"].get("produto")) else 0
        return same_cluster + same_product
    pool = [x for x in live if x["slug"] != a["slug"]]
    pool.sort(key=lambda x: (-score(x), x["date"]))
    return pool[:n]


MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
BRT = dt.timezone(dt.timedelta(hours=-3))
NEWS_DIR = ROOT / "content" / "news"


def fmt_date(d) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def today_label(d) -> str:
    return f"{DIAS[d.weekday()].capitalize()}, {fmt_date(d)}"


def ago(d: dt.datetime, now: dt.datetime) -> str:
    secs = (now - d).total_seconds()
    if secs < 3600:
        return "agora há pouco"
    if secs < 86400:
        return f"há {int(secs // 3600)} h"
    days = int(secs // 86400)
    if days == 1:
        return "ontem"
    if days < 7:
        return f"há {days} dias"
    return d.astimezone(BRT).strftime("%d/%m/%Y")


def _norm(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def seo_ov(slug: str, title: str, desc: str):
    """Aplica título e descrição aprovados pelo gerente (content/seo_overrides.json). Só afeta <title> e meta description."""
    try:
        ov = json.loads((ROOT / "content" / "seo_overrides.json").read_text(encoding="utf-8")).get(slug, {})
    except Exception:  # noqa: BLE001
        return title, desc
    if ov.get("status") == "aprovado" and 10 <= len(ov.get("title", "")) <= 60 and 110 <= len(ov.get("description", "")) <= 155:
        return ov["title"], ov["description"]
    return title, desc


def load_news(now: dt.datetime) -> list:
    items = []
    try:  # ignora notícias de fontes removidas da lista e itens com termos de descarte
        cfg = json.loads((ROOT / "news_sources.json").read_text(encoding="utf-8"))
        allowed = {x["name"] for x in cfg.get("sources", [])}
        drop = [_norm(x) for x in cfg.get("drop_keywords", [])]
    except Exception:
        allowed, drop = set(), []
    if NEWS_DIR.exists():
        for f in NEWS_DIR.glob("*.json"):
            try:
                n = json.loads(f.read_text(encoding="utf-8"))
                n["dt"] = dt.datetime.fromisoformat(n["published"])
                if n["dt"].tzinfo is None:
                    n["dt"] = n["dt"].replace(tzinfo=dt.timezone.utc)
            except Exception:
                continue
            if n["dt"] > now + dt.timedelta(days=1):
                continue
            if n.get("enrich_v") != 3:  # textos de versões antigas do enriquecimento não vão ao ar
                n.pop("body", None)
                n.pop("bridge_lead", None)
            if allowed and n.get("source") not in allowed:
                continue
            if any(d in _norm(n.get("title", "") + " " + n.get("summary", "")) for d in drop):
                continue
            items.append(n)
    items.sort(key=lambda n: n["dt"], reverse=True)
    return items


def cover_svg(seed: str, hue: int) -> str:
    """Capa editorial gerada (SVG 640x360): degradê duotom + padrão geométrico determinado pelo texto da notícia."""
    import math
    h = hashlib.sha256(seed.encode()).digest()
    r = lambda i, lo, hi: lo + (h[i % 32] / 255.0) * (hi - lo)
    h2 = (hue + int(r(0, 18, 48))) % 360
    kind = h[1] % 5
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="640" height="360">'
           f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl({hue} 50% 18%)"/>'
           f'<stop offset="1" stop-color="hsl({h2} 56% 34%)"/></linearGradient></defs><rect width="640" height="360" fill="url(#g)"/>']
    if kind == 0:  # círculos sobrepostos
        for i in range(4):
            out.append(f'<circle cx="{r(2 + i * 3, 0, 640):.0f}" cy="{r(3 + i * 3, 0, 360):.0f}" r="{r(4 + i * 3, 70, 190):.0f}" '
                       f'fill="#fff" fill-opacity="{r(5 + i * 3, .05, .15):.2f}"/>')
    elif kind == 1:  # anéis concêntricos
        cx, cy = r(2, 380, 700), r(3, -40, 200)
        for k in range(1, 10):
            out.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{k * 40}" fill="none" stroke="#fff" stroke-opacity="{max(.04, .24 - k * .02):.2f}" stroke-width="2"/>')
    elif kind == 2:  # grade de pontos com faixa diagonal
        a = r(2, -0.6, 0.6)
        for gx in range(20, 640, 30):
            for gy in range(16, 360, 30):
                d = abs((gy - 180) - (gx - 320) * a) / 180.0
                op = max(0.04, 0.5 - d * 0.55)
                out.append(f'<circle cx="{gx}" cy="{gy}" r="2.4" fill="#fff" fill-opacity="{op:.2f}"/>')
    elif kind == 3:  # ondas
        for k in range(6):
            y0 = 90 + k * 42
            amp, per, ph = r(2 + k, 12, 34), r(8 + k, 60, 120), r(14 + k, 0, 6.28)
            pts = " ".join(f"{x},{y0 + amp * math.sin(x / per + ph):.1f}" for x in range(0, 661, 20))
            out.append(f'<polyline points="{pts}" fill="none" stroke="#fff" stroke-opacity="{.26 - k * .03:.2f}" stroke-width="2.5"/>')
    else:  # blocos arredondados
        for i in range(5):
            out.append(f'<rect x="{r(2 + i * 3, 20, 520):.0f}" y="{r(3 + i * 3, -20, 260):.0f}" width="{r(4 + i * 3, 90, 220):.0f}" height="{r(5 + i * 3, 90, 220):.0f}" '
                       f'rx="26" fill="#fff" fill-opacity="{r(6 + i * 2, .05, .14):.2f}" transform="rotate({r(7 + i, -25, 25):.0f} 320 180)"/>')
    out.append('<rect x="28" y="318" width="64" height="5" fill="hsl(40 82% 60%)"/></svg>')
    return "".join(out)


def load_site():
    return json.loads((ROOT / "site.json").read_text(encoding="utf-8"))


def render(tpl: str, ctx: dict) -> str:
    """Substituição simples de {{chave}} (valores já são HTML seguro quando necessário)."""
    def sub(m):
        return str(ctx.get(m.group(1), ""))
    return re.sub(r"\{\{\s*([a-z_]+)\s*\}\}", sub, tpl)


def parse_article(path: Path):
    raw = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        raise ValueError(f"{path.name}: front matter ausente")
    meta = yaml.safe_load(m.group(1))
    meta["body"] = m.group(2).strip()
    meta["slug"] = meta.get("slug") or path.stem
    d = meta.get("date")
    meta["date"] = d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d))
    return meta


BLOCK = re.compile(r"\[\[se-produto:([a-z0-9_]+)\]\](.*?)\[\[/se-produto\]\]", re.S)


def apply_shortcodes(body: str, site: dict, warnings: list, slug: str) -> str:
    # Bloco condicional: só aparece se o produto tiver link de afiliado configurado
    def block(m):
        prod = site["products"].get(m.group(1), {})
        if prod.get("url", "").strip():
            return m.group(2)
        warnings.append(f"{slug}: bloco de indicação '{m.group(1)}' omitido (sem link de afiliado)")
        return ""
    body = BLOCK.sub(block, body)

    def sub(m):
        key, label = m.group(1), m.group(2)
        prod = site["products"].get(key)
        if not prod:
            warnings.append(f"{slug}: produto '{key}' não existe em site.json")
            return label
        url = prod.get("url", "").strip()
        if not url:
            warnings.append(f"{slug}: produto '{key}' sem link de afiliado (link omitido)")
            return label
        return (f'<a href="{html.escape(url)}" rel="sponsored nofollow noopener" '
                f'target="_blank" data-product="{key}" data-dest="produto">{label}</a>')
    return SHORTCODE.sub(sub, body)


def reading_minutes(text: str) -> int:
    return max(1, round(len(re.findall(r"\w+", text)) / 200))


def jsonld(obj: dict) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False) + "</script>"


def build_cta(a: dict, site: dict, where: str, warnings: list) -> str:
    """Caixa com botão para a página do produto ou de vendas, definida em `cta:` no front matter.
    where: 'topo' ou 'fim'. Só aparece se o produto tiver o link configurado."""
    cta = a.get("cta")
    if not cta:
        return ""
    pos_raw = str(cta.get("posicao", "fim"))
    pos = set(pos_raw.replace("ambos", "topo+fim").split("+"))
    if where not in pos:
        return ""
    key = cta.get("produto", "")
    prod = site["products"].get(key)
    if not prod:
        warnings.append(f"{a['slug']}: CTA com produto '{key}' inexistente")
        return ""
    dest = cta.get("destino", "produto")
    url = (prod.get("sales_url") if dest == "vendas" else prod.get("url")) or prod.get("url", "")
    url = (url or "").strip()
    if not url:
        warnings.append(f"{a['slug']}: CTA omitido (produto '{key}' sem link de afiliado)")
        return ""
    label = cta.get("texto") or ("Ver conteúdo, preço e garantia" if dest == "vendas" else "Ver a página do curso")
    title = html.escape(prod.get("cta_title", prod.get("name", "")))
    text = html.escape(prod.get("cta_text", ""))
    cls = "cta-box cta-" + where
    return (f'<aside class="{cls}"><p class="cta-title">{title}</p>'
            + (f'<p>{text}</p>' if text else "")
            + f'<p><a class="btn" href="{html.escape(url)}" rel="sponsored nofollow noopener" target="_blank" '
              f'data-product="{html.escape(key)}" data-dest="{html.escape(dest)}">{html.escape(label)}</a></p>'
            + "<p class='fine'>Cada programa de pós-graduação decide o que aceita: confirme com a sua coordenação. "
              "Este é um link de parceria: podemos receber uma comissão se você contratar, sem custo extra para você.</p></aside>")


def ad_banner(site: dict, slot: str, kind: str) -> str:
    """Espaço de anunciante (banner largo ou quadrado). Hoje preenchido com os links de afiliado."""
    sl = (site.get("ad_slots") or {}).get(slot)
    if not sl:
        return ""
    prod = site["products"].get(sl.get("produto", ""), {})
    dest = sl.get("destino", "produto")
    url = ((prod.get("sales_url") if dest == "vendas" else prod.get("url")) or prod.get("url", "")).strip()
    if not url:
        return ""
    e = html.escape
    img = "espanhol" if "espanhol" in sl.get("produto", "") else "ingles"
    ext = "jpg" if (STATIC / "ads" / f"{img}.jpg").exists() else "svg"
    return (f'<aside class="ad ad-{kind}" aria-label="Publicidade"><span class="ad-label">Publicidade</span>'
            f'<img class="ad-img" src="/ads/{img}.{ext}" alt="" width="600" height="400" loading="lazy">'
            f'<div class="ad-body"><span class="ad-eyebrow">{e(sl.get("eyebrow", ""))}</span><strong class="ad-title">{e(sl.get("title", ""))}</strong>'
            f'<span class="ad-text">{e(sl.get("text", ""))}</span>'
            f'<a class="ad-btn" href="{e(url)}" rel="sponsored nofollow noopener" target="_blank" '
            f'data-product="{e(sl.get("produto", ""))}" data-dest="{e(dest)}">{e(sl.get("button", "Saiba mais"))}</a></div></aside>')


def email_form(site: dict) -> str:
    action = (site.get("email_form_action") or "").strip()
    # Sem provedor de e-mail configurado, não exibe o formulário (evita captar e-mails sem destino)
    if not action or "SEU-USUARIO" in action:
        return ""
    lm = site["lead_magnet"]
    return f"""<form class="optin" action="{html.escape(site['email_form_action'])}" method="post" target="_blank">
  <h3>{html.escape(lm['title'])}</h3>
  <p>{html.escape(lm['description'])}</p>
  <label for="email-optin">Seu melhor e-mail</label>
  <input type="email" name="email" id="email-optin" required autocomplete="email" placeholder="voce@email.com">
  <button type="submit">Quero receber</button>
  <p class="fine">Sem spam. Você pode cancelar quando quiser. Veja a <a href="/privacidade/">política de privacidade</a>.</p>
</form>"""


def build(preview: bool):
    site = load_site()
    # BUILD_DATE=AAAA-MM-DD permite simular uma data (testar o agendamento)
    today = dt.date.fromisoformat(os.environ["BUILD_DATE"]) if os.environ.get("BUILD_DATE") else dt.date.today()
    warnings = []

    articles = []
    for p in sorted(CONTENT.glob("*.md")):
        a = parse_article(p)
        live = a.get("status") == "published" and a["date"] <= today
        if live or preview:
            a["is_live"] = live
            articles.append(a)
    articles.sort(key=lambda a: a["date"], reverse=True)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    if STATIC.exists():
        shutil.copytree(STATIC, OUT, dirs_exist_ok=True)

    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    base_path = site.get("base_path", "").strip().rstrip("/")
    if base_path and not base_path.startswith("/"):
        base_path = "/" + base_path
    # todas as URLs absolutas (canonical, sitemap, schema, rss) já incluem a subpasta
    domain = site["domain"].rstrip("/") + base_path

    # Search Console (meta de verificação) e GA4 (carregado só após consentimento)
    gsc = (site.get("gsc_verification") or "").strip()
    ga_id = (site.get("ga4_measurement_id") or "").strip()
    head_extra = f'<meta name="google-site-verification" content="{html.escape(gsc)}">' if gsc else ""
    body_end = (f'<script>window.GA_ID="{html.escape(ga_id)}";</script>'
                '<script src="/analytics.js" defer></script>') if ga_id else ""

    def prefix_links(h: str) -> str:
        """Prefixa links internos (href/src começando com '/') com a subpasta, se houver."""
        if not base_path:
            return h
        return re.sub(r"""(href|src)=(["'])/(?!/)""", lambda m: f"{m.group(1)}={m.group(2)}{base_path}/", h)

    # --- notícias (portal) ---
    cats = site.get("news_categories", [])
    cat_by = {c["slug"]: c for c in cats}
    default_cat = {"slug": "pesquisa-ciencia", "name": "Pesquisa e ciência", "emoji": "🔬", "hue": 160, "desc": ""}
    now_utc = dt.datetime.now(dt.timezone.utc)
    news = load_news(now_utc)
    for n in news:
        n["cat"] = cat_by.get(n.get("category"), default_cat)
    cats_live = [c for c in cats if any(n.get("category") == c["slug"] for n in news)] or cats
    providers = sorted({(n.get("image") or {}).get("provider") for n in news if (n.get("image") or {}).get("provider")})
    links = {"Pexels": "https://www.pexels.com", "Pixabay": "https://pixabay.com"}
    photo_credit = ('<p class="fine">Fotos das notícias por ' + " e ".join(
        f'<a href="{links.get(x, "#")}" target="_blank" rel="noopener nofollow">{html.escape(x)}</a>' for x in providers)
        + ', com crédito aos fotógrafos nas páginas.</p>') if providers else ""
    nav_html = "".join(f'<a href="/noticias/{c["slug"]}/">{html.escape(c["name"])}</a>' for c in cats_live[:6]) \
        + '<a href="/guias/" class="nav-strong">Guias</a><a href="/sobre/">Sobre</a>'
    indexable_mode = site.get("news_indexable", "auto")

    def news_indexable(n) -> bool:
        if indexable_mode is True or indexable_mode == "true":
            return True
        if indexable_mode is False or indexable_mode == "false":
            return False
        # Qualidade antes de quantidade: só entra no Google a notícia útil (editais, bolsas, regras) com texto suficiente
        if n.get("category") not in ("editais-selecoes", "bolsas-fomento", "mestrado", "doutorado", "politica-avaliacao"):
            return False
        low = re.compile(r"em[eé]rit|homenag|solene|cerim[oô]nia|honoris|men[cç][aã]o honrosa|premi|concurso|feira|lan[cç]a s[eé]rie|evento|encontro", re.I)
        if low.search(n.get("title", "")):
            return False
        txt = " ".join(n.get("body") or []) or n.get("summary", "")
        return len(txt) >= 120

    def cat_chip(c) -> str:
        return f'<span class="kicker" style="--h:{c["hue"]}">{html.escape(c["name"])}</span>'

    (OUT / "covers").mkdir(parents=True, exist_ok=True)

    def cover(n, caption=False) -> str:
        c = n["cat"]
        img = n.get("image")
        if img and img.get("url"):
            cap = ""
            if caption and img.get("credit"):
                cap = (f'<figcaption>Foto: <a href="{html.escape(img.get("credit_url") or img.get("page") or "#")}" '
                       f'rel="nofollow noopener" target="_blank">{html.escape(img["credit"])}</a> / {html.escape(img.get("provider", ""))}</figcaption>')
            return (f'<figure class="cover"><img src="{html.escape(img["url"])}" alt="{html.escape(img.get("alt") or n["title"])}" '
                    f'loading="lazy" decoding="async" width="640" height="360">{cap}</figure>')
        f_ = OUT / "covers" / f"{n['slug']}.svg"
        if not f_.exists():
            f_.write_text(cover_svg(n["slug"], c["hue"]), encoding="utf-8")
        return (f'<figure class="cover"><img src="/covers/{n["slug"]}.svg" alt="" loading="lazy" decoding="async" width="640" height="360"></figure>')

    def abs_url(u: str) -> str:
        return (site["domain"].rstrip("/") + base_path + u) if u.startswith("/") else u

    def story_card(n) -> str:
        return (f'<a class="story-card" href="/noticias/{n["slug"]}/">{cover(n)}<div class="story-body">{cat_chip(n["cat"])}'
                f'<h3>{html.escape(n["title"])}</h3><p class="story-meta">{html.escape(n["source"])} · {ago(n["dt"], now_utc)}</p></div></a>')

    def feature_card(n) -> str:
        ex = f'<p class="feature-excerpt">{html.escape(n["summary"])}</p>' if n.get("summary") else ""
        return (f'<a class="feature-card" href="/noticias/{n["slug"]}/">{cover(n)}<div class="feature-body">{cat_chip(n["cat"])}'
                f'<h2>{html.escape(n["title"])}</h2>{ex}<p class="story-meta">{html.escape(n["source"])} · {ago(n["dt"], now_utc)}</p></div></a>')

    def side_story(n) -> str:
        return (f'<a class="side-story" href="/noticias/{n["slug"]}/"><div class="side-text">{cat_chip(n["cat"])}'
                f'<span class="row-title">{html.escape(n["title"])}</span>'
                f'<span class="story-meta">{html.escape(n["source"])} · {ago(n["dt"], now_utc)}</span></div>{cover(n)}</a>')

    def story_row(n) -> str:
        return (f'<a class="story-row" href="/noticias/{n["slug"]}/">{cat_chip(n["cat"])}<span class="row-title">{html.escape(n["title"])}</span>'
                f'<span class="story-meta">{html.escape(n["source"])} · {ago(n["dt"], now_utc)}</span></a>')

    def list_row(n) -> str:
        return (f'<a class="list-row" href="/noticias/{n["slug"]}/"><span class="row-when">{ago(n["dt"], now_utc)}</span>'
                f'<div>{cat_chip(n["cat"])}<span class="row-title">{html.escape(n["title"])}</span>'
                f'<span class="story-meta">{html.escape(n["source"])}</span></div></a>')

    md = markdown.Markdown(extensions=["extra", "toc", "sane_lists", "admonition"],
                           extension_configs={"toc": {"toc_depth": "2-2", "permalink": False}})

    def page(path: str, title: str, desc: str, content: str, schema: str = "", noindex=False, plain=False):
        url = f"{domain}{path}"
        if plain:
            content = f'<div class="post plain">{content}</div>'
        html_out = render(base, {
            "lang": site["lang"],
            "title": html.escape(title),
            "description": html.escape(desc),
            "canonical": url,
            "site_name": html.escape(site["name"]),
            "tagline": html.escape(site["tagline"]),
            "robots": "noindex,follow" if noindex else "index,follow,max-image-preview:large",
            "schema": schema,
            "content": content,
            "year": today.year,
            "footer_note": html.escape(site["disclaimer"]),
            "head_extra": head_extra,
            "body_end": body_end,
            "nav": nav_html,
            "photo_credit": photo_credit,
            "affiliate_note": html.escape(site.get("affiliate_note", "")),
            "tagline_short": html.escape(site.get("tagline_short", "Notícias de pós-graduação, mestrado e doutorado")),
            "today_label": today_label(today),
        })
        html_out = prefix_links(html_out)
        target = OUT / path.strip("/") / "index.html" if path != "/" else OUT / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_out, encoding="utf-8")

    # --- artigos ---
    live_articles = sorted([a for a in articles if a["is_live"]], key=lambda a: a["date"], reverse=True)
    live_by_slug = {a["slug"]: a for a in live_articles}
    built_slugs = {a["slug"] for a in articles}
    all_article_slugs = {p_.stem for p_ in CONTENT.glob("*.md")}

    for a in articles:
        md.reset()
        body = apply_shortcodes(a["body"], site, warnings, a["slug"])
        body_html = md.convert(body)
        body_html = body_html.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")
        # links para guias ainda não publicados viram texto simples (voltam a ser link quando o guia sair)
        def _unwrap(m):
            slug = m.group(1)
            return m.group(0) if (slug in built_slugs or slug not in all_article_slugs) else m.group(2)
        body_html = re.sub(r'<a href="/([a-z0-9-]+)/">(.*?)</a>', _unwrap, body_html, flags=re.S)
        url = f"{domain}/{a['slug']}/"
        cluster = a.get("cluster", "")
        cluster_name = site["clusters"].get(cluster, "")

        faq_html, faq_ld = "", None
        if a.get("faq"):
            items = "".join(
                f"<details><summary>{html.escape(q['q'])}</summary><p>{html.escape(q['a'])}</p></details>"
                for q in a["faq"])
            faq_html = f"<section class='faq' id='faq'><h2>Perguntas frequentes</h2>{items}</section>"
            faq_ld = {"@context": "https://schema.org", "@type": "FAQPage",
                      "mainEntity": [{"@type": "Question", "name": q["q"],
                                      "acceptedAnswer": {"@type": "Answer", "text": q["a"]}}
                                     for q in a["faq"]]}

        article_ld = {
            "@context": "https://schema.org", "@type": "Article",
            "headline": a["title"], "description": a["description"],
            "datePublished": a["date"].isoformat(),
            "dateModified": str(a.get("updated", a["date"])),
            "author": {"@type": "Organization", "name": site["author"]},
            "publisher": {"@type": "Organization", "name": site["name"]},
            "mainEntityOfPage": url, "inLanguage": site["lang"],
        }
        crumbs_ld = {
            "@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Início", "item": domain + "/"},
                {"@type": "ListItem", "position": 2, "name": "Guias", "item": domain + "/guias/"},
                {"@type": "ListItem", "position": 3, "name": a["title"], "item": url}]}
        schema = jsonld(article_ld) + jsonld(crumbs_ld) + (jsonld(faq_ld) if faq_ld else "")

        upd = a.get("updated", a["date"])
        if not hasattr(upd, "strftime"):
            upd = dt.date.fromisoformat(str(upd))
        resumo = ""
        if a.get("resumo"):
            resumo = ("<aside class='tldr'><span class='tldr-icon' aria-hidden='true'>⚡</span><div>"
                      "<p class='tldr-title'>Resposta rápida</p><p>" + html.escape(a["resumo"]) + "</p></div></aside>")
        draft_banner = "" if a["is_live"] else "<p class='draft'>RASCUNHO — não publicado</p>"
        disclosure = ""
        legal = f"<p class='fine legal'>{html.escape(site['disclaimer'])}</p>"
        cta_mid = build_cta(a, site, "meio", warnings)
        if cta_mid:
            parts = re.split(r"(?=<h2)", body_html)
            if len(parts) >= 4:
                body_html = "".join(parts[:3]) + cta_mid + "".join(parts[3:])
            else:
                body_html = body_html + cta_mid  # texto curto: o CTA do meio fica no fim do corpo
        cta_top = build_cta(a, site, "topo", warnings)
        cta_end = build_cta(a, site, "fim", warnings)
        toc = build_toc(md, bool(a.get("faq")))

        rel = related_posts(a, live_articles)
        related_html = ""
        if rel:
            related_html = ("<section class='related'><h2>Leia também</h2><div class='card-grid'>"
                            + "".join(post_card(r, site) for r in rel) + "</div></section>")

        content = f"""{draft_banner}<article class="post">
<nav class="crumbs"><a href="/">Início</a> <span>›</span> <a href="/guias/">Guias</a> <span>›</span> {html.escape(cluster_name)}</nav>
<header class="post-head">
{chip(site, cluster)}
<h1>{html.escape(a['title'])}</h1>
<p class="meta">Atualizado em {upd.strftime('%d/%m/%Y')} · {reading_minutes(a['body'])} min de leitura</p>
</header>
{resumo}
{toc}
{cta_top}
<div class="prose">
{body_html}
</div>
{cta_end}
{faq_html}
{disclosure}
{email_form(site)}
{legal}
</article>
{related_html}"""
        _t, _d = seo_ov(a["slug"], a.get("seo_title") or a["title"], a["description"])
        page(f"/{a['slug']}/", _t, _d, content, schema,
             noindex=not a["is_live"])

    # --- home ---
    home_ld = jsonld({"@context": "https://schema.org", "@type": "WebSite",
                      "name": site["name"], "url": domain + "/",
                      "inLanguage": site["lang"]})

    def live_links(entries):
        return [(e, live_by_slug[e["slug"]]) for e in entries if e["slug"] in live_by_slug]

    first_slug = next((s_ for s_ in site.get("home_start", []) if s_ in live_by_slug), None)
    first_href = f"/{first_slug}/" if first_slug else "/guias/"

    paths = live_links(site.get("home_paths", []))[:6]
    paths_html = ""
    if paths:
        paths_html = ("<section class='home-sec'><h2>Qual é a sua situação?</h2><div class='card-grid'>"
                      + "".join(f"<a class='path-card' href='/{e['slug']}/'><span class='path-emoji' aria-hidden='true'>"
                                f"{e['emoji']}</span><span class='path-title'>{html.escape(e['title'])}</span>"
                                f"<span class='path-text'>{html.escape(e['text'])}</span></a>" for e, _ in paths)
                      + "</div></section>")

    start = [live_by_slug[x] for x in site.get("home_start", []) if x in live_by_slug]
    start_html = ""
    if start:
        start_html = ("<section class='home-sec'><h2>Comece por aqui</h2><div class='card-grid'>"
                      + "".join(post_card(a, site) for a in start) + "</div></section>")

    recent = [a for a in live_articles if a["slug"] not in {s_["slug"] for s_ in start}][:6]
    recent_html = ""
    if recent:
        recent_html = ("<section class='home-sec'><h2>Guias mais recentes</h2><div class='card-grid'>"
                       + "".join(post_card(a, site) for a in recent)
                       + "</div><p class='more'><a href='/guias/'>Ver todos os guias →</a></p></section>")
    empty_html = ""
    if not live_articles:
        empty_html = ("<section class='home-sec soon'><h2>Os primeiros guias estão chegando</h2>"
                      "<p>Estamos publicando dois guias por semana, às segundas e quintas. "
                      "Volte em breve ou assine o <a href='/rss.xml'>feed RSS</a>.</p></section>")

    home_guides = f"""<section class="hero">
<div class="hero-text">
<p class="eyebrow">Mestrado e doutorado</p>
<h1>Prova de proficiência, sem drama</h1>
<p class="lead">Guias diretos para entender como a prova funciona, estudar com método e confirmar o que o <strong>seu</strong> programa aceita.</p>
<p class="hero-actions"><a class="btn" href="{first_href}">Começar pelo guia da prova</a> <a class="btn btn-ghost" href="/guias/">Ver todos os guias</a></p>
</div>
<div class="hero-art" aria-hidden="true">{HERO_SVG}</div>
</section>
{paths_html}{start_html}{recent_html}{empty_html}
<section class="home-sec trust">
<h2>Como a gente trabalha</h2>
<ul class="trust-list">
<li><span aria-hidden="true">🔎</span><div><strong>Regra do seu programa vem primeiro.</strong> Formato, prazo e certificados mudam de curso para curso. Aqui você aprende a conferir.</div></li>
<li><span aria-hidden="true">🤝</span><div><strong>Sem promessa de aprovação.</strong> Nada de "aprovado garantido". Ensinamos método, não milagre.</div></li>
<li><span aria-hidden="true">🏷️</span><div><strong>Fontes sempre citadas.</strong> Cada notícia leva à matéria original, e os botões de produtos aparecem identificados como publicidade. <a href="/politica-editorial/">Política editorial</a>.</div></li>
</ul>
</section>
{email_form(site)}"""
    # ---- home em formato de portal de notícias (se houver notícias) ----
    guides_band = ""
    band_slugs = [x for x in site.get("news_guides_default", []) if x in live_by_slug][:3]
    if band_slugs:
        items_ = "".join(
            f"<li><a href='/{x}/'><span class='num'>{i + 1}</span><span class='band-text'><span class='band-title'>{html.escape(live_by_slug[x]['title'])}</span>"
            f"<span class='band-desc'>{html.escape(live_by_slug[x]['description'])}</span></span></a></li>" for i, x in enumerate(band_slugs))
        guides_band = ("<section class='guides-band'><div class='band-head'><span class='kicker kicker-brand'>Prova de proficiência</span>"
                       "<h2>Vai fazer a prova de proficiência? Comece por aqui</h2>"
                       "<p>Guias práticos para entender a prova, estudar com método e confirmar o que o seu programa aceita.</p></div>"
                       f"<ol class='band-list'>{items_}</ol><p class='more'><a class='btn' href='/guias/'>Ver todos os guias</a></p></section>")

    if news:
        top = news[0]
        side = news[1:5]
        grid3 = news[5:8]
        more_rows = news[8:22]
        edit = [n for n in news if n.get("category") == "editais-selecoes"][:5]
        lead = (f"<section class='lead-grid'>{feature_card(top)}<div class='side-stories'>"
                + "".join(side_story(n) for n in side) + "</div></section>" + ad_banner(site, "wide", "wide"))
        grid_html = ("<section class='home-sec'><h2 class='sec-title'>Em destaque</h2><div class='cards-3'>"
                     + "".join(story_card(n) for n in grid3) + "</div></section>") if grid3 else ""
        more_html = ("<section class='home-sec'><h2 class='sec-title'>Mais notícias</h2><div class='list-cols'>"
                     + "".join(list_row(n) for n in more_rows) + "</div><p class='more'><a href='/noticias/'>Ver todas as notícias →</a></p></section>") if more_rows else ""
        counts = {c["slug"]: sum(1 for n in news if n.get("category") == c["slug"]) for c in cats}
        side_html = "<aside class='portal-side'><div class='ad-squares'>" + ad_banner(site, "sq1", "sq") + ad_banner(site, "sq2", "sq") + "</div>"
        side_html += ("<div class='side-box'><h3>Editorias</h3><ul class='cat-list'>"
                      + "".join(f"<li><a href='/noticias/{c['slug']}/'>{html.escape(c['name'])}<span>{counts[c['slug']]}</span></a></li>" for c in cats_live)
                      + "</ul></div>")
        if edit:
            side_html += "<div class='side-box'><h3>Editais e seleções</h3><div class='rows'>" + "".join(story_row(n) for n in edit) + "</div></div>"
        side_html += "</aside>"
        h1 = ("<h1 style='position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap'>"
              "Notícias de pós-graduação, mestrado e doutorado</h1>")
        home = f"<div class='portal'>{h1}<div class='portal-main'>{lead}{guides_band}{grid_html}{more_html}</div>{side_html}</div>"
    else:
        home = home_guides
    page("/", f"{site['name']} — {site['home_title_suffix']}", site["tagline"], home, home_ld)

    # ---- páginas de notícia, categorias e índice ----
    for n in news:
        c = n["cat"]
        url = f"{domain}/noticias/{n['slug']}/"
        pub_d = n["dt"].astimezone(BRT)
        ld = jsonld({"@context": "https://schema.org", "@type": "NewsArticle", "headline": n["title"],
                     "datePublished": n["dt"].isoformat(), "inLanguage": site["lang"], "mainEntityOfPage": url,
                     "isBasedOn": n["url"], "publisher": {"@type": "Organization", "name": site["name"]},
                     "author": {"@type": "Organization", "name": site["name"]},
                     **({"image": [abs_url(n["image"]["url"])]} if n.get("image") and n["image"].get("url") else {})})
        crumbs = jsonld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Início", "item": domain + "/"},
            {"@type": "ListItem", "position": 2, "name": c["name"], "item": f"{domain}/noticias/{c['slug']}/"},
            {"@type": "ListItem", "position": 3, "name": n["title"], "item": url}]})
        if n.get("body"):
            summary = (f"<p class='news-summary'>{html.escape(n['body'][0])}</p>"
                       + "".join(f"<p>{html.escape(x)}</p>" for x in n["body"][1:]))
        elif n.get("summary"):
            summary = f"<p class='news-summary'>{html.escape(n['summary'])}</p>"
        else:
            summary = (f"<p class='news-summary'>{html.escape(n['source'])} divulgou a informação acima, que interessa a quem faz ou "
                       "pretende fazer pós-graduação.</p>")
        ex = site.get("news_explainers", {}).get(n.get("category"))
        explainer_html = ""
        if ex:
            parts = []
            for s_ in ex.get("sections", []):
                parts.append(f"<h2>{html.escape(s_['h'])}</h2>")
                parts += [f"<p>{html.escape(p_)}</p>" for p_ in s_.get("p", [])]
                if s_.get("li"):
                    parts.append("<ul>" + "".join(f"<li>{html.escape(i_)}</li>" for i_ in s_["li"]) + "</ul>")
            if ex.get("faq"):
                parts.append("<h2>Perguntas frequentes</h2>")
                parts += [f"<h3>{html.escape(f_['q'])}</h3><p>{html.escape(f_['a'])}</p>" for f_ in ex["faq"]]
            explainer_html = "<section class='explainer'>" + "".join(parts) + "</section>"
        # transição para o assunto vendido: texto por editoria + guia interno + caixa de produto (identificada como publicidade)
        br = site.get("news_bridge", {}).get(n.get("category"))
        bridge_html = ""
        if br:
            variants = br.get("paragraphs", [])
            para = variants[int(hashlib.sha1(n["slug"].encode()).hexdigest(), 16) % len(variants)] if variants else ""
            g = br.get("guide")
            glink = (f"<p><a class='bridge-link' href='/{g}/'>{html.escape(br.get('guide_text', 'Saiba mais'))} →</a></p>"
                     if g and g in live_by_slug else "")
            cta_html = ""
            if br.get("cta"):
                cta_html = build_cta({"slug": n["slug"], "cta": {**br["cta"], "posicao": "fim"}}, site, "fim", warnings)
            if n.get("bridge_lead"):
                para = n["bridge_lead"]
            bridge_html = (f"<section class='bridge'><p class='bridge-kicker'>Para quem faz pós</p><h2>{html.escape(br['heading'])}</h2>"
                           f"<p>{html.escape(para)}</p>{glink}</section>{cta_html}")
        lic = (f"<p class='fine'>Conteúdo originalmente publicado sob licença {html.escape(n['license'])}.</p>"
               if str(n.get("license", "")).startswith("CC BY 3.0") else "")
        rel_news = [x for x in news if x["slug"] != n["slug"] and x.get("category") == n.get("category")][:4] \
            or [x for x in news if x["slug"] != n["slug"]][:4]
        guides_n = [live_by_slug[x] for x in site.get("news_guides_default", []) if x in live_by_slug][:2]
        guides_box = ""
        if guides_n:
            guides_box = ("<section class='guides-band compact'><h2>Para quem faz pós: guias da prova de proficiência</h2><div class='card-grid'>"
                          + "".join(post_card(g, site) for g in guides_n) + "</div></section>")
        more_n = ("<section class='related'><h2>Mais notícias</h2><div class='rows'>" + "".join(story_row(x) for x in rel_news) + "</div></section>") if rel_news else ""
        content = f"""<article class="post news-post">
<nav class="crumbs"><a href="/">Início</a> <span>›</span> <a href="/noticias/">Notícias</a> <span>›</span> <a href="/noticias/{c['slug']}/">{html.escape(c['name'])}</a></nav>
<header class="post-head">{cat_chip(c)}<h1>{html.escape(n['title'])}</h1>
<p class="meta">{pub_d.strftime('%d/%m/%Y')} às {pub_d.strftime('%H:%M')} · Fonte: <strong>{html.escape(n['source'])}</strong></p>
<p class="byline"><img src="/douglas-vince.jpg" alt="" width="36" height="36"> <span>Por <a href="/douglas-vince/">Douglas Vince</a> · Redação {html.escape(site['name'])}</span></p></header>
{cover(n, caption=True)}
<div class="prose">
{summary}
{explainer_html}
{bridge_html}
<p class="source-line">Fonte: <strong>{html.escape(n['source'])}</strong>. Resumo informativo; <a href="{html.escape(n['url'])}" target="_blank" rel="noopener nofollow" data-source="{html.escape(n['source'])}">ver a publicação original</a>.</p>
{lic}
</div>
</article>
{ad_banner(site, "wide", "wide")}
{guides_box}
<div class="post">{more_n}</div>"""
        desc_src = (n["body"][0] if n.get("body") else n.get("summary")) or n["title"]
        if len(desc_src) > 155:
            desc_src = desc_src[:152].rsplit(" ", 1)[0].rstrip(" ,;:-(") + "…"
        share = ""
        if n.get("image") and n["image"].get("url"):
            share = (f'<meta property="og:image" content="{html.escape(abs_url(n["image"]["url"]))}">'
                     '<meta name="twitter:card" content="summary_large_image">')
        _t, _d = seo_ov(n["slug"], n["title"], desc_src)
        page(f"/noticias/{n['slug']}/", _t, _d, content, ld + crumbs + share,
             noindex=not news_indexable(n))

    def listing(title_html, items, empty="Ainda não há notícias nesta seção."):
        if not items:
            return f"<p>{empty}</p>"
        return "<div class='card-grid'>" + "".join(story_card(n) for n in items[:60]) + "</div>"

    for c in cats:
        its = [n for n in news if n.get("category") == c["slug"]]
        page(f"/noticias/{c['slug']}/", f"{c['name']}: notícias de pós-graduação — {site['name']}", c["desc"] or c["name"],
             f"<header class='page-head'><p class='eyebrow'>{c['emoji']} Notícias</p><h1>{html.escape(c['name'])}</h1>"
             f"<p class='lead'>{html.escape(c['desc'])}</p></header>{listing(c['name'], its)}", noindex=not its)
    page("/noticias/", f"Últimas notícias de pós-graduação — {site['name']}", "Notícias recentes sobre pós-graduação, mestrado, doutorado, bolsas e editais.",
         "<header class='page-head'><h1>Últimas notícias</h1><p class='lead'>Notícias recentes sobre pós-graduação, com link para a fonte.</p></header>"
         + listing("Notícias", news), noindex=not news)

    # --- índice de guias ---
    groups = {}
    for a in live_articles:
        groups.setdefault(a.get("cluster", ""), []).append(a)
    guide_sections = ""
    for key, name in site["clusters"].items():
        if key not in groups:
            continue
        guide_sections += (f"<section class='home-sec'><h2>{CLUSTER_EMOJI.get(key, '📄')} {html.escape(name)}</h2>"
                           "<div class='card-grid'>" + "".join(post_card(a, site) for a in sorted(groups[key], key=lambda x: x['date']))
                           + "</div></section>")
    if not guide_sections:
        guide_sections = "<p>Os primeiros guias chegam em breve.</p>"
    page("/guias/", f"Todos os guias — {site['name']}", "Todos os guias sobre prova de proficiência para mestrado e doutorado, por tema.",
         f"<header class='page-head'><h1>Todos os guias</h1><p class='lead'>Organizados por tema. Comece pelo que está mais perto da sua dúvida.</p></header>{guide_sections}")

    # --- páginas institucionais ---
    page("/sobre/", f"Sobre — {site['name']}", "Quem somos e como produzimos o conteúdo.", f"""<h1>Sobre o {html.escape(site['name'])}</h1>
<p class="lead">Um site para quem precisa passar na prova de proficiência e está cansado de explicação confusa.</p>
<h2>Por que ele existe</h2>
<p>{html.escape(site['about'])}</p>
<h2>O que a gente faz</h2>
<ul>
<li>Explica como as provas costumam funcionar, em português claro.</li>
<li>Ensina técnicas de leitura que dá para treinar.</li>
<li>Mostra como conferir, no regulamento e com a coordenação, o que o <strong>seu</strong> programa aceita.</li>
</ul>
<h2>O que a gente não faz</h2>
<ul>
<li>Não promete aprovação, nem aceitação garantida de certificados.</li>
<li>Não substitui o edital, o regulamento ou a orientação da sua coordenação.</li>
<li>Não aplica provas nem emite certificados.</li>
</ul>
<h2>Fale com a gente</h2>
<p>Encontrou algo desatualizado ou tem uma dúvida? Escreva para {html.escape(site['contact_email'])}.</p>""", plain=True)
    page("/douglas-vince/", f"Douglas Vince, redator — {site['name']}", "Douglas Vince é redator, dono de agência de marketing digital e responsável editorial do Radar Pós.", f"""<div class="author-card"><img src="/douglas-vince.jpg" alt="Douglas Vince" width="120" height="120"><div><h1>Douglas Vince</h1><p class="muted">Redator e responsável editorial · {html.escape(site['name'])}</p></div></div>
<p>Douglas Vince é redator com 15 anos de experiência, dono de uma agência de marketing digital e com bagagem em eventos editoriais. No {html.escape(site['name'])}, ele responde pela linha editorial do portal.</p>
<h2>Como o conteúdo é produzido</h2>
<ul><li>As notícias são resumos com link para a fonte original, produzidos com apoio de ferramentas de inteligência artificial e publicados sob a responsabilidade editorial de Douglas.</li>
<li>O portal não copia o texto das matérias e não inventa números, prazos ou regras.</li>
<li>Não há promessa de aprovação, de aceitação de certificado ou de resultado em provas.</li></ul>
<p>Cada programa de pós-graduação define as suas regras: confirme sempre no edital e com a coordenação do curso. Veja também a <a href="/politica-editorial/">política editorial</a> e a página de <a href="/divulgacao/">parcerias e transparência</a>. Encontrou um erro? Escreva para <a href="mailto:{html.escape(site.get('contact_email',''))}">{html.escape(site.get('contact_email',''))}</a>.</p>""", plain=True)

    page("/politica-editorial/", "Política editorial", "Como selecionamos notícias, citamos fontes e tratamos correções.", f"""<h1>Política editorial</h1>
<p class="lead">Como o {html.escape(site['name'])} escolhe, resume e identifica as notícias que publica.</p>
<h2>De onde vêm as notícias</h2>
<p>Coletamos manchetes de feeds públicos de órgãos e veículos sobre pós-graduação, como agências de notícias, universidades e instituições de fomento. Cada notícia mostra a <strong>fonte</strong> e leva à <strong>matéria original</strong>.</p>
<h2>O que publicamos</h2>
<ul>
<li>Título e um <strong>trecho</strong> oferecido pela própria fonte, nunca a reportagem completa.</li>
<li>Em fontes com licença restritiva, apenas o título e o link.</li>
<li>Link claro para a matéria completa, para quem quiser ler na fonte.</li>
</ul>
<h2>Imagens</h2>
<p>As capas são ilustrações geradas pelo próprio site ou fotos de bancos de imagens gratuitos, com crédito ao autor. Não reproduzimos fotos das matérias das fontes.</p>
<h2>Publicidade</h2>
<p>Alguns guias do site trazem botões de produtos, sempre identificados como <strong>publicidade</strong> (link de afiliado). A publicidade não influencia a seleção das notícias.</p>
<h2>Correções e remoção de conteúdo</h2>
<p>Encontrou um erro ou é responsável por uma fonte e quer que um item seja removido? Escreva para {html.escape(site['contact_email'])} com o link da página. Atendemos rapidamente.</p>""", plain=True)
    page("/divulgacao/", "Publicidade e links de afiliado", "Como ganhamos dinheiro com este site.", """<h1>Divulgação de links de afiliado</h1>
<p class="lead">Transparência: este site pode ganhar uma comissão quando você compra por alguns dos nossos links.</p>
<p>Se você comprar um produto por um desses links, podemos receber uma comissão, <strong>sem custo adicional para você</strong>.</p>
<h2>O que isso muda no conteúdo?</h2>
<p>Nada. Só indicamos produtos que avaliamos, dizemos o que são dados do produtor ("segundo o produtor") e deixamos claro que cada programa de pós-graduação decide o que aceita.</p>
<p>Links de afiliado levam o atributo <code>rel="sponsored"</code>, e as caixas com botão trazem o aviso de comissão.</p>""", plain=True)
    analytics_note = ("<p>Usamos o Google Analytics 4 para medir a audiência do site (páginas visitadas, origem do acesso e cliques em links). "
                      "Ele só é carregado se você aceitar os cookies no aviso exibido no site. Você pode recusar ou mudar de ideia em "
                      "\"Preferências de cookies\", no rodapé.</p>\n") if ga_id else ""
    page("/privacidade/", "Política de privacidade", "Como tratamos seus dados (LGPD).", f"""<h1>Política de privacidade</h1>
<p>Coletamos apenas o e-mail que você informa voluntariamente para receber nossos conteúdos. Usamos esse dado somente para enviar e-mails do {html.escape(site['name'])} e você pode cancelar a qualquer momento pelo link no rodapé de cada mensagem.</p>
{analytics_note}<p>Não vendemos seus dados. Para solicitar acesso, correção ou exclusão (LGPD), escreva para {html.escape(site['contact_email'])}.</p>
<p><em>Modelo inicial: revise com um profissional antes de publicar.</em></p>""", plain=True)
    page("/404.html".replace(".html", "/"), "Página não encontrada", "Página não encontrada.",
         "<h1>Opa, essa página não existe (ainda)</h1><p class='lead'>O link pode estar errado ou o guia ainda não foi publicado.</p>"
         "<p><a class='btn' href='/guias/'>Ver todos os guias</a> <a class='btn btn-ghost' href='/'>Voltar ao início</a></p>", noindex=True, plain=True)
    shutil.copy(OUT / "404" / "index.html", OUT / "404.html")

    # --- sitemap, robots, rss, llms.txt ---
    urls = [domain + "/", domain + "/guias/", domain + "/sobre/", domain + "/douglas-vince/", domain + "/divulgacao/", domain + "/privacidade/"]
    sm = ["<?xml version='1.0' encoding='UTF-8'?>",
          "<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"]
    for u in urls:
        sm.append(f"<url><loc>{u}</loc></url>")
    for a in live_articles:
        sm.append(f"<url><loc>{domain}/{a['slug']}/</loc><lastmod>{a.get('updated', a['date'])}</lastmod></url>")
    if news:
        sm.append(f"<url><loc>{domain}/noticias/</loc></url>")
        for c in cats:
            if any(n.get("category") == c["slug"] for n in news):
                sm.append(f"<url><loc>{domain}/noticias/{c['slug']}/</loc></url>")
        for n in news:
            if news_indexable(n):
                sm.append(f"<url><loc>{domain}/noticias/{n['slug']}/</loc><lastmod>{n['dt'].date()}</lastmod></url>")
    sm.append("</urlset>")
    (OUT / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {domain}/sitemap.xml\n", encoding="utf-8")

    items = "".join(
        f"<item><title>{html.escape(a['title'])}</title><link>{domain}/{a['slug']}/</link>"
        f"<guid>{domain}/{a['slug']}/</guid><description>{html.escape(a['description'])}</description>"
        f"<pubDate>{a['date'].strftime('%a, %d %b %Y 12:00:00 +0000')}</pubDate></item>"
        for a in live_articles[:30])
    (OUT / "rss.xml").write_text(
        f"<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel>"
        f"<title>{html.escape(site['name'])}</title><link>{domain}/</link>"
        f"<description>{html.escape(site['tagline'])}</description>{items}</channel></rss>", encoding="utf-8")

    llms = [f"# {site['name']}", "", f"> {site['tagline']}", "",
            site["llms_description"], "",
            "## Guias"]
    for a in live_articles:
        llms.append(f"- [{a['title']}]({domain}/{a['slug']}/): {a['description']}")
    (OUT / "llms.txt").write_text("\n".join(llms) + "\n", encoding="utf-8")

    print(f"OK: {len(live_articles)} artigo(s) publicado(s)"
          + (f", {len(articles) - len(live_articles)} rascunho(s) em preview" if preview else "")
          + f" -> {OUT}")
    for w in sorted(set(warnings)):
        print("AVISO:", w)
    if "SEU-DOMINIO" in site["domain"]:
        print("AVISO: defina 'domain' em site.json antes de publicar.")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    sys.exit(build(ap.parse_args().preview))
