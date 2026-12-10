"""Normalização dos nomes dos índices, para comparar grafias diferentes."""

from __future__ import annotations

import re
import unicodedata


def normalize_label(label: str) -> str:
    """
    Maiúsculas, sem acentos, sem o prefixo "ÍNDICE DE", sem pontuação e
    com espaços simples: "Índice de Asfalto Borracha" e "ASFALTO BORRACHA"
    ficam iguais. A chamada de rodapé colada ao nome ("ADP1") já foi
    tirada pelo leitor.
    """
    text = unicodedata.normalize("NFKD", label.upper())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"^INDICE DE ", "", text)
    text = re.sub(r"[^A-Z0-9 ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()
