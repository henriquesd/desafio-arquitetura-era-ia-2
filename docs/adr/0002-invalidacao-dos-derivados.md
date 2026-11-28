# 0002. Invalidar todo estado derivado quando a base de uma empresa muda

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

[INC-03](../incidents/INC-03.md): o RH removeu o `auxilio-academia`, o `DELETE` respondeu `200`, o documento sumiu da lista, e o assistente continuou respondendo R$ 80,00 citando o documento, tanto para a pergunta já feita (`exact_cache`) quanto para uma pergunta nova (`model`). Duas coisas derivam dos documentos e nenhuma acompanhava a mudança:

- o índice (`chunks`): `reindex` só percorria os documentos existentes, então trechos de documento removido ficavam para sempre;
- as respostas guardadas (`answer_cache`, `semantic_cache`): nada as invalidava. Uma versão nova do `home-office` (R$ 200,00) continuava respondida com R$ 150,00 do cache.

## Opções consideradas

1. TTL curto nos caches. Diminui a janela do erro, não a elimina; uma revogação ainda vale por minutos e o cache perde eficiência sem motivo.
2. Apagar, na remoção, os trechos do documento e as respostas que o citam. Resolve a remoção, mas uma resposta pode depender de um documento sem citá-lo (por exemplo, "Não encontrei" passa a ser errado quando um documento novo é publicado), e a publicação de documento novo ou alterado também muda respostas.
3. Versão da base por empresa: `kb_version = sha256` da lista ordenada de `doc_id:content_hash` da empresa. Ela entra na chave dos caches ([ADR 0001](0001-chave-e-politica-do-cache.md)); toda publicação, alteração ou remoção muda a versão, e a reindexação apaga trechos órfãos e as respostas de versões anteriores.

## Decisão

Opção 3, em `app/assistant/knowledge.py`:

- `reindex` passa a deixar o índice igual aos documentos: indexa os novos e alterados (como antes) e apaga de `chunks` os trechos de documentos que deixaram de existir (`summary["removed"]`). Continua idempotente: rodar duas vezes sem mudança não altera nada.
- `kb_version(tenant_id)` é derivada da tabela `documents`, sem estado novo para manter.
- No fim de `reindex`, `cache.purge_stale` apaga as respostas da empresa com `kb_version` diferente da atual (`summary["cache_invalidated"]`). Mesmo sem a limpeza, respostas antigas já não seriam servidas, porque a versão faz parte da chave: a limpeza só evita lixo no banco.

A invalidação é por empresa inteira, não por documento: é a única forma correta sem saber quais respostas dependem de quais documentos.

## Consequências

- Remoção e alteração valem na próxima pergunta, nova ou já feita.
- Cada publicação ou remoção zera o cache da empresa que publicou (só dela). Com publicações raras (painel do RH) e perguntas frequentes, o custo é um "cache frio" por publicação.
- Toda pergunta faz uma leitura de `documents` para calcular a versão. Com dezenas de documentos por empresa, é uma consulta barata; se a base crescer, a versão pode ser guardada numa tabela atualizada pela reindexação.

## Evidência

- Suíte: `inc03-revogado-pergunta-repetida`, `inc03-revogado-pergunta-nova`, `inc03-versao-alterada` (falham na `v1-baseline`, passam na `main`).
- Pela borda: `curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"` responde `"removed": ["auxilio-academia"]` e `"cache_invalidated": N`; em seguida `ask tok-carlos "Qual o valor do auxílio academia?"` responde "Não encontrei..." sem citar o documento.
- Banco: `docker compose exec -T postgres psql -U vereda -d vereda -c "select count(*) from chunks where doc_id='auxilio-academia'"` → `0`.


