"""
Acesso à API por JWT emitido pelo manifold-api (como no budget-engine).

O manifold-api assina tokens EdDSA (Ed25519) e publica as chaves
públicas em /.well-known/jwks.json. Aqui o token é conferido (assinatura,
issuer, audience, validade e claims obrigatórias) e cada rota exige um
scope de leitura do seu app:

    sicro:read        /arquivos-base/, /itens/, /composicoes/, /valores-monetarios/, /massas-unitarias/, /compositions/...
    validations:read  /validacoes-composicoes/
    indices:read      /indices-reajustamento*/
    anp:read          /precos-asfalticos*/, /aliquotas-icms/ e /origens-asfalticas/

Configuração (.env): MANIFOLD_JWKS_URL, MANIFOLD_JWT_ISSUER (padrão
manifold-api) e MANIFOLD_JWT_AUDIENCE (padrão pricebook-engine). O admin
do Django continua com o login de usuário e senha de sempre.
"""
