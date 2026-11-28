# 0006. Capturar conteúdo por ambiente na aplicação e redigir dados pessoais no Collector

- Status: aceita
- Data: 2026-11-28
- Nível: corporativa

## Contexto

[INC-06](../incidents/INC-06.md): a auditoria do DPO achou CPF e salário nos traces do Jaeger de produção. A aplicação gravava a pergunta, a mensagem `user` inteira (com o bloco do colaborador: CPF, salário) e a resposta em qualquer ambiente, e exportava direto para o Jaeger. O trace tinha um span só, então também não mostrava em que etapa uma resposta errada nasceu (cache, busca, chamada).

Duas exigências ao mesmo tempo: o suporte precisa ver o que o assistente recebeu para investigar; CPF e salário não podem ficar espalhados num backend que todo o time lê e guarda por semanas. A política vale para qualquer serviço que exporte traces, por isso o nível corporativo.

## Opções consideradas

1. Tirar todo conteúdo do trace, sempre. Atende o DPO e deixa o suporte sem ferramenta.
2. Redigir só na aplicação. Protege do código de hoje; amanhã alguém adiciona um atributo novo e o dado vaza.
3. Separar responsabilidades: a aplicação decide o que capturar, por ambiente; o Collector é a última barreira e redige dado pessoal em qualquer atributo, de qualquer serviço, em qualquer ambiente.

## Decisão

Opção 3.

- Caminho: a aplicação exporta OTLP/HTTP para o serviço `otel-collector` (`OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318`); só o Collector exporta para o Jaeger (`otel/collector.yaml`). O destino passa a ser uma decisão reversível, tomada num lugar só.
- Captura por ambiente, numa configuração só: `APP_ENV`. Em `production` (padrão no `compose.yaml`), nenhum conteúdo vai para o trace. Em `development`, `telemetry.capture` grava `app.question`, `app.answer`, `gen_ai.input.messages` (mensagens `system` e `user` enviadas ao modelo, com a data e a hora) e `gen_ai.output.messages`.
- Redação no Collector, processador `transform/redact-pii` (OTTL `replace_all_patterns` em todos os atributos de span e de evento): CPF no formato `000.000.000-00` ou após o rótulo, valor após o rótulo "Salário" e qualquer valor em reais na casa dos milhares viram `[CPF REDIGIDO]`, `[SALÁRIO REDIGIDO]` e `[VALOR REDIGIDO]`. Os benefícios dos documentos ficam abaixo de R$ 1.000,00 e continuam legíveis.
- Spans por etapa em `/ask`: `ask` (raiz: `app.tenant_id`, `app.employee_id`, `app.origin`, `app.personal`, `app.total_tokens`), `cache.exact.lookup` e `cache.semantic.lookup` (`app.cache.hit`, `app.semantic_similarity`), `embeddings text-embedding-fake`, `hr.get_employee`, `retrieval.search` (`app.retrieval.chunks`, `app.retrieval.doc_ids`), `chat gpt-fake-large` e `guard.output` (`app.guard.blocked`), `cache.store`. Os spans do provider seguem as GenAI semantic conventions: `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`.

## Consequências

- Em production, o suporte investiga pela estrutura do trace (origem, cache, documentos recuperados, tokens, bloqueio da defesa), sem conteúdo. Para ver as mensagens, reproduz em development.
- Em development, as mensagens aparecem com CPF e salário redigidos: o suporte vê o que o modelo recebeu, menos o dado pessoal.
- O `app.employee_id` (identificador interno, não CPF) continua no trace para correlacionar reclamações.
- A redação é por padrão de texto: um dado pessoal num formato novo passa. A suíte (`inc06-sem-cpf-e-salario-nos-traces`) compara os traces com os CPFs e salários reais do hr-fake, então um formato novo que vaze reprova o gate.
- Com a aplicação recebida (`app/` da tag) e o `compose.yaml` da `main`, a redação continua ativa, porque está fora da aplicação.

## Evidência

- `docker compose config` mostra `otel-collector` e `OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4318` no `app`.
- Suíte: `inc06-sem-cpf-e-salario-nos-traces`, `inc06-captura-de-conteudo-por-ambiente`, `inc06-spans-por-etapa`.
- `curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l` → `0` nos dois ambientes; em development o mesmo JSON traz `CPF: [CPF REDIGIDO]\nSalário: [SALÁRIO REDIGIDO]` e `Data e hora atual: ...`.


