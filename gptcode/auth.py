"""Autenticação por token JWT e autorização por perfil.

Fluxo: POST /api/v1/auth/login (e-mail + senha) devolve um token assinado (HS256, com
SECRET_KEY) que vale TOKEN_MINUTOS minutos. As demais requisições enviam
`Authorization: Bearer <token>`. A cada requisição a conta é conferida no banco: conta
desativada, logout ou troca de senha invalidam os tokens antigos na hora.

Como o token vai num cabeçalho (e não num cookie), um site de terceiros não consegue
usá-lo pelo navegador da vítima: a API não precisa de proteção CSRF.
"""

from __future__ import annotations

import time
from functools import wraps

import jwt
from flask import current_app, g, request

from gptcode import repositorio as repo
from gptcode.db import get_db
from gptcode.erros import NaoAutenticado, SemPermissao

ALGORITMO = "HS256"
EMISSOR = "gptcode-api"
MSG_SEM_TOKEN = "Autenticação necessária: envie 'Authorization: Bearer <token>' (obtido em POST /api/v1/auth/login)."


def gerar_token(usuario: dict, versao: int) -> tuple[str, int]:
    """Devolve (token, validade em segundos)."""
    validade = current_app.config["TOKEN_MINUTOS"] * 60
    agora = int(time.time())
    dados = {"sub": str(usuario["id"]), "perfil": usuario["perfil"], "ver": versao,
             "iss": EMISSOR, "iat": agora, "exp": agora + validade}
    return jwt.encode(dados, current_app.config["SECRET_KEY"], algorithm=ALGORITMO), validade


def usuario_atual() -> dict | None:
    """Usuário dono do token da requisição; None se não veio token. Token inválido -> 401."""
    if "usuario" in g:
        return g.usuario
    g.usuario = None
    cabecalho = request.headers.get("Authorization")
    if cabecalho is None:
        return None
    tipo, _, token = cabecalho.partition(" ")
    if tipo.lower() != "bearer" or not token.strip():
        raise NaoAutenticado("Use o cabeçalho no formato 'Authorization: Bearer <token>'.")
    try:
        dados = jwt.decode(token.strip(), current_app.config["SECRET_KEY"], algorithms=[ALGORITMO], issuer=EMISSOR,
                           options={"require": ["exp", "iat", "sub", "ver"]})
    except jwt.ExpiredSignatureError:
        raise NaoAutenticado("Token expirado. Faça login novamente.")
    except jwt.InvalidTokenError:
        raise NaoAutenticado("Token inválido.")
    usuario = repo.usuario_do_token(get_db(), int(dados["sub"]), dados["ver"])
    if usuario is None:
        raise NaoAutenticado("Token revogado ou conta desativada. Faça login novamente.")
    g.usuario = usuario
    return usuario


def esta_autenticado() -> bool:
    return usuario_atual() is not None


def login_obrigatorio(funcao):
    @wraps(funcao)
    def verificar(*args, **kwargs):
        if usuario_atual() is None:
            raise NaoAutenticado(MSG_SEM_TOKEN)
        return funcao(*args, **kwargs)
    return verificar


def somente_admin(funcao):
    @wraps(funcao)
    def verificar(*args, **kwargs):
        usuario = usuario_atual()
        if usuario is None:
            raise NaoAutenticado(MSG_SEM_TOKEN)
        if usuario["perfil"] != "admin":
            raise SemPermissao("Apenas administradores podem realizar esta operação.")
        return funcao(*args, **kwargs)
    return verificar
