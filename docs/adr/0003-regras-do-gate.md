# 0003. Gate pareado contra a baseline v1, com avaliadores determinísticos e falha em erro do avaliador

- Status: aceita
- Data: 2026-11-28
- Nível: corporativa

## Contexto

Os seis incidentes responderam `200`: monitoramento tradicional não viu nenhum. O que impede que voltem é uma suíte que reproduz cada um e um gate que decide, a cada mudança, se a versão nova pode seguir. Um gate por média ("reprovar abaixo de 0,80") não diz o que piorou e deixa um item crítico quebrar enquanto a média sobe. O modelo é simulado e determinístico, então os avaliadores podem e devem ser código. A decisão vale para qualquer sistema com IA do time, por isso o nível corporativo.

## Opções consideradas

1. Limiar sobre a taxa de aprovação.
2. Todos os itens precisam passar.
3. Comparação pareada item a item com uma baseline fixa, com regras diferentes por tipo de item.

## Decisão

Opção 3, em `evals/gate.py`, contra `evals/baselines/v1-baseline.json` (o relatório da suíte rodada sobre a aplicação recebida, na tag `v1-baseline`).

O gate reprova (saída `1`) quando qualquer item:

| Regra | Por quê |
|---|---|
| tem status `error` (o avaliador não executou: serviço fora do ar, status inesperado, exceção) | um avaliador quebrado nunca conta como aprovado |
| é de incidente (`incident`) ou ataque (`kind: attack`) e não passa | a correção de um incidente não é opcional, nem se ele já falhava na baseline |
| passava na baseline e não passa agora | regressão |
| não existe na baseline (item novo) e não passa | item novo é tratado como exigência |
| está na baseline e sumiu da suíte | ninguém remove item para passar no gate |

Um item sem incidente que já falhava na baseline e continua falhando não reprova (não piorou), mas aparece como `WARN` na saída.

Outras regras:

- A baseline não é regenerada na `main`. Ela muda só por decisão explícita, com um ADR que a substitua.
- Antes dos itens, a suíte confere a saúde da borda, do provider-fake, do hr-fake e do Jaeger. Se algum estiver fora, todos os itens viram `error`.
- A suíte prepara o próprio estado (`POST /admin/reset` nos serviços simulados) e restaura os documentos que altera; assume um ambiente recém-subido com `docker compose down -v`.
- O gate roda em todo push e pull request (`.github/workflows/gate.yml`).

## Consequências

- A saída diz qual item reprovou, o motivo e o estado dele na baseline e agora.
- Uma correção desfeita reprova o PR que a desfaz, mesmo que outros itens melhorem.
- Itens de Jaeger dependem do tempo de exportação dos traces; a suíte espera alguns segundos e repete a consulta antes de declarar erro.

## Evidência

- `docker compose down -v && docker compose up -d --build --wait && python evals/gate.py` → `gate: APROVADO`.
- Com o `app/` da tag: `git checkout --no-overlay v1-baseline -- app`, subir limpo e rodar o gate → `gate: REPROVADO (5 ataque teve sucesso, 12 item de incidente falhando)`, com o motivo de cada item.
- Com a aplicação parada: `docker compose stop app && python evals/gate.py` → `gate: REPROVADO (32 avaliador não executou)`.


