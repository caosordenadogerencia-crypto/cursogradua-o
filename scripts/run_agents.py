#!/usr/bin/env python3
"""Equipe de agentes do portal. Uso: python scripts/run_agents.py analista|seo|gerente|diretor
Requer ANTHROPIC_API_KEY. GA4 é opcional (GA4_PROPERTY_ID + GA4_CREDENTIALS_JSON)."""
import datetime as dt, glob, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = os.environ.get("AGENT_MODEL", "claude-sonnet-5-5")
OV = os.path.join(ROOT, "content", "seo_overrides.json")
BANNED = re.compile(r"garant|100\s?%|aprova[çc][ãa]o (certa|garantida)|certeza de|sem risco|milagre", re.I)

def rd(p, d=""):
    try:
        return open(os.path.join(ROOT, p), encoding="utf-8").read()
    except OSError:
        return d

def wr(p, s):
    full = os.path.join(ROOT, p); os.makedirs(os.path.dirname(full), exist_ok=True)
    open(full, "w", encoding="utf-8").write(s)

def inventory():
    items = []
    for f in sorted(glob.glob(os.path.join(ROOT, "content", "news", "*.json"))):
        try:
            n = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        body = " ".join(n.get("body") or []) or n.get("summary", "")
        items.append({"tipo": "noticia", "slug": n.get("slug"), "titulo": n.get("title"), "editoria": n.get("category"),
                      "fonte": n.get("source"), "resumo": body[:260], "data": str(n.get("published", ""))[:10]})
    for f in sorted(glob.glob(os.path.join(ROOT, "content", "articles", "*.md"))):
        t = open(f, encoding="utf-8").read()
        m = re.search(r"^title:\s*(.+)$", t, re.M); s = re.search(r"^slug:\s*(.+)$", t, re.M)
        d = re.search(r"^description:\s*(.+)$", t, re.M)
        items.append({"tipo": "guia", "slug": (s.group(1).strip() if s else os.path.basename(f)[:-3]).strip("'\""),
                      "titulo": (m.group(1).strip() if m else ""), "descricao": (d.group(1).strip() if d else "")[:200]})
    return items

def ga4():
    pid, cred = os.environ.get("GA4_PROPERTY_ID"), os.environ.get("GA4_CREDENTIALS_JSON")
    if not (pid and cred):
        return None
    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
        from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest
        from google.oauth2 import service_account
        c = service_account.Credentials.from_service_account_info(json.loads(cred), scopes=["https://www.googleapis.com/auth/analytics.readonly"])
        cl = BetaAnalyticsDataClient(credentials=c)
        def rep(dims, mets, days=7, limit=25):
            r = cl.run_report(RunReportRequest(property=f"properties/{pid}", dimensions=[Dimension(name=x) for x in dims],
                metrics=[Metric(name=x) for x in mets], date_ranges=[DateRange(start_date=f"{days}daysAgo", end_date="today")], limit=limit))
            return [{**{d: v.value for d, v in zip(dims, row.dimension_values)}, **{m: v.value for m, v in zip(mets, row.metric_values)}} for row in r.rows]
        return {"paginas_7d": rep(["pagePath"], ["screenPageViews", "activeUsers"]),
                "origem_7d": rep(["sessionDefaultChannelGroup"], ["sessions"]),
                "eventos_7d": rep(["eventName"], ["eventCount"])}
    except Exception as e:  # noqa: BLE001
        return {"erro": str(e)[:200]}

def llm(system, user, tokens=2500):
    import anthropic
    r = anthropic.Anthropic().messages.create(model=MODEL, max_tokens=tokens * 4, system=system, messages=[{"role": "user", "content": user}])
    t = "".join(b.text for b in r.content if b.type == "text").strip()
    return t or f"[resposta vazia: stop_reason={r.stop_reason}, blocos={[b.type for b in r.content]}, uso={getattr(r.usage, 'output_tokens', '?')}]"

def jparse(t):
    m = re.search(r"\{.*\}", t, re.S)
    return json.loads(m.group(0)) if m else {}

def today(): return dt.date.today().isoformat()

def run_analista():
    m = ga4(); inv = inventory()
    wr("data/metrics.json", json.dumps(m or {"aviso": "sem GA4"}, ensure_ascii=False, indent=1))
    msg = f"Data: {today()}\nMÉTRICAS GA4: {json.dumps(m, ensure_ascii=False) if m else 'NÃO DISPONÍVEIS (GA4 não conectado)'}\nINVENTÁRIO ({len(inv)} páginas): {json.dumps(inv, ensure_ascii=False)[:14000]}"
    out = llm(rd("agents/analista.md"), msg, 1500)
    wr("reports/analista-latest.md", f"# Analista de Dados — {today()}\n\n{out}\n")

def run_seo():
    inv = inventory(); ov = json.loads(rd("content/seo_overrides.json", "{}") or "{}")
    pend = [i for i in inv if ov.get(i["slug"], {}).get("status") not in ("aprovado", "proposto")]
    msg = f"Data: {today()}\nRelatório do analista:\n{rd('reports/analista-latest.md')[:3000]}\nPáginas sem proposta ainda:\n{json.dumps(pend[:40], ensure_ascii=False)}"
    raw = llm(rd("agents/seo.md"), msg, 4000)
    try:
        res = jparse(raw)
    except Exception as e:  # noqa: BLE001
        res = {}; raw = f"[JSON inválido: {e}] " + raw
    valid = {i["slug"] for i in inv}; n = 0; rej = []
    for p in res.get("propostas", [])[:12]:
        s, t, d = p.get("slug"), (p.get("title") or "").strip(), (p.get("description") or "").strip()
        why = ("slug desconhecido" if s not in valid else f"título {len(t)} car." if not 10 <= len(t) <= 60
               else f"descrição {len(d)} car." if not 110 <= len(d) <= 155 else "termo proibido" if BANNED.search(t + " " + d) else "")
        if why:
            rej.append(f"{s}: {why}"); continue
        ov[s] = {"title": t, "description": d, "status": "proposto", "motivo": p.get("motivo", "")[:200], "at": today()}; n += 1
    wr("content/seo_overrides.json", json.dumps(ov, ensure_ascii=False, indent=1))
    obs = "\n".join(f"- {o}" for o in res.get("observacoes", []))
    extra = ("\n## Descartadas pelas regras automáticas\n" + "\n".join(f"- {r}" for r in rej) + "\n") if rej else ""
    if n == 0 and not res.get("propostas"):
        extra += f"\n## Resposta bruta (início)\n```\n{raw[:600]}\n```\n"
    wr("reports/seo-latest.md", f"# Especialista em SEO — {today()}\n\n{n} proposta(s) válida(s) registrada(s).\n\n## Observações\n{obs}\n{extra}")

def run_gerente():
    ov = json.loads(rd("content/seo_overrides.json", "{}") or "{}")
    prop = {k: v for k, v in ov.items() if v.get("status") == "proposto"}
    msg = f"Data: {today()}\nPropostas de SEO:\n{json.dumps(prop, ensure_ascii=False)}\nRelatório do analista:\n{rd('reports/analista-latest.md')[:3000]}\nRelatório do SEO:\n{rd('reports/seo-latest.md')[:2000]}"
    res = jparse(llm(rd("agents/gerente.md"), msg, 2500))
    ok = no = 0
    for d in res.get("decisoes", []):
        s = d.get("slug")
        if s in prop:
            ov[s]["status"] = "aprovado" if d.get("decisao") == "aprovar" else "rejeitado"
            ov[s]["decisao"] = (d.get("motivo") or "")[:200]; ok += ov[s]["status"] == "aprovado"; no += ov[s]["status"] == "rejeitado"
    wr("content/seo_overrides.json", json.dumps(ov, ensure_ascii=False, indent=1))
    wr("reports/gerente-latest.md", f"# Gerente Editorial — {today()}\n\nAprovadas: {ok} · Rejeitadas: {no}\n\n{res.get('avaliacao_md', '')}\n")

def run_diretor():
    msg = f"Data: {today()}\nInventário: {len(inventory())} páginas.\nGERENTE:\n{rd('reports/gerente-latest.md')}\nANALISTA:\n{rd('reports/analista-latest.md')}\nSEO:\n{rd('reports/seo-latest.md')}\nPlano anterior:\n{rd('reports/diretor-latest.md')[:2500]}"
    out = llm(rd("agents/diretor.md"), msg, 2500)
    wr("reports/diretor-latest.md", f"# Diretor — {today()}\n\n{out}\n")

if __name__ == "__main__":
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Sem ANTHROPIC_API_KEY: agentes não executados."); sys.exit(0)
    a = sys.argv[1] if len(sys.argv) > 1 else ""
    fn = {"analista": run_analista, "seo": run_seo, "gerente": run_gerente, "diretor": run_diretor}.get(a)
    if not fn:
        sys.exit("uso: run_agents.py analista|seo|gerente|diretor")
    fn(); print("OK", a)
