# Equipe de agentes do Radar Pós

Hierarquia: **Diretor** (longo prazo) → **Gerente** (avalia e aprova) → **Analista de Dados** e **Especialista em SEO Editorial**.

| Agente | Quando roda | O que entrega |
|---|---|---|
| Analista de Dados | todo dia | `reports/analista-latest.md` e `data/metrics.json` |
| Especialista em SEO | todo dia, depois do analista | `reports/seo-latest.md` e propostas em `content/seo_overrides.json` (status `proposto`) |
| Gerente | todo dia, depois dos dois | `reports/gerente-latest.md`; aprova ou rejeita cada proposta de SEO |
| Diretor | toda segunda-feira | `reports/diretor-latest.md` (plano de 30/90 dias e prioridades) |

Só propostas **aprovadas pelo gerente** e que passam nas regras automáticas chegam ao site (título e descrição de página, nunca promessas de aprovação).
Prompts de cada agente: `agents/*.md`. Execução: `scripts/run_agents.py` (workflow `agentes.yml`).
Dados reais: configure os secrets `GA4_PROPERTY_ID` e `GA4_CREDENTIALS_JSON` (conta de serviço com leitura no GA4). Sem eles, o analista trabalha só com o inventário do site e avisa que não há métricas.
