#!/usr/bin/env python3
"""Enriquece as notícias coletadas com um texto curto original (corpo) e uma frase de transição.

Só roda com ANTHROPIC_API_KEY definida; sem a chave, não faz nada (o site continua funcionando com os textos-padrão).
Regras para o modelo: usar SOMENTE o que está no título e no trecho da fonte, sem inventar fatos, nomes, números ou datas.
Depois, um validador rejeita saídas com números ou links que não existam na entrada.

Uso: ANTHROPIC_API_KEY=... python scripts/enrich_news.py --max 20
"""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEWS_DIR = ROOT / "content" / "news"
MODEL = os.environ.get("ENRICH_MODEL", "claude-sonnet-5-5")
ENRICH_V = 3
PATTERNS = [
    "Se você pretende ingressar em um mestrado ou doutorado, vale lembrar que muitos programas pedem comprovação de proficiência em língua estrangeira, com regras definidas por cada um.",
    "Quem pensa em concorrer a uma vaga de pós-graduação deve conferir no edital se o programa exige comprovação de proficiência em língua estrangeira e qual é o prazo.",
    "Um detalhe que costuma passar despercebido ao planejar a pós-graduação: muitos programas exigem comprovação de proficiência em língua estrangeira, cada um com as suas regras.",
    "Antes de se candidatar a um programa de pós-graduação, confira se ele pede comprovação de proficiência em língua estrangeira e como ela deve ser feita.",
    "Na hora de planejar o mestrado ou o doutorado, entra na conta a comprovação de proficiência em língua estrangeira, exigida por muitos programas, com regras próprias.",
    "Muitos programas de pós-graduação pedem comprovação de proficiência em língua estrangeira. Quem quer entrar em um deles ganha tempo conferindo as regras com antecedência.",
]

SYSTEM = """Você é redator(a) de um portal brasileiro de notícias sobre pós-graduação (mestrado, doutorado, bolsas, editais e pesquisa).
Receberá o TÍTULO, a FONTE e um TRECHO de uma notícia publicada por terceiros. Escreva em português do Brasil, com suas próprias palavras:

1) "body": de 1 a 2 parágrafos curtos (cada um com até 60 palavras) que resumam a notícia usando SOMENTE o que está no título e no trecho.
   - NÃO invente nem acrescente fatos, nomes, números, datas, valores, citações, contexto, tendências ou generalizações sobre a área.
   - NUNCA fale sobre o que falta: não use as palavras "trecho", "a fonte não informou", "não há mais detalhes", "o título indica" e similares.
     Se houver pouca informação, escreva UM parágrafo curto que reformule o título, atribuindo à instituição ("segundo a UFSC"), e pare ali.
2) "bridge_lead": UMA frase neutra (até 35 palavras) que ligue o assunto à exigência de comprovação de proficiência em língua estrangeira,
   comum em muitos programas de pós-graduação, cujas regras cada programa define. Você receberá um "PADRÃO DA TRANSIÇÃO": reescreva essa
   frase com outras palavras e pequenas adaptações ao tema (por exemplo, citar mestrado, doutorado, edital ou seleção), mantendo a mesma
   ideia e um tom natural. NÃO copie o padrão palavra por palavra e NÃO faça afirmações sobre a notícia, sobre a área ou sobre o mundo
   acadêmico em geral. Proibido: "cada vez mais", "internacional", "referências", "tendência". Não prometa aprovação, não afirme que o
   certificado de alguém será aceito e não cite produtos ou marcas.

Responda APENAS com JSON válido: {"body": ["..."], "bridge_lead": "..."}"""

BANNED = ["aprovação garantida", "garantimos", "vai aceitar", "fique fluente", "100%"]
BANNED_BODY = ["trecho", "a fonte não", "não há mais detalhes", "não traz", "não informa", "o título indica", "não detalha", "sem detalhar"]
BANNED_LEAD = ["cada vez mais", "internacional", "internacionais", "referências", "tendência", "diferentes países"]


def numbers(text: str) -> set:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text))


def validate(out: dict, source_text: str) -> str:
    """Retorna '' se válido; senão, o motivo da rejeição."""
    body, lead = out.get("body"), out.get("bridge_lead", "")
    if not isinstance(body, list) or not 1 <= len(body) <= 2 or not all(isinstance(p, str) and p.strip() for p in body):
        return "body inválido"
    if not isinstance(lead, str) or not lead.strip():
        return "bridge_lead ausente"
    whole = " ".join(body) + " " + lead
    if any(len(p) > 520 for p in body) or len(lead) > 330:
        return "texto longo demais"
    if "http" in whole.lower() or "www." in whole.lower():
        return "contém link"
    if not numbers(whole) <= numbers(source_text):
        return f"números fora da fonte: {sorted(numbers(whole) - numbers(source_text))}"
    low = whole.lower()
    if any(b in low for b in BANNED):
        return "promessa proibida"
    if any(b in " ".join(body).lower() for b in BANNED_BODY):
        return "texto fala do que falta na fonte"
    if any(b in lead.lower() for b in BANNED_LEAD):
        return "transição com generalização"
    if lead.strip() in PATTERNS:
        return "transição idêntica ao padrão"
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=20)
    args = ap.parse_args()
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        print("Sem ANTHROPIC_API_KEY: enriquecimento de notícias ignorado.")
        return 0
    import anthropic
    client = anthropic.Anthropic()

    todo = []
    for f in sorted(NEWS_DIR.glob("*.json"), reverse=True):
        n = json.loads(f.read_text(encoding="utf-8"))
        if n.get("enrich_v") != ENRICH_V:
            todo.append((f, n))
    done = rejected = 0
    for f, n in todo[: args.max]:
        src = f"{n['title']}\n{n.get('summary', '')}\n{n['published'][:10]}"
        pattern = PATTERNS[int(hashlib.sha1(n["slug"].encode()).hexdigest(), 16) % len(PATTERNS)]
        prompt = (f"TÍTULO: {n['title']}\nFONTE: {n['source']}\nDATA: {n['published'][:10]}\n"
                  f"TRECHO: {n.get('summary') or '(a fonte não ofereceu trecho; use apenas o título)'}\n"
                  f"PADRÃO DA TRANSIÇÃO: {pattern}")
        try:
            msg = client.messages.create(model=MODEL, max_tokens=700, system=SYSTEM,
                                         messages=[{"role": "user", "content": prompt}])
            text = "".join(b.text for b in msg.content if b.type == "text").strip()
            text = re.sub(r"^```(?:json)?\n|\n```$", "", text)
            out = json.loads(text)
        except Exception as e:  # noqa: BLE001
            print(f"  ! {n['slug'][:50]}: {type(e).__name__}: {str(e)[:80]}")
            rejected += 1
            continue
        why = validate(out, src)
        if why:
            print(f"  - rejeitado ({why}): {n['title'][:60]}")
            rejected += 1
            continue
        n["body"] = [p.strip() for p in out["body"]]
        n["bridge_lead"] = out["bridge_lead"].strip()
        n["enrich_v"] = ENRICH_V
        f.write_text(json.dumps(n, ensure_ascii=False, indent=2), encoding="utf-8")
        done += 1
    print(f"Enriquecidas: {done} | rejeitadas/erro: {rejected} | pendentes: {max(0, len(todo) - args.max)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
