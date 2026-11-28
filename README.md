# Proficiência na Pós — site de afiliados (SEO + GEO + e-mail)

Site estático em Python (sem servidor, custo ~zero) sobre provas de proficiência em línguas para mestrado e doutorado.
Os artigos entram no ar sozinhos na data programada.

## Como funciona o automático
1. `content/article_map.csv`: mapa dos 30 artigos (palavra-chave, intenção, data).
2. `content/articles/*.md`: artigos. Só vão ao ar os com `status: published` e `date` <= hoje.
3. `.github/workflows/publish.yml`: toda segunda e quinta o GitHub reconstrói o site e publica na Vercel.
4. Opcional: `scripts/draft_article.py` rascunha os artigos que faltam com a API da Anthropic (`status: review`).

Já escritos: 6 artigos (1 a 6 do mapa). Faltam 24.

## Hospedagem: Vercel, no domínio extremedoctors.com.br
O site tem domínio próprio, separado do Portrait Hunter. Não é preciso rewrite nem subpasta (o gerador ainda aceita `base_path` em `site.json`, caso um dia você queira servir em subpasta).

### Passo a passo
1. **Repositório**: crie um repositório no GitHub com esta pasta e envie o código.
2. **Projeto na Vercel**: crie um projeto (ex.: `extremedoctors`) sem framework. Anote o `VERCEL_PROJECT_ID` e o `VERCEL_ORG_ID` (Project Settings > General; ou rode `npx vercel link` localmente e veja `.vercel/project.json`).
3. **Token**: crie um token em vercel.com/account/tokens.
4. **Secrets no GitHub** (Settings > Secrets and variables > Actions): `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`.
5. **Primeiro deploy**: rode o workflow "Publicar site (Vercel)" manualmente (Actions > Run workflow).
6. **Domínio**: na Vercel, Project > Settings > Domains, adicione `extremedoctors.com.br` e `www.extremedoctors.com.br`. A Vercel mostra os registros DNS exatos a criar no seu provedor de domínio (por exemplo, no Registro.br). Use os valores que ela indicar. Defina um dos dois como principal e redirecione o outro.
7. **Teste**: abra `https://extremedoctors.com.br/`. A propagação do DNS pode levar de minutos a algumas horas.
8. **Search Console**: adicione a propriedade do domínio e envie `https://extremedoctors.com.br/sitemap.xml`.

### Outros itens
- E-mail de contato: o `site.json` usa `contato@extremedoctors.com.br`. Crie essa caixa (ou troque por outro e-mail) antes de publicar.
- Crie a conta do provedor de e-mail, copie a URL do formulário para `email_form_action` e monte a automação com `emails/sequencia-boas-vindas.md`.
- Na Hotmart, solicite a afiliação do **Curso de Proficiência em Inglês** (por aprovação) e cole o **Hotlink original** em `site.json > products.curso_ingles.url`.
- Material de isca: checklist do edital + plano de 30 dias (conteúdo-base nos artigos 4 e 5).

### Anúncios e pixel (LGPD)
Para formar audiências de remarketing, instale o pixel (Meta/Google) **com aviso de cookies e consentimento** e atualize a política de privacidade. O site já tem uma política-modelo para você revisar.

## Google Analytics 4 e Search Console
O código já está pronto e fica **desligado** até você preencher dois campos em `site.json`:

| Campo | O que colocar |
|---|---|
| `ga4_measurement_id` | O ID de medição do GA4 (formato `G-XXXXXXXXXX`) |
| `gsc_verification` | O conteúdo da meta tag de verificação do Search Console (só o valor de `content`) |

- **GA4 com consentimento (LGPD):** o Analytics só é carregado depois que o visitante clica em "Aceitar" no aviso de cookies. Recusar não carrega nada. O rodapé tem "Preferências de cookies" para mudar a escolha.
- **Eventos extras** (só com consentimento): `affiliate_click` (clique em links da Hotmart) e `generate_lead` (envio do formulário de e-mail). Marque `generate_lead` como evento-chave no GA4.
- **Política de privacidade:** o texto passa a mencionar o GA4 automaticamente quando o ID está preenchido.

### Passo a passo
1. **GA4:** analytics.google.com > Admin > criar propriedade > fluxo de dados da Web com a URL `https://extremedoctors.com.br`. Copie o ID de medição.
2. **Search Console:** search.google.com/search-console > adicionar propriedade.
   - **Prefixo do URL** (`https://extremedoctors.com.br/`) com a **meta tag HTML**: copie só o valor de `content` para `gsc_verification`, publique e clique em Verificar; ou
   - **Domínio** com um registro **TXT** no Registro.br ("Configurar endereçamento"), que cobre `www` e todas as variações.
3. Envie `https://extremedoctors.com.br/sitemap.xml` no Search Console.
4. No GA4, vincule o Search Console (Admin > Vínculos de produtos > Search Console).
5. Depois de publicar, teste: abra o site, aceite os cookies e veja o evento em tempo real no GA4 (Relatórios > Tempo real).

## Notícias (portal)
O site funciona como portal de notícias de pós-graduação, com os guias de conversão no meio da home.

- **Coleta automática:** `scripts/fetch_news.py` lê feeds públicos (lista em `news_sources.json`) a cada 4 horas pelo GitHub Actions e grava em `content/news/*.json`. Guarda só **título, trecho do feed e link da fonte**, com atribuição. Não copia a matéria inteira nem imagens.
- **Filtro e categorias:** palavras-chave de pós-graduação filtram o que entra, e regras classificam em Bolsas, Editais, Mestrado, Doutorado, Política, Pesquisa e Carreira.
- **Imagens:** capas geradas pelo site. Para fotos, crie uma chave gratuita no Pexels (pexels.com/api) e salve como secret `PEXELS_API_KEY` no GitHub; as fotos passam a ter crédito ao autor. Não use imagens de buscadores ou de outros sites.
- **Indexação:** `news_indexable` em `site.json` ("auto" indexa só notícias com trecho de pelo menos 120 caracteres; `true` indexa todas; `false` nenhuma).
- **Fontes:** em `news_sources.json`, cada fonte pode ter `feed` (URL do RSS) ou `page` (o script procura o feed na página). `title_only: true` grava só título e link (para licenças restritivas). Respeite os termos de cada fonte.
- Teste local: `python scripts/fetch_news.py --dry-run`.
- Publicidade: os botões de produtos continuam identificados como **Publicidade** (link de afiliado), como exigem a lei e as regras da Hotmart.

## Rodar localmente
```bash
pip install markdown pyyaml
python build.py --preview   # inclui rascunhos e artigos futuros (noindex)
python build.py             # só o que está publicável hoje
```

## Produtos afiliados (Hotmart)
| Produto | `site.json` | Observações |
|---|---|---|
| Curso de Proficiência em Inglês | `curso_ingles` | 20% do valor líquido (~R$ 100 em R$ 597) |
| Curso de Proficiência em Espanhol | `curso_espanhol` | 20% do valor líquido (~R$ 100 em R$ 597), cookie de 180 dias, "Você já é afiliado" confirmado |

O "receba até R$ 53,43" que a Hotmart mostra usa preços antigos: vale o que o produtor informa (20% do líquido).

## Regras do programa de afiliados (vale para os dois cursos)
- Comissão de 20% sobre o valor líquido (cerca de R$ 100 no preço de R$ 597), paga depois do prazo de garantia. Venda reembolsada não gera comissão. Sem cupom.
- **Não compre pelo próprio link** (mesmo CPF, telefone, e-mail ou endereço): anula a comissão.
- Palavras proibidas na divulgação: "vai aceitar", "aprovação garantida", "fique fluente". Pode-se dizer que o certificado "pode ser aceito; quem decide é a coordenação".
- **Sem anúncio pago com a marca ou o nome da professora.**
- **Nenhuma promessa** de aprovação, de aceitação automática ou de fluência.
- Dados do produtor (alunos, programas) só com "segundo o produtor".

O conteúdo e o script de rascunhos já seguem essas regras. Releia a página do produto na Hotmart de tempos em tempos: as regras podem mudar.

## Antes de publicar, confira
- Preço e comissão: o produtor informa R$ 597 e cerca de R$ 100 por venda (20% do valor líquido). O "receba até" da Hotmart usa preços antigos e não vale.
- Divulgação de afiliado visível; links com `rel="sponsored"` (já automático).
- As páginas de privacidade e divulgação são modelos: revise.
- Nada de promessa de resultado.
- Rascunhos automáticos: revisar antes de mudar para `published` (nunca citar regra de instituição específica sem conferir).
