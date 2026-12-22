# Catálogo de instalações de canteiro

O catálogo pertence ao domínio SICRO do pricebook-engine. Ele separa os tipos de contêiner das finalidades de instalação:

- `CanteiroContainerType`: código SICRO, descrição, dimensões, área unitária e referência documental.
- `CanteiroInstallationReference`: natureza, código e nome da finalidade, tipo de contêiner relacionado, ordem, referência e estado ativo.

A primeira natureza cadastrada é `ROAD_MAINTENANCE` (Conservação rodoviária). O catálogo não armazena quantidades por orçamento nem valores monetários.

## Rotas

- `GET /canteiros/tipos-conteiner/`
- `GET /canteiros/instalacoes/?nature=ROAD_MAINTENANCE`

Ambas são somente leitura e exigem `sicro:read`. As áreas e dimensões seed refletem a referência SICRO V06 do mockup. Alterações futuras devem ser versionadas por edição/referência para preservar a rastreabilidade dos orçamentos que guardam snapshots no budget-engine.
