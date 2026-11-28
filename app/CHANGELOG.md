# Changelog do assistente

## 2026-11-28
- Cache de respostas por empresa e por versão da base de documentos; perguntas pessoais não passam pelo cache (INC-01, INC-02; ADR 0001).
- A reindexação apaga trechos de documentos removidos e invalida as respostas guardadas da versão anterior da base (INC-03; ADR 0002).
- Manual estático primeiro e data e hora numa mensagem logo depois, para o cache de prompt do provider voltar a funcionar (INC-04; ADR 0004).
- Conteúdo hostil removido na indexação e barrado na saída (INC-05; ADR 0005).
- Traces pelo OpenTelemetry Collector, um span por etapa com atributos GenAI, conteúdo só em development e CPF/salário redigidos no Collector (INC-06; ADR 0006).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
