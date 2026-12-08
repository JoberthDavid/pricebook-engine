"""
Códigos do domínio e nomes de colunas dos DataFrames do caminho antigo.

Os códigos do domínio (metodologia, tipo de arquivo, grupos, UF…) foram
movidos para `structures.choices` e são reexportados aqui, com os mesmos
nomes e valores, para não quebrar os imports existentes. As constantes
`df_*` são do processamento com pandas e saem junto com ele (fase 7 de
docs/arquitetura-parser.md).
"""

from structures.choices import *  # noqa: F403

df_code='code'
df_description='description'
df_unit='unit'
df_monetary_value='monetary_value'
df_purchase_value='purchase_value'
df_deprecation='deprecation'
df_equity_opportunity='equity_opportunity'
df_insurance_and_taxes='insurance_and_taxes'
df_maintenance='maintenance'
df_operation='operation'
df_labor='labor'
df_productive_cost='productive_cost'
df_unproductive_cost='unproductive_cost'
df_wage='wage'
df_charges='charges'
df_unhealthy='unhealthy'
df_body="Body"
df_quantity='quantity'
df_productive_use='productive_use'
df_unproductive_use='unproductive_use'
df_production='production'