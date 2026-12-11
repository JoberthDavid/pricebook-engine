# Configuração no manifold-api

A configuração do caminho entre o pricebook-engine e o composition-engine
(integrações, operações, audience e scopes, endpoints técnicos, serviços
e tokens) fica no próprio manifold-api:

    python manage.py shell < scripts/configurar_ambiente_local.py

O script imprime as linhas do `.env` do pricebook-engine
(`MANIFOLD_API_BASE_URL`, `MANIFOLD_SERVICE_TOKEN`, `MANIFOLD_JWKS_URL`,
`MANIFOLD_JWT_ISSUER`, `MANIFOLD_JWT_AUDIENCE=pricebook-engine`).

No Manifold, a integração que lê este serviço tem o slug
`pricebook-engine` (antes `scraper`): as leituras do composition-engine
passam por `/api/integrations/pricebook-engine/<operação>/`, com o scope
`sicro:read`.
