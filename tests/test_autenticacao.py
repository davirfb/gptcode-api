"""3.3 Testes de autenticação (JWT) e autorização por perfil (anônimo, editor, administrador)."""

import time

import jwt

from tests.conftest import ADMIN, EDITOR, SENHA

NOVA = {"titulo": "Categoria de teste"}


def _login(cliente, email, senha=SENHA):
    return cliente.post("/api/v1/auth/login", json={"email": email, "senha": senha})


def test_leitura_publica_sem_token(anonimo):
    assert anonimo.get("/api/v1/projetos").status_code == 200


def test_escrita_sem_autenticacao(anonimo):
    r = anonimo.post("/api/v1/categorias", json=NOVA)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"].startswith("Bearer")
    assert "Authorization: Bearer" in r.json["erro"]


def test_login_com_senha_errada(anonimo):
    r = _login(anonimo, EDITOR["email"], "SenhaErrada999")
    assert r.status_code == 401 and r.json == {"erro": "E-mail ou senha incorretos."}


def test_login_com_email_inexistente_tem_a_mesma_resposta(anonimo):
    r = _login(anonimo, "ninguem@teste.ifb.edu.br")
    assert r.status_code == 401 and r.json == {"erro": "E-mail ou senha incorretos."}


def test_login_valido_e_uso_do_token(anonimo):
    r = _login(anonimo, EDITOR["email"])
    assert r.status_code == 200
    assert r.json["token_type"] == "Bearer" and r.json["expires_in"] == 3600
    assert r.json["usuario"]["perfil"] == "editor" and "senha_hash" not in r.json["usuario"]
    cabecalho = {"Authorization": f"Bearer {r.json['access_token']}"}
    assert anonimo.get("/api/v1/auth/me", headers=cabecalho).json["email"] == EDITOR["email"]
    assert anonimo.post("/api/v1/categorias", json=NOVA, headers=cabecalho).status_code == 201


def test_token_invalido_ou_mal_formatado(anonimo, app):
    for cabecalho in ("Bearer token-falso", "Basic dXNlcjpzZW5oYQ==", "Bearer"):
        assert anonimo.post("/api/v1/categorias", json=NOVA, headers={"Authorization": cabecalho}).status_code == 401
    falsificado = jwt.encode({"sub": "1", "ver": 0, "iss": "gptcode-api", "iat": int(time.time()),
                              "exp": int(time.time()) + 60}, "chave-errada-" * 4, algorithm="HS256")
    r = anonimo.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {falsificado}"})
    assert r.status_code == 401 and r.json == {"erro": "Token inválido."}


def test_token_expirado(anonimo, app):
    vencido = jwt.encode({"sub": "1", "ver": 0, "iss": "gptcode-api", "iat": int(time.time()) - 7200,
                          "exp": int(time.time()) - 3600}, app.config["SECRET_KEY"], algorithm="HS256")
    r = anonimo.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {vencido}"})
    assert r.status_code == 401 and "expirado" in r.json["erro"]


def test_logout_revoga_o_token(anonimo):
    token = _login(anonimo, EDITOR["email"]).json["access_token"]
    cabecalho = {"Authorization": f"Bearer {token}"}
    assert anonimo.post("/api/v1/auth/logout", headers=cabecalho).status_code == 204
    assert anonimo.get("/api/v1/auth/me", headers=cabecalho).status_code == 401


def test_conta_desativada_perde_o_acesso(admin, editor):
    assert editor.get("/api/v1/auth/me").status_code == 200
    assert admin.patch(f"/api/v1/usuarios/{EDITOR['id']}", json={"ativo": False}).status_code == 200
    assert editor.get("/api/v1/auth/me").status_code == 401
    assert _login(admin, EDITOR["email"]).status_code == 401


def test_bloqueio_apos_5_senhas_erradas(anonimo):
    codigos = [_login(anonimo, EDITOR["email"], "Errada12345").status_code for _ in range(5)]
    assert codigos == [401, 401, 401, 401, 429]
    r = _login(anonimo, EDITOR["email"])  # nem a senha certa passa durante o bloqueio
    assert r.status_code == 429 and "minuto" in r.json["erro"]
    assert _login(anonimo, ADMIN["email"]).status_code == 200  # outra conta continua entrando


def test_editor_cria_e_altera_mas_nao_exclui(editor):
    r = editor.post("/api/v1/categorias", json=NOVA)
    assert r.status_code == 201
    assert editor.patch(f"/api/v1/categorias/{r.json['id']}", json={"ordem_exibicao": 3}).status_code == 200
    r = editor.delete(f"/api/v1/categorias/{r.json['id']}")
    assert r.status_code == 403 and r.json == {"erro": "Apenas administradores podem realizar esta operação."}


def test_admin_exclui(admin):
    r = admin.post("/api/v1/categorias", json=NOVA)
    assert admin.delete(f"/api/v1/categorias/{r.json['id']}").status_code == 204


def test_usuarios_so_para_admin(anonimo, editor, admin):
    assert anonimo.get("/api/v1/usuarios").status_code == 401
    assert editor.get("/api/v1/usuarios").status_code == 403
    assert editor.post("/api/v1/usuarios", json={}).status_code == 403
    r = admin.get("/api/v1/usuarios")
    assert r.status_code == 200 and r.json["count"] == 2
    assert all("senha_hash" not in u for u in r.json["results"])


def test_admin_cria_usuario_com_senha_forte(admin, anonimo):
    fraca = admin.post("/api/v1/usuarios", json={"nome": "Nova Pessoa", "email": "nova@ifb.edu.br", "senha": "123"})
    assert fraca.status_code == 422 and "senha" in fraca.json["campos"]
    r = admin.post("/api/v1/usuarios", json={"nome": "Nova Pessoa", "email": "nova@ifb.edu.br", "senha": "OutraSenha42"})
    assert r.status_code == 201 and r.json["perfil"] == "editor"
    assert _login(anonimo, "nova@ifb.edu.br", "OutraSenha42").status_code == 200


def test_admin_nao_remove_o_proprio_acesso(admin):
    r = admin.patch(f"/api/v1/usuarios/{ADMIN['id']}", json={"perfil": "editor"})
    assert r.status_code == 409


def test_mensagens_privadas(anonimo, editor):
    assert anonimo.get("/api/v1/mensagens").status_code == 401
    assert editor.get("/api/v1/mensagens").status_code == 200


def test_publico_nao_ve_email_nem_inativos(anonimo, editor):
    editor.patch("/api/v1/membros/2", json={"email": "fernando@ifb.edu.br", "ativo": False})
    assert anonimo.get("/api/v1/membros/2").status_code == 404
    assert all(m["id"] != 2 for m in anonimo.get("/api/v1/membros?page_size=100").json["results"])
    editor.patch("/api/v1/membros/2", json={"ativo": True})
    assert "email" not in anonimo.get("/api/v1/membros/2").json
    assert editor.get("/api/v1/membros/2").json["email"] == "fernando@ifb.edu.br"


def test_limite_de_mensagens_por_ip(anonimo):
    codigos = [anonimo.post("/api/v1/mensagens", json={
        "nome_remetente": "Maria", "email_remetente": "maria@example.com", "mensagem": f"Mensagem de teste {i}."
    }).status_code for i in range(6)]
    assert codigos == [201] * 5 + [429]
