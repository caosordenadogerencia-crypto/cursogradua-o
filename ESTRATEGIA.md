# Estratégia de artigos e botões (CTA)

Objetivo: atrair quem pesquisa sobre a prova de proficiência, ajudar de verdade e, quando fizer sentido, levar a pessoa à página do curso. Cada artigo tem **um papel** e **um destino**.

## Os três papéis dos artigos
| Papel | O leitor está... | Exemplos | Botão |
|---|---|---|---|
| **Aprender** (topo) | descobrindo como a prova funciona | guia geral, dicionário, doutorado, TOEFL/IELTS | **Página do produto** no fim (discreto) |
| **Treinar** (meio) | já decidiu estudar e quer técnica | falsos cognatos, grupos nominais, skimming, vocabulário, plano de 30 dias | **Página do produto** no fim |
| **Decidir** (fundo) | comparando cursos ou com prazo apertado | "vale a pena?", prazo, reprovei, comparativo de cursos, espanhol | **Página de vendas**, no começo e no fim |

- **Página do produto** (Hotmart): mais informativa, boa para quem ainda está avaliando.
- **Página de vendas** (do produtor): mais direta, boa para quem já quer comprar.
- Artigos **sem produto** (por exemplo, francês e alemão, checklist do edital) não têm botão: ficam puramente informativos e reforçam a confiança no site.

## Regras do botão
1. **Um produto por artigo**, o que combina com a língua do tema (inglês → curso de inglês, espanhol → curso de espanhol).
2. **Só entra se o produto tiver link** configurado em `site.json` (`url` = página do produto, `sales_url` = página de vendas).
3. Texto sempre neutro: **"segundo o produtor"**, sem promessa de aprovação, de aceitação do certificado ou de fluência, e com o lembrete de que cada programa decide o que aceita.
4. Divulgação visível: o botão traz "Link de afiliado" e o link usa `rel="sponsored"`.
5. Proibido pelo programa de afiliados: cupom, anúncio pago com a marca ou o nome da professora, compra pelo próprio link.

## Como configurar um artigo
No topo do arquivo `.md`, depois de `cluster:`:

```yaml
cta:
  produto: curso_ingles      # ou curso_espanhol
  destino: vendas            # ou produto
  posicao: ambos             # fim (padrão), topo ou ambos
  texto: "Ver conteúdo, preço e garantia"   # opcional
```

O mapa (`content/article_map.csv`) tem as colunas `produto` e `destino` de todos os 30 artigos, e o script de rascunhos já usa esses valores.

## Como medir (GA4)
O evento `affiliate_click` registra, para cada clique em link de afiliado: `product` (qual curso), `destination` (produto ou vendas) e a página do artigo. Só é enviado quando o visitante aceita os cookies.
- **Quais artigos geram mais cliques?** Relatório de eventos > `affiliate_click` por página.
- **Produto ou vendas converte mais cliques?** Compare o parâmetro `destination`. (A venda em si só aparece no painel da Hotmart.)

## Como evoluir
- **A cada 30 dias**, no Search Console: veja as consultas que levam ao site, as posições e o CTR. Artigos com muitas impressões e poucos cliques ganham título e descrição melhores.
- **Artigos que ranqueiam** ganham mais profundidade e links internos para os de fundo.
- **Artigos de fundo** (decidir) são prioridade de revisão, porque estão mais perto da venda.
- Se um produto tiver muitos cliques e poucas vendas na Hotmart, revise o texto do botão ou o destino.
- Links internos: cada artigo de treino aponta para o guia geral e para pelo menos um artigo de fundo.

## Cadência
Duas publicações por semana (segunda e quinta), conforme o mapa. A ordem prioriza os artigos que mais se conectam aos produtos (guia, estratégia, "vale a pena", certificado, espanhol).

## Guia de estilo (para o site não virar "textão")
**Voz:** segunda pessoa, direta e acolhedora, com leve bom humor. Reconhece a dúvida do leitor logo no começo ("Se essa dúvida passou pela sua cabeça...") e responde sem rodeio.

**Cada artigo tem:** resposta rápida (resumo), índice "Neste artigo", tabelas para comparar, callouts e perguntas frequentes. No fim, "Leia também" escolhe artigos do mesmo tema.

**Callouts** (texto indentado em 4 espaços):
```
!!! dica "Título curto"
    Texto da dica.
```
Tipos: `dica` (💡), `atencao` (⚠️), `exemplo` (🧪), `importante` (📌), `nota` (📝), `passo` (👣).

**Regras de escrita:** parágrafos curtos; títulos de seção que dizem o que o leitor vai resolver; no mínimo dois componentes por artigo; nunca prometer aprovação, fluência ou aceitação de certificado; dados do produtor sempre com "segundo o produtor".

**Home:** hero, "Qual é a sua situação?" (atalhos para os guias já publicados), "Comece por aqui", guias recentes e "Como a gente trabalha". Os atalhos ficam em `site.json` (`home_paths`, `home_start`) e só aparecem para artigos já publicados.
