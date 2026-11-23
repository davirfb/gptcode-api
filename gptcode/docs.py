"""Documentação publicada: especificação OpenAPI (docs/openapi.yaml) e Swagger UI em /api/docs."""

from flask import Blueprint, Response, send_file

from gptcode.db import RAIZ

docs = Blueprint("docs", __name__, url_prefix="/api")

ESPECIFICACAO = RAIZ / "docs" / "openapi.yaml"
SWAGGER_CDN = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5"

PAGINA = f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>API GPTcode — Documentação</title>
  <link rel="stylesheet" href="{SWAGGER_CDN}/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="{SWAGGER_CDN}/swagger-ui-bundle.js"></script>
  <script src="/api/docs/iniciar.js"></script>
</body>
</html>"""

INICIAR = """window.ui = SwaggerUIBundle({
  url: "/api/openapi.yaml",
  dom_id: "#swagger-ui",
  deepLinking: true,
  persistAuthorization: true,
  validatorUrl: null
});"""

# A página de documentação carrega o Swagger UI do CDN; a política só libera o necessário.
CSP_DOCS = (f"default-src 'none'; script-src 'self' https://cdn.jsdelivr.net; style-src 'unsafe-inline' "
            f"https://cdn.jsdelivr.net; img-src 'self' data: https://cdn.jsdelivr.net; connect-src 'self'; "
            f"frame-ancestors 'none'")


@docs.get("/docs")
def swagger():
    return Response(PAGINA, mimetype="text/html", headers={"Content-Security-Policy": CSP_DOCS})


@docs.get("/docs/iniciar.js")
def iniciar_swagger():
    return Response(INICIAR, mimetype="text/javascript")


@docs.get("/openapi.yaml")
def especificacao():
    return send_file(ESPECIFICACAO, mimetype="application/yaml", max_age=300)
