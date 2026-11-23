"""Fixtures dos testes: um PostgreSQL de verdade (pgserver) criado só para a sessão de testes.

Cada teste começa com o conteúdo inicial do site e duas contas:
  * admin@teste.ifb.edu.br  (perfil admin)
  * editor@teste.ifb.edu.br (perfil editor)
ambas com a senha SENHA.
"""

import os

import pgserver
import pytest
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

from gptcode import criar_app
from gptcode.auth import gerar_token
from gptcode.db import apagar_schema, carregar_semente, conectar, criar_schema
from gptcode.repositorio import METODO_HASH

SENHA = "SenhaForte123"
HASH = generate_password_hash(SENHA, method=METODO_HASH)
ADMIN = {"id": 1, "perfil": "admin", "email": "admin@teste.ifb.edu.br"}
EDITOR = {"id": 2, "perfil": "editor", "email": "editor@teste.ifb.edu.br"}
HOST = "api.teste.local"


@pytest.fixture(scope="session")
def banco_url(tmp_path_factory):
    servidor = pgserver.get_server(tmp_path_factory.mktemp("postgres"), cleanup_mode="stop")
    url = servidor.get_uri()
    os.environ["DATABASE_URL"] = url  # nunca o banco de produção, mesmo que exista um .env
    with conectar(url) as conn:
        apagar_schema(conn)
        criar_schema(conn)
    yield url
    servidor.cleanup()


@pytest.fixture(autouse=True)
def dados(banco_url):
    with conectar(banco_url) as conn:
        tabelas = conn.execute("SELECT string_agg(tablename, ', ') AS t FROM pg_tables WHERE schemaname = 'public'")
        conn.execute(f"TRUNCATE {tabelas.fetchone()['t']} RESTART IDENTITY CASCADE")
        carregar_semente(conn)
        conn.execute(
            "INSERT INTO usuario (nome, email, senha_hash, perfil) VALUES "
            "('Admin de Teste', %s, %s, 'admin'), ('Editor de Teste', %s, %s, 'editor')",
            (ADMIN["email"], HASH, EDITOR["email"], HASH),
        )


class ClienteHttps(FlaskClient):
    """Requisições para https://HOST, como chegam em produção (a menos que o teste diga outro endereço)."""

    def open(self, *args, **kwargs):
        if not (args and isinstance(args[0], str) and args[0].startswith("http")):
            kwargs.setdefault("base_url", f"https://{HOST}")
        return super().open(*args, **kwargs)


@pytest.fixture
def app(banco_url):
    # configuração de PRODUÇÃO: é ela que precisa estar certa
    aplicacao = criar_app({"DESENVOLVIMENTO": False, "SECRET_KEY": "chave-de-teste-" + "x" * 40,
                           "TRUSTED_HOSTS": [HOST], "PROXY_HOPS": 0, "CORS_ORIGINS": []})
    aplicacao.test_client_class = ClienteHttps
    return aplicacao


@pytest.fixture
def anonimo(app):
    return app.test_client()


def _cliente_com_token(app, usuario):
    cliente = app.test_client()
    with app.app_context():
        token, _ = gerar_token(usuario, 0)
    cliente.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    return cliente


@pytest.fixture
def admin(app):
    return _cliente_com_token(app, ADMIN)


@pytest.fixture
def editor(app):
    return _cliente_com_token(app, EDITOR)


@pytest.fixture
def banco(banco_url):
    with conectar(banco_url) as conn:
        yield conn
