"""Sobe a API localmente com um PostgreSQL embutido (pgserver): não é preciso instalar o PostgreSQL.

Uso:  python scripts/servidor_local.py        (http://127.0.0.1:5000/api/docs)

Os dados ficam em .pgdata/ (ignorada pelo Git). Na primeira vez cria as tabelas, carrega o conteúdo
inicial e cria a conta admin@local.test com uma senha aleatória, mostrada no terminal.
"""

import os
import secrets
import sys
from pathlib import Path

import pgserver

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

servidor = pgserver.get_server(RAIZ / ".pgdata", cleanup_mode="stop")
os.environ["DATABASE_URL"] = servidor.get_uri()
os.environ["DESENVOLVIMENTO"] = "true"

from gptcode import criar_app, repositorio as repo  # noqa: E402
from gptcode.db import carregar_semente, conectar, criar_schema  # noqa: E402

with conectar() as conn:
    if conn.execute("SELECT to_regclass('public.usuario') AS t").fetchone()["t"] is None:
        criar_schema(conn)
        carregar_semente(conn)
        senha = f"Dev{secrets.token_urlsafe(9)}7"
        repo.definir_administrador(conn, "Administrador Local", "admin@local.test", senha)
        print(f"\n  Banco local criado. Login: admin@local.test / senha: {senha}\n")

criar_app().run(host="127.0.0.1", port=int(os.getenv("PORTA", "5000")))
