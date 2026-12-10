"""
Passa a integração "scraper" do manifold-api (leitura do pricebook-engine
pelo composition-engine) a autenticar com o JWT do Manifold.

Desde que a API do pricebook-engine exige token (app security), toda
chamada a ela precisa de um JWT EdDSA do manifold-api com audience
"pricebook-engine" e o scope de leitura do app chamado. As operações da
integração "scraper" leem o catálogo do SICRO: scope "sicro:read".

Rode no manifold-api (não no pricebook-engine), com o banco dele:

    python manage.py shell < /caminho/para/pricebook-engine/docs/manifold/configurar_pricebook_jwt.py

Pode rodar de novo. Depois, no .env do pricebook-engine:

    MANIFOLD_JWKS_URL=http://127.0.0.1:8000/.well-known/jwks.json   (endereço do manifold-api)
    MANIFOLD_JWT_ISSUER=manifold-api
    MANIFOLD_JWT_AUDIENCE=pricebook-engine

Novas operações para os outros apps do pricebook-engine usam o scope do
app: indices:read (/indices-reajustamento*/), anp:read
(/precos-asfalticos*/) e validations:read (/validacoes-composicoes/).
"""

from apps.integrations.models import Integration, IntegrationOperation

AUDIENCE = "pricebook-engine"
SCOPES = ["sicro:read"]

integration = Integration.objects.filter(slug="scraper").first()
if integration is None:
    print("[Integration] 'scraper' não encontrada: rode antes o configurar_composition_scraper.py do manifold-api.")
else:
    integration.authentication_type = "MANIFOLD_JWT"
    integration.save(update_fields=["authentication_type"])
    print(f"[Integration] {integration.slug}: autenticação MANIFOLD_JWT")

    for operation in IntegrationOperation.objects.filter(integration=integration).order_by("slug"):
        schema = dict(operation.request_schema or {})
        schema["authentication"] = {"audience": AUDIENCE, "scopes": SCOPES}
        operation.request_schema = schema
        operation.save(update_fields=["request_schema"])
        print(f"[Operation] {operation.slug} ({operation.path}): audience {AUDIENCE}, scopes {SCOPES}")
