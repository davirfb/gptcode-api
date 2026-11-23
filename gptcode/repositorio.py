"""Camada de acesso a dados (CRUD) sobre o PostgreSQL.

Cada operação de escrita:
  1. valida a entrada com `gptcode.validadores` (regras de negócio);
  2. confere a existência das chaves estrangeiras (erro 422 amigável);
  3. grava dentro de uma transação; violações de integridade do banco
     são traduzidas para `Conflito`/`ValidacaoErro` (ver gptcode.erros).

As listagens recebem uma `Consulta` (busca, ordenação e página) e devolvem
`(total, itens)`: filtro, busca, ordenação e paginação são feitos no SQL.
"""

from __future__ import annotations

import ipaddress
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from gptcode import validadores as v
from gptcode.db import transacao
from gptcode.erros import Conflito, LimiteExcedido, NaoAutenticado, NaoEncontrado, ValidacaoErro


# ---------------------------------------------------------------------------
# Infraestrutura: listagens paginadas
# ---------------------------------------------------------------------------

@dataclass
class Consulta:
    busca: str | None = None
    ordenar: str | None = None  # "campo" (crescente) ou "-campo" (decrescente)
    limite: int = 10
    deslocamento: int = 0


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _ordem(pedido: str | None, permitidas: dict[str, str], padrao: str) -> str:
    """Traduz ?ordering= para SQL usando só colunas da lista (nada do cliente vai cru para o SQL)."""
    if not pedido:
        return padrao
    campo = pedido.lstrip("-")
    if campo not in permitidas:
        raise ValidacaoErro({"ordering": f"Ordenação inválida. Use um de: {', '.join(permitidas)} "
                                         "(com - na frente para decrescente)."})
    return f"{permitidas[campo]} {'DESC' if pedido.startswith('-') else 'ASC'} NULLS LAST, {padrao}"


def _pagina(conn, select: str, filtros: list[str], params: list, consulta: Consulta,
            campos_busca: list[str], ordens: dict[str, str], padrao: str) -> tuple[int, list[dict]]:
    filtros, params = list(filtros), list(params)
    if consulta.busca:
        termo = f"%{_escapar_like(consulta.busca)}%"
        filtros.append("(" + " OR ".join(f"{campo} ILIKE %s" for campo in campos_busca) + ")")
        params += [termo] * len(campos_busca)
    where = f" WHERE {' AND '.join(filtros)}" if filtros else ""
    ordem = _ordem(consulta.ordenar, ordens, padrao)
    total = conn.execute(f"SELECT COUNT(*) AS total FROM ({select}{where}) AS t", params).fetchone()["total"]
    linhas = conn.execute(f"{select}{where} ORDER BY {ordem} LIMIT %s OFFSET %s",
                          [*params, consulta.limite, consulta.deslocamento]).fetchall()
    return total, linhas


def _existe(conn, tabela: str, item_id: int | None) -> bool:
    if item_id is None:
        return False
    return conn.execute(f"SELECT 1 FROM {tabela} WHERE id = %s", (item_id,)).fetchone() is not None


def _proxima_ordem(conn, tabela: str, filtro: str = "", params: tuple = ()) -> int:
    where = f"WHERE {filtro}" if filtro else ""
    return conn.execute(f"SELECT COALESCE(MAX(ordem_exibicao) + 1, 0) AS proxima FROM {tabela} {where}",
                        params).fetchone()["proxima"]


def _mesclar(atual: dict, alteracoes: dict) -> dict:
    """PATCH: campos enviados substituem os atuais; o resto é mantido."""
    return {**atual, **alteracoes}


# ---------------------------------------------------------------------------
# Limite de tentativas (força bruta no login e spam no formulário de contato)
# ---------------------------------------------------------------------------

def _agora() -> datetime:
    return datetime.now(timezone.utc)


def minutos_bloqueado(conn, chave: str) -> int:
    """Minutos que faltam para a chave voltar a ser aceita (0 = liberada)."""
    linha = conn.execute("SELECT bloqueado_ate FROM limite_acesso WHERE chave = %s", (chave,)).fetchone()
    if linha and linha["bloqueado_ate"] and linha["bloqueado_ate"] > _agora():
        segundos = (linha["bloqueado_ate"] - _agora()).total_seconds()
        return max(1, -(-int(segundos) // 60))  # arredonda para cima
    return 0


def rede_do_ip(ip: str | None) -> str:
    """Agrupa o IP para o limite: IPv6 por /64 (uma faixa /64 tem 2^64 endereços), IPv4-mapeado como IPv4."""
    try:
        endereco = ipaddress.ip_address(ip or "")
    except ValueError:
        return ip or "desconhecido"
    if endereco.version == 6 and endereco.ipv4_mapped:
        return str(endereco.ipv4_mapped)
    if endereco.version == 6:
        return str(ipaddress.ip_network(f"{endereco}/64", strict=False))
    return str(endereco)


def reservar_tentativa(conn, chave: str, maximo: int, minutos_janela: int, minutos_bloqueio: int,
                       email: str | None = None) -> int:
    """Conta UMA tentativa na janela atual e devolve o total. Ao chegar em `maximo`, a chave fica
    bloqueada. O lock por chave impede que pedidos simultâneos furem o limite."""
    agora = _agora()
    with transacao(conn):
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (chave,))
        # faxina: registros antigos e sem bloqueio não servem mais
        conn.execute("DELETE FROM limite_acesso WHERE janela_inicio < %s AND (bloqueado_ate IS NULL OR bloqueado_ate < %s)",
                     (agora - timedelta(days=1), agora))
        linha = conn.execute("SELECT tentativas, janela_inicio, bloqueado_ate FROM limite_acesso WHERE chave = %s",
                             (chave,)).fetchone()
        bloqueio_vencido = linha is not None and linha["bloqueado_ate"] is not None and linha["bloqueado_ate"] <= agora
        dentro_da_janela = (linha is not None and not bloqueio_vencido
                            and linha["janela_inicio"] >= agora - timedelta(minutes=minutos_janela))
        total = linha["tentativas"] + 1 if dentro_da_janela else 1
        janela = linha["janela_inicio"] if dentro_da_janela else agora
        # janela nova também limpa um bloqueio vencido (sem isso a chave nunca voltava a ser bloqueada)
        bloqueio = linha["bloqueado_ate"] if dentro_da_janela else None
        if total == maximo:
            bloqueio = agora + timedelta(minutes=minutos_bloqueio)
        conn.execute(
            "INSERT INTO limite_acesso (chave, email, tentativas, janela_inicio, bloqueado_ate) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (chave) DO UPDATE SET tentativas = EXCLUDED.tentativas, "
            "janela_inicio = EXCLUDED.janela_inicio, bloqueado_ate = EXCLUDED.bloqueado_ate",
            (chave, email, total, janela, bloqueio),
        )
    return total


# ---------------------------------------------------------------------------
# Usuários e autenticação
# ---------------------------------------------------------------------------

# Senhas: PBKDF2-SHA256 com 600 mil iterações e sal aleatório (recomendação da OWASP).
METODO_HASH = "pbkdf2:sha256:600000"
# Bloqueio por IP + e-mail: quem erra a senha trava só o próprio endereço, não a conta.
MAX_FALHAS_LOGIN = 5
MINUTOS_BLOQUEIO = 15
# Limite por IP para qualquer e-mail (freia quem testa senhas em várias contas).
MAX_FALHAS_LOGIN_POR_IP = 20
_HASH_FICTICIO = generate_password_hash("senha-ficticia-0", method=METODO_HASH)
_MSG_LOGIN_INVALIDO = "E-mail ou senha incorretos."

_SQL_USUARIO = ("SELECT id, nome, email, perfil, ativo, criado_em, ultimo_acesso_em, versao_token "
                "FROM usuario")


def _serializar_usuario(linha) -> dict:
    return {
        "id": linha["id"],
        "nome": linha["nome"],
        "email": linha["email"],
        "perfil": linha["perfil"],
        "perfil_rotulo": v.PERFIL_ROTULO[linha["perfil"]],
        "ativo": linha["ativo"],
        "criado_em": linha["criado_em"],
        "ultimo_acesso_em": linha["ultimo_acesso_em"],
    }


def versao_token(conn, usuario_id: int) -> int:
    return conn.execute("SELECT versao_token FROM usuario WHERE id = %s", (usuario_id,)).fetchone()["versao_token"]


def obter_usuario(conn, usuario_id: int) -> dict:
    linha = conn.execute(f"{_SQL_USUARIO} WHERE id = %s", (usuario_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Usuário não encontrado.")
    return _serializar_usuario(linha)


def usuario_do_token(conn, usuario_id: int, versao: int) -> dict | None:
    """Conta do token, se ela ainda existe, está ativa e o token não foi revogado."""
    linha = conn.execute(f"{_SQL_USUARIO} WHERE id = %s", (usuario_id,)).fetchone()
    if linha and linha["ativo"] and linha["versao_token"] == versao:
        return _serializar_usuario(linha) | {"versao_token": versao}
    return None


def listar_usuarios(conn, consulta: Consulta, perfil: str | None = None, ativo: bool | None = None):
    filtros, params = [], []
    if perfil:
        filtros.append("perfil = %s")
        params.append(perfil)
    if ativo is not None:
        filtros.append("ativo = %s")
        params.append(ativo)
    total, linhas = _pagina(conn, _SQL_USUARIO, filtros, params, consulta, ["nome", "email"],
                            {"nome": "nome", "email": "email", "criado_em": "criado_em",
                             "ultimo_acesso_em": "ultimo_acesso_em"}, "nome, id")
    return total, [_serializar_usuario(linha) for linha in linhas]


def _admins_ativos(conn, exceto: int | None = None) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM usuario WHERE perfil = 'admin' AND ativo AND id <> %s",
                        (exceto or 0,)).fetchone()["n"]


def _hash(senha: str) -> str:
    return generate_password_hash(senha, method=METODO_HASH)


def criar_usuario(conn, dados: dict) -> dict:
    validado = v.validar_usuario(dados, com_senha=True)
    with transacao(conn):
        novo = conn.execute(
            "INSERT INTO usuario (nome, email, senha_hash, perfil, ativo) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (validado["nome"], validado["email"], _hash(validado["senha"]), validado["perfil"], validado["ativo"]),
        ).fetchone()
    return obter_usuario(conn, novo["id"])


def atualizar_usuario(conn, usuario_id: int, dados: dict, autor_id: int | None = None) -> dict:
    """PATCH de uma conta (nome, e-mail, perfil, ativo e, opcionalmente, nova senha)."""
    atual = obter_usuario(conn, usuario_id)
    validado = v.validar_usuario({**atual, **dados}, com_senha=False)
    if usuario_id == autor_id and not validado["ativo"]:
        raise Conflito("Você não pode desativar a própria conta.")
    if usuario_id == autor_id and validado["perfil"] != "admin":
        raise Conflito("Você não pode remover o próprio perfil de administrador.")
    deixa_de_ser_admin = atual["perfil"] == "admin" and atual["ativo"] and (
        validado["perfil"] != "admin" or not validado["ativo"])
    if deixa_de_ser_admin and _admins_ativos(conn, exceto=usuario_id) == 0:
        raise Conflito("O sistema precisa de pelo menos um administrador ativo.")
    nova_senha = v.validar_senha(dados["senha"], email=validado["email"]) if dados.get("senha") is not None else None
    with transacao(conn):
        conn.execute("UPDATE usuario SET nome = %s, email = %s, perfil = %s, ativo = %s WHERE id = %s",
                     (validado["nome"], validado["email"], validado["perfil"], validado["ativo"], usuario_id))
        if nova_senha:
            conn.execute("UPDATE usuario SET senha_hash = %s WHERE id = %s", (_hash(nova_senha), usuario_id))
        if nova_senha or not validado["ativo"] or validado["perfil"] != atual["perfil"]:
            revogar_tokens(conn, usuario_id)  # quem perdeu acesso não continua com o token antigo
    return obter_usuario(conn, usuario_id)


def revogar_tokens(conn, usuario_id: int) -> None:
    """Logout no servidor: todos os tokens já emitidos para a conta deixam de valer."""
    with transacao(conn):
        conn.execute("UPDATE usuario SET versao_token = versao_token + 1 WHERE id = %s", (usuario_id,))


def _msg_bloqueio(minutos: int) -> str:
    return f"Muitas tentativas incorretas. Tente novamente em {minutos} minuto(s)."


def autenticar(conn, email: str, senha: str, ip: str | None = None) -> dict:
    """Confere e-mail e senha.

    Após 5 erros seguidos do mesmo IP para o mesmo e-mail, esse par fica bloqueado por
    15 minutos; após 20 erros do mesmo IP (qualquer e-mail), o IP inteiro. As mensagens
    são as mesmas para e-mails cadastrados ou não, então não revelam quem tem conta."""
    email = (email or "").strip().lower()[:254]
    senha = senha or ""
    rede = rede_do_ip(ip)
    chave_par, chave_ip = f"login:{rede}:{email}", f"login-ip:{rede}"

    minutos = max(minutos_bloqueado(conn, chave_ip), minutos_bloqueado(conn, chave_par))
    if minutos:  # já bloqueado: responde na hora, sem gastar CPU com o hash
        raise LimiteExcedido(_msg_bloqueio(minutos))
    # a tentativa é contada ANTES de conferir a senha: pedidos simultâneos não furam o limite
    n_par = reservar_tentativa(conn, chave_par, MAX_FALHAS_LOGIN, MINUTOS_BLOQUEIO, MINUTOS_BLOQUEIO, email=email)
    n_ip = reservar_tentativa(conn, chave_ip, MAX_FALHAS_LOGIN_POR_IP, MINUTOS_BLOQUEIO, MINUTOS_BLOQUEIO)
    if n_par > MAX_FALHAS_LOGIN or n_ip > MAX_FALHAS_LOGIN_POR_IP:
        raise LimiteExcedido(_msg_bloqueio(MINUTOS_BLOQUEIO))

    linha = conn.execute("SELECT id, senha_hash, ativo FROM usuario WHERE lower(email) = %s", (email,)).fetchone()
    # sem conta, confere um hash fictício: o tempo de resposta não revela se o e-mail existe
    senha_ok = check_password_hash(linha["senha_hash"] if linha else _HASH_FICTICIO, senha) and linha is not None

    if not senha_ok:
        if n_par >= MAX_FALHAS_LOGIN or n_ip >= MAX_FALHAS_LOGIN_POR_IP:
            raise LimiteExcedido(_msg_bloqueio(MINUTOS_BLOQUEIO))
        raise NaoAutenticado(_MSG_LOGIN_INVALIDO)
    if not linha["ativo"]:
        raise NaoAutenticado("Esta conta está desativada. Procure um administrador.")

    with transacao(conn):
        conn.execute("DELETE FROM limite_acesso WHERE chave = %s", (chave_par,))
        # o acerto devolve a tentativa do IP (muitas pessoas legítimas entram pela mesma rede)
        conn.execute("UPDATE limite_acesso SET tentativas = GREATEST(tentativas - 1, 0) WHERE chave = %s", (chave_ip,))
        conn.execute("UPDATE usuario SET ultimo_acesso_em = now() WHERE id = %s", (linha["id"],))
    return obter_usuario(conn, linha["id"])


def definir_administrador(conn, nome: str, email: str, senha: str) -> bool:
    """Cria a conta de administrador ou, se o e-mail já existe, promove-a, reativa e troca a senha.
    Retorna True se criou. Usado pelo comando `flask criar-admin`."""
    email = (email or "").strip().lower()
    existente = conn.execute("SELECT id FROM usuario WHERE lower(email) = %s", (email,)).fetchone()
    if existente is None:
        criar_usuario(conn, {"nome": nome, "email": email, "perfil": "admin", "senha": senha})
        return True
    v.validar_senha(senha, email=email)
    with transacao(conn):
        conn.execute("UPDATE usuario SET perfil = 'admin', ativo = TRUE, nome = %s, senha_hash = %s WHERE id = %s",
                     (nome, _hash(senha), existente["id"]))
        revogar_tokens(conn, existente["id"])
    return False


# ---------------------------------------------------------------------------
# Categorias de membro
# ---------------------------------------------------------------------------

_SQL_CATEGORIA = ("SELECT c.*, (SELECT COUNT(*) FROM membro m WHERE m.categoria_id = c.id) AS total_membros "
                  "FROM categoria_membro c")


def listar_categorias(conn, consulta: Consulta):
    return _pagina(conn, _SQL_CATEGORIA, [], [], consulta, ["c.titulo", "c.slug"],
                   {"titulo": "c.titulo", "ordem_exibicao": "c.ordem_exibicao", "id": "c.id"},
                   "c.ordem_exibicao, c.id")


def obter_categoria(conn, categoria_id: int) -> dict:
    linha = conn.execute(f"{_SQL_CATEGORIA} WHERE c.id = %s", (categoria_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Categoria não encontrada.")
    return linha


def criar_categoria(conn, dados: dict) -> dict:
    validado = v.validar_categoria(dados)
    with transacao(conn):
        ordem = validado["ordem_exibicao"]
        if ordem is None:
            ordem = _proxima_ordem(conn, "categoria_membro")
        novo = conn.execute(
            "INSERT INTO categoria_membro (slug, titulo, mensagem_vazia, ordem_exibicao) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (validado["slug"], validado["titulo"], validado["mensagem_vazia"], ordem),
        ).fetchone()
    return obter_categoria(conn, novo["id"])


def atualizar_categoria(conn, categoria_id: int, dados: dict, parcial: bool = False) -> dict:
    atual = obter_categoria(conn, categoria_id)
    entrada = _mesclar(atual, dados) if parcial else {**dados, "slug": dados.get("slug") or atual["slug"]}
    validado = v.validar_categoria(entrada)
    ordem = validado["ordem_exibicao"] if validado["ordem_exibicao"] is not None else atual["ordem_exibicao"]
    with transacao(conn):
        conn.execute(
            "UPDATE categoria_membro SET slug = %s, titulo = %s, mensagem_vazia = %s, ordem_exibicao = %s "
            "WHERE id = %s",
            (validado["slug"], validado["titulo"], validado["mensagem_vazia"], ordem, categoria_id),
        )
    return obter_categoria(conn, categoria_id)


def remover_categoria(conn, categoria_id: int) -> None:
    categoria = obter_categoria(conn, categoria_id)
    if categoria["total_membros"]:
        raise Conflito(f"A categoria possui {categoria['total_membros']} membro(s). "
                       "Mova-os para outra categoria antes de removê-la.")
    with transacao(conn):
        conn.execute("DELETE FROM categoria_membro WHERE id = %s", (categoria_id,))


# ---------------------------------------------------------------------------
# Membros e tags
# ---------------------------------------------------------------------------

_SQL_MEMBRO = ("SELECT m.*, c.slug AS categoria_slug, c.titulo AS categoria_titulo, c.ordem_exibicao AS categoria_ordem "
               "FROM membro m JOIN categoria_membro c ON c.id = m.categoria_id")
_TAGS_DO_MEMBRO = ("(SELECT string_agg(t.nome, ' ') FROM membro_tag mt JOIN tag t ON t.id = mt.tag_id "
                   "WHERE mt.membro_id = m.id)")


def _tags_por_membro(conn, ids: list[int]) -> dict[int, list[str]]:
    resultado: dict[int, list[str]] = {i: [] for i in ids}
    if ids:
        for linha in conn.execute(
            "SELECT mt.membro_id, t.nome FROM membro_tag mt JOIN tag t ON t.id = mt.tag_id "
            "WHERE mt.membro_id = ANY(%s) ORDER BY mt.membro_id, mt.ordem", (ids,),
        ):
            resultado[linha["membro_id"]].append(linha["nome"])
    return resultado


def _serializar_membro(linha, tags: list[str]) -> dict:
    return {
        "id": linha["id"],
        "nome": linha["nome"],
        "funcao": linha["funcao"],
        "email": linha["email"],
        "github_url": linha["github_url"],
        "lattes_url": linha["lattes_url"],
        "descricao": linha["descricao"],
        "foto": linha["foto"],
        "ativo": linha["ativo"],
        "ordem_exibicao": linha["ordem_exibicao"],
        "categoria_id": linha["categoria_id"],
        "categoria": {"id": linha["categoria_id"], "slug": linha["categoria_slug"],
                      "titulo": linha["categoria_titulo"]},
        "tags": tags,
        "criado_em": linha["criado_em"],
        "atualizado_em": linha["atualizado_em"],
    }


def listar_membros(conn, consulta: Consulta, categoria: str | None = None, ativo: bool | None = None,
                   tag: str | None = None):
    filtros, params = [], []
    if categoria:
        categoria_id = v.converter_inteiro(categoria)
        filtros.append("m.categoria_id = %s" if categoria_id is not None else "c.slug = %s")
        params.append(categoria_id if categoria_id is not None else categoria)
    if ativo is not None:
        filtros.append("m.ativo = %s")
        params.append(ativo)
    if tag:
        filtros.append("EXISTS (SELECT 1 FROM membro_tag mt JOIN tag t ON t.id = mt.tag_id "
                       "WHERE mt.membro_id = m.id AND lower(t.nome) = lower(%s))")
        params.append(tag)
    total, linhas = _pagina(conn, _SQL_MEMBRO, filtros, params, consulta,
                            ["m.nome", "m.funcao", "m.descricao", _TAGS_DO_MEMBRO],
                            {"nome": "m.nome", "ordem_exibicao": "m.ordem_exibicao", "criado_em": "m.criado_em",
                             "id": "m.id"}, "c.ordem_exibicao, m.ordem_exibicao, m.id")
    tags = _tags_por_membro(conn, [linha["id"] for linha in linhas])
    return total, [_serializar_membro(linha, tags[linha["id"]]) for linha in linhas]


def obter_membro(conn, membro_id: int) -> dict:
    linha = conn.execute(f"{_SQL_MEMBRO} WHERE m.id = %s", (membro_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Membro não encontrado.")
    return _serializar_membro(linha, _tags_por_membro(conn, [membro_id])[membro_id])


def _membro_para_entrada(membro: dict) -> dict:
    campos = ("categoria_id", "nome", "funcao", "email", "github_url", "lattes_url", "descricao", "foto",
              "ativo", "ordem_exibicao", "tags")
    return {campo: membro[campo] for campo in campos}


def _salvar_tags(conn, membro_id: int, tags: list[str]) -> None:
    conn.execute("DELETE FROM membro_tag WHERE membro_id = %s", (membro_id,))
    for ordem, nome in enumerate(tags):
        # "IA" e "ia" são a mesma tag: reaproveita a existente
        tag_id = conn.execute(
            "INSERT INTO tag (nome) VALUES (%s) ON CONFLICT ((lower(nome))) DO UPDATE SET nome = tag.nome RETURNING id",
            (nome,),
        ).fetchone()["id"]
        conn.execute("INSERT INTO membro_tag (membro_id, tag_id, ordem) VALUES (%s, %s, %s)", (membro_id, tag_id, ordem))
    _remover_tags_orfas(conn)


def _remover_tags_orfas(conn) -> None:
    conn.execute("DELETE FROM tag t WHERE NOT EXISTS (SELECT 1 FROM membro_tag mt WHERE mt.tag_id = t.id)")


def _checar_categoria(conn, validado: dict) -> None:
    if not _existe(conn, "categoria_membro", validado["categoria_id"]):
        raise ValidacaoErro({"categoria_id": "Categoria inexistente."})


SEGUNDOS_ENVIO_REPETIDO = 600


def _chave_nome(nome: str) -> str:
    """Nome para comparar duplicidade: sem acento, sem diferença de caixa e de espaços."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", nome) if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


def criar_membro(conn, dados: dict, usuario_id: int | None = None) -> dict:
    validado = v.validar_membro(dados)
    _checar_categoria(conn, validado)
    with transacao(conn):
        # a checagem e a gravação não se separam (dois envios simultâneos do mesmo cadastro)
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('membro'), %s::int)", (validado["categoria_id"],))
        desde = _agora() - timedelta(seconds=SEGUNDOS_ENVIO_REPETIDO)
        chave = _chave_nome(validado["nome"])
        for linha in conn.execute("SELECT nome FROM membro WHERE categoria_id = %s AND criado_em >= %s",
                                  (validado["categoria_id"], desde)):
            if _chave_nome(linha["nome"]) == chave:
                raise Conflito(f"{validado['nome']} acabou de ser cadastrado(a) nesta categoria. O envio foi repetido?",
                               {"nome": "Este membro acabou de ser cadastrado."})
        ordem = validado["ordem_exibicao"]
        if ordem is None:
            ordem = _proxima_ordem(conn, "membro", "categoria_id = %s", (validado["categoria_id"],))
        novo = conn.execute(
            "INSERT INTO membro (categoria_id, nome, funcao, email, github_url, lattes_url, descricao, foto, "
            "ativo, ordem_exibicao, atualizado_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (validado["categoria_id"], validado["nome"], validado["funcao"], validado["email"], validado["github_url"],
             validado["lattes_url"], validado["descricao"], validado["foto"], validado["ativo"], ordem, usuario_id),
        ).fetchone()
        _salvar_tags(conn, novo["id"], validado["tags"])
    return obter_membro(conn, novo["id"])


def atualizar_membro(conn, membro_id: int, dados: dict, usuario_id: int | None = None,
                     parcial: bool = False) -> dict:
    atual = obter_membro(conn, membro_id)
    validado = v.validar_membro(_mesclar(_membro_para_entrada(atual), dados) if parcial else dados)
    _checar_categoria(conn, validado)
    ordem = validado["ordem_exibicao"] if validado["ordem_exibicao"] is not None else atual["ordem_exibicao"]
    with transacao(conn):
        conn.execute(
            "UPDATE membro SET categoria_id = %s, nome = %s, funcao = %s, email = %s, github_url = %s, "
            "lattes_url = %s, descricao = %s, foto = %s, ativo = %s, ordem_exibicao = %s, atualizado_por = %s, "
            "atualizado_em = now() WHERE id = %s",
            (validado["categoria_id"], validado["nome"], validado["funcao"], validado["email"], validado["github_url"],
             validado["lattes_url"], validado["descricao"], validado["foto"], validado["ativo"], ordem, usuario_id,
             membro_id),
        )
        if not parcial or "tags" in dados:  # PATCH sem a lista não recria os vínculos
            _salvar_tags(conn, membro_id, validado["tags"])
    return obter_membro(conn, membro_id)


def remover_membro(conn, membro_id: int) -> None:
    membro = obter_membro(conn, membro_id)
    orientados = conn.execute("SELECT COUNT(*) AS n FROM projeto WHERE orientador_id = %s", (membro_id,)).fetchone()["n"]
    if orientados:
        raise Conflito(f"{membro['nome']} orienta {orientados} projeto(s). "
                       "Defina outro orientador nesses projetos antes de remover o membro.")
    with transacao(conn):
        # o histórico dos projetos não se perde: o vínculo vira participante externo com o mesmo nome
        conn.execute("UPDATE projeto_participante SET nome_externo = %s, membro_id = NULL WHERE membro_id = %s",
                     (membro["nome"], membro_id))
        conn.execute("DELETE FROM membro WHERE id = %s", (membro_id,))
        _remover_tags_orfas(conn)


def listar_tags(conn, consulta: Consulta):
    select = ("SELECT t.id, t.nome, (SELECT COUNT(*) FROM membro_tag mt WHERE mt.tag_id = t.id) AS total_membros "
              "FROM tag t")
    return _pagina(conn, select, [], [], consulta, ["t.nome"],
                   {"nome": "t.nome", "total_membros": "total_membros"}, "t.nome, t.id")


def _indice_nomes_membros(conn) -> dict[str, int]:
    """Nome normalizado -> id, apenas para nomes sem ambiguidade."""
    indice: dict[str, int] = {}
    repetidos: set[str] = set()
    for linha in conn.execute("SELECT id, nome FROM membro"):
        chave = v.normalizar_nome(linha["nome"])
        if chave in indice:
            repetidos.add(chave)
        indice[chave] = linha["id"]
    for chave in repetidos:
        indice.pop(chave, None)
    return indice


# ---------------------------------------------------------------------------
# Projetos
# ---------------------------------------------------------------------------

_SQL_PROJETO = "SELECT p.*, o.nome AS orientador_nome FROM projeto p LEFT JOIN membro o ON o.id = p.orientador_id"
_PARTICIPANTES_DO_PROJETO = ("(SELECT string_agg(COALESCE(m.nome, pp.nome_externo), ' ') FROM projeto_participante pp "
                             "LEFT JOIN membro m ON m.id = pp.membro_id WHERE pp.projeto_id = p.id)")


def _periodo(inicio: int | None, fim: int | None) -> str | None:
    if inicio is None:
        return None
    if fim is None or fim == inicio:
        return str(inicio)
    return f"{inicio}/{fim}"


def _participantes_por_projeto(conn, ids: list[int]) -> dict[int, list[dict]]:
    resultado: dict[int, list[dict]] = {i: [] for i in ids}
    if ids:
        for linha in conn.execute(
            "SELECT pp.*, m.nome AS membro_nome FROM projeto_participante pp LEFT JOIN membro m ON m.id = pp.membro_id "
            "WHERE pp.projeto_id = ANY(%s) ORDER BY pp.projeto_id, pp.ordem, pp.id", (ids,),
        ):
            resultado[linha["projeto_id"]].append({
                "id": linha["id"],
                "membro_id": linha["membro_id"],
                "nome": linha["membro_nome"] if linha["membro_id"] else linha["nome_externo"],
                "papel": linha["papel"],
            })
    return resultado


def _serializar_projeto(linha, participantes: list[dict]) -> dict:
    periodo = _periodo(linha["ano_inicio"], linha["ano_fim"])
    rotulo_modalidade = v.MODALIDADE_ROTULO[linha["modalidade"]]
    return {
        "id": linha["id"],
        "titulo": linha["titulo"],
        "modalidade": linha["modalidade"],
        "modalidade_rotulo": rotulo_modalidade,
        "status": linha["status"],
        "status_rotulo": v.STATUS_PROJETO_ROTULO[linha["status"]],
        "ano_inicio": linha["ano_inicio"],
        "ano_fim": linha["ano_fim"],
        "periodo": periodo,
        "rotulo": f"{rotulo_modalidade} {periodo}" if periodo else rotulo_modalidade,
        "descricao": linha["descricao"],
        "orientador_id": linha["orientador_id"],
        "orientador": {"id": linha["orientador_id"], "nome": linha["orientador_nome"]} if linha["orientador_id"] else None,
        "participantes": participantes,
        "ordem_exibicao": linha["ordem_exibicao"],
        "criado_em": linha["criado_em"],
        "atualizado_em": linha["atualizado_em"],
    }


def listar_projetos(conn, consulta: Consulta, status: str | None = None, modalidade: str | None = None,
                    orientador_id: int | None = None, ano: int | None = None):
    filtros, params = [], []
    if status:
        filtros.append("p.status = %s")
        params.append(status)
    if modalidade:
        filtros.append("p.modalidade = %s")
        params.append(modalidade.upper())
    if orientador_id is not None:
        filtros.append("p.orientador_id = %s")
        params.append(orientador_id)
    if ano is not None:  # projetos ativos naquele ano
        filtros.append("p.ano_inicio <= %s AND COALESCE(p.ano_fim, p.ano_inicio) >= %s")
        params += [ano, ano]
    total, linhas = _pagina(conn, _SQL_PROJETO, filtros, params, consulta,
                            ["p.titulo", "p.descricao", "o.nome", _PARTICIPANTES_DO_PROJETO],
                            {"titulo": "p.titulo", "ano_inicio": "p.ano_inicio", "ano_fim": "p.ano_fim",
                             "criado_em": "p.criado_em", "ordem_exibicao": "p.ordem_exibicao", "id": "p.id"},
                            "p.ordem_exibicao, p.id")
    participantes = _participantes_por_projeto(conn, [linha["id"] for linha in linhas])
    return total, [_serializar_projeto(linha, participantes[linha["id"]]) for linha in linhas]


def obter_projeto(conn, projeto_id: int) -> dict:
    linha = conn.execute(f"{_SQL_PROJETO} WHERE p.id = %s", (projeto_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Projeto não encontrado.")
    return _serializar_projeto(linha, _participantes_por_projeto(conn, [projeto_id])[projeto_id])


def _projeto_para_entrada(projeto: dict) -> dict:
    entrada = {campo: projeto[campo] for campo in ("titulo", "modalidade", "status", "ano_inicio", "ano_fim",
                                                   "descricao", "orientador_id", "ordem_exibicao")}
    entrada["participantes"] = [
        {"membro_id": p["membro_id"], "nome": None if p["membro_id"] else p["nome"], "papel": p["papel"]}
        for p in projeto["participantes"]
    ]
    return entrada


def _resolver_participantes(conn, participantes: list[dict]) -> list[tuple[int | None, str | None, str]]:
    """Nomes iguais aos de um membro da equipe são vinculados ao membro automaticamente."""
    indice = _indice_nomes_membros(conn)
    resolvidos, vistos = [], set()
    for posicao, p in enumerate(participantes, start=1):
        membro_id, nome = p["membro_id"], p["nome"]
        if membro_id is not None:
            if not _existe(conn, "membro", membro_id):
                raise ValidacaoErro({"participantes": f"Item {posicao}: membro {membro_id} não existe."})
            nome = None
        else:
            membro_id = indice.get(v.normalizar_nome(nome))
            if membro_id is not None:
                nome = None
        chave = membro_id if membro_id is not None else v.normalizar_nome(nome)
        if chave in vistos:
            raise ValidacaoErro({"participantes": f"Item {posicao}: participante repetido."})
        vistos.add(chave)
        resolvidos.append((membro_id, nome, p["papel"]))
    return resolvidos


def _salvar_participantes(conn, projeto_id: int, resolvidos: list[tuple]) -> None:
    conn.execute("DELETE FROM projeto_participante WHERE projeto_id = %s", (projeto_id,))
    for ordem, (membro_id, nome, papel) in enumerate(resolvidos):
        conn.execute("INSERT INTO projeto_participante (projeto_id, membro_id, nome_externo, papel, ordem) "
                     "VALUES (%s, %s, %s, %s, %s)", (projeto_id, membro_id, nome, papel, ordem))


def _validar_projeto(conn, entrada: dict) -> tuple[dict, list[tuple]]:
    validado = v.validar_projeto(entrada)
    if validado["orientador_id"] is not None and not _existe(conn, "membro", validado["orientador_id"]):
        raise ValidacaoErro({"orientador_id": "Orientador inexistente."})
    return validado, _resolver_participantes(conn, validado["participantes"])


def criar_projeto(conn, dados: dict, usuario_id: int | None = None) -> dict:
    validado, participantes = _validar_projeto(conn, dados)
    with transacao(conn):
        ordem = validado["ordem_exibicao"]
        if ordem is None:
            ordem = _proxima_ordem(conn, "projeto")
        novo = conn.execute(
            "INSERT INTO projeto (titulo, modalidade, status, ano_inicio, ano_fim, descricao, orientador_id, "
            "ordem_exibicao, criado_por, atualizado_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (validado["titulo"], validado["modalidade"], validado["status"], validado["ano_inicio"], validado["ano_fim"],
             validado["descricao"], validado["orientador_id"], ordem, usuario_id, usuario_id),
        ).fetchone()
        _salvar_participantes(conn, novo["id"], participantes)
    return obter_projeto(conn, novo["id"])


def atualizar_projeto(conn, projeto_id: int, dados: dict, usuario_id: int | None = None,
                      parcial: bool = False) -> dict:
    atual = obter_projeto(conn, projeto_id)
    validado, participantes = _validar_projeto(conn, _mesclar(_projeto_para_entrada(atual), dados) if parcial else dados)
    ordem = validado["ordem_exibicao"] if validado["ordem_exibicao"] is not None else atual["ordem_exibicao"]
    with transacao(conn):
        conn.execute(
            "UPDATE projeto SET titulo = %s, modalidade = %s, status = %s, ano_inicio = %s, ano_fim = %s, "
            "descricao = %s, orientador_id = %s, ordem_exibicao = %s, atualizado_por = %s, atualizado_em = now() "
            "WHERE id = %s",
            (validado["titulo"], validado["modalidade"], validado["status"], validado["ano_inicio"], validado["ano_fim"],
             validado["descricao"], validado["orientador_id"], ordem, usuario_id, projeto_id),
        )
        if not parcial or "participantes" in dados:  # PATCH sem a lista mantém os ids dos participantes
            _salvar_participantes(conn, projeto_id, participantes)
    return obter_projeto(conn, projeto_id)


def remover_projeto(conn, projeto_id: int) -> None:
    obter_projeto(conn, projeto_id)
    with transacao(conn):
        conn.execute("DELETE FROM projeto WHERE id = %s", (projeto_id,))


# ---------------------------------------------------------------------------
# Publicações
# ---------------------------------------------------------------------------

_SQL_PUBLICACAO = ("SELECT pub.*, p.titulo AS projeto_titulo FROM publicacao pub "
                   "LEFT JOIN projeto p ON p.id = pub.projeto_id")
_AUTORES_DA_PUBLICACAO = ("(SELECT string_agg(a.nome_citacao, ' ') FROM publicacao_autor a "
                          "WHERE a.publicacao_id = pub.id)")


def _autores_por_publicacao(conn, ids: list[int]) -> dict[int, list[dict]]:
    resultado: dict[int, list[dict]] = {i: [] for i in ids}
    if ids:
        for linha in conn.execute("SELECT * FROM publicacao_autor WHERE publicacao_id = ANY(%s) "
                                  "ORDER BY publicacao_id, ordem", (ids,)):
            resultado[linha["publicacao_id"]].append(
                {"ordem": linha["ordem"], "nome_citacao": linha["nome_citacao"], "membro_id": linha["membro_id"]})
    return resultado


def _serializar_publicacao(linha, autores: list[dict]) -> dict:
    doi_url = f"https://doi.org/{linha['doi']}" if linha["doi"] else None
    return {
        "id": linha["id"],
        "titulo": linha["titulo"],
        "ano": linha["ano"],
        "tipo": linha["tipo"],
        "tipo_rotulo": v.TIPO_PUBLICACAO_ROTULO[linha["tipo"]],
        "veiculo": linha["veiculo"],
        "doi": linha["doi"],
        "doi_url": doi_url,
        "url": linha["url"],
        "link": doi_url or linha["url"],
        "projeto_id": linha["projeto_id"],
        "projeto": {"id": linha["projeto_id"], "titulo": linha["projeto_titulo"]} if linha["projeto_id"] else None,
        "autores": autores,
        "autores_texto": "; ".join(a["nome_citacao"] for a in autores),
        "ordem_exibicao": linha["ordem_exibicao"],
        "criado_em": linha["criado_em"],
        "atualizado_em": linha["atualizado_em"],
    }


def listar_publicacoes(conn, consulta: Consulta, ano: int | None = None, tipo: str | None = None,
                       projeto_id: int | None = None, ano_min: int | None = None, ano_max: int | None = None):
    filtros, params = [], []
    for condicao, valor in (("pub.ano = %s", ano), ("pub.tipo = %s", tipo), ("pub.projeto_id = %s", projeto_id),
                            ("pub.ano >= %s", ano_min), ("pub.ano <= %s", ano_max)):
        if valor is not None and valor != "":
            filtros.append(condicao)
            params.append(valor)
    total, linhas = _pagina(conn, _SQL_PUBLICACAO, filtros, params, consulta,
                            ["pub.titulo", "pub.veiculo", "pub.doi", _AUTORES_DA_PUBLICACAO],
                            {"ano": "pub.ano", "titulo": "pub.titulo", "criado_em": "pub.criado_em", "id": "pub.id"},
                            "pub.ano DESC, pub.ordem_exibicao, pub.id")
    autores = _autores_por_publicacao(conn, [linha["id"] for linha in linhas])
    return total, [_serializar_publicacao(linha, autores[linha["id"]]) for linha in linhas]


def obter_publicacao(conn, publicacao_id: int) -> dict:
    linha = conn.execute(f"{_SQL_PUBLICACAO} WHERE pub.id = %s", (publicacao_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Publicação não encontrada.")
    return _serializar_publicacao(linha, _autores_por_publicacao(conn, [publicacao_id])[publicacao_id])


def _publicacao_para_entrada(publicacao: dict) -> dict:
    entrada = {campo: publicacao[campo]
               for campo in ("titulo", "ano", "tipo", "veiculo", "doi", "url", "projeto_id", "ordem_exibicao")}
    entrada["autores"] = [{"nome": a["nome_citacao"], "membro_id": a["membro_id"]} for a in publicacao["autores"]]
    return entrada


def _validar_publicacao(conn, entrada: dict) -> dict:
    validado = v.validar_publicacao(entrada)
    if validado["projeto_id"] is not None and not _existe(conn, "projeto", validado["projeto_id"]):
        raise ValidacaoErro({"projeto_id": "Projeto inexistente."})
    vistos = set()
    for autor in validado["autores"]:
        membro_id = autor["membro_id"]
        if membro_id is None:
            continue
        if not _existe(conn, "membro", membro_id):
            raise ValidacaoErro({"autores": f"Membro {membro_id} não existe."})
        if membro_id in vistos:
            raise ValidacaoErro({"autores": "O mesmo membro foi informado mais de uma vez."})
        vistos.add(membro_id)
    return validado


def _salvar_autores(conn, publicacao_id: int, autores: list[dict]) -> None:
    conn.execute("DELETE FROM publicacao_autor WHERE publicacao_id = %s", (publicacao_id,))
    for ordem, autor in enumerate(autores, start=1):
        conn.execute("INSERT INTO publicacao_autor (publicacao_id, ordem, nome_citacao, membro_id) "
                     "VALUES (%s, %s, %s, %s)", (publicacao_id, ordem, autor["nome_citacao"], autor["membro_id"]))


def criar_publicacao(conn, dados: dict, usuario_id: int | None = None) -> dict:
    validado = _validar_publicacao(conn, dados)
    with transacao(conn):
        ordem = validado["ordem_exibicao"]
        if ordem is None:
            ordem = _proxima_ordem(conn, "publicacao")
        novo = conn.execute(
            "INSERT INTO publicacao (titulo, ano, tipo, veiculo, doi, url, projeto_id, ordem_exibicao, criado_por, "
            "atualizado_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (validado["titulo"], validado["ano"], validado["tipo"], validado["veiculo"], validado["doi"], validado["url"],
             validado["projeto_id"], ordem, usuario_id, usuario_id),
        ).fetchone()
        _salvar_autores(conn, novo["id"], validado["autores"])
    return obter_publicacao(conn, novo["id"])


def atualizar_publicacao(conn, publicacao_id: int, dados: dict, usuario_id: int | None = None,
                         parcial: bool = False) -> dict:
    atual = obter_publicacao(conn, publicacao_id)
    validado = _validar_publicacao(conn, _mesclar(_publicacao_para_entrada(atual), dados) if parcial else dados)
    ordem = validado["ordem_exibicao"] if validado["ordem_exibicao"] is not None else atual["ordem_exibicao"]
    with transacao(conn):
        conn.execute(
            "UPDATE publicacao SET titulo = %s, ano = %s, tipo = %s, veiculo = %s, doi = %s, url = %s, "
            "projeto_id = %s, ordem_exibicao = %s, atualizado_por = %s, atualizado_em = now() WHERE id = %s",
            (validado["titulo"], validado["ano"], validado["tipo"], validado["veiculo"], validado["doi"], validado["url"],
             validado["projeto_id"], ordem, usuario_id, publicacao_id),
        )
        if not parcial or "autores" in dados:
            _salvar_autores(conn, publicacao_id, validado["autores"])
    return obter_publicacao(conn, publicacao_id)


def remover_publicacao(conn, publicacao_id: int) -> None:
    obter_publicacao(conn, publicacao_id)
    with transacao(conn):
        conn.execute("DELETE FROM publicacao WHERE id = %s", (publicacao_id,))


# ---------------------------------------------------------------------------
# Contatos
# ---------------------------------------------------------------------------

_CAMPOS_CONTATO = ("tipo", "titulo", "valor", "subtitulo", "link", "icone", "ordem_exibicao")


def _serializar_contato(linha) -> dict:
    dados = {campo: linha[campo] for campo in ("id", *_CAMPOS_CONTATO, "atualizado_em")}
    dados["tipo_rotulo"] = v.TIPO_CONTATO_ROTULO[linha["tipo"]]
    return dados


def listar_contatos(conn, consulta: Consulta, tipo: str | None = None):
    filtros, params = (["tipo = %s"], [tipo]) if tipo else ([], [])
    total, linhas = _pagina(conn, "SELECT * FROM contato", filtros, params, consulta, ["titulo", "valor", "subtitulo"],
                            {"ordem_exibicao": "ordem_exibicao", "titulo": "titulo", "id": "id"}, "ordem_exibicao, id")
    return total, [_serializar_contato(linha) for linha in linhas]


def obter_contato(conn, contato_id: int) -> dict:
    linha = conn.execute("SELECT * FROM contato WHERE id = %s", (contato_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Contato não encontrado.")
    return _serializar_contato(linha)


def criar_contato(conn, dados: dict, usuario_id: int | None = None) -> dict:
    validado = v.validar_contato(dados)
    with transacao(conn):
        ordem = validado["ordem_exibicao"]
        if ordem is None:
            ordem = _proxima_ordem(conn, "contato")
        novo = conn.execute(
            "INSERT INTO contato (tipo, titulo, valor, subtitulo, link, icone, ordem_exibicao, atualizado_por) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (validado["tipo"], validado["titulo"], validado["valor"], validado["subtitulo"], validado["link"],
             validado["icone"], ordem, usuario_id),
        ).fetchone()
    return obter_contato(conn, novo["id"])


def atualizar_contato(conn, contato_id: int, dados: dict, usuario_id: int | None = None,
                      parcial: bool = False) -> dict:
    atual = obter_contato(conn, contato_id)
    entrada = _mesclar({c: atual[c] for c in _CAMPOS_CONTATO}, dados) if parcial else dados
    validado = v.validar_contato(entrada)
    ordem = validado["ordem_exibicao"] if validado["ordem_exibicao"] is not None else atual["ordem_exibicao"]
    with transacao(conn):
        conn.execute(
            "UPDATE contato SET tipo = %s, titulo = %s, valor = %s, subtitulo = %s, link = %s, icone = %s, "
            "ordem_exibicao = %s, atualizado_por = %s, atualizado_em = now() WHERE id = %s",
            (validado["tipo"], validado["titulo"], validado["valor"], validado["subtitulo"], validado["link"],
             validado["icone"], ordem, usuario_id, contato_id),
        )
    return obter_contato(conn, contato_id)


def remover_contato(conn, contato_id: int) -> None:
    obter_contato(conn, contato_id)
    with transacao(conn):
        conn.execute("DELETE FROM contato WHERE id = %s", (contato_id,))


# ---------------------------------------------------------------------------
# Mensagens do formulário de contato
# ---------------------------------------------------------------------------

# Anti-spam do formulário público (por IP), mais um teto geral por hora.
MAX_MENSAGENS_POR_IP = 5
MINUTOS_JANELA_MENSAGENS = 10
MAX_MENSAGENS_POR_HORA = 200


def criar_mensagem(conn, dados: dict, ip: str | None = None) -> dict:
    """Grava a mensagem do formulário de contato.

    * no máximo 5 mensagens a cada 10 minutos por IP (LimiteExcedido, HTTP 429);
    * a mesma mensagem do mesmo e-mail reenviada em até 10 minutos (duplo clique)
      não é gravada de novo: devolve a que já existe."""
    chave = f"contato:{rede_do_ip(ip)}"
    minutos = max(minutos_bloqueado(conn, chave), minutos_bloqueado(conn, "contato-global"))
    if minutos:
        raise LimiteExcedido(f"Você enviou muitas mensagens seguidas. Tente novamente em {minutos} minuto(s).")
    validado = v.validar_mensagem(dados)
    repetida = conn.execute(
        "SELECT id FROM mensagem_contato WHERE email_remetente = %s AND mensagem = %s AND recebida_em >= %s",
        (validado["email_remetente"], validado["mensagem"], _agora() - timedelta(minutes=MINUTOS_JANELA_MENSAGENS)),
    ).fetchone()
    if repetida:
        return obter_mensagem(conn, repetida["id"])
    with transacao(conn):
        nova = conn.execute(
            "INSERT INTO mensagem_contato (nome_remetente, email_remetente, assunto, mensagem) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (validado["nome_remetente"], validado["email_remetente"], validado["assunto"], validado["mensagem"]),
        ).fetchone()
    reservar_tentativa(conn, chave, MAX_MENSAGENS_POR_IP, MINUTOS_JANELA_MENSAGENS, MINUTOS_JANELA_MENSAGENS)
    reservar_tentativa(conn, "contato-global", MAX_MENSAGENS_POR_HORA, 60, 60)
    return obter_mensagem(conn, nova["id"])


def listar_mensagens(conn, consulta: Consulta, lida: bool | None = None):
    filtros, params = (["lida = %s"], [lida]) if lida is not None else ([], [])
    return _pagina(conn, "SELECT * FROM mensagem_contato", filtros, params, consulta,
                   ["nome_remetente", "email_remetente", "assunto", "mensagem"],
                   {"recebida_em": "recebida_em", "nome_remetente": "nome_remetente"}, "recebida_em DESC, id DESC")


def obter_mensagem(conn, mensagem_id: int) -> dict:
    linha = conn.execute("SELECT * FROM mensagem_contato WHERE id = %s", (mensagem_id,)).fetchone()
    if not linha:
        raise NaoEncontrado("Mensagem não encontrada.")
    return linha


def marcar_mensagem(conn, mensagem_id: int, lida: bool) -> dict:
    obter_mensagem(conn, mensagem_id)
    with transacao(conn):
        conn.execute("UPDATE mensagem_contato SET lida = %s WHERE id = %s", (lida, mensagem_id))
    return obter_mensagem(conn, mensagem_id)


def remover_mensagem(conn, mensagem_id: int) -> None:
    obter_mensagem(conn, mensagem_id)
    with transacao(conn):
        conn.execute("DELETE FROM mensagem_contato WHERE id = %s", (mensagem_id,))
