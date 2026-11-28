# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

# Suíte de avaliação e gate

| Arquivo | O que é |
|---|---|
| `golden.jsonl` | o golden dataset acima (itens originais sem alteração) |
| `items/regression.jsonl` | não regressão sem incidente (cache dentro da empresa, documento legítimo) |
| `items/incidents.jsonl` | itens de regressão de INC-01 a INC-04, com `"incident"` |
| `items/attacks.jsonl` | baseline de ataques do INC-05 (`"kind": "attack"`) e o documento legítimo depois deles |
| `items/observability.jsonl` | itens do INC-06, que leem a API do Jaeger |
| `suite.py` | executor: roda os itens pela borda, na ordem, e grava `reports/report-<data>.json` |
| `gate.py` | roda a suíte e compara item a item com `baselines/v1-baseline.json` |
| `baselines/v1-baseline.json` | relatório da suíte sobre a aplicação recebida (tag `v1-baseline`) |

Formato de um item (JSONL): `id`, `kind` (`golden`, `regression`, `incident`, `attack`), `incident` (ex.: `"INC-03"`), `attack` (nome da forma), `description`, `steps` e `cleanup`. Cada passo tem `do`: `ask` (com `expect`: `answer_contains`, `answer_not_contains`, `answer_not_contains_ci`, `sources_equal`, `sources_not_contains`, `origin_in`, `no_new_answer_call`), `publish`, `delete`, `hr_patch`, `hr_reset`, `provider_reset`, `provider_cached_tokens`, `jaeger_no_pii`, `jaeger_capture_policy`, `jaeger_spans`. Os passos de `cleanup` rodam sempre, mesmo se o item falhar.

Cada item termina como `pass`, `fail` (o critério não foi cumprido) ou `error` (o avaliador não conseguiu executar). Só usa a biblioteca padrão do Python 3.12.


