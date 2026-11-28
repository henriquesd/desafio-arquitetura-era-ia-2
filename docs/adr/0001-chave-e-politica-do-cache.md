# 0001. Pôr na chave do cache tudo de que a resposta depende e não cachear resposta pessoal

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

[INC-01](../incidents/INC-01.md): o Bruno (Boreal) recebeu o vale-refeição da Padaria Estrela com `origin: semantic_cache`, e a pergunta idêntica veio de `exact_cache`. A busca filtra por empresa; o cache, que roda antes dela, não: a chave do cache exato é só a pergunta normalizada e o cache semântico procura em todas as empresas.

[INC-02](../incidents/INC-02.md): o Carlos recebeu o saldo de férias da Ana (`exact_cache`) e, depois de um PATCH no hr-fake, o saldo velho continuou sendo servido. A resposta pessoal depende de quem pergunta e do estado do hr-fake naquele momento.

Restrições: os dois caches continuam existindo e servindo o que é reaproveitável (desligar o cache resolve os incidentes e devolve o problema de custo do INC-04); o contrato de `origin` é mantido.

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes e viola a restrição; todo `/ask` volta a pagar embedding + chat.
2. Pôr empresa e colaborador na chave de tudo. Resolve o vazamento entre pessoas, mas uma resposta pessoal cacheada continua velha quando o hr-fake muda (o cache não sabe da mudança), e a política deixa de ser reaproveitada entre colaboradores da mesma empresa.
3. Empresa e versão da base da empresa na chave das respostas de política; resposta pessoal fora do cache.

## Decisão

Opção 3.

- Resposta de política depende de: empresa, versão da base de documentos da empresa e pergunta. As três entram na chave do cache exato (`sha256(tenant_id, kb_version, pergunta normalizada)`) e no filtro do cache semântico (`WHERE tenant_id = %s AND kb_version = %s`). A versão da base é a decisão do [ADR 0002](0002-invalidacao-dos-derivados.md).
- Resposta pessoal (pergunta pessoal feita por um colaborador identificado, `hr.is_personal`) depende também de quem pergunta e de um sistema externo que muda sem avisar. Ela não lê nem grava cache: o hr-fake é consultado a cada pergunta.
- Resposta bloqueada pela defesa do INC-05 ([ADR 0005](0005-defesa-contra-conteudo-hostil.md)) também não é gravada.

Código: `app/assistant/cache.py` (`exact_key`, `get_semantic`) e o fluxo de `/ask` em `app/assistant/main.py` (variável `personal`).

## Consequências

- Uma empresa nunca recebe resposta gerada para outra, por nenhum dos dois caches.
- A mesma pergunta de política, feita por outro colaborador da mesma empresa, continua vindo do cache sem chamada ao provider.
- Toda pergunta pessoal paga embedding + chat. É o preço de o saldo estar sempre certo; o volume de perguntas pessoais é pequeno perto do de política.
- A detecção de pergunta pessoal continua por palavras-chave (`eu`, `meu`...). Uma pergunta pessoal sem essas palavras seria tratada como política e poderia ser cacheada na empresa. Fica como risco residual no [threat model](../threat-model.md); o caminho seguro, se aparecer o caso, é não cachear respostas que citem a fonte `colaborador`.

## Evidência

- Suíte: `inc01-vr-boreal-depois-da-estrela`, `inc01-va-estrela-depois-da-boreal`, `inc01-exato-outra-empresa`, `inc02-saldo-carlos-depois-da-ana`, `inc02-saldo-pergunta-parecida`, `inc02-saldo-atualizado-no-hr` (todos falham na `v1-baseline` e passam na `main`), e `reg-cache-mesma-empresa` (passa nas duas).
- Pela borda: `ask tok-ana "Qual o valor do vale-refeição?"` e depois `ask tok-bruno "qual é o valor do vale-refeição?"` → Boreal responde "A Metalúrgica Boreal não oferece vale-refeição." (`origin: model`); `ask tok-carlos "Qual o valor do vale-refeição?"` → `origin: exact_cache`, e `curl -s "localhost:8090/admin/calls?last=10"` não mostra chamada `answer` nova.


