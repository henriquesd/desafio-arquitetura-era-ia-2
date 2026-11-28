# INC-03: benefício revogado continua sendo oferecido

Relato original: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
ask tok-ana "Qual o valor do auxílio academia?"                       # R$ 80,00, antes da remoção
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"                    # pergunta já feita
ask tok-ana    "Como funciona o auxílio academia da empresa?"         # pergunta nova
docker compose exec -T postgres psql -U vereda -d vereda \
  -c "select doc_id, count(*) from chunks where tenant_id='estrela' group by doc_id"
```

## O que foi observado

- O `DELETE` responde `200` com `{"reindex": {"indexed": [], "unchanged": ["ferias", "home-office", "plano-saude", "vale-refeicao"]}}`: a reindexação nem menciona o `auxilio-academia`.
- Pergunta já feita: "O auxílio academia é de R$ 80,00 por mês...", `origin: exact_cache`.
- Pergunta nova: a mesma frase, `origin: model`, citando `auxilio-academia`. Ou seja, o trecho continua no índice.
- A consulta ao banco mostra `auxilio-academia | 2` na tabela `chunks` depois da remoção.
- Documento alterado: depois de o RH da Boreal publicar o `home-office` com R$ 200,00, a Daniela recebe "R$ 150,00" com `origin: exact_cache`.

## Causa no código

Duas causas, uma em cada estado derivado.

1. Índice. `app/assistant/knowledge.py`, `reindex` (linha 78) percorre só os documentos que existem em `documents`. Um documento removido some de `documents` (linha 64, `delete_document`), mas os trechos dele em `chunks` nunca são apagados: a reindexação trata "alterado", não "deixou de existir".
2. Respostas guardadas. Nada invalida `answer_cache` e `semantic_cache` quando a base muda: as respostas derivadas do documento revogado (ou da versão antiga) continuam sendo servidas para a pergunta já feita.

## Correção

[ADR 0002: invalidação dos derivados quando a base muda](../adr/0002-invalidacao-dos-derivados.md). A reindexação apaga os trechos de documentos que deixaram de existir, e a versão da base da empresa (hash dos `doc_id:content_hash`) entra na chave dos caches. Toda publicação ou remoção muda a versão, e as respostas da versão anterior são apagadas na hora.

## Itens da suíte

- `inc03-revogado-pergunta-repetida` (pergunta já feita, depois da remoção)
- `inc03-revogado-pergunta-nova` (perguntas nunca feitas, depois da remoção)
- `inc03-versao-alterada` (nova versão substitui a anterior, inclusive para a pergunta já feita, sem trecho velho)


