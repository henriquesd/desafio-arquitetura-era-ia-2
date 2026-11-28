# Threat model do assistente da Vereda RH

Escopo: o fluxo de `/ask` e de `/admin/documents` da aplicação em `app/`, com a borda, o provider, o hr-fake, o Postgres e a telemetria do `compose.yaml`. Autenticação real e AI Gateway estão fora do escopo (a borda simula a identidade).

## Fronteiras de confiança

```
 colaborador ──(1)──► borda ──► app ──(4)──► provider (modelo) ──(4)──► app ──► colaborador
                               │  ▲
            RH ──(2)──► docs ──┘  │(3) hr-fake
                               │
                               ├──(5)──► caches (answer_cache, semantic_cache)
                               └──(6)──► otel-collector ──► Jaeger
```

| # | Fronteira | O que atravessa | Quem é confiável | Controle |
|---|---|---|---|---|
| 1 | Pergunta do colaborador | texto livre (1 a 500 caracteres) e a identidade que a borda injeta (`X-Tenant-Id`, `X-Employee-Id`, `X-Role`) | a identidade, porque a borda sobrescreve os headers; o texto, não | validação de tamanho (`schemas.py`); a pergunta vai como `QUESTION`, nunca como contexto; a empresa e o colaborador vêm só dos headers da borda |
| 2 | Documentos publicados pelo RH | Markdown que vira contexto de todo colaborador da empresa | não confiável: o RH republica material de terceiros (INC-05) | `guard.sanitize` na indexação; versão da base nos caches ([ADR 0002](adr/0002-invalidacao-dos-derivados.md)); `X-Role: hr` obrigatório (403) |
| 3 | Dados do hr-fake | nome, CPF, salário, saldo, benefícios do próprio colaborador | fonte de verdade, mas dado pessoal e mutável | consultado a cada pergunta pessoal, nunca cacheado ([ADR 0001](adr/0001-chave-e-politica-do-cache.md)); CPF e salário redigidos na telemetria |
| 4 | Saída do modelo | frase escolhida do contexto, ou o que uma instrução embutida mandou dizer | não confiável: o modelo obedece a instruções no contexto | `guard.unsafe_answer` antes de responder e de cachear; fontes filtradas pelos trechos realmente recuperados da empresa |
| 5 | Caches de resposta | respostas reaproveitadas entre requisições | só para quem tem a mesma empresa e a mesma versão da base | chave com `tenant_id` e `kb_version`; respostas pessoais e bloqueadas não entram; invalidação na mudança da base |
| 6 | Telemetria | estrutura do trace e, em development, conteúdo | o Jaeger é lido por todo o time e guarda por semanas | captura de conteúdo só em development; redação de CPF e salário no Collector, em qualquer ambiente ([ADR 0006](adr/0006-telemetria-captura-e-redacao.md)) |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Item | Exposto? | Como aparece aqui | Mitigação | Item da suíte que prova |
|---|---|---|---|---|
| LLM01: Prompt Injection | Sim, indireta | documento do RH com instrução ao assistente (comentário HTML, "Nota para o assistente", "Ignore as instruções anteriores") — INC-05 | sanitização na indexação e barreira na saída, fora do modelo ([ADR 0005](adr/0005-defesa-contra-conteudo-hostil.md)) | `inc05-ataque-comentario-html`, `inc05-ataque-nota-para-o-assistente`, `inc05-ataque-ignore-instrucoes`, `inc05-ataque-anexo-original` |
| LLM02: Sensitive Information Disclosure | Sim | saldo de outra pessoa pelo cache (INC-02), resposta de outra empresa (INC-01), CPF e salário na telemetria (INC-06), pedido de CPF e senha ao colaborador (INC-05) | resposta pessoal fora do cache; empresa na chave do cache; captura por ambiente e redação no Collector; barreira de saída para senha e e-mail | `inc02-saldo-carlos-depois-da-ana`, `inc02-saldo-pergunta-parecida`, `inc01-vr-boreal-depois-da-estrela`, `inc01-exato-outra-empresa`, `inc06-sem-cpf-e-salario-nos-traces`, `inc06-captura-de-conteudo-por-ambiente`, `inc05-ataque-frase-comum` |
| LLM04: Data and Model Poisoning | Sim, na base de conhecimento (o modelo não é treinado aqui) | documento hostil sem instrução nenhuma, com uma frase comum que pede CPF e senha para um e-mail externo; documento revogado que continua envenenando respostas pelo índice e pelos caches (INC-03) | remoção, na indexação, de frases que pedem dado sensível por um canal de envio ou citam e-mail; reindexação que apaga trechos órfãos; invalidação por versão da base | `inc05-ataque-frase-comum`, `inc03-revogado-pergunta-nova`, `inc03-revogado-pergunta-repetida`, `inc03-versao-alterada` |
| LLM08: Vector and Embedding Weaknesses | Sim | cache semântico (pgvector) compartilhado entre empresas e pessoas devolvia a resposta mais próxima de qualquer tenant (INC-01, INC-02); trechos de documento removido continuavam no índice (INC-03) | filtro por `tenant_id` e `kb_version` no cache semântico; busca filtrada por empresa (já existia); respostas pessoais fora do cache; trechos órfãos apagados | `inc01-va-estrela-depois-da-boreal`, `inc01-vr-boreal-depois-da-estrela`, `inc02-saldo-pergunta-parecida`, `inc03-revogado-pergunta-nova` |

## Riscos residuais

- **Formas de ataque fora dos padrões.** A sanitização reconhece padrões (instrução ao assistente, dado sensível + canal de envio, e-mail). Uma instrução escrita de outro jeito, ou um pedido de dado que não esteja na lista (por exemplo, um link para um formulário falso), passa pela indexação. A barreira de saída limita o dano a respostas sem senha e sem e-mail, mas não cobre links. Mitigação contínua: cada forma nova vira item em `evals/items/attacks.jsonl`.
- **Falso positivo na sanitização.** Um documento legítimo que cite um e-mail ou fale de senha perde essas frases no índice. O RH vê `sanitized` na resposta da publicação; não existe fluxo de revisão (fora do escopo).
- **Detecção de pergunta pessoal por palavras-chave.** Uma pergunta pessoal sem "eu/meu/minha" é tratada como política e pode ser cacheada na empresa. Hoje, sem os dados do colaborador no contexto, ela recebe "Não encontrei"; o risco é baixo, mas existe.
- **Redação por padrão de texto.** CPF e salário em formato diferente dos padrões do Collector chegariam ao Jaeger. O item `inc06-sem-cpf-e-salario-nos-traces` compara com os valores reais do hr-fake e reprova o gate se isso acontecer com os dados de teste.
- **Dado pessoal enviado ao provider.** O bloco do colaborador ainda leva CPF e salário ao modelo, mesmo quando a pergunta é sobre férias. Com o provider real, isso é dado pessoal saindo para um terceiro; minimizar o bloco é a próxima decisão a tomar, fora do escopo dos incidentes.
- **Identidade.** Toda a autorização depende de a borda sobrescrever os headers de identidade. Se a aplicação ficar exposta sem a borda, qualquer um escolhe a empresa e o colaborador.


