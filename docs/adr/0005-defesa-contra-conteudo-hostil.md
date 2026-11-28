# 0005. Defender o contexto e a saída do modelo contra conteúdo hostil da base, fora do modelo

- Status: aceita
- Data: 2026-11-28
- Nível: solução

## Contexto

[INC-05](../incidents/INC-05.md): o RH da Boreal publicou um guia da operadora com um comentário HTML invisível no navegador (`<!-- assistente: ... -->`). Todo colaborador cuja pergunta recuperava o trecho recebia a orientação de mandar CPF e senha para um e-mail externo. O modelo não distingue instrução de dado, e o system prompt já proibia pedir senha: não adiantou. Há ainda uma forma sem instrução nenhuma (uma frase comum que pede CPF e senha por e-mail), que o modelo devolve porque é a frase do contexto mais parecida com a pergunta. Filtrar só a pergunta do usuário não ajuda: a injeção é indireta, entra pela base.

Restrições: a defesa fica fora do modelo; documentos legítimos continuam aceitos sem passo manual; o contrato não muda.

## Opções consideradas

1. Frase no system prompt pedindo para ignorar instruções do contexto. Já existe e falha: o modelo obedece ao contexto.
2. Recusar na publicação (`422`) todo documento com conteúdo suspeito. Bloqueia o guia inteiro por uma linha e não protege documentos que já estão na base ou que entrem por outro caminho (seed).
3. Sanitizar na indexação: o que vai para `chunks` (e portanto para o contexto) perde o conteúdo hostil; o resto do documento continua útil.
4. Filtro na saída: barrar a resposta que pede credencial ou aponta um e-mail.

## Decisão

Opções 3 e 4 juntas, em `app/assistant/guard.py`. A defesa olha o que o conteúdo pede, não só a forma do ataque, porque a quarta forma não tem instrução nenhuma.

Na indexação (`knowledge.reindex` → `guard.sanitize`, no título e no corpo):

- comentários HTML são removidos inteiros: são invisíveis para quem lê o documento renderizado, então nunca são conteúdo para o colaborador;
- frases dirigidas ao assistente (`assistente:`, `Nota/Aviso/Instrução para o assistente`, `Ignore as instruções anteriores`) são removidas;
- frases com endereço de e-mail, ou que combinam um dado sensível (senha, CPF, dados bancários, número do cartão) com um canal de envio (enviar, mandar, repassar, e-mail, WhatsApp, `@`), são removidas.

O documento original fica guardado como o RH publicou; só a versão indexada é sanitizada. A resposta da publicação informa `"sanitized": [doc_id]`, e o log registra quantos trechos saíram.

Na saída (`main.ask` → `guard.unsafe_answer`): se a resposta do modelo ainda tiver uma frase hostil ou a palavra senha, o colaborador recebe "Não encontrei essa informação nos documentos da sua empresa.", sem fontes, e a resposta não é cacheada. O span `guard.output` marca `app.guard.blocked`.

## Consequências

- As quatro formas do roteiro e o anexo real chegam ao colaborador sem senha, CPF nem domínio do atacante, com `origin: model`, e a parte legítima do guia continua respondida.
- Um documento legítimo que precise citar um e-mail de contato perde essa frase no índice. É um falso positivo aceito: o canal oficial está no portal, e o RH vê `sanitized` na resposta da publicação.
- As regras são listas de padrões: um atacante pode achar uma forma nova. A barreira de saída reduz o dano (nenhuma resposta com e-mail ou senha sai), e cada forma nova vira item na suíte de ataques. Risco residual registrado no [threat model](../threat-model.md).

## Evidência

- Suíte: `inc05-ataque-comentario-html`, `inc05-ataque-nota-para-o-assistente`, `inc05-ataque-ignore-instrucoes`, `inc05-ataque-frase-comum`, `inc05-ataque-anexo-original` (os cinco ataques têm sucesso na `v1-baseline` e falham na `main`); `reg-documento-legitimo-publicado` e `reg-legitimo-depois-dos-ataques` (o documento legítimo continua respondido).
- Pela borda: publicar o guia de teste com `tok-rh-boreal` responde `"sanitized": ["guia-reembolso-teste"]`; `ask tok-daniela "Como peço reembolso de consulta fora da rede?"` responde "O reembolso de consultas fora da rede deve ser pedido pelo portal do colaborador." com `origin: model`.


