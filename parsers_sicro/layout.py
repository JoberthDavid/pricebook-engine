"""
Layout das planilhas do SICRO: posições de coluna e padrões de código.

Os valores reproduzem o caminho antigo (`core/usefuls/synthetic_validator.py`
e `core/usefuls/data_structure.py`). Mudar algo aqui muda o que é lido,
e os testes de referência devem acusar.
"""

from __future__ import annotations

# ----------------------------------------------------------------------
# Padrões de código (os mesmos de structures.codes)
# ----------------------------------------------------------------------

COMPOSITION_CODE = r"\d{7}"
EQUIPMENT_CODE = r"[EA]\d{4}"
WORKMAN_CODE = r"P\d{4}"
MATERIAL_CODE = r"M\d{4}"

# Célula numérica sem valor nos sintéticos. O caminho antigo troca por 0
# (`replace("-", 0)`) antes de converter.
DASH = "-"

# ----------------------------------------------------------------------
# Sintético de composições (SI)
#
#   Código | Descrição do Serviço | Unidade | Custo Unitário
# ----------------------------------------------------------------------

SI_CODE = 0
SI_DESCRIPTION = 1
SI_UNIT = 2
SI_VALUE = 3
