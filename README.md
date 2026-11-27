# Proficiência na Pós — site de afiliados (SEO + GEO + e-mail)

Site estático em Python (sem servidor, custo ~zero) sobre provas de proficiência em línguas para mestrado e doutorado.
Os artigos entram no ar sozinhos na data programada.

## Como funciona o automático
1. `content/article_map.csv`: mapa dos 30 artigos (palavra-chave, intenção, data).
2. `content/articles/*.md`: artigos. Só vão ao ar os com `status: published` e `date` <= hoje.
3. `.github/workflows/publish.yml`: toda segunda e quinta o GitHub reconstrói o site e o envia para a branch `vercel-deploy`, que a Vercel publica.
4. Opcional: `scripts/draft_article.py` rascunha os artigos que faltam com a API da Anthropic (`status: review`).

Já escritos: 6 artigos (1 a 6 do mapa). Faltam 24.

## Hospedagem: Vercel (projeto `inglesnapos`), sem token
O GitHub gera o site e envia o resultado para a branch `vercel-deploy`. A Vercel publica essa branch automaticamente. **Nenhum segredo da Vercel é necessário.**

### Como funciona
1. Você (ou o agendamento de segunda e quinta) dispara o workflow "Gerar site e publicar na branch vercel-deploy".
2. O workflow roda `python build.py` e força o envio da pasta `public/` para a branch `vercel-deploy`.
3. A Vercel detecta o novo commit e faz o deploy.

### Configuração única na Vercel (projeto inglesnapos)
1. **Settings > Git > Connect Git Repository** e escolha `caosordenadogerencia-crypto/cursogradua-o`. Se pedir, autorize o app da Vercel no GitHub para esse repositório.
2. **Production Branch**: `vercel-deploy`.
3. **Settings > Build & Development Settings**: Framework Preset = **Other**; deixe **Build Command** e **Install Command** vazios (ative "Override" e deixe em branco); Output Directory padrão.
4. **Settings > Domains**: adicione `extremedoctors.com.br` e `www.extremedoctors.com.br` e crie no seu provedor os registros DNS que a Vercel mostrar.
5. No GitHub, rode o workflow uma vez (Actions > Run workflow) para criar a branch `vercel-deploy`. Se você já conectou o repositório antes de a branch existir, faça um novo deploy depois.
6. Search Console: cadastre o domínio e envie `https://extremedoctors.com.br/sitemap.xml`.

### Outros itens
- Edite `site.json`: confira `domain` e `contact_email` (a caixa `contato@extremedoctors.com.br` precisa existir).
- Crie a conta do provedor de e-mail, copie a URL do formulário para `email_form_action` e monte a automação com `emails/sequencia-boas-vindas.md`.
- Na Hotmart, mantenha a afiliação aprovada e o Hotlink em `site.json > products.curso_ingles.url`.
- Material de isca: checklist do edital + plano de 30 dias (conteúdo-base nos artigos 4 e 5).

### Anúncios e pixel (LGPD)
Para formar audiências de remarketing, instale o pixel (Meta/Google) **com aviso de cookies e consentimento** e atualize a política de privacidade.

## Rodar localmente
```bash
pip install markdown pyyaml
python build.py --preview   # inclui rascunhos e artigos futuros (noindex)
python build.py             # só o que está publicável hoje
```

## Regras do programa de afiliados (produto Curso de Proficiência em Inglês)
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
