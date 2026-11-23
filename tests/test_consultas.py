"""3.4 e 3.5 Filtros, busca textual, ordenação e paginação."""


def test_filtro_por_campo(anonimo, banco):
    r = anonimo.get("/api/v1/publicacoes?tipo=artigo")
    esperado = banco.execute("SELECT COUNT(*) AS n FROM publicacao WHERE tipo = 'artigo'").fetchone()["n"]
    assert r.json["count"] == esperado and all(p["tipo"] == "artigo" for p in r.json["results"])


def test_busca_textual_sem_diferenciar_maiusculas(anonimo):
    r = anonimo.get("/api/v1/membros?search=DAUSTER")
    assert r.json["count"] == 1 and "Dauster" in r.json["results"][0]["nome"]


def test_busca_em_participantes_e_autores(anonimo, banco):
    nome = banco.execute("SELECT nome_citacao FROM publicacao_autor LIMIT 1").fetchone()["nome_citacao"]
    r = anonimo.get("/api/v1/publicacoes", query_string={"search": nome})
    assert r.json["count"] >= 1 and all(nome in p["autores_texto"] for p in r.json["results"])


def test_busca_trata_curingas_como_texto(anonimo):
    assert anonimo.get("/api/v1/projetos?search=%25").json["count"] == 0  # "%" não vira "qualquer coisa"


def test_ordenacao_crescente_e_decrescente(anonimo):
    cres = [p["ano"] for p in anonimo.get("/api/v1/publicacoes?ordering=ano&page_size=100").json["results"]]
    decr = [p["ano"] for p in anonimo.get("/api/v1/publicacoes?ordering=-ano&page_size=100").json["results"]]
    assert cres == sorted(cres) and decr == sorted(decr, reverse=True) and cres != decr


def test_ordenacao_por_texto(anonimo):
    titulos = [p["titulo"] for p in anonimo.get("/api/v1/projetos?ordering=titulo&page_size=100").json["results"]]
    assert titulos == sorted(titulos, key=str.lower) or titulos == sorted(titulos)


def test_ordenacao_invalida(anonimo):
    r = anonimo.get("/api/v1/projetos?ordering=senha")
    assert r.status_code == 422 and "ordering" in r.json["campos"]


def test_filtros_combinados(anonimo):
    r = anonimo.get("/api/v1/projetos?status=em_andamento&modalidade=pibic&ordering=-ano_inicio")
    assert r.json["count"] >= 1
    assert all(p["status"] == "em_andamento" and p["modalidade"] == "PIBIC" for p in r.json["results"])


def test_filtro_por_intervalo_de_anos(anonimo):
    anos = [p["ano"] for p in anonimo.get("/api/v1/publicacoes?ano_min=2019&ano_max=2021&page_size=100").json["results"]]
    assert anos and all(2019 <= a <= 2021 for a in anos)


def test_consulta_sem_resultados(anonimo):
    r = anonimo.get("/api/v1/projetos?search=xyzinexistente")
    assert r.status_code == 200 and r.json["count"] == 0 and r.json["results"] == [] and r.json["next"] is None


def test_filtro_por_tag_e_categoria(anonimo, banco):
    tag = banco.execute("SELECT t.nome FROM tag t JOIN membro_tag mt ON mt.tag_id = t.id LIMIT 1").fetchone()["nome"]
    r = anonimo.get("/api/v1/membros", query_string={"tag": tag.upper()})
    assert r.json["count"] >= 1 and all(tag in m["tags"] for m in r.json["results"])
    r = anonimo.get("/api/v1/membros?categoria=professores&page_size=100")
    assert r.json["count"] >= 1 and all(m["categoria"]["slug"] == "professores" for m in r.json["results"])


def test_paginacao(anonimo, banco):
    total = banco.execute("SELECT COUNT(*) AS n FROM membro WHERE ativo").fetchone()["n"]
    p1 = anonimo.get("/api/v1/membros?page_size=5").json
    assert (p1["count"], len(p1["results"]), p1["page"], p1["previous"]) == (total, 5, 1, None)
    assert p1["total_pages"] == -(-total // 5)
    assert p1["next"].startswith("https://") and "page=2" in p1["next"] and "page_size=5" in p1["next"]
    p2 = anonimo.get(p1["next"]).json
    assert p2["previous"] is not None
    assert {m["id"] for m in p1["results"]}.isdisjoint(m["id"] for m in p2["results"])


def test_ultima_pagina_e_pagina_inexistente(anonimo):
    p = anonimo.get("/api/v1/projetos?page_size=4").json
    ultima = anonimo.get(f"/api/v1/projetos?page_size=4&page={p['total_pages']}").json
    assert ultima["next"] is None and len(ultima["results"]) == p["count"] - 4 * (p["total_pages"] - 1)
    assert anonimo.get("/api/v1/projetos?page=999").status_code == 404


def test_tamanho_de_pagina_fora_do_limite(anonimo):
    assert anonimo.get("/api/v1/projetos?page_size=101").status_code == 422
    assert anonimo.get("/api/v1/projetos?page=0").status_code == 422
