"""Conexão com o PostgreSQL, transações, criação do schema e carga do conteúdo inicial."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from flask import g
from psycopg import sql
from psycopg.rows import dict_row

from gptcode.erros import traduzir_integridade

RAIZ = Path(__file__).resolve().parent.parent
SCHEMA = RAIZ / "database" / "schema.sql"
SEMENTE = RAIZ / "database" / "semente.json"


def url_banco() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Defina a variável de ambiente DATABASE_URL (veja .env.example).")
    return url


def conectar(url: str | None = None) -> psycopg.Connection:
    # autocommit: leituras não abrem transação; escritas usam `transacao()` explicitamente
    return psycopg.connect(url or url_banco(), row_factory=dict_row, autocommit=True, connect_timeout=10)


def get_db() -> psycopg.Connection:
    """Uma conexão por requisição, fechada em `fechar_db` (teardown do Flask)."""
    if "db" not in g:
        g.db = conectar()
    return g.db


def fechar_db(_erro=None) -> None:
    conexao = g.pop("db", None)
    if conexao is not None:
        conexao.close()


@contextmanager
def transacao(conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """Tudo ou nada; violações de integridade viram Conflito (409) / ValidacaoErro (422)."""
    try:
        with conn.transaction():
            yield conn
    except psycopg.errors.IntegrityError as exc:
        raise traduzir_integridade(exc) from exc


def criar_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA.read_text(encoding="utf-8"))


def apagar_schema(conn: psycopg.Connection) -> None:
    """Remove todas as tabelas (usado pelos testes e por `flask criar-banco --recriar`)."""
    conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")


def carregar_semente(conn: psycopg.Connection) -> int:
    """Insere o conteúdo público inicial (database/semente.json). Devolve o total de linhas."""
    tabelas: dict[str, list[dict]] = json.loads(SEMENTE.read_text(encoding="utf-8"))
    total = 0
    with transacao(conn):
        for tabela, linhas in tabelas.items():
            if not linhas:
                continue
            colunas = list(linhas[0])
            comando = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(tabela),
                sql.SQL(", ").join(map(sql.Identifier, colunas)),
                sql.SQL(", ").join(sql.Placeholder() * len(colunas)),
            )
            with conn.cursor() as cursor:
                cursor.executemany(comando, [[linha[c] for c in colunas] for linha in linhas])
            total += len(linhas)
            if "id" in colunas:  # os próximos cadastros continuam depois dos ids da semente
                conn.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({t}, 'id'), (SELECT MAX(id) FROM {i}))")
                             .format(t=sql.Literal(tabela), i=sql.Identifier(tabela)))
    return total
