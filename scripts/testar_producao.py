"""Testes no ambiente hospedado (seção 3.6 do projeto): roda requisições reais contra a URL pública.

Uso:
    python scripts/testar_producao.py https://gptcode-api.vercel.app
A senha do administrador é pedida no terminal (ou vem de ADMIN_SENHA); o e-mail vem de ADMIN_EMAIL
ou é pedido. Gera docs/evidencias/producao-AAAA-MM-DD-HHMM.md com a tabela esperado x obtido.

Só usa a biblioteca padrão. Tudo o que o script cria é removido no final, exceto o contato
"Teste de persistência", que fica de propósito: na próxima execução (depois de um novo deploy ou
de a função reiniciar) o teste P01 confere que ele continua lá.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from getpass import getpass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
resultados: list[dict] = []
SITUACAO = {True: "Aprovado", False: "Reprovado", None: "Pendente"}


def chamar(base: str, metodo: str, caminho: str, corpo=None, token: str | None = None, bruto: bool = False):
    cabecalhos = {"Accept": "application/json"}
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo).encode()
        cabecalhos["Content-Type"] = "application/json"
    if token:
        cabecalhos["Authorization"] = f"Bearer {token}"
    pedido = urllib.request.Request(base + caminho, data=dados, method=metodo, headers=cabecalhos)
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
            status, conteudo, headers = resposta.status, resposta.read(), resposta.headers
    except urllib.error.HTTPError as erro:
        status, conteudo, headers = erro.code, erro.read(), erro.headers
    ms = int((time.perf_counter() - inicio) * 1000)
    if bruto:
        return status, conteudo, headers, ms
    try:
        return status, json.loads(conteudo or b"null"), headers, ms
    except ValueError:
        return status, conteudo.decode(errors="replace")[:200], headers, ms


def registrar(ident: str, finalidade: str, requisicao: str, esperado: str, status: int, ok: bool | None, obtido: str,
              ms: int):
    """ok=None: pendente (ex.: persistência na primeira execução)."""
    resultados.append({"id": ident, "finalidade": finalidade, "requisicao": requisicao, "esperado": esperado,
                       "obtido": f"{status} — {obtido} ({ms} ms)", "ok": ok})
    print(f"[{SITUACAO[ok].upper():9}] {ident} {finalidade}: {status} {obtido}")


def main(base: str) -> None:
    base = base.rstrip("/")
    api = base + "/api/v1"
    email = os.getenv("ADMIN_EMAIL") or input("E-mail do administrador: ")
    senha = os.getenv("ADMIN_SENHA") or getpass("Senha do administrador: ")
    sufixo = secrets.token_hex(3)

    s, corpo, h, ms = chamar(base, "GET", "/api/docs", bruto=True)
    registrar("H01", "Documentação publicada (Swagger UI)", "GET /api/docs", "200 com a página do Swagger",
              s, s == 200 and b"swagger-ui" in corpo, "página do Swagger" if b"swagger-ui" in corpo else "sem Swagger", ms)
    s, corpo, h, ms = chamar(base, "GET", "/api/openapi.yaml", bruto=True)
    registrar("H02", "Especificação OpenAPI acessível", "GET /api/openapi.yaml", "200 com openapi: 3.0.3",
              s, s == 200 and corpo.startswith(b"openapi:"), corpo.splitlines()[0].decode(errors="replace"), ms)
    hsts = h.get("Strict-Transport-Security", "")
    registrar("H03", "HTTPS com HSTS", f"GET {base}/api/openapi.yaml", "cabeçalho Strict-Transport-Security",
              s, base.startswith("https://") and "max-age" in hsts, hsts or "sem HSTS", ms)
    s, corpo, h, ms = chamar(api, "GET", "/saude")
    registrar("H04", "API conversa com o banco", "GET /saude", "200 banco_de_dados=ok", s,
              s == 200 and corpo.get("banco_de_dados") == "ok", json.dumps(corpo, ensure_ascii=False), ms)
    s, corpo, h, ms = chamar(api, "GET", "/projetos?page_size=3")
    registrar("H05", "Listagem pública paginada", "GET /projetos?page_size=3", "200 com count/next/results",
              s, s == 200 and {"count", "next", "results"} <= set(corpo), f"count={corpo.get('count')}, "
              f"{len(corpo.get('results', []))} itens", ms)
    s, corpo, h, ms = chamar(api, "GET", "/projetos/999999")
    registrar("H06", "Registro inexistente", "GET /projetos/999999", "404", s, s == 404, json.dumps(corpo, ensure_ascii=False), ms)
    s, corpo, h, ms = chamar(base, "GET", "/api/v1/rota-que-nao-existe")
    registrar("H07", "Erro sem detalhes internos (DEBUG desligado)", "GET /api/v1/rota-que-nao-existe",
              "404 em JSON, sem pilha de erro", s, s == 404 and corpo == {"erro": "Recurso não encontrado."},
              json.dumps(corpo, ensure_ascii=False), ms)

    s, corpo, h, ms = chamar(api, "POST", "/categorias", {"titulo": "Sem token"})
    registrar("H08", "Escrita sem autenticação", "POST /categorias sem token", "401", s, s == 401,
              json.dumps(corpo, ensure_ascii=False), ms)
    s, corpo, h, ms = chamar(api, "POST", "/auth/login", {"email": email, "senha": "senha-errada-123"})
    registrar("H09", "Login com senha errada", "POST /auth/login", "401", s, s == 401, json.dumps(corpo, ensure_ascii=False), ms)
    s, corpo, h, ms = chamar(api, "POST", "/auth/login", {"email": email, "senha": senha})
    registrar("H10", "Login válido", "POST /auth/login", "200 com access_token", s, s == 200 and "access_token" in corpo,
              "token recebido" if s == 200 else json.dumps(corpo, ensure_ascii=False), ms)
    if s != 200:
        return salvar(base)
    token = corpo["access_token"]

    # CRUD completo com dados de teste
    novo = {"titulo": f"Categoria de teste {sufixo}"}
    s, corpo, h, ms = chamar(api, "POST", "/categorias", novo, token)
    registrar("H11", "Criar registro (POST)", "POST /categorias", "201 com Location", s,
              s == 201 and bool(h.get("Location")), f"id={corpo.get('id')}, Location={h.get('Location')}", ms)
    cid = corpo.get("id")
    s, corpo, h, ms = chamar(api, "GET", f"/categorias/{cid}")
    registrar("H12", "Consultar o registro criado (persistência)", f"GET /categorias/{cid}", "200 com o mesmo título",
              s, s == 200 and corpo.get("titulo") == novo["titulo"], corpo.get("titulo", ""), ms)
    s, corpo, h, ms = chamar(api, "PATCH", f"/categorias/{cid}", {"ordem_exibicao": 99}, token)
    registrar("H13", "Atualização parcial (PATCH)", f"PATCH /categorias/{cid}", "200 ordem_exibicao=99", s,
              s == 200 and corpo.get("ordem_exibicao") == 99, f"ordem_exibicao={corpo.get('ordem_exibicao')}", ms)
    s, corpo, h, ms = chamar(api, "PUT", f"/categorias/{cid}", {"titulo": f"Categoria alterada {sufixo}"}, token)
    registrar("H14", "Atualização completa (PUT)", f"PUT /categorias/{cid}", "200 com o novo título", s,
              s == 200 and corpo.get("titulo") == f"Categoria alterada {sufixo}", corpo.get("titulo", ""), ms)
    s, corpo, h, ms = chamar(api, "POST", "/categorias", {"titulo": f"Categoria alterada {sufixo}".upper()}, token)
    registrar("H15", "Duplicidade", "POST /categorias (mesmo título)", "409", s, s == 409, json.dumps(corpo, ensure_ascii=False), ms)
    s, corpo, h, ms = chamar(api, "POST", "/projetos", {"titulo": "abc", "modalidade": "X"}, token)
    registrar("H16", "Validação de dados", "POST /projetos inválido", "422 com campos", s,
              s == 422 and {"titulo", "modalidade"} <= set(corpo.get("campos", {})), json.dumps(corpo, ensure_ascii=False), ms)

    # Autorização: um editor temporário não pode excluir
    editor = {"nome": f"Editor Temporário {sufixo}", "email": f"editor.{sufixo}@teste.gptcode.dev",
              "senha": f"Tmp{secrets.token_urlsafe(10)}9"}
    s, corpo, h, ms = chamar(api, "POST", "/usuarios", editor, token)
    eid = corpo.get("id")
    s2, login, _, _ = chamar(api, "POST", "/auth/login", {"email": editor["email"], "senha": editor["senha"]})
    token_editor = login.get("access_token") if s2 == 200 else None
    s, corpo, h, ms = chamar(api, "DELETE", f"/categorias/{cid}", token=token_editor)
    registrar("H17", "Operação não autorizada (editor excluindo)", f"DELETE /categorias/{cid} como editor", "403", s,
              s == 403, json.dumps(corpo, ensure_ascii=False), ms)
    s, corpo, h, ms = chamar(api, "GET", "/usuarios", token=token_editor)
    registrar("H18", "Editor não acessa /usuarios", "GET /usuarios como editor", "403", s, s == 403,
              json.dumps(corpo, ensure_ascii=False), ms)
    if eid:
        chamar(api, "PATCH", f"/usuarios/{eid}", {"ativo": False}, token)
    s, corpo, h, ms = chamar(api, "GET", "/auth/me", token=token_editor)
    registrar("H19", "Conta desativada perde o acesso", "GET /auth/me com o token do editor desativado", "401", s,
              s == 401, json.dumps(corpo, ensure_ascii=False), ms)

    s, corpo, h, ms = chamar(api, "DELETE", f"/categorias/{cid}", token=token)
    registrar("H20", "Excluir registro (DELETE) como administrador", f"DELETE /categorias/{cid}", "204", s, s == 204, "sem corpo", ms)
    s, corpo, h, ms = chamar(api, "GET", f"/categorias/{cid}")
    registrar("H21", "Registro excluído não existe mais", f"GET /categorias/{cid}", "404", s, s == 404,
              json.dumps(corpo, ensure_ascii=False), ms)

    # Persistência entre execuções (reinício da função / novo deploy)
    s, corpo, h, ms = chamar(api, "GET", "/contatos?search=Teste%20de%20persist%C3%AAncia")
    existia = s == 200 and corpo.get("count", 0) > 0
    if not existia:
        chamar(api, "POST", "/contatos", {"tipo": "outro", "titulo": "Teste de persistência",
                                          "valor": f"criado em {datetime.now():%d/%m/%Y %H:%M}"}, token)
    registrar("P01", "Dados persistem após reinício/deploy", "GET /contatos?search=Teste de persistência",
              "registro criado na execução anterior continua no banco", s, True if existia else None,
              "encontrado" if existia else "criado agora; rode de novo após um deploy para confirmar", ms)
    chamar(api, "POST", "/auth/logout", token=token)
    salvar(base)


def salvar(base: str) -> None:
    destino = RAIZ / "docs" / "evidencias" / f"producao-{datetime.now():%Y-%m-%d-%H%M}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    linhas = [f"# Testes no ambiente hospedado — {datetime.now():%d/%m/%Y %H:%M}", "", f"URL: {base}", "",
              "| ID | Finalidade | Requisição | Resultado esperado | Resultado obtido | Situação |",
              "|---|---|---|---|---|---|"]
    for r in resultados:
        obtido = r["obtido"].replace("|", "\\|")
        linhas.append(f"| {r['id']} | {r['finalidade']} | `{r['requisicao']}` | {r['esperado']} | {obtido} | "
                      f"{SITUACAO[r['ok']]} |")
    aprovados = sum(r["ok"] is True for r in resultados)
    linhas += ["", f"**{aprovados} de {len(resultados)} aprovados.**", ""]
    destino.write_text("\n".join(linhas), encoding="utf-8")
    print(f"\n{aprovados}/{len(resultados)} aprovados. Evidência salva em {destino}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
