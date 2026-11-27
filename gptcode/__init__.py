"""API GPTcode: criação e configuração da aplicação Flask.

Toda configuração sensível ou que muda entre ambientes vem de variáveis de ambiente
(veja .env.example). Em produção (sem DESENVOLVIMENTO=true) a aplicação se recusa a subir
sem SECRET_KEY forte e sem ALLOWED_HOSTS.
"""

from __future__ import annotations

import logging
import os
import secrets
from datetime import date, datetime
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, request
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from gptcode.db import fechar_db
from gptcode.erros import ErroDominio

RAIZ = Path(__file__).resolve().parent.parent
log = logging.getLogger(__name__)
VARIAVEIS_HOST_VERCEL = ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL")

MENSAGENS_HTTP = {
    400: "Requisição inválida.",
    404: "Recurso não encontrado.",
    405: "Método não permitido para este endereço.",
    413: "Corpo da requisição grande demais.",
    415: "Tipo de conteúdo não suportado.",
}


def env_bool(nome: str, padrao: bool = False) -> bool:
    return os.getenv(nome, str(padrao)).strip().lower() in ("1", "true", "sim", "yes")


def env_lista(nome: str) -> list[str]:
    return [item.strip() for item in os.getenv(nome, "").split(",") if item.strip()]


class JSONProvider(DefaultJSONProvider):
    sort_keys = False  # mantém a ordem dos campos como no código (id primeiro)
    ensure_ascii = False  # "não" em vez de "não" ao abrir a resposta no navegador

    @staticmethod
    def default(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


def criar_app(config: dict | None = None) -> Flask:
    load_dotenv(RAIZ / ".env")  # só para desenvolvimento local; não sobrescreve variáveis já definidas
    app = Flask(__name__)
    desenvolvimento = env_bool("DESENVOLVIMENTO")
    # domínios que a própria Vercel informa (produção, branch e deploy atual) entram em ALLOWED_HOSTS
    hosts = env_lista("ALLOWED_HOSTS") + [os.environ[nome] for nome in VARIAVEIS_HOST_VERCEL if os.getenv(nome)]
    app.config.update(
        DESENVOLVIMENTO=desenvolvimento,
        SECRET_KEY=os.getenv("SECRET_KEY", ""),
        TOKEN_MINUTOS=int(os.getenv("TOKEN_MINUTOS", "60")),
        TRUSTED_HOSTS=hosts or None,
        CORS_ORIGINS=env_lista("CORS_ORIGINS"),
        PROXY_HOPS=int(os.getenv("PROXY_HOPS", "0" if desenvolvimento else "1")),
        MAX_CONTENT_LENGTH=1024 * 1024,  # 1 MB: a API só recebe JSON
    )
    app.config.update(config or {})
    _conferir_configuracao(app)

    app.json = JSONProvider(app)
    if app.config["PROXY_HOPS"]:
        # a Vercel recebe o HTTPS e repassa a requisição: IP e protocolo reais vêm nos cabeçalhos X-Forwarded-*
        hops = app.config["PROXY_HOPS"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=0)
    if app.config["CORS_ORIGINS"]:
        CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
             allow_headers=["Authorization", "Content-Type"], max_age=600)

    from gptcode.comandos import registrar_comandos
    from gptcode.docs import docs
    from gptcode.rotas import api

    app.register_blueprint(api)
    app.register_blueprint(docs)
    app.teardown_appcontext(fechar_db)
    registrar_comandos(app)
    _registrar_seguranca(app)
    _registrar_erros(app)

    @app.get("/")
    def inicio():
        return redirect("/api/docs", code=302)

    return app


def _conferir_configuracao(app: Flask) -> None:
    if app.config["DESENVOLVIMENTO"]:
        if len(app.config["SECRET_KEY"]) < 32:
            app.config["SECRET_KEY"] = secrets.token_urlsafe(48)
            log.warning("SECRET_KEY ausente ou curta: usando uma chave temporária (só em desenvolvimento).")
        return
    if len(app.config["SECRET_KEY"]) < 32:
        raise RuntimeError("Defina SECRET_KEY com ao menos 32 caracteres aleatórios (obrigatória em produção).")
    if not app.config["TRUSTED_HOSTS"]:
        raise RuntimeError("Defina ALLOWED_HOSTS com os domínios da API (obrigatória em produção).")


def _registrar_seguranca(app: Flask) -> None:
    producao = not app.config["DESENVOLVIMENTO"]

    @app.before_request
    def conferir_host_e_https():
        request.host  # noqa: B018 -- ao ler o host, o Flask confere TRUSTED_HOSTS (host falso -> 400)
        if producao and request.scheme == "http":  # defesa extra: a Vercel já redireciona para HTTPS
            return redirect(request.url.replace("http://", "https://", 1), code=308)

    @app.after_request
    def cabecalhos_de_seguranca(resposta):
        cabecalhos = resposta.headers
        cabecalhos.setdefault("X-Content-Type-Options", "nosniff")
        cabecalhos.setdefault("X-Frame-Options", "DENY")
        cabecalhos.setdefault("Referrer-Policy", "no-referrer")
        cabecalhos.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if producao:
            cabecalhos.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.headers.get("Authorization"):
            cabecalhos["Cache-Control"] = "no-store"  # respostas com dados privados não ficam em cache
        return resposta


def _registrar_erros(app: Flask) -> None:
    """Toda resposta de erro é JSON e nunca expõe detalhes internos (pilha, SQL, caminhos)."""

    @app.errorhandler(ErroDominio)
    def erro_dominio(exc: ErroDominio):
        resposta = jsonify(exc.como_dict())
        resposta.status_code = exc.status_http
        if exc.status_http == 401:
            resposta.headers["WWW-Authenticate"] = 'Bearer realm="gptcode-api"'
        return resposta

    @app.errorhandler(HTTPException)
    def erro_http(exc: HTTPException):
        resposta = jsonify({"erro": MENSAGENS_HTTP.get(exc.code, exc.name)})
        resposta.status_code = exc.code
        if exc.code == 405 and exc.valid_methods:
            resposta.headers["Allow"] = ", ".join(exc.valid_methods)
        return resposta

    @app.errorhandler(psycopg.errors.NumericValueOutOfRange)
    def id_fora_do_limite(_exc):
        return jsonify({"erro": "Recurso não encontrado."}), 404  # ex.: /projetos/99999999999999999999

    @app.errorhandler(Exception)
    def erro_inesperado(exc: Exception):
        log.exception("erro inesperado em %s %s", request.method, request.path)
        return jsonify({"erro": "Erro interno do servidor. Tente novamente mais tarde."}), 500
