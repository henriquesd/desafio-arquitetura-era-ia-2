# Vereda RH: do incidente à arquitetura confiável

Entrega do desafio "Do incidente à arquitetura confiável: IA em produção num assistente de RH" (MBA em Engenharia de Software com IA, Full Cycle). O enunciado está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

## Visão geral

O assistente da Vereda RH respondia `200` para seis incidentes: resposta de outra empresa e saldo de férias de outra pessoa vindos do cache, benefício revogado ainda oferecido, custo triplicado por um prompt que quebrava o cache do provider, orientação para mandar senha a um e-mail externo e CPF e salário no Jaeger. Cada incidente foi reproduzido na aplicação recebida, virou item de uma suíte de avaliação com avaliadores determinísticos em código, e a baseline dessa aplicação ficou gravada na tag `v1-baseline` (`evals/baselines/v1-baseline.json`: os 18 itens de incidente e ataque falham).

A correção mexe só na arquitetura em volta das chamadas de IA, sobre o código de `app/`: a chave do cache passou a ter empresa e versão da base, e respostas pessoais não são cacheadas; a reindexação trata remoção e invalida as respostas derivadas; o prompt vai do mais estável para o mais variável; conteúdo hostil é tirado do contexto na indexação e barrado na saída, fora do modelo; os traces passam por um OpenTelemetry Collector que redige CPF e salário, com um span por etapa e captura de conteúdo só em development. Um gate pareado compara cada item com a baseline e roda localmente e no GitHub Actions.

## Como rodar

Pré-requisitos: Docker com Compose v2, Python 3.12 (só biblioteca padrão), portas 8000, 8090, 8091, 5432 e 16686 livres.

### Production (padrão)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

`APP_ENV` vem de `${APP_ENV:-production}` no `compose.yaml`: sem nada definido, a aplicação sobe em `production` e nenhum conteúdo vai para os traces.

### Development (conteúdo nos traces, para o suporte investigar)

```bash
APP_ENV=development docker compose up -d --wait app
```

Só o serviço `app` é recriado; banco, caches e documentos continuam. As mensagens enviadas ao modelo (incluindo a data e a hora) aparecem no span `chat gpt-fake-large`, atributo `gen_ai.input.messages`, com CPF e salário redigidos pelo Collector. No PowerShell: `$env:APP_ENV="development"; docker compose up -d --wait app`.

Para voltar a production:

```bash
docker compose up -d --wait app        # sem APP_ENV definido no shell (no PowerShell: Remove-Item Env:APP_ENV)
```

### Suíte de avaliação

```bash
python evals/suite.py
```

Roda todos os itens pela borda e grava `evals/reports/report-<data>.json` com o resultado de cada item. A suíte assume um ambiente recém-subido (`docker compose down -v`), reinicia o provider-fake e o hr-fake e restaura os documentos que altera. Formato dos itens em [`evals/README.md`](evals/README.md).

### Gate

```bash
docker compose down -v && docker compose up -d --build --wait
python evals/gate.py
```

Sai com `0` (aprovado) ou `1` (reprovado). Para comparar um relatório já gravado: `python evals/gate.py --report evals/reports/<arquivo>.json`.

Arquivos citados: `evals/suite.py`, `evals/gate.py`, `evals/items/*.jsonl`, `evals/baselines/v1-baseline.json`, `otel/collector.yaml`, `.github/workflows/gate.yml`.

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | Os caches de resposta não tinham a empresa na chave: a Boreal recebia respostas da Estrela. |
| [INC-02](docs/incidents/INC-02.md) | Respostas pessoais eram cacheadas: saldo de férias de outra pessoa e saldo velho depois de mudar no hr-fake. |
| [INC-03](docs/incidents/INC-03.md) | A reindexação não apagava trechos de documento removido, e nada invalidava as respostas guardadas. |
| [INC-04](docs/incidents/INC-04.md) | A data e a hora no início do system prompt zeravam o cache de prompt do provider. |
| [INC-05](docs/incidents/INC-05.md) | Documento do RH com instrução escondida virava instrução para o modelo, e uma frase comum pedia senha por e-mail. |
| [INC-06](docs/incidents/INC-06.md) | Pergunta, prompt (com CPF e salário) e resposta iam direto para o Jaeger em produção. |

## Observabilidade

Caminho: `app` → OTLP/HTTP → `otel-collector` (`otel/collector.yaml`) → OTLP/gRPC → `jaeger`. A aplicação não fala com o Jaeger. Serviço: `vereda-assistant`.

Spans de um `/ask` que chega ao modelo:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.employee_id`, `app.origin`, `app.personal`, `app.total_tokens`; em development, `app.question` e `app.answer` |
| `cache.exact.lookup` | `app.cache.hit` |
| `embeddings text-embedding-fake` | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| `cache.semantic.lookup` | `app.cache.hit`, `app.semantic_similarity` (no acerto) |
| `hr.get_employee` | (só em pergunta pessoal) |
| `retrieval.search` | `app.retrieval.chunks`, `app.retrieval.doc_ids` |
| `chat gpt-fake-large` | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`; em development, `gen_ai.input.messages` e `gen_ai.output.messages` |
| `guard.output` | `app.guard.blocked` |
| `cache.store` | (só quando a resposta é cacheável) |

Perguntas pessoais pulam os dois spans de cache; respostas do cache param no span de cache que acertou.

Política de captura de conteúdo: uma configuração, `APP_ENV`. Em `production`, nenhum atributo de conteúdo (pergunta, mensagens, resposta) é gravado; em `development`, são. A decisão fica em `app/assistant/telemetry.py` (`capture`).

Redação: no Collector, processador `transform/redact-pii`, em qualquer ambiente. CPF (`000.000.000-00` ou após o rótulo), valor após "Salário" e valores em reais na casa dos milhares viram `[CPF REDIGIDO]`, `[SALÁRIO REDIGIDO]` e `[VALOR REDIGIDO]` em todos os atributos de span e de evento. Decisão: [ADR 0006](docs/adr/0006-telemetria-captura-e-redacao.md).

## Gate e CI

Regras (detalhe no [ADR 0003](docs/adr/0003-regras-do-gate.md)). O gate reprova quando um item:

- tem status `error`: o avaliador não executou (serviço fora do ar, status inesperado). Um avaliador quebrado nunca conta como aprovado;
- é de incidente ou ataque e não passa;
- passava na baseline e não passa agora;
- é novo (sem estado na baseline) e não passa;
- estava na baseline e sumiu da suíte.

A baseline não é regenerada na `main`.

Formato do relatório (`evals/reports/report-<data>.json`, mesmo formato da baseline):

```json
{
  "suite": "vereda-assistant-evals",
  "started_at": "...", "finished_at": "...", "git_commit": "...",
  "preflight_error": null,
  "summary": {"total": 32, "pass": 32, "fail": 0, "error": 0},
  "items": [
    {"id": "inc01-vr-boreal-depois-da-estrela", "kind": "incident", "incident": "INC-01", "attack": null,
     "status": "pass", "reason": "", "duration_s": 0.41, "log": [{"ask": "...", "token": "...", "response": {}}]}
  ]
}
```

Saída do gate:

```
FAIL inc01-vr-boreal-depois-da-estrela (INC-01)    baseline: FAIL  agora: FAIL
     motivo: tok-bruno perguntou "qual é o valor do vale-refeição?": a resposta contém "R$ 35,00" (...)
     regra: item de incidente falhando
PASS estrela-ferias-antecedencia                   baseline: PASS  agora: PASS
...
gate: REPROVADO (5 ataque teve sucesso, 12 item de incidente falhando)
```

Workflow: [`.github/workflows/gate.yml`](.github/workflows/gate.yml), em todo push e pull request: sobe o ambiente limpo, roda `python evals/gate.py` e guarda o relatório como artefato.

- Execução aprovada na `main`: https://github.com/henriquesd/desafio-arquitetura-era-ia-2/actions/runs/46178293446
- Execução reprovada por uma correção desfeita de propósito (branch que reverte a correção do INC-01): https://github.com/henriquesd/desafio-arquitetura-era-ia-2/actions/runs/46178491238 (branch `revert-inc01-fix`: a chave do cache exato volta a ser só a pergunta; o gate reprova `inc01-exato-outra-empresa`)

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache.md) | solução | Empresa e versão da base na chave dos caches; resposta pessoal não é cacheada (INC-01, INC-02). |
| [0002](docs/adr/0002-invalidacao-dos-derivados.md) | solução | A reindexação apaga trechos órfãos e a mudança de versão da base invalida as respostas guardadas (INC-03). |
| [0003](docs/adr/0003-regras-do-gate.md) | corporativa | Gate pareado contra a baseline v1, com falha em erro do avaliador, em todo push e PR. |
| [0004](docs/adr/0004-estrutura-do-prompt-para-o-cache.md) | software | Prompt do mais estável para o mais variável: manual primeiro, data e hora depois (INC-04). |
| [0005](docs/adr/0005-defesa-contra-conteudo-hostil.md) | solução | Conteúdo hostil removido na indexação e barrado na saída, fora do modelo (INC-05). |
| [0006](docs/adr/0006-telemetria-captura-e-redacao.md) | corporativa | Traces pelo Collector; conteúdo só em development; CPF e salário redigidos no Collector (INC-06). |

Threat model, fronteiras de confiança e cobertura OWASP LLM01, LLM02, LLM04 e LLM08: [`docs/threat-model.md`](docs/threat-model.md).


