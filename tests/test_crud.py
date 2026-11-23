"""3.1 Testes funcionais do CRUD: criar, listar, consultar, atualizar (PUT/PATCH), excluir e inexistentes."""

PROJETO = {
    "titulo": "Realidade Aumentada no combate ao tabagismo",
    "modalidade": "TCC",
    "ano_inicio": 2026,
    "orientador_id": 1,
    "descricao": "Aplicativo de RA para campanhas de saúde.",
    "participantes": [{"membro_id": 5}, {"nome": "Pessoa Externa", "papel": "colaborador"}],
}


def test_criar_projeto(editor, banco):
    r = editor.post("/api/v1/projetos", json=PROJETO)
    assert r.status_code == 201
    assert r.headers["Location"] == f"/api/v1/projetos/{r.json['id']}"
    assert r.json["status"] == "em_andamento"  # valor padrão
    assert r.json["orientador"]["id"] == 1
    assert [p["nome"] for p in r.json["participantes"]][1] == "Pessoa Externa"
    # persistiu de verdade no banco
    assert banco.execute("SELECT titulo FROM projeto WHERE id = %s", (r.json["id"],)).fetchone()["titulo"] == PROJETO["titulo"]


def test_listar_projetos(anonimo, banco):
    r = anonimo.get("/api/v1/projetos")
    assert r.status_code == 200
    assert r.json["count"] == banco.execute("SELECT COUNT(*) AS n FROM projeto").fetchone()["n"]
    assert {"count", "next", "previous", "results"} <= set(r.json)


def test_consultar_projeto(anonimo):
    r = anonimo.get("/api/v1/projetos/1")
    assert r.status_code == 200
    assert r.json["id"] == 1 and r.json["titulo"]


def test_put_substitui_o_registro(editor):
    r = editor.put("/api/v1/projetos/1", json={"titulo": "Título totalmente novo", "modalidade": "PIBITI",
                                               "status": "concluido", "ano_inicio": 2024, "ano_fim": 2025})
    assert r.status_code == 200
    assert (r.json["titulo"], r.json["modalidade"], r.json["ano_fim"]) == ("Título totalmente novo", "PIBITI", 2025)
    assert r.json["descricao"] is None  # PUT: campo omitido vira null
    assert r.json["participantes"] == []


def test_patch_altera_so_o_campo_enviado(editor, anonimo):
    antes = anonimo.get("/api/v1/projetos/1").json
    r = editor.patch("/api/v1/projetos/1", json={"descricao": "Nova descrição"})
    assert r.status_code == 200
    assert r.json["descricao"] == "Nova descrição"
    assert r.json["titulo"] == antes["titulo"] and r.json["participantes"] == antes["participantes"]


def test_excluir_publicacao(admin):
    assert admin.delete("/api/v1/publicacoes/1").status_code == 204
    assert admin.get("/api/v1/publicacoes/1").status_code == 404


def test_registro_inexistente(admin):
    for metodo in (admin.get, admin.delete):
        r = metodo("/api/v1/projetos/9999")
        assert r.status_code == 404 and r.json == {"erro": "Projeto não encontrado."}
    assert admin.patch("/api/v1/projetos/9999", json={"status": "suspenso"}).status_code == 404
    assert admin.put("/api/v1/projetos/9999", json=PROJETO).status_code == 404


def test_id_gigante_responde_404(anonimo):
    assert anonimo.get("/api/v1/projetos/99999999999999999999999").status_code == 404


def test_crud_completo_de_categoria(admin):
    r = admin.post("/api/v1/categorias", json={"titulo": "Pós-graduação"})
    assert r.status_code == 201 and r.json["slug"] == "pos-graduacao"  # slug gerado do título
    novo = r.json["id"]
    assert admin.patch(f"/api/v1/categorias/{novo}", json={"ordem_exibicao": 9}).json["ordem_exibicao"] == 9
    assert admin.delete(f"/api/v1/categorias/{novo}").status_code == 204


def test_categoria_com_membros_nao_pode_ser_excluida(admin):
    r = admin.delete("/api/v1/categorias/1")
    assert r.status_code == 409 and "membro" in r.json["erro"]


def test_membro_com_tags_e_links_normalizados(editor):
    r = editor.post("/api/v1/membros", json={
        "categoria_id": 2, "nome": "Nova Integrante", "github_url": "novaintegrante",
        "lattes_url": "1234567890123456", "tags": ["IA", "ia", "Web"]})
    assert r.status_code == 201
    assert r.json["tags"] == ["IA", "Web"]  # duplicata ignorada
    assert r.json["github_url"] == "https://github.com/novaintegrante"
    assert r.json["lattes_url"] == "http://lattes.cnpq.br/1234567890123456"


def test_orientador_nao_pode_ser_excluido(admin):
    assert admin.delete("/api/v1/membros/1").status_code == 409


def test_excluir_membro_preserva_participacao(admin, banco):
    vinculo = banco.execute(
        "SELECT pp.projeto_id, pp.membro_id, m.nome FROM projeto_participante pp JOIN membro m ON m.id = pp.membro_id "
        "WHERE pp.membro_id NOT IN (SELECT orientador_id FROM projeto WHERE orientador_id IS NOT NULL) LIMIT 1"
    ).fetchone()
    assert admin.delete(f"/api/v1/membros/{vinculo['membro_id']}").status_code == 204
    participantes = admin.get(f"/api/v1/projetos/{vinculo['projeto_id']}").json["participantes"]
    assert {"membro_id": None, "nome": vinculo["nome"]}.items() <= next(
        p for p in participantes if p["nome"] == vinculo["nome"]).items()


def test_publicacao_com_autores_e_doi_normalizado(editor):
    r = editor.post("/api/v1/publicacoes", json={
        "titulo": "Gamificação no ensino de estruturas de dados", "ano": 2026, "tipo": "anais",
        "doi": "https://doi.org/10.5753/sbie.2026.1234",
        "autores": [{"nome": "PEREIRA, Dauster S.", "membro_id": 1}, "SANTOS, Mayara"]})
    assert r.status_code == 201
    assert r.json["doi"] == "10.5753/sbie.2026.1234"
    assert [a["ordem"] for a in r.json["autores"]] == [1, 2]


def test_contato_email_ganha_link_e_icone(editor):
    r = editor.post("/api/v1/contatos", json={"tipo": "email", "titulo": "Secretaria", "valor": "Sec@IFB.edu.br"})
    assert r.status_code == 201
    assert (r.json["valor"], r.json["link"], r.json["icone"]) == ("sec@ifb.edu.br", "mailto:sec@ifb.edu.br",
                                                                    "bi-envelope-fill")


def test_mensagem_publica_e_moderacao(anonimo, editor):
    r = anonimo.post("/api/v1/mensagens", json={"nome_remetente": "Maria", "email_remetente": "maria@example.com",
                                                "mensagem": "Gostaria de participar do grupo."})
    assert r.status_code == 201 and set(r.json) == {"id", "recebida_em"}  # o público não recebe os dados de volta
    assert editor.get(f"/api/v1/mensagens/{r.json['id']}").json["lida"] is False
    assert editor.patch(f"/api/v1/mensagens/{r.json['id']}", json={"lida": True}).json["lida"] is True
    assert editor.get("/api/v1/mensagens?lida=true").json["count"] == 1


def test_mensagem_repetida_nao_duplica(anonimo, editor):
    corpo = {"nome_remetente": "Maria", "email_remetente": "maria@example.com", "mensagem": "Mensagem enviada 2x."}
    ids = {anonimo.post("/api/v1/mensagens", json=corpo).json["id"] for _ in range(2)}
    assert len(ids) == 1 and editor.get("/api/v1/mensagens").json["count"] == 1


def test_tags_somente_leitura(anonimo, editor):
    assert anonimo.get("/api/v1/tags").json["count"] > 0
    assert editor.post("/api/v1/tags", json={"nome": "x"}).status_code == 405
