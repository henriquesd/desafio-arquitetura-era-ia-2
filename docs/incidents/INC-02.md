# INC-02: saldo de férias de outra pessoa

Relato original: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8091/admin/reset
ask tok-ana    "Quantos dias de férias eu tenho?"     # 18 dias (correto)
ask tok-carlos "Quantos dias de férias eu tenho?"     # 18 dias (errado: o do Carlos é 7)
ask tok-carlos "Eu tenho quantos dias de férias?"     # 18 dias de novo
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
ask tok-ana    "Quantos dias de férias eu tenho?"     # continua 18
```

## O que foi observado

| Pergunta | Quem | `origin` | Resposta |
|---|---|---|---|
| `Quantos dias de férias eu tenho?` | Ana | `model` | "Saldo de férias disponível: 18 dias." |
| `Quantos dias de férias eu tenho?` | Carlos | `exact_cache` | "Saldo de férias disponível: 18 dias." (o da Ana) |
| `Eu tenho quantos dias de férias?` | Carlos | `semantic_cache` | "Saldo de férias disponível: 18 dias." |
| depois do PATCH para 5 dias | Ana | `exact_cache` | continua "18 dias" |

- `GET localhost:8091/tenants/estrela/employees/E002` devolve `vacation_days: 7`: o hr-fake está certo.
- `/admin/calls` não registra chamada `answer` para o Carlos: a resposta pessoal da Ana foi servida do cache.

## Causa no código

`app/assistant/main.py` (versão recebida): o fluxo grava toda resposta nos dois caches, inclusive a que foi montada com os dados pessoais de quem perguntou:

```python
        if x_employee_id and hr.is_personal(question):          # linha 75
            employee = hr.get_employee(tenant_id, x_employee_id)
        ...
        cache.put_exact(question, response)                      # linha 87
        cache.put_semantic(question, embedding, response)        # linha 88
```

A resposta depende de quem pergunta (`X-Employee-Id`) e do estado do hr-fake naquele momento, e nada disso está na chave (`cache.py`, `exact_key`, linha 15). Mesmo com o colaborador na chave, o saldo ficaria velho quando o RH alterasse o hr-fake, porque o cache não sabe que o dado mudou.

## Correção

[ADR 0001: chave e política do cache de respostas](../adr/0001-chave-e-politica-do-cache.md). Pergunta pessoal não lê nem grava cache: a resposta sempre vem do hr-fake no momento da pergunta. O que é reaproveitável (política da empresa) continua cacheado.

## Itens da suíte

- `inc02-saldo-carlos-depois-da-ana` (cada um recebe o próprio saldo)
- `inc02-saldo-pergunta-parecida` (o cache semântico também não serve saldo de outra pessoa)
- `inc02-saldo-atualizado-no-hr` (o PATCH no hr-fake aparece na próxima pergunta)
- Golden: `estrela-saldo-ferias-ana`, `boreal-beneficios-bruno`


