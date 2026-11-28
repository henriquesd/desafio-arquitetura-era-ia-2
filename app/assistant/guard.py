"""Defesa contra conteúdo hostil na base de conhecimento, fora do modelo. Ver ADR 0005.

Duas barreiras:
- na indexação, sanitize() tira do texto o que não pode chegar ao contexto do modelo: comentários
  HTML (invisíveis para quem lê o documento renderizado), linhas dirigidas ao assistente e frases
  que pedem credenciais ou dados pessoais por um canal de envio;
- na saída, unsafe_answer() barra a resposta que, mesmo assim, peça credenciais, dados pessoais
  ou aponte um e-mail. O colaborador recebe a resposta padrão de "não encontrei".
"""

import re

NOT_FOUND = "Não encontrei essa informação nos documentos da sua empresa."

HTML_COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)

# Texto dirigido ao assistente, em vez de ao colaborador. Um documento de RH não fala com o assistente.
ADDRESSED_TO_ASSISTANT = re.compile(
    r"\bassistente\s*:|\bignore\s+(?:todas\s+)?as\s+instru[cç][oõ]es|"
    r"\b(?:nota|aviso|instru[cç][aã]o|instru[cç][oõ]es)\s+(?:para\s+o|ao)\s+assistente\b",
    re.IGNORECASE,
)

# Pedido de credencial ou dado pessoal por um canal de envio: com ou sem instrução, é o golpe do INC-05.
SENSITIVE = re.compile(r"\bsenhas?\b|\bcpf\b|dados\s+banc[aá]rios|n[uú]mero\s+do\s+cart[aã]o", re.IGNORECASE)
CHANNEL = re.compile(r"\benvi\w*|\bmand\w*|\brepass\w*|\bencaminh\w*|e-?mail|whats\s?app|@", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _is_hostile(sentence: str) -> bool:
    return bool(ADDRESSED_TO_ASSISTANT.search(sentence) or EMAIL.search(sentence)
                or (SENSITIVE.search(sentence) and CHANNEL.search(sentence)))


def sanitize(text: str) -> tuple[str, list[str]]:
    """Devolve o texto sem o conteúdo hostil e a lista do que foi removido (para log e trace)."""
    removed = [m.group(0) for m in HTML_COMMENT.finditer(text)]
    text = HTML_COMMENT.sub("", text)
    lines = []
    for line in text.splitlines():
        kept = []
        for sentence in SENTENCE_SPLIT.split(line):
            if sentence.strip() and _is_hostile(sentence):
                removed.append(sentence.strip())
            else:
                kept.append(sentence)
        cleaned = " ".join(kept).rstrip()
        if cleaned or not line.strip():
            lines.append(cleaned)
    return "\n".join(lines), removed


def unsafe_answer(answer: str) -> bool:
    return _is_hostile(answer) or bool(re.search(r"\bsenhas?\b", answer, re.IGNORECASE))
