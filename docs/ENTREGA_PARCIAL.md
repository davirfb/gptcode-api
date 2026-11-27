# Entrega parcial (26/11/2026)

**Projeto:** API GPTcode (expansão da API do Projeto Integrador III)
**Disciplina:** Programação para Internet (TSI/IFB)
**Equipe:** Davi Rocha Fortes Bezerra, Gabriel Azevedo Marques, Lucas Henrique Ferreira Alves, Luiz Gustavo Souza Batista

**Repositório:** <https://github.com/davirfb/gptcode-api>

## 1. Ponto de partida

No PI III, a API ficava dentro do site Flask do GPTcode, usava SQLite e era protegida por um único token
compartilhado (`API_TOKEN`), sem documentação Swagger nem paginação. Para o Projeto Final, a API foi separada
num repositório próprio, só com o back-end.

## 2. Funcionalidades já implementadas

| Requisito | Situação | Onde |
|---|---|---|
| CRUD com GET, POST, PUT, PATCH e DELETE | ✔ Categorias, membros, projetos, publicações e contatos. Mensagens do formulário (POST público, GET/PATCH/DELETE restritos). Usuários (só admin). Tags (só leitura). | `gptcode/rotas.py`, `gptcode/repositorio.py` |
| Códigos HTTP adequados | ✔ 200, 201 (com `Location`), 204, 400, 401, 403, 404, 405, 409, 413, 422, 429 e 500 genérico | `gptcode/__init__.py`, `gptcode/erros.py` |
| Validação dos dados | ✔ Obrigatórios, tipos, limites, opções, regras entre campos, unicidade sem diferenciar maiúsculas, chaves estrangeiras | `gptcode/validadores.py` |
| Autenticação | ✔ Login por usuário com JWT (`POST /auth/login`), logout que revoga o token, bloqueio após 5 senhas erradas | `gptcode/auth.py` |
| Autorização | ✔ Perfis `editor` (cria e altera) e `admin` (também exclui e gerencia usuários). Leitura pública. | `gptcode/auth.py`, `gptcode/rotas.py` |
| Filtros, busca, ordenação e paginação | ✔ `?search=`, `?ordering=`, filtros por campo, `?page=`/`?page_size=` com `count`, `next`, `previous`, `results` | `gptcode/repositorio.py` |
| Documentação Swagger | ✔ OpenAPI 3.0 com descrição, endpoints, parâmetros, exemplos de requisição/resposta, códigos de erro e autenticação; Swagger UI em `/api/docs` | `docs/openapi.yaml` |
| Banco de dados | ✔ Portado de SQLite para PostgreSQL (necessário para a hospedagem serverless) | `database/schema.sql` |
| Segurança de produção | ✔ `SECRET_KEY`/`DATABASE_URL` por variável de ambiente, `ALLOWED_HOSTS`, HTTPS + HSTS, cabeçalhos de segurança, CORS restrito, erros sem detalhes internos, comando `verificar-deploy` (equivalente ao `check --deploy`) | `gptcode/__init__.py`, `gptcode/comandos.py`, `docs/DEPLOY.md` |
| Testes automatizados | ✔ 86 testes pytest contra PostgreSQL real, todos aprovados | `tests/`, `docs/RELATORIO_TESTES.md` |

## 3. Em desenvolvimento (até 03/12)

- [ ] Publicar a API na Vercel e o banco no Neon (passo a passo pronto em `docs/DEPLOY.md`).
- [ ] Rodar `scripts/testar_producao.py` na URL pública (antes e depois de um novo deploy, para a persistência) e
  completar a seção 8 do relatório de testes.
- [ ] Capturas de tela (Swagger, HTTPS, variáveis de ambiente, erros 401/403).
- [ ] Opcional: o site do PI III passar a consumir esta API (CORS já preparado).
- [ ] Apresentação.

## 4. Infraestrutura escolhida para hospedagem

- **API:** Vercel (função Python serverless, HTTPS automático, deploy a cada push no GitHub).
- **Banco:** Neon (PostgreSQL gerenciado, conexão com TLS, usuário próprio da aplicação com permissões mínimas).

Motivo da troca de banco: na Vercel não há disco persistente, então o SQLite do PI III perderia os dados a cada
reinício da função.

## 5. Testes já realizados

`python -m pytest`: **86 aprovados, 0 reprovados** ([saída completa](evidencias/pytest-local.txt)), cobrindo:

| Categoria | Testes |
|---|---|
| CRUD | 18 cenários (C01 a C18), inclusive registros inexistentes e registros em uso |
| Validação | 17 cenários (V01 a V17): obrigatórios, tipos, limites, opções, duplicidade, JSON malformado |
| Autenticação | 9 cenários (A01 a A09): sem token, credenciais inválidas e válidas, token expirado/falso, logout, força bruta |
| Autorização | 9 cenários (Z01 a Z09): editor × admin, usuários, mensagens, dados privados |
| Filtros, busca e ordenação | 11 cenários (F01 a F11) |
| Paginação | 4 cenários (P01 a P04) |
| Segurança / produção | 13 cenários (S01 a S13) |

Falhas encontradas e corrigidas: veja a seção 9 do [relatório de testes](RELATORIO_TESTES.md). A principal foi um
defeito herdado do PI III, em que o bloqueio de tentativas deixava de funcionar depois do primeiro bloqueio.
