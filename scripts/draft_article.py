#!/usr/bin/env python3
"""Gera rascunhos dos artigos do mapa que ainda não existem, usando a API da Anthropic.

Uso:
  ANTHROPIC_API_KEY=... python scripts/draft_article.py --max 2

Por padrão grava com status 'review' (NÃO publica). Para publicar automaticamente
defina AUTO_PUBLISH=1 -- não recomendado em conteúdo jurídico sem revisão humana.
"""
import argparse
import csv
import datetime as dt
import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "content" / "article_map.csv"
OUT = ROOT / "content" / "articles"
MODEL = os.environ.get("DRAFT_MODEL", "claude-sonnet-5-5")

SYSTEM = """Você escreve artigos em português do Brasil para um site informativo sobre provas de proficiência em línguas estrangeiras para mestrado e doutorado.
Regras obrigatórias:
- Conteúdo útil, específico e prático, para candidatos e alunos de pós-graduação. Sem enrolação.
- NUNCA prometa aprovação, aceitação automática de certificado ou fluência. Cada programa decide as suas regras:
  sempre oriente o leitor a conferir o regulamento/edital e a confirmar com a coordenação.
- NUNCA invente regras de instituições específicas, notas mínimas, prazos, estatísticas ou citações.
  Se não tiver certeza de um fato, não o inclua; fale em termos gerais e mande conferir na fonte oficial.
- Dados de produtos de terceiros (número de alunos, programas que aceitam) só com "segundo o produtor".
- Não use cupons nem sugira anúncio pago com a marca de terceiros.
- Use H2/H3, listas e, quando útil, uma tabela. 900 a 1400 palavras.
- Voz: segunda pessoa ("você"), direta, acolhedora e com leve bom humor. Parágrafos curtos, títulos que respondem a perguntas
  ou indicam passos, sem jargão desnecessário. Nada de "textão": quebre o texto com componentes.
- Componentes (use pelo menos 2 por artigo), sintaxe de callout com texto indentado em 4 espaços:
    !!! dica "Título curto"
        Texto da dica.
  Tipos: dica, atencao, exemplo, importante, nota, passo. Use também tabelas e listas numeradas.
- Comece o artigo com 2 a 4 linhas que reconheçam a dúvida do leitor, antes do primeiro H2.
- Links internos: use /slug-do-artigo/ apenas para slugs listados no mapa fornecido.
- Responda SOMENTE com o arquivo Markdown, começando por front matter YAML com os campos:
  title, description (até 155 caracteres), date, status, cluster, resumo (1-2 frases), faq (3 itens com q e a).
- Se o mapa indicar produto e destino, inclua no front matter, depois de cluster:
  cta:
    produto: <produto do mapa>
    destino: <produto|vendas do mapa>
    posicao: <fim, ou ambos quando destino for vendas>
  Não escreva botões nem links de afiliado no corpo do texto: o site insere o CTA sozinho.
"""


def load_rows():
    with open(MAP, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=2)
    args = ap.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Defina ANTHROPIC_API_KEY.", file=sys.stderr)
        return 1
    import anthropic
    client = anthropic.Anthropic()

    rows = load_rows()
    slugs = "\n".join(f"- /{r['slug']}/ : {r['titulo']}" for r in rows)
    status = "published" if os.environ.get("AUTO_PUBLISH") == "1" else "review"
    done = 0

    for r in sorted(rows, key=lambda r: r["publicar_em"]):
        target = OUT / f"{r['slug']}.md"
        if target.exists():
            continue
        if done >= args.max:
            break
        prompt = (f"Escreva o artigo.\nTítulo: {r['titulo']}\nPalavra-chave principal: {r['palavra_chave_principal']}\n"
                  f"Intenção de busca: {r['intencao']}\nCluster: {r['cluster']}\n"
                  f"Data de publicação: {r['publicar_em']}\nStatus no front matter: {status}\n"
                  f"Produto do CTA: {r.get('produto','nenhum')} | Destino: {r.get('destino','')}\n\n"
                  f"Slugs disponíveis para links internos:\n{slugs}")
        msg = client.messages.create(model=MODEL, max_tokens=6000, system=SYSTEM,
                                     messages=[{"role": "user", "content": prompt}])
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        text = re.sub(r"^```(?:markdown|md)?\n|\n```$", "", text)
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if not m:
            print(f"[{r['slug']}] resposta sem front matter; ignorado")
            continue
        try:
            meta = yaml.safe_load(m.group(1))
            assert meta.get("title") and meta.get("description")
        except Exception as e:  # noqa: BLE001
            print(f"[{r['slug']}] front matter inválido ({e}); ignorado")
            continue
        target.write_text(text + "\n", encoding="utf-8")
        print(f"[{r['slug']}] rascunho gerado com status={status}")
        done += 1

    print(f"{done} rascunho(s) gerado(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
