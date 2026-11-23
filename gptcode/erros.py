"""Erros de domínio: cada um sabe o seu código HTTP e o formato JSON da resposta."""

from __future__ import annotations

import logging

import psycopg

log = logging.getLogger(__name__)


class ErroDominio(Exception):
    status_http = 400

    def __init__(self, mensagem: str, campos: dict[str, str] | None = None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.campos = campos or {}

    def como_dict(self) -> dict:
        corpo = {"erro": self.mensagem}
        if self.campos:
            corpo["campos"] = self.campos
        return corpo


class ValidacaoErro(ErroDominio):
    """Dados que violam regras de negócio (HTTP 422). `campos` diz o problema de cada campo."""

    status_http = 422

    def __init__(self, campos: dict[str, str], mensagem: str = "Dados inválidos."):
        super().__init__(mensagem, campos)


class NaoAutenticado(ErroDominio):
    """Sem token, token inválido/expirado ou login recusado (HTTP 401)."""

    status_http = 401


class SemPermissao(ErroDominio):
    """Autenticado, mas o perfil não pode fazer a operação (HTTP 403)."""

    status_http = 403


class NaoEncontrado(ErroDominio):
    status_http = 404


class Conflito(ErroDominio):
    """Valor duplicado ou registro em uso por outro (HTTP 409)."""

    status_http = 409


class LimiteExcedido(ErroDominio):
    """Muitas requisições do mesmo endereço em pouco tempo (HTTP 429)."""

    status_http = 429


# Nome da restrição no schema.sql -> (campo, mensagem amigável)
_MENSAGENS_UNICIDADE = {
    "usuario_email_unico": ("email", "Já existe um usuário com este e-mail."),
    "categoria_slug_unico": ("slug", "Já existe uma categoria com este identificador."),
    "categoria_titulo_unico": ("titulo", "Já existe uma categoria com este título."),
    "membro_email_unico": ("email", "Já existe um membro com este e-mail."),
    "projeto_titulo_unico": ("titulo", "Já existe um projeto com este título."),
    "participante_membro_unico": ("participantes", "O mesmo membro foi informado mais de uma vez."),
    "participante_externo_unico": ("participantes", "O mesmo participante foi informado mais de uma vez."),
    "publicacao_doi_unico": ("doi", "Já existe uma publicação com este DOI."),
    "publicacao_titulo_ano_unico": ("titulo", "Já existe uma publicação com este título neste ano."),
    "autor_membro_unico": ("autores", "O mesmo membro foi informado mais de uma vez como autor."),
    "contato_tipo_valor_unico": ("valor", "Este canal de contato já está cadastrado."),
}


def traduzir_integridade(exc: psycopg.errors.IntegrityError) -> ErroDominio:
    """Converte o erro cru do PostgreSQL em erro de domínio, sem expor tabelas e colunas ao cliente."""
    restricao = getattr(exc.diag, "constraint_name", None)
    if isinstance(exc, psycopg.errors.UniqueViolation):
        campo, mensagem = _MENSAGENS_UNICIDADE.get(restricao, ("_", "Registro duplicado."))
        return Conflito(mensagem, {campo: mensagem})
    if isinstance(exc, psycopg.errors.ForeignKeyViolation):
        return Conflito("Operação bloqueada: o registro está vinculado a outros cadastros.")
    # CHECK / NOT NULL: o detalhe fica só no log do servidor
    log.warning("restrição do banco violada: %s (%s)", restricao, exc.diag.message_primary)
    return ValidacaoErro({"_": "Algum dado enviado não é aceito. Revise os campos e tente novamente."})
