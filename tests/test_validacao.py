"""3.2 Testes de validação: obrigatórios, tipos, limites, opções predefinidas, duplicidade e formato."""

import pytest

BASE = {"titulo": "Projeto válido", "modalidade": "TCC"}


def test_campos_obrigatorios_ausentes(editor):
    r = editor.post("/api/v1/projetos", json={})
    assert r.status_code == 422
    assert r.json["campos"] == {"titulo": "Campo obrigatório.", "modalidade": "Campo obrigatório."}


@pytest.mark.parametrize("campo,valor", [("ano_inicio", "dois mil"), ("ano_inicio", 2025.5), ("titulo", ["lista"]),
                                         ("orientador_id", True)])
def test_tipo_de_dado_incorreto(editor, campo, valor):
    r = editor.post("/api/v1/projetos", json={**BASE, campo: valor})
    assert r.status_code == 422 and campo in r.json["campos"]


@pytest.mark.parametrize("campo,valor,mensagem", [
    ("ano_inicio", 1999, "O valor mínimo é 2000."),
    ("ano_inicio", 2101, "O valor máximo é 2100."),
    ("titulo", "abc", "Informe ao menos 5 caracteres."),
    ("titulo", "x" * 201, "Máximo de 200 caracteres."),
])
def test_valor_fora_dos_limites(editor, campo, valor, mensagem):
    r = editor.post("/api/v1/projetos", json={**BASE, campo: valor})
    assert r.status_code == 422 and r.json["campos"][campo] == mensagem


def test_opcao_nao_permitida(editor):
    r = editor.post("/api/v1/projetos", json={**BASE, "modalidade": "MESTRADO", "status": "arquivado"})
    assert r.status_code == 422
    assert r.json["campos"]["modalidade"].startswith("Valor inválido. Use um de: PIBIC")
    assert "status" in r.json["campos"]


def test_regras_entre_campos(editor):
    r = editor.post("/api/v1/projetos", json={**BASE, "ano_inicio": 2026, "ano_fim": 2025})
    assert r.json["campos"]["ano_fim"] == "O ano de término não pode ser anterior ao de início."
    r = editor.post("/api/v1/projetos", json={**BASE, "status": "concluido", "ano_inicio": 2025})
    assert r.json["campos"]["ano_fim"] == "Projeto concluído precisa do ano de término."


def test_patch_considera_o_valor_ja_salvo(editor, banco):
    projeto = banco.execute("SELECT id FROM projeto WHERE ano_fim IS NULL LIMIT 1").fetchone()
    r = editor.patch(f"/api/v1/projetos/{projeto['id']}", json={"status": "concluido"})
    assert r.status_code == 422 and "ano_fim" in r.json["campos"]


def test_chave_estrangeira_inexistente(editor):
    r = editor.post("/api/v1/projetos", json={**BASE, "orientador_id": 999})
    assert r.status_code == 422 and r.json["campos"] == {"orientador_id": "Orientador inexistente."}


def test_titulo_duplicado_sem_diferenciar_maiusculas(editor, anonimo):
    titulo = anonimo.get("/api/v1/projetos/1").json["titulo"].upper()
    r = editor.post("/api/v1/projetos", json={**BASE, "titulo": titulo})
    assert r.status_code == 409 and r.json["campos"] == {"titulo": "Já existe um projeto com este título."}


def test_publicacao_duplicada_no_mesmo_ano(editor):
    corpo = {"titulo": "Uma publicação qualquer", "ano": 2025, "autores": ["SILVA, Ana"]}
    assert editor.post("/api/v1/publicacoes", json=corpo).status_code == 201
    assert editor.post("/api/v1/publicacoes", json={**corpo, "titulo": corpo["titulo"].upper()}).status_code == 409
    assert editor.post("/api/v1/publicacoes", json={**corpo, "ano": 2024}).status_code == 201  # outro ano pode


def test_publicacao_sem_autores_e_doi_invalido(editor):
    r = editor.post("/api/v1/publicacoes", json={"titulo": "Título qualquer", "ano": 2025, "autores": [], "doi": "abc"})
    assert r.status_code == 422 and {"autores", "doi"} <= set(r.json["campos"])


def test_mensagem_invalida(anonimo):
    r = anonimo.post("/api/v1/mensagens", json={"nome_remetente": "M", "email_remetente": "nao-e-email", "mensagem": "oi"})
    assert r.status_code == 422
    assert set(r.json["campos"]) == {"nome_remetente", "email_remetente", "mensagem"}


def test_url_e_email_invalidos_no_membro(editor):
    r = editor.post("/api/v1/membros", json={"categoria_id": 1, "nome": "Fulano de Tal", "email": "x@",
                                             "lattes_url": "https://evil.com/cnpq.br/1", "foto": "ftp://x"})
    assert r.status_code == 422 and {"email", "lattes_url", "foto"} <= set(r.json["campos"])


def test_contato_duplicado(editor):
    corpo = {"tipo": "telefone", "titulo": "Telefone", "valor": "(61) 2103-2200"}
    assert editor.post("/api/v1/contatos", json=corpo).status_code == 201
    r = editor.post("/api/v1/contatos", json=corpo)
    assert r.status_code == 409 and "valor" in r.json["campos"]


def test_json_malformado(editor):
    r = editor.post("/api/v1/projetos", data="{titulo: sem aspas", content_type="application/json")
    assert r.status_code == 400 and r.json == {"erro": "JSON malformado."}


def test_corpo_que_nao_e_objeto_ou_nao_e_json(editor):
    assert editor.post("/api/v1/projetos", json=["lista"]).status_code == 400
    assert editor.post("/api/v1/projetos", data="titulo=x").status_code == 400


def test_filtro_com_valor_invalido(anonimo):
    r = anonimo.get("/api/v1/publicacoes?ano=abc")
    assert r.status_code == 422 and "ano" in r.json["campos"]
