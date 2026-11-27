#!/usr/bin/env python3
"""Gerador de site estático para o projeto IA na Advocacia.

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
    md = markdown.Markdown(extensions=["extra", "toc", "sane_lists"])

    def page(path: str, title: str, desc: str, content: str, schema: str = "", noindex=False):
        url = f"{domain}{path}"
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
    for a in articles:
        md.reset()
        body = apply_shortcodes(a["body"], site, warnings, a["slug"])
        body_html = md.convert(body)
        url = f"{domain}/{a['slug']}/"
        cluster_name = site["clusters"].get(a.get("cluster", ""), "")

        faq_html, faq_ld = "", None
        if a.get("faq"):
            items = "".join(
                f"<details><summary>{html.escape(q['q'])}</summary><p>{html.escape(q['a'])}</p></details>"
                for q in a["faq"])
            faq_html = f"<section class='faq'><h2>Perguntas frequentes</h2>{items}</section>"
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
                {"@type": "ListItem", "position": 2, "name": a["title"], "item": url}]}
        schema = jsonld(article_ld) + jsonld(crumbs_ld) + (jsonld(faq_ld) if faq_ld else "")

        upd = a.get("updated", a["date"])
        if not hasattr(upd, "strftime"):
            upd = dt.date.fromisoformat(str(upd))
        resumo = ""
        if a.get("resumo"):
            resumo = ("<aside class='tldr'><strong>Resposta rápida:</strong> "
                      + html.escape(a["resumo"]) + "</aside>")
        draft_banner = "" if a["is_live"] else "<p class='draft'>RASCUNHO — não publicado</p>"
        disclosure = ("<p class='disclosure'>Transparência: esta página pode conter links de afiliado. "
                      "Se você comprar por eles, podemos receber comissão, sem custo extra para você. "
                      "<a href='/divulgacao/'>Saiba mais</a>.</p>")
        legal = f"<p class='fine'>{html.escape(site['disclaimer'])}</p>"
        cta_top = build_cta(a, site, "topo", warnings)
        cta_end = build_cta(a, site, "fim", warnings)
        content = f"""{draft_banner}<article>
<nav class="crumbs"><a href="/">Início</a> › {html.escape(cluster_name)}</nav>
<h1>{html.escape(a['title'])}</h1>
<p class="meta">Atualizado em {upd.strftime('%d/%m/%Y')} · {reading_minutes(a['body'])} min de leitura</p>
{resumo}{disclosure}
{cta_top}
{body_html}
{cta_end}
{faq_html}
{email_form(site)}
{legal}
</article>"""
        page(f"/{a['slug']}/", a.get("seo_title") or a["title"], a["description"], content, schema,
             noindex=not a["is_live"])

    live_articles = [a for a in articles if a["is_live"]]

    # --- home ---
    cards = "".join(
        f"<li><a href='/{a['slug']}/'>{html.escape(a['title'])}</a>"
        f"<span>{html.escape(a['description'])}</span></li>" for a in live_articles)
    home_ld = jsonld({"@context": "https://schema.org", "@type": "WebSite",
                      "name": site["name"], "url": domain + "/",
                      "inLanguage": site["lang"]})
    home = f"""<section class="hero"><h1>{html.escape(site['name'])}</h1>
<p>{html.escape(site['tagline'])}</p></section>
{email_form(site)}
<h2>Guias mais recentes</h2>
<ul class="cards">{cards or '<li>Em breve.</li>'}</ul>"""
    page("/", f"{site['name']} — {site['home_title_suffix']}", site["tagline"], home, home_ld)

    # --- páginas institucionais ---
    page("/sobre/", f"Sobre — {site['name']}", "Quem somos e como produzimos o conteúdo.", f"""<h1>Sobre</h1>
<p>{html.escape(site['about'])}</p>
<p>Dúvidas ou correções: {html.escape(site['contact_email'])}.</p>""")
    page("/divulgacao/", "Divulgação de links de afiliado", "Como ganhamos dinheiro com este site.", """<h1>Divulgação de links de afiliado</h1>
<p>Este site pode conter links de afiliado. Se você comprar um produto por um desses links, podemos receber uma comissão, sem custo adicional para você.</p>
<p>Só indicamos produtos que avaliamos, e a comissão não altera o que escrevemos sobre eles. Links patrocinados levam o atributo <code>rel="sponsored"</code>.</p>""")
    analytics_note = ("<p>Usamos o Google Analytics 4 para medir a audiência do site (páginas visitadas, origem do acesso e cliques em links). "
                      "Ele só é carregado se você aceitar os cookies no aviso exibido no site. Você pode recusar ou mudar de ideia em "
                      "\"Preferências de cookies\", no rodapé.</p>\n") if ga_id else ""
    page("/privacidade/", "Política de privacidade", "Como tratamos seus dados (LGPD).", f"""<h1>Política de privacidade</h1>
<p>Coletamos apenas o e-mail que você informa voluntariamente para receber nossos conteúdos. Usamos esse dado somente para enviar e-mails do {html.escape(site['name'])} e você pode cancelar a qualquer momento pelo link no rodapé de cada mensagem.</p>
{analytics_note}<p>Não vendemos seus dados. Para solicitar acesso, correção ou exclusão (LGPD), escreva para {html.escape(site['contact_email'])}.</p>
<p><em>Modelo inicial: revise com um profissional antes de publicar.</em></p>""")
    page("/404.html".replace(".html", "/"), "Página não encontrada", "Página não encontrada.",
         "<h1>Página não encontrada</h1><p><a href='/'>Voltar ao início</a></p>", noindex=True)
    shutil.copy(OUT / "404" / "index.html", OUT / "404.html")

    # --- sitemap, robots, rss, llms.txt ---
    urls = [domain + "/", domain + "/sobre/", domain + "/divulgacao/", domain + "/privacidade/"]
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
