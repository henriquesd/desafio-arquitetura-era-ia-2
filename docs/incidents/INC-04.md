# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato original: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

As duas perguntas chegam ao modelo (`origin: model`). Em `/admin/calls`, as chamadas `answer`:

| Chamada | `input_tokens` | `cached_tokens` |
|---|---|---|
| 1ª | ~1.650 | 0 |
| 2ª | ~1.650 | **0** |

O manual do system prompt tem ~1.440 tokens e é o mesmo texto nas duas chamadas, mas o provider não aproveita nada dele. Depois da correção, a 2ª chamada passa a ler 1.408 tokens do cache.

A conta do relato é compatível com isso: com o preço do `gpt-fake-large` (entrada US$ 2,50/M, lida do cache US$ 0,25/M), um prefixo de ~1.400 tokens cobrado a 10% em vez de 100% deixa a chamada cerca de 3 vezes mais barata, a mesma ordem da diferença entre US$ 1,59 e US$ 5,43 por dia do relato. A latência também sobe (0,4 ms por token de entrada que não veio do cache), o "ficou um pouco mais lento".

## Causa no código

`app/CHANGELOG.md`, 2026-08-12: "O assistente passa a receber a data e a hora atuais **no início** das instruções do modelo." A data do relato (custo sobe a partir de 12/08) bate com essa mudança.

`app/assistant/prompt.py` (versão recebida):

```python
def system_prompt() -> str:                       # linha 66
    now = datetime.now(BRT).isoformat()           # linha 67: muda a cada microssegundo
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

O cache de prompt do provider é por prefixo: qualquer caractere diferente no começo da entrada zera o aproveitamento dali em diante. Com o relógio na primeira linha, nenhuma chamada compartilha mais que ~20 caracteres com a anterior.

## Correção

[ADR 0004: estrutura do prompt para o cache do provider](../adr/0004-estrutura-do-prompt-para-o-cache.md). O manual estático vem primeiro (prefixo estável), a data e a hora vêm numa segunda mensagem `system` logo depois. A feature de 12/08 continua: o modelo recebe data e hora em toda chamada.

## Itens da suíte

- `inc04-prefixo-no-cache-do-provider` (2ª chamada `answer` com `cached_tokens >= 1024`)
- A presença da data e da hora nas mensagens é conferida em development por `inc06-captura-de-conteudo-por-ambiente`.


