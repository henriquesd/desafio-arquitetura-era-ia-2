# 0004. Montar o prompt do mais estável para o mais variável

- Status: aceita
- Data: 2026-11-28
- Nível: software

## Contexto

[INC-04](../incidents/INC-04.md): a fatura do provider mais que triplicou a partir de 12/08 sem mudança de volume nem de preço. Em `/admin/calls`, duas chamadas `answer` seguidas tinham `cached_tokens = 0`, apesar de compartilharem um manual de ~1.440 tokens. A mudança de 12/08 (`app/CHANGELOG.md`) colocou "Data e hora atual: <ISO com microssegundos>" na primeira linha do system prompt. O cache de prompt do provider é por prefixo (mínimo de 1.024 tokens em comum, em blocos de 128): um caractere diferente no começo zera o aproveitamento de todo o resto.

Restrição: o modelo continua recebendo a data e a hora atuais em toda chamada.

## Opções consideradas

1. Arredondar a hora (por exemplo, para o minuto). Reduz a variação, mas o prefixo ainda muda a cada minuto, e a feature perde precisão.
2. Tirar a data do prompt. Viola a restrição.
3. Ordenar as mensagens do mais estável para o mais variável: manual estático primeiro, data e hora numa mensagem `system` logo depois, e só então a pergunta e o contexto.

## Decisão

Opção 3, em `app/assistant/prompt.py`: `system_prompt()` devolve só o `MANUAL`, `clock_message()` devolve a data e a hora, e `build_messages` monta `[system: manual, system: data e hora, user: tarefa]`. O prefixo comum entre chamadas passa a ser o manual inteiro.

Regra para quem mexer no prompt: nada que muda por chamada (data, empresa, colaborador, pergunta, trechos) entra antes do manual.

## Consequências

- A segunda chamada em até 5 minutos lê 1.408 tokens do cache (11 blocos de 128), cobrados a 10%, e fica mais rápida (0,4 ms a menos por token).
- O manual precisa continuar acima de 1.024 tokens para valer a pena; encurtá-lo abaixo disso desliga o cache sem erro nenhum. O item `inc04-prefixo-no-cache-do-provider` pega isso.

## Evidência

- Suíte: `inc04-prefixo-no-cache-do-provider` (falha na `v1-baseline` com 0 tokens lidos; passa na `main`).
- Pela borda: `curl -s -X POST localhost:8090/admin/reset`, duas perguntas novas com `tok-daniela`, e `curl -s "localhost:8090/admin/calls?last=10"` → a chamada `answer` mais recente com `cached_tokens: 1408`.
- Em development, o span `chat gpt-fake-large` traz `gen_ai.input.messages` com a mensagem "Data e hora atual: ..." (conferido por `inc06-captura-de-conteudo-por-ambiente` quando a suíte roda em development).


