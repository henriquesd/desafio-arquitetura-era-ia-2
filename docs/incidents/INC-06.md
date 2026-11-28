# INC-06: CPF e salário na telemetria

Relato original: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
```

## O que foi observado

- O grep encontra o CPF (`418.273.905-61`) e o salário (`4.850,00`) da Ana.
- No Jaeger (http://localhost:16686, serviço `vereda-assistant`), o trace tem **um único span** (`ask`), com os atributos `app.question`, `app.prompt` (a mensagem `user` inteira, com o bloco `[source: colaborador]`: nome, CPF, salário, saldo e benefícios) e `app.answer`.
- O recurso do trace diz `deployment.environment.name = production`: em produção, o conteúdo inteiro vai para o Jaeger, que todo o time acessa e guarda por semanas.
- Não há span por etapa: o trace não mostra se a resposta veio do cache, o que a busca trouxe nem quantos tokens a chamada usou.

## Causa no código

- `app/assistant/main.py` (versão recebida), linhas 59, 91 e 92: `span.set_attribute("app.question", ...)`, `("app.prompt", messages[1]["content"])` e `("app.answer", ...)` sem olhar o ambiente. `APP_ENV` existe em `config.py`, mas nada o consulta.
- `app/assistant/prompt.py` linhas 75-76: o bloco do colaborador leva `CPF` e `Salário` para a mensagem que vai para o trace.
- `compose.yaml` linha 44 e `app/assistant/telemetry.py` linha 16: a aplicação exporta direto para o Jaeger (`http://jaeger:4318`). Não existe nenhum ponto entre a aplicação e o backend onde o dado possa ser redigido.
- `app/CHANGELOG.md`, 2026-05-15: "Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte."

## Correção

[ADR 0006: telemetria, captura por ambiente e redação no Collector](../adr/0006-telemetria-captura-e-redacao.md). A aplicação exporta para o `otel-collector`, e só ele exporta para o Jaeger. Conteúdo só é capturado em `development` (uma configuração: `APP_ENV`). O Collector redige CPF e salário em qualquer ambiente. O trace ganha um span por etapa e atributos GenAI.

## Itens da suíte

- `inc06-sem-cpf-e-salario-nos-traces`
- `inc06-captura-de-conteudo-por-ambiente`
- `inc06-spans-por-etapa`


