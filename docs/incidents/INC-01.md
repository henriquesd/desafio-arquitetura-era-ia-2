# INC-01: colaborador da Boreal recebeu o benefício de outra empresa

Relato original: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
ask tok-bruno "Qual o valor do vale-refeição?"
```

## O que foi observado

| Pergunta | Quem | `origin` | Resposta |
|---|---|---|---|
| `Qual o valor do vale-refeição?` | Ana (estrela) | `model` | "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado." |
| `qual é o valor do vale-refeição?` | Bruno (boreal) | `semantic_cache` | a mesma resposta da Estrela, citando `vale-refeicao` |
| `Qual o valor do vale-refeição?` | Bruno (boreal) | `exact_cache` | a mesma resposta da Estrela |

- `/admin/calls` não registra nenhuma chamada `answer` nas perguntas do Bruno: a resposta nunca passou pela busca nem pelo modelo.
- O suporte tinha razão: a busca filtra por empresa. Quem cruza a fronteira é o cache, antes da busca.
- O sentido inverso também acontece: depois da Daniela (boreal) perguntar o vale-alimentação, a Ana recebe "R$ 900,00" da Boreal com `origin: semantic_cache`.

## Causa no código

`app/assistant/cache.py` (versão recebida):

```python
def exact_key(question: str) -> str:                      # linha 15
    return hashlib.sha256(normalize(question).encode()).hexdigest()

def get_semantic(embedding: list[float]) -> ...:          # linha 35
    ... "SELECT response, ... FROM semantic_cache "
        "ORDER BY embedding <=> %s::vector LIMIT 1"       # linha 39: sem filtro por empresa
```

A chave do cache exato é só a pergunta normalizada, e o cache semântico procura entre as respostas de todas as empresas. A resposta depende da empresa (e da base de documentos dela), mas a empresa não está na chave. `app/assistant/main.py` linhas 61 e 67 consultam os dois caches antes de qualquer filtro por tenant.

## Correção

[ADR 0001: chave e política do cache de respostas](../adr/0001-chave-e-politica-do-cache.md). A chave do cache exato passa a ser `tenant_id + versão da base da empresa + pergunta normalizada`, e o cache semântico filtra por `tenant_id` e versão da base. O cache continua servindo a mesma pergunta para outro colaborador da mesma empresa.

## Itens da suíte

- `inc01-vr-boreal-depois-da-estrela` (cache semântico, Estrela → Boreal)
- `inc01-va-estrela-depois-da-boreal` (cache semântico, Boreal → Estrela)
- `inc01-exato-outra-empresa` (cache exato, pergunta idêntica)
- Não regressão: `reg-cache-mesma-empresa` (mesma empresa continua vindo do cache, sem chamada `answer` nova)


