"""
Cadastro, no manifold-api, da validação das composições do pricebook-engine.

Rode no manifold-api (não no pricebook-engine), com o banco dele:

    python manage.py shell < /caminho/para/pricebook-engine/docs/manifold/configurar_pricebook_validacao.py

Pode rodar de novo: cada passo cria ou atualiza.

O que este script faz:

1. Integration "composition-engine" (já existente): cria a operação
   "calcular-composicao" (POST /compositions/{composition_code}/calculate,
   JWT do Manifold com audience composition-engine e scope
   composition:calculate) e garante timeout de pelo menos 120 s (o cálculo
   de uma composição consulta vários dados).
2. TechnicalEndpoint público: POST /api/integrations/composition-engine/calcular-composicao/.
3. Service "pricebook-engine" (consumidor), autorizado nesse endpoint.
4. ServiceCredential do pricebook-engine: criada só se ainda não houver uma
   ativa. O token aparece UMA vez, neste terminal: copie para o .env do
   pricebook-engine (MANIFOLD_SERVICE_TOKEN) e não o cole em outro lugar.
5. Integration "scraper" (de onde o composition-engine lê composições e
   preços): aponta para o pricebook-engine (PRICEBOOK_BASE_URL) e passa a
   repassar o filtro de UF dos valores monetários (source_file_uf).

Ajuste os endereços abaixo para o ambiente.
"""

from apps.integrations.models import Integration, IntegrationOperation
from apps.security.models import Service, ServiceCredential, ServiceTechnicalEndpoint, TechnicalEndpoint
from apps.security.services.service_credentials import ServiceCredentialService

PRICEBOOK_BASE_URL = "http://127.0.0.1:8003"
MIN_TIMEOUT = 120

CALCULATE_SLUG = "calcular-composicao"
CALCULATE_QUERY = {
    name: name
    for name in ("source_file_uf", "type_system", "methodology", "monetary_base_date", "reference_base_date")
}

# ============================================================
# 1. COMPOSITION ENGINE: operação de cálculo
# ============================================================

engine = Integration.objects.filter(slug="composition-engine").first()
if engine is None:
    raise RuntimeError("Integration 'composition-engine' não encontrada; cadastre o composition-engine antes.")
if engine.timeout < MIN_TIMEOUT:
    engine.timeout = MIN_TIMEOUT
    engine.save(update_fields=["timeout"])
print(f"[Integration] {engine.name} ({engine.slug}) - timeout {engine.timeout} s")

operation, created = IntegrationOperation.objects.update_or_create(
    integration=engine,
    slug=CALCULATE_SLUG,
    defaults={
        "name": "Calcular composição",
        "http_method": "POST",
        "path": "/compositions/{composition_code}/calculate",
        "request_schema": {
            "authentication": {"audience": "composition-engine", "scopes": ["composition:calculate"]},
            "path": {"composition_code": "composition_code"},
            "query": CALCULATE_QUERY,
        },
        "enabled": True,
    },
)
print(f"[Operation] {'CRIADA' if created else 'ATUALIZADA'}: {operation.slug} -> {operation.path}")

# ============================================================
# 2. ENDPOINT TÉCNICO
# ============================================================

endpoint, created = TechnicalEndpoint.objects.update_or_create(
    http_method="POST",
    path=f"/api/integrations/composition-engine/{CALCULATE_SLUG}/",
    defaults={
        "name": "Calcular composição - pricebook-engine",
        "description": "Usado pelo pricebook-engine para validar as composições ingeridas.",
        "enabled": True,
    },
)
print(f"[TechnicalEndpoint] {'CRIADO' if created else 'ATUALIZADO'}: {endpoint.path}")

# ============================================================
# 3. SERVICE pricebook-engine + AUTORIZAÇÃO
# ============================================================

service, created = Service.objects.get_or_create(
    slug="pricebook-engine",
    defaults={"name": "Pricebook Engine", "enabled": True},
)
if not service.enabled:
    raise RuntimeError("O Service 'pricebook-engine' está desabilitado; habilite-o no admin do Manifold.")
print(f"[Service] {'CRIADO' if created else 'ENCONTRADO'}: {service.name} ({service.slug})")

authorization, created = ServiceTechnicalEndpoint.objects.update_or_create(
    service=service, endpoint=endpoint, defaults={"enabled": True}
)
print(f"[Authorization] {'CRIADA' if created else 'ATUALIZADA'}: {service.slug} -> {endpoint.path}")

# ============================================================
# 4. CREDENCIAL (só se não houver uma ativa)
# ============================================================

if ServiceCredential.objects.filter(service=service, enabled=True).exists():
    print("[ServiceCredential] já existe uma ativa; nenhum token novo foi gerado.")
else:
    credential, token = ServiceCredentialService.create(name="pricebook-engine (validação)", service=service)
    print("[ServiceCredential] CRIADA. Copie para o .env do pricebook-engine (aparece só agora):")
    print(f"MANIFOLD_SERVICE_TOKEN={token}")

# ============================================================
# 5. LEITURA PELO COMPOSITION ENGINE: integração "scraper" -> pricebook-engine
# ============================================================

reader = Integration.objects.filter(slug="scraper").first()
if reader is None:
    print("[Integration] 'scraper' não encontrada: rode antes o configurar_composition_scraper.py do manifold-api.")
else:
    reader.base_url = PRICEBOOK_BASE_URL
    reader.save(update_fields=["base_url"])
    print(f"[Integration] scraper -> {reader.base_url} (pricebook-engine)")
    values = IntegrationOperation.objects.filter(integration=reader, slug="buscar-valores-monetarios").first()
    if values is not None:
        schema = dict(values.request_schema or {})
        query = dict(schema.get("query") or {})
        query["source_file_uf"] = "source_file_uf"
        schema["query"] = query
        values.request_schema = schema
        values.save(update_fields=["request_schema"])
        print("[Operation] buscar-valores-monetarios repassa source_file_uf")
