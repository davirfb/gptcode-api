"""Comandos de administração: `flask --app app <comando>` (veja `flask --app app --help`)."""

from __future__ import annotations

import os
import subprocess
from getpass import getpass
from urllib.parse import parse_qs, urlparse

import click
from flask import Flask, current_app

from gptcode import repositorio as repo
from gptcode.db import RAIZ, apagar_schema, carregar_semente, conectar, criar_schema
from gptcode.erros import ErroDominio


def registrar_comandos(app: Flask) -> None:
    app.cli.add_command(criar_banco)
    app.cli.add_command(criar_admin)
    app.cli.add_command(verificar_deploy)


@click.command("criar-banco")
@click.option("--recriar", is_flag=True, help="APAGA todas as tabelas e dados antes de criar.")
@click.option("--sem-semente", is_flag=True, help="Não carrega o conteúdo inicial do site.")
def criar_banco(recriar: bool, sem_semente: bool) -> None:
    """Cria as tabelas (database/schema.sql) e carrega o conteúdo inicial."""
    with conectar() as conn:
        if recriar:
            click.confirm("Isto apaga TODOS os dados do banco. Continuar?", abort=True)
            apagar_schema(conn)
        criar_schema(conn)
        click.echo("Tabelas criadas.")
        if not sem_semente:
            click.echo(f"Conteúdo inicial carregado: {carregar_semente(conn)} linhas.")


@click.command("criar-admin")
@click.option("--nome", default=lambda: os.getenv("ADMIN_NOME", "Coordenação GPTcode"))
@click.option("--email", default=lambda: os.getenv("ADMIN_EMAIL"), help="Padrão: variável ADMIN_EMAIL.")
def criar_admin(nome: str, email: str | None) -> None:
    """Cria (ou redefine) uma conta de administrador. A senha é pedida sem aparecer na tela."""
    email = email or click.prompt("E-mail")
    senha = os.getenv("ADMIN_SENHA") or getpass("Senha (mín. 8, com letras e números): ")
    with conectar() as conn:
        try:
            criou = repo.definir_administrador(conn, nome, email, senha)
        except ErroDominio as exc:
            raise click.ClickException(f"{exc.mensagem} {exc.campos}")
    click.echo(f"Administrador {'criado' if criou else 'atualizado'}: {email}")


@click.command("verificar-deploy")
def verificar_deploy() -> None:
    """Confere a configuração de produção (equivalente ao `manage.py check --deploy` do Django)."""
    cfg = current_app.config
    avisos = []

    def conferir(codigo: str, ok: bool, problema: str) -> None:
        click.echo(f"  [{'OK   ' if ok else 'AVISO'}] {codigo} {'' if ok else problema}".rstrip())
        if not ok:
            avisos.append(codigo)

    url_banco = urlparse(os.getenv("DATABASE_URL", ""))
    ssl = parse_qs(url_banco.query).get("sslmode", [""])[0]
    rastreados = subprocess.run(["git", "ls-files", ".env"], cwd=RAIZ, capture_output=True, text=True).stdout.strip()
    segredo = cfg["SECRET_KEY"]

    click.echo("Verificação da configuração de produção:")
    conferir("GPT.D001 modo de produção", not cfg["DESENVOLVIMENTO"] and not current_app.debug,
             "DESENVOLVIMENTO=true ou FLASK_DEBUG ligado: erros mostrariam detalhes internos.")
    conferir("GPT.S001 SECRET_KEY", len(segredo) >= 50 and len(set(segredo)) >= 10,
             "use ao menos 50 caracteres aleatórios (python -c \"import secrets; print(secrets.token_urlsafe(50))\").")
    conferir("GPT.H001 ALLOWED_HOSTS", bool(cfg["TRUSTED_HOSTS"]) and "*" not in (cfg["TRUSTED_HOSTS"] or []),
             "liste só os domínios da API (sem '*').")
    conferir("GPT.B001 banco remoto", url_banco.scheme.startswith("postgres") and url_banco.hostname not in
             (None, "localhost", "127.0.0.1"), "DATABASE_URL ausente ou apontando para um banco local.")
    conferir("GPT.B002 conexão criptografada", ssl in ("require", "verify-ca", "verify-full"),
             "acrescente ?sslmode=require à DATABASE_URL.")
    conferir("GPT.B003 usuário próprio da aplicação", not (url_banco.username or "").endswith("_owner"),
             "a API usa o dono do banco; crie um usuário só com SELECT/INSERT/UPDATE/DELETE (docs/DEPLOY.md).")
    conferir("GPT.C001 CORS", "*" not in cfg["CORS_ORIGINS"] and all(o.startswith("https://") for o in cfg["CORS_ORIGINS"]),
             "CORS_ORIGINS deve listar só origens https:// confiáveis (nunca '*').")
    conferir("GPT.T001 validade do token", cfg["TOKEN_MINUTOS"] <= 120, "tokens com mais de 2 h aumentam o risco se vazarem.")
    conferir("GPT.P001 proxy HTTPS", cfg["PROXY_HOPS"] >= 1,
             "atrás da Vercel use PROXY_HOPS=1 (IP real do cliente e detecção de HTTPS).")
    conferir("GPT.G001 .env fora do Git", not rastreados, "o arquivo .env está versionado: remova-o e troque as chaves.")
    click.echo(f"\n{len(avisos)} aviso(s)." if avisos else "\nNenhum problema encontrado.")
    if avisos:
        raise SystemExit(1)
