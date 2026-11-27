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

## 3. Andamento

- [x] API publicada na Vercel e banco no Neon (São Paulo): <https://gptcode-api.vercel.app/api/docs>.
- [x] `scripts/testar_producao.py` executado na URL pública: **22 de 22 aprovados**, inclusive a persistência dos
  dados depois de um novo deploy.
- [x] Capturas de tela das principais operações (seção 6).
- [ ] Opcional: o site do PI III passar a consumir esta API (CORS já preparado).
- [ ] Apresentação.

## 4. Infraestrutura escolhida para hospedagem

- **API:** Vercel (função Python serverless, HTTPS automático, deploy a cada push no GitHub).
- **Banco:** Neon (PostgreSQL gerenciado, conexão com TLS, usuário próprio da aplicação com permissões mínimas).

Motivo da troca de banco: na Vercel não há disco persistente, então o SQLite do PI III perderia os dados a cada
reinício da função.

## 5. Testes já realizados

**No ambiente hospedado:** 22 de 22 aprovados (documentação, HTTPS, CRUD, validação, 401, 403, 409 e
persistência).

**Automatizados, na máquina local:** `python -m pytest`: **86 aprovados, 0 reprovados** ([saída completa](evidencias/pytest-local.txt)), cobrindo:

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

## 6. Evidências (capturas de tela)

Capturas feitas em 27/11/2026 no Swagger UI publicado em <https://gptcode-api.vercel.app/api/docs>. A conta usada
foi criada só para as capturas e desativada em seguida, o que invalida a senha e o token que aparecem nelas.

| # | Evidência | Arquivo |
|---|---|---|
| 6.1 | Documentação Swagger publicada com HTTPS | ![](evidencias/prints/01-swagger-https.png) |
| 6.2 | Login com credenciais válidas (200 e token JWT) | ![](evidencias/prints/02-login-200.png) |
| 6.3 | Requisição autenticada (200) e cabeçalhos de segurança | ![](evidencias/prints/03b-auth-me-200.png) |
| 6.4 | Criação de registro (201 e cabeçalho Location) | ![](evidencias/prints/04-post-categoria-201.png) |
| 6.5 | Validação: registro duplicado recusado (409) | ![](evidencias/prints/05-post-duplicado-409.png) |
| 6.6 | Autenticação: senha errada (401) | ![](evidencias/prints/06-login-invalido-401.png) |
| 6.7 | Autenticação: escrita sem token (401) | ![](evidencias/prints/07-sem-token-401.png) |
| 6.8 | Erro sem detalhes internos (DEBUG desligado) | ![](evidencias/prints/08-erro-sem-detalhes-404.png) |
| 6.9 | Testes no terminal: 22 de 22 online e 86 aprovados no pytest | ![](evidencias/prints/12-terminal-testes.png) |
