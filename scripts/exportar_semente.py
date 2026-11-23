"""Gera database/semente.json a partir do semente.db (SQLite) do site do Projeto Integrador III.

Uso (uma vez, ou quando o conteúdo público do site mudar):
    python scripts/exportar_semente.py <caminho>/Site-GPTcode/backend/data/semente.db

Só exporta conteúdo público (sem usuários, senhas ou mensagens). As fotos viram o endereço
público da imagem no site, já que a API não guarda arquivos.
"""

import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

SITE = "https://gptcode-ifb.onrender.com/static/"
DESTINO = Path(__file__).resolve().parent.parent / "database" / "semente.json"

# tabela -> colunas copiadas (na ordem de inserção, respeitando as chaves estrangeiras)
TABELAS = {
    "categoria_membro": ["id", "slug", "titulo", "mensagem_vazia", "ordem_exibicao"],
    "membro": ["id", "categoria_id", "nome", "funcao", "email", "github_url", "lattes_url", "descricao", "foto",
               "ativo", "ordem_exibicao", "criado_em", "atualizado_em"],
    "tag": ["id", "nome"],
    "membro_tag": ["membro_id", "tag_id", "ordem"],
    "projeto": ["id", "titulo", "modalidade", "status", "ano_inicio", "ano_fim", "descricao", "orientador_id",
                "ordem_exibicao", "criado_em", "atualizado_em"],
    "projeto_participante": ["id", "projeto_id", "membro_id", "nome_externo", "papel", "ordem"],
    "publicacao": ["id", "titulo", "ano", "tipo", "veiculo", "doi", "url", "projeto_id", "ordem_exibicao",
                   "criado_em", "atualizado_em"],
    "publicacao_autor": ["publicacao_id", "ordem", "nome_citacao", "membro_id"],
    "contato": ["id", "tipo", "titulo", "valor", "subtitulo", "link", "icone", "ordem_exibicao", "atualizado_em"],
}


def converter(coluna: str, valor):
    if valor is None:
        return None
    if coluna == "ativo":
        return bool(valor)
    if coluna == "foto":
        return SITE + quote(valor)
    if coluna.endswith("_em"):
        return f"{valor}+00"  # o SQLite guardava UTC sem fuso
    return valor


def main(origem: str) -> None:
    conn = sqlite3.connect(origem)
    conn.row_factory = sqlite3.Row
    saida = {}
    for tabela, colunas in TABELAS.items():
        ordem = "id" if "id" in colunas else ", ".join(colunas[:2])
        linhas = conn.execute(f"SELECT {', '.join(colunas)} FROM {tabela} ORDER BY {ordem}").fetchall()
        saida[tabela] = [{c: converter(c, linha[c]) for c in colunas} for linha in linhas]
    assert not any(m["email"] for m in saida["membro"]), "a semente não pode ter e-mails pessoais"
    DESTINO.write_text(json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(map(len, saida.values()))} linhas em {DESTINO}")


if __name__ == "__main__":
    main(sys.argv[1])
