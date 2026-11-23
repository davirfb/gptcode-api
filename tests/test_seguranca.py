"""Configuração de produção, segurança e documentação."""

from datetime import datetime, timedelta, timezone

import pytest
import yaml
from openapi_spec_validator import validate

from gptcode import criar_app, repositorio as repo
from gptcode.db import RAIZ


def test_cabecalhos_de_seguranca(anonimo):
    r = anonimo.get("/api/v1/projetos")
    assert r.headers["Strict-Transport-Security"].startswith("max-age=31536000")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]


def test_resposta_autenticada_nao_fica_em_cache(editor):
    assert editor.get("/api/v1/mensagens").headers["Cache-Control"] == "no-store"


def test_host_nao_permitido_e_recusado(app):
    r = app.test_client().get("/api/v1/projetos", base_url="https://site-falso.com")
    assert r.status_code == 400


def test_http_redireciona_para_https(app):
    r = app.test_client().get("/api/v1/projetos?page=2", base_url="http://api.teste.local")
    assert r.status_code == 308 and r.headers["Location"] == "https://api.teste.local/api/v1/projetos?page=2"


def test_producao_exige_segredos(monkeypatch):
    monkeypatch.delenv("DESENVOLVIMENTO", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        criar_app({"DESENVOLVIMENTO": False, "SECRET_KEY": "curta", "TRUSTED_HOSTS": ["x"]})
    with pytest.raises(RuntimeError, match="ALLOWED_HOSTS"):
        criar_app({"DESENVOLVIMENTO": False, "SECRET_KEY": "x" * 40, "TRUSTED_HOSTS": None})


def test_erro_interno_nao_expoe_detalhes(app, anonimo):
    @app.get("/api/v1/teste-erro")
    def explode():
        raise RuntimeError("senha=segredo; tabela usuario; C:\\caminho\\interno.py")

    r = anonimo.get("/api/v1/teste-erro")
    assert r.status_code == 500
    assert r.json == {"erro": "Erro interno do servidor. Tente novamente mais tarde."}


def test_erros_http_em_json(anonimo):
    r = anonimo.get("/api/v1/nao-existe")
    assert r.status_code == 404 and r.json == {"erro": "Recurso não encontrado."}
    r = anonimo.put("/api/v1/projetos")
    assert r.status_code == 405 and "GET" in r.headers["Allow"]


def test_corpo_grande_demais(editor):
    r = editor.post("/api/v1/projetos", data="x" * (1024 * 1024 + 1), content_type="application/json")
    assert r.status_code == 413


def test_violacao_de_restricao_nao_expoe_o_banco(editor, banco):
    # o validador já barra isto; aqui o banco é a última barreira e a mensagem continua genérica
    from gptcode.db import transacao
    from gptcode.erros import ValidacaoErro
    with pytest.raises(ValidacaoErro) as erro:
        with transacao(banco):
            banco.execute("UPDATE projeto SET ano_inicio = 1900 WHERE id = 1")
    assert "projeto" not in str(erro.value.campos) and "ano_inicio" not in str(erro.value.campos)


def test_bloqueio_vencido_pode_voltar_a_bloquear(banco):
    """Falha encontrada no código do PI III e corrigida: depois que um bloqueio vencia, a chave
    nunca mais era bloqueada (o contador voltava a 1 a cada tentativa)."""
    for _ in range(3):
        repo.reservar_tentativa(banco, "teste", 3, 10, 10)
    assert repo.minutos_bloqueado(banco, "teste") > 0
    passado = datetime.now(timezone.utc) - timedelta(minutes=30)
    banco.execute("UPDATE limite_acesso SET bloqueado_ate = %s, janela_inicio = %s WHERE chave = 'teste'",
                  (passado, passado))
    assert repo.minutos_bloqueado(banco, "teste") == 0
    totais = [repo.reservar_tentativa(banco, "teste", 3, 10, 10) for _ in range(3)]
    assert totais == [1, 2, 3] and repo.minutos_bloqueado(banco, "teste") > 0


def test_saude_confirma_o_banco(anonimo):
    assert anonimo.get("/api/v1/saude").json == {"status": "ok", "banco_de_dados": "ok"}


def test_documentacao_publicada(anonimo):
    r = anonimo.get("/api/docs")
    assert r.status_code == 200 and b"swagger-ui" in r.data
    assert "cdn.jsdelivr.net" in r.headers["Content-Security-Policy"]
    assert anonimo.get("/api/openapi.yaml").status_code == 200
    assert anonimo.get("/").headers["Location"] == "/api/docs"


def test_especificacao_openapi_valida_e_completa(app):
    especificacao = yaml.safe_load((RAIZ / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    validate(especificacao)
    documentadas = {(caminho, metodo.upper()) for caminho, ops in especificacao["paths"].items() for metodo in ops
                    if metodo in ("get", "post", "put", "patch", "delete")}
    rotas = set()
    for regra in app.url_map.iter_rules():
        if regra.rule.startswith("/api/v1"):
            caminho = regra.rule.removeprefix("/api/v1").replace("<int:item_id>", "{id}") or "/"
            rotas |= {(caminho, m) for m in regra.methods - {"HEAD", "OPTIONS"}}
    assert rotas - documentadas == set(), "rotas sem documentação"
    assert documentadas - rotas == set(), "documentação de rotas que não existem"


def test_dominios_da_vercel_entram_em_allowed_hosts(monkeypatch):
    monkeypatch.delenv("DESENVOLVIMENTO", raising=False)
    monkeypatch.setenv("ALLOWED_HOSTS", "api.gptcode.dev")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "gptcode-api.vercel.app")
    monkeypatch.setenv("SECRET_KEY", "x" * 50)
    app = criar_app()
    assert app.config["TRUSTED_HOSTS"] == ["api.gptcode.dev", "gptcode-api.vercel.app"]
