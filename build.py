#!/usr/bin/env python3
"""Gerador de site estático (afiliados, SEO e GEO) — Proficiência na Pós.

Uso:
  python build.py            # publica só artigos com status=published e data <= hoje
  python build.py --preview  # inclui todos os artigos (rascunhos também), para revisão local

Dependências: pip install markdown pyyaml
"""
import argparse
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
    return f'<span class="chip chip-{cluster}">{CLUSTER_EMOJI.get(cluster, "📄")} {html.escape(name)}</span>'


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
    pos = cta.get("posicao", "fim")
    if (where == "topo" and pos not in ("topo", "ambos")) or (where == "fim" and pos not in ("fim", "ambos")):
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
            + "<p class='fine'>Link de afiliado: podemos receber comissão, sem custo extra para você. "
              "Cada programa de pós-graduação decide o que aceita: confirme com a sua coordenação.</p></aside>")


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
        })
        html_out = prefix_links(html_out)
        target = OUT / path.strip("/") / "index.html" if path != "/" else OUT / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_out, encoding="utf-8")

    # --- artigos ---
    live_articles = sorted([a for a in articles if a["is_live"]], key=lambda a: a["date"], reverse=True)
    live_by_slug = {a["slug"]: a for a in live_articles}

    for a in articles:
        md.reset()
        body = apply_shortcodes(a["body"], site, warnings, a["slug"])
        body_html = md.convert(body)
        body_html = body_html.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")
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
        disclosure = ("<p class='disclosure'>Transparência: esta página pode conter links de afiliado. "
                      "Se você comprar por eles, podemos receber comissão, sem custo extra para você. "
                      "<a href='/divulgacao/'>Saiba mais</a>.</p>")
        legal = f"<p class='fine legal'>{html.escape(site['disclaimer'])}</p>"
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
        page(f"/{a['slug']}/", a.get("seo_title") or a["title"], a["description"], content, schema,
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

    home = f"""<section class="hero">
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
<li><span aria-hidden="true">🏷️</span><div><strong>Transparência com afiliados.</strong> Alguns links podem render comissão, sem custo extra para você, e isso não muda o que escrevemos. <a href="/divulgacao/">Saiba mais</a>.</div></li>
</ul>
</section>
{email_form(site)}"""
    page("/", f"{site['name']} — {site['home_title_suffix']}", site["tagline"], home, home_ld)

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
    page("/divulgacao/", "Divulgação de links de afiliado", "Como ganhamos dinheiro com este site.", """<h1>Divulgação de links de afiliado</h1>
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
    urls = [domain + "/", domain + "/guias/", domain + "/sobre/", domain + "/divulgacao/", domain + "/privacidade/"]
    sm = ["<?xml version='1.0' encoding='UTF-8'?>",
          "<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"]
    for u in urls:
        sm.append(f"<url><loc>{u}</loc></url>")
    for a in live_articles:
        sm.append(f"<url><loc>{domain}/{a['slug']}/</loc><lastmod>{a.get('updated', a['date'])}</lastmod></url>")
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
            "## Artigos"]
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
