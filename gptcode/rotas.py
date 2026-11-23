"""Endpoints da API (prefixo /api/v1).

Permissões:
  * leitura (GET) do conteúdo público: aberta;
  * criar e alterar (POST/PUT/PATCH): editor ou administrador;
  * excluir (DELETE) e gerenciar usuários: só administrador;
  * POST /mensagens (formulário de contato do site): público, com limite por IP.
Documentação: /api/docs (Swagger UI) e openapi.yaml.
"""

from __future__ import annotations

from math import ceil

from flask import Blueprint, g, jsonify, request, url_for
from werkzeug.exceptions import BadRequest

from gptcode import repositorio as repo
from gptcode.auth import esta_autenticado, gerar_token, login_obrigatorio, somente_admin, usuario_atual
from gptcode.db import get_db
from gptcode.erros import ErroDominio, NaoEncontrado, ValidacaoErro
from gptcode.validadores import converter_booleano, converter_inteiro

api = Blueprint("api", __name__, url_prefix="/api/v1")

POR_PAGINA_PADRAO = 10
POR_PAGINA_MAXIMO = 100


# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------

def dados_requisicao() -> dict:
    """Corpo da requisição: precisa ser um objeto JSON."""
    if not request.is_json:
        raise ErroDominio("Envie o corpo em JSON (Content-Type: application/json).")
    try:
        corpo = request.get_json()
    except BadRequest:
        raise ErroDominio("JSON malformado.")
    if not isinstance(corpo, dict):
        raise ErroDominio("O corpo da requisição deve ser um objeto JSON.")
    return corpo


def criado(corpo: dict, endpoint: str, **valores):
    resposta = jsonify(corpo)
    resposta.status_code = 201
    resposta.headers["Location"] = url_for(endpoint, **valores)
    return resposta


def sem_conteudo():
    return "", 204


def _inteiro_arg(nome: str, minimo: int | None = None, maximo: int | None = None) -> int | None:
    valor = request.args.get(nome)
    if valor in (None, ""):
        return None
    numero = converter_inteiro(valor)
    if numero is None or (minimo is not None and numero < minimo) or (maximo is not None and numero > maximo):
        limites = f" entre {minimo} e {maximo}" if minimo is not None and maximo is not None else ""
        raise ValidacaoErro({nome: f"Informe um número inteiro{limites}."})
    return numero


def _bool_arg(nome: str) -> bool | None:
    valor = request.args.get(nome)
    if valor in (None, ""):
        return None
    convertido = converter_booleano(valor)
    if convertido is None:
        raise ValidacaoErro({nome: "Use true ou false."})
    return convertido


def consulta() -> repo.Consulta:
    """Lê ?page, ?page_size, ?search e ?ordering da URL."""
    pagina = _inteiro_arg("page", 1, 1_000_000) or 1
    por_pagina = _inteiro_arg("page_size", 1, POR_PAGINA_MAXIMO) or POR_PAGINA_PADRAO
    g.pagina = (pagina, por_pagina)
    return repo.Consulta(busca=(request.args.get("search") or "").strip()[:100] or None,
                         ordenar=(request.args.get("ordering") or "").strip() or None,
                         limite=por_pagina, deslocamento=(pagina - 1) * por_pagina)


def paginada(resultado: tuple[int, list]):
    """Resposta padrão das listagens: count, next, previous e results."""
    total, itens = resultado
    pagina, por_pagina = g.pagina
    ultima = max(1, ceil(total / por_pagina))
    if pagina > ultima:
        raise NaoEncontrado(f"Página inexistente: a última é a {ultima}.")

    def link(numero: int) -> str:
        argumentos = {**request.args.to_dict(), "page": numero}
        return url_for(request.endpoint, _external=True, **(request.view_args or {}), **argumentos)

    return jsonify({
        "count": total,
        "page": pagina,
        "page_size": por_pagina,
        "total_pages": ultima,
        "next": link(pagina + 1) if pagina < ultima else None,
        "previous": link(pagina - 1) if pagina > 1 else None,
        "results": itens,
    })


def _parcial() -> bool:
    return request.method == "PATCH"


def _uid() -> int:
    return usuario_atual()["id"]


# ---------------------------------------------------------------------------
# Índice, saúde e autenticação
# ---------------------------------------------------------------------------

@api.get("/")
def indice():
    recursos = ("categorias", "membros", "tags", "projetos", "publicacoes", "contatos", "mensagens", "usuarios")
    return jsonify({
        "nome": "API GPTcode",
        "versao": "1.0.0",
        "documentacao": url_for("docs.swagger", _external=True),
        "autenticacao": url_for("api.login", _external=True),
        "recursos": {nome: url_for(f"api.listar_{nome}", _external=True) for nome in recursos},
    })


@api.get("/saude")
def saude():
    """Confirma que a API está no ar e conversa com o banco de dados."""
    get_db().execute("SELECT 1")
    return jsonify({"status": "ok", "banco_de_dados": "ok"})


@api.post("/auth/login")
def login():
    dados = dados_requisicao()
    conn = get_db()
    usuario = repo.autenticar(conn, dados.get("email"), dados.get("senha"), ip=request.remote_addr)
    token, validade = gerar_token(usuario, repo.versao_token(conn, usuario["id"]))
    return jsonify({"access_token": token, "token_type": "Bearer", "expires_in": validade, "usuario": usuario})


@api.post("/auth/logout")
@login_obrigatorio
def logout():
    repo.revogar_tokens(get_db(), _uid())
    return sem_conteudo()


@api.get("/auth/me")
@login_obrigatorio
def eu():
    usuario = dict(usuario_atual())
    usuario.pop("versao_token", None)
    return jsonify(usuario)


# ---------------------------------------------------------------------------
# Usuários (só administrador)
# ---------------------------------------------------------------------------

@api.get("/usuarios")
@somente_admin
def listar_usuarios():
    perfil = request.args.get("perfil")
    return paginada(repo.listar_usuarios(get_db(), consulta(), perfil=perfil, ativo=_bool_arg("ativo")))


@api.get("/usuarios/<int:item_id>")
@somente_admin
def obter_usuario(item_id: int):
    return jsonify(repo.obter_usuario(get_db(), item_id))


@api.post("/usuarios")
@somente_admin
def criar_usuario():
    usuario = repo.criar_usuario(get_db(), dados_requisicao())
    return criado(usuario, "api.obter_usuario", item_id=usuario["id"])


@api.patch("/usuarios/<int:item_id>")
@somente_admin
def atualizar_usuario(item_id: int):
    return jsonify(repo.atualizar_usuario(get_db(), item_id, dados_requisicao(), autor_id=_uid()))


# ---------------------------------------------------------------------------
# Categorias
# ---------------------------------------------------------------------------

@api.get("/categorias")
def listar_categorias():
    return paginada(repo.listar_categorias(get_db(), consulta()))


@api.get("/categorias/<int:item_id>")
def obter_categoria(item_id: int):
    return jsonify(repo.obter_categoria(get_db(), item_id))


@api.post("/categorias")
@login_obrigatorio
def criar_categoria():
    categoria = repo.criar_categoria(get_db(), dados_requisicao())
    return criado(categoria, "api.obter_categoria", item_id=categoria["id"])


@api.route("/categorias/<int:item_id>", methods=["PUT", "PATCH"])
@login_obrigatorio
def atualizar_categoria(item_id: int):
    return jsonify(repo.atualizar_categoria(get_db(), item_id, dados_requisicao(), parcial=_parcial()))


@api.delete("/categorias/<int:item_id>")
@somente_admin
def remover_categoria(item_id: int):
    repo.remover_categoria(get_db(), item_id)
    return sem_conteudo()


# ---------------------------------------------------------------------------
# Membros e tags
# ---------------------------------------------------------------------------

def _membro_publico(membro: dict) -> dict:
    """Sem login, o e-mail do membro não é exibido."""
    if esta_autenticado():
        return membro
    return {chave: valor for chave, valor in membro.items() if chave != "email"}


@api.get("/membros")
def listar_membros():
    # o público só vê membros ativos; o filtro ?ativo= vale para quem está autenticado
    ativo = _bool_arg("ativo") if esta_autenticado() else True
    total, membros = repo.listar_membros(get_db(), consulta(), categoria=request.args.get("categoria"),
                                         ativo=ativo, tag=request.args.get("tag"))
    return paginada((total, [_membro_publico(m) for m in membros]))


@api.get("/membros/<int:item_id>")
def obter_membro(item_id: int):
    membro = repo.obter_membro(get_db(), item_id)
    if not membro["ativo"] and not esta_autenticado():
        raise NaoEncontrado("Membro não encontrado.")
    return jsonify(_membro_publico(membro))


@api.post("/membros")
@login_obrigatorio
def criar_membro():
    membro = repo.criar_membro(get_db(), dados_requisicao(), _uid())
    return criado(membro, "api.obter_membro", item_id=membro["id"])


@api.route("/membros/<int:item_id>", methods=["PUT", "PATCH"])
@login_obrigatorio
def atualizar_membro(item_id: int):
    return jsonify(repo.atualizar_membro(get_db(), item_id, dados_requisicao(), _uid(), parcial=_parcial()))


@api.delete("/membros/<int:item_id>")
@somente_admin
def remover_membro(item_id: int):
    repo.remover_membro(get_db(), item_id)
    return sem_conteudo()


@api.get("/tags")
def listar_tags():
    return paginada(repo.listar_tags(get_db(), consulta()))


# ---------------------------------------------------------------------------
# Projetos
# ---------------------------------------------------------------------------

@api.get("/projetos")
def listar_projetos():
    return paginada(repo.listar_projetos(
        get_db(), consulta(), status=request.args.get("status"), modalidade=request.args.get("modalidade"),
        orientador_id=_inteiro_arg("orientador_id"), ano=_inteiro_arg("ano"),
    ))


@api.get("/projetos/<int:item_id>")
def obter_projeto(item_id: int):
    return jsonify(repo.obter_projeto(get_db(), item_id))


@api.post("/projetos")
@login_obrigatorio
def criar_projeto():
    projeto = repo.criar_projeto(get_db(), dados_requisicao(), _uid())
    return criado(projeto, "api.obter_projeto", item_id=projeto["id"])


@api.route("/projetos/<int:item_id>", methods=["PUT", "PATCH"])
@login_obrigatorio
def atualizar_projeto(item_id: int):
    return jsonify(repo.atualizar_projeto(get_db(), item_id, dados_requisicao(), _uid(), parcial=_parcial()))


@api.delete("/projetos/<int:item_id>")
@somente_admin
def remover_projeto(item_id: int):
    repo.remover_projeto(get_db(), item_id)
    return sem_conteudo()


# ---------------------------------------------------------------------------
# Publicações
# ---------------------------------------------------------------------------

@api.get("/publicacoes")
def listar_publicacoes():
    return paginada(repo.listar_publicacoes(
        get_db(), consulta(), ano=_inteiro_arg("ano"), tipo=request.args.get("tipo"),
        projeto_id=_inteiro_arg("projeto_id"), ano_min=_inteiro_arg("ano_min"), ano_max=_inteiro_arg("ano_max"),
    ))


@api.get("/publicacoes/<int:item_id>")
def obter_publicacao(item_id: int):
    return jsonify(repo.obter_publicacao(get_db(), item_id))


@api.post("/publicacoes")
@login_obrigatorio
def criar_publicacao():
    publicacao = repo.criar_publicacao(get_db(), dados_requisicao(), _uid())
    return criado(publicacao, "api.obter_publicacao", item_id=publicacao["id"])


@api.route("/publicacoes/<int:item_id>", methods=["PUT", "PATCH"])
@login_obrigatorio
def atualizar_publicacao(item_id: int):
    return jsonify(repo.atualizar_publicacao(get_db(), item_id, dados_requisicao(), _uid(), parcial=_parcial()))


@api.delete("/publicacoes/<int:item_id>")
@somente_admin
def remover_publicacao(item_id: int):
    repo.remover_publicacao(get_db(), item_id)
    return sem_conteudo()


# ---------------------------------------------------------------------------
# Contatos
# ---------------------------------------------------------------------------

@api.get("/contatos")
def listar_contatos():
    return paginada(repo.listar_contatos(get_db(), consulta(), tipo=request.args.get("tipo")))


@api.get("/contatos/<int:item_id>")
def obter_contato(item_id: int):
    return jsonify(repo.obter_contato(get_db(), item_id))


@api.post("/contatos")
@login_obrigatorio
def criar_contato():
    contato = repo.criar_contato(get_db(), dados_requisicao(), _uid())
    return criado(contato, "api.obter_contato", item_id=contato["id"])


@api.route("/contatos/<int:item_id>", methods=["PUT", "PATCH"])
@login_obrigatorio
def atualizar_contato(item_id: int):
    return jsonify(repo.atualizar_contato(get_db(), item_id, dados_requisicao(), _uid(), parcial=_parcial()))


@api.delete("/contatos/<int:item_id>")
@somente_admin
def remover_contato(item_id: int):
    repo.remover_contato(get_db(), item_id)
    return sem_conteudo()


# ---------------------------------------------------------------------------
# Mensagens do formulário de contato
# ---------------------------------------------------------------------------

@api.post("/mensagens")
def criar_mensagem():
    """Pública: é o envio do formulário de contato do site. Só JSON, com limite por IP."""
    mensagem = repo.criar_mensagem(get_db(), dados_requisicao(), ip=request.remote_addr)
    corpo = mensagem if esta_autenticado() else {"id": mensagem["id"], "recebida_em": mensagem["recebida_em"]}
    return criado(corpo, "api.obter_mensagem", item_id=mensagem["id"])


@api.get("/mensagens")
@login_obrigatorio
def listar_mensagens():
    return paginada(repo.listar_mensagens(get_db(), consulta(), lida=_bool_arg("lida")))


@api.get("/mensagens/<int:item_id>")
@login_obrigatorio
def obter_mensagem(item_id: int):
    return jsonify(repo.obter_mensagem(get_db(), item_id))


@api.patch("/mensagens/<int:item_id>")
@login_obrigatorio
def marcar_mensagem(item_id: int):
    lida = converter_booleano(dados_requisicao().get("lida"))
    if lida is None:
        raise ValidacaoErro({"lida": "Informe true ou false."})
    return jsonify(repo.marcar_mensagem(get_db(), item_id, lida))


@api.delete("/mensagens/<int:item_id>")
@somente_admin
def remover_mensagem(item_id: int):
    repo.remover_mensagem(get_db(), item_id)
    return sem_conteudo()
