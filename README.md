# API GPTcode

API REST do **GPTcode**, o Grupo de Pesquisa em Tecnologias Computacionais do Instituto Federal de Brasília (IFB).
É o Projeto Final da disciplina **Programação para Internet**: expande a API criada no Projeto Integrador III
([repositório do site](https://github.com/infocbra/2025-2-vespertino-pi1-g3-2025-2)) com documentação Swagger,
autenticação JWT, testes e hospedagem online.

| | |
|---|---|
| **API (produção)** | <https://gptcode-api.vercel.app/api/v1/> |
| **Documentação (Swagger UI)** | <https://gptcode-api.vercel.app/api/docs> |
| **Especificação OpenAPI** | <https://gptcode-api.vercel.app/api/openapi.yaml> ([arquivo](docs/openapi.yaml)) |
| **Relatório de testes** | [docs/RELATORIO_TESTES.md](docs/RELATORIO_TESTES.md) |
| **Implantação e segurança** | [docs/DEPLOY.md](docs/DEPLOY.md) |
| **Demonstração em vídeo** | <https://youtu.be/MFVllaFw7QA> |

## O que a API faz

Mantém o conteúdo do site do grupo de pesquisa:

| Recurso | Endpoints | Leitura | Escrita |
|---|---|---|---|
| Autenticação | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | — | — |
| Categorias da equipe | `GET/POST /categorias`, `GET/PUT/PATCH/DELETE /categorias/{id}` | pública | editor/admin |
| Membros | `GET/POST /membros`, `GET/PUT/PATCH/DELETE /membros/{id}` | pública (só ativos, sem e-mail) | editor/admin |
| Tags | `GET /tags` | pública | — |
| Projetos de pesquisa | `GET/POST /projetos`, `GET/PUT/PATCH/DELETE /projetos/{id}` | pública | editor/admin |
| Publicações | `GET/POST /publicacoes`, `GET/PUT/PATCH/DELETE /publicacoes/{id}` | pública | editor/admin |
| Contatos | `GET/POST /contatos`, `GET/PUT/PATCH/DELETE /contatos/{id}` | pública | editor/admin |
| Mensagens do formulário | `POST /mensagens` (público), `GET /mensagens`, `GET/PATCH/DELETE /mensagens/{id}` | editor/admin | — |
| Usuários | `GET/POST /usuarios`, `GET/PATCH /usuarios/{id}` | admin | admin |
| Saúde | `GET /saude` (API + banco) | pública | — |

- **`DELETE` é exclusivo do administrador**: o editor recebe 403.
- **Listagens** são paginadas (`?page=`, `?page_size=`), com busca (`?search=`), ordenação (`?ordering=campo` ou
  `-campo`) e filtros por campo (ex.: `/projetos?status=em_andamento&modalidade=PIBIC`).
- **Erros** sempre em JSON: `{"erro": "...", "campos": {"campo": "mensagem"}}`, com 400, 401, 403, 404, 409,
  422 e 429 conforme o caso.

Os detalhes de cada endpoint estão na [documentação Swagger](docs/openapi.yaml).

## Arquitetura e tecnologias

```
Cliente (site, Postman, Swagger UI)
        │ HTTPS + JSON (Authorization: Bearer <JWT>)
        ▼
Vercel (função Python serverless) ── Flask 3 ── gptcode/rotas.py         (endpoints, permissões)
                                               gptcode/auth.py          (JWT, perfis)
                                               gptcode/validadores.py   (regras de negócio)
                                               gptcode/repositorio.py   (SQL, paginação, busca)
        │ TLS (sslmode=require)
        ▼
Neon (PostgreSQL 16 gerenciado)
```

| Camada | Tecnologia |
|---|---|
| Linguagem / framework | Python 3.12, Flask 3.1 |
| Banco de dados | PostgreSQL (Neon) com psycopg 3 |
| Autenticação | JWT (PyJWT, HS256) e senhas com PBKDF2-SHA256 (600 mil iterações) |
| Documentação | OpenAPI 3.0 + Swagger UI |
| Testes | pytest com um PostgreSQL real e temporário (pgserver) |
| Hospedagem | Vercel (API) e Neon (banco) |

> **Por que Flask e não Django?** O Projeto Integrador III foi feito em Flask, e o professor autorizou manter a
> tecnologia. Os requisitos de Django/DRF do enunciado têm equivalentes aqui: `DEBUG`, `SECRET_KEY`,
> `ALLOWED_HOSTS`, HTTPS e CORS ficam em variáveis de ambiente, e `flask --app app verificar-deploy` faz o papel do
> `manage.py check --deploy` (veja [docs/DEPLOY.md](docs/DEPLOY.md)).

## Estrutura do repositório

```
gptcode-api/
├── app.py                    ← ponto de entrada (Vercel e comando flask)
├── gptcode/                  ← código da API
│   ├── __init__.py           ← criar_app(): configuração, segurança, tratamento de erros
│   ├── rotas.py              ← endpoints /api/v1
│   ├── auth.py               ← login JWT, login_obrigatorio, somente_admin
│   ├── repositorio.py        ← acesso ao banco (CRUD, paginação, busca, ordenação, limite de tentativas)
│   ├── validadores.py        ← regras de negócio de cada recurso
│   ├── erros.py              ← erros de domínio → códigos HTTP
│   ├── db.py                 ← conexão, transações, schema e conteúdo inicial
│   ├── docs.py               ← Swagger UI e openapi.yaml
│   └── comandos.py           ← criar-banco, criar-admin, verificar-deploy
├── database/
│   ├── schema.sql            ← modelo físico PostgreSQL
│   └── semente.json          ← conteúdo público inicial do site (sem dados pessoais)
├── docs/
│   ├── openapi.yaml          ← documentação da API
│   ├── DEPLOY.md             ← implantação, configurações de produção e segurança
│   ├── RELATORIO_TESTES.md   ← relatório de testes
│   ├── ENTREGA_PARCIAL.md    ← registro da entrega parcial (26/11)
│   └── evidencias/           ← saídas dos testes (local e produção)
├── scripts/
│   ├── servidor_local.py     ← sobe a API com um PostgreSQL embutido
│   ├── testar_producao.py    ← testes contra a URL pública
│   └── exportar_semente.py   ← gera semente.json a partir do banco do PI III
├── tests/                    ← pytest
├── requirements.txt          ← dependências de produção
└── requirements-dev.txt      ← + dependências de teste
```

## Como instalar e executar

Pré-requisito: Python 3.12.

```powershell
git clone <url-deste-repositorio>
cd gptcode-api
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Opção 1 — sem instalar o PostgreSQL (recomendada para testar)

```powershell
python scripts/servidor_local.py
```

Sobe um PostgreSQL embutido em `.pgdata/`, cria as tabelas, carrega o conteúdo inicial e cria a conta
`admin@local.test` (a senha aparece no terminal na primeira vez). Abra <http://127.0.0.1:5000/api/docs>.

### Opção 2 — com um PostgreSQL seu (ou o Neon)

```powershell
copy .env.example .env           # preencha DATABASE_URL e, se quiser, SECRET_KEY
flask --app app criar-banco      # cria as tabelas e carrega o conteúdo inicial
flask --app app criar-admin      # cria o administrador (a senha é pedida no terminal)
flask --app app run
```

### Testes automatizados

```powershell
python -m pytest
```

Cada execução cria um PostgreSQL temporário: os testes nunca tocam no banco de produção.

## Variáveis de ambiente

| Variável | Obrigatória em produção | Para que serve |
|---|---|---|
| `SECRET_KEY` | sim | Assina os tokens JWT (mínimo 32 caracteres; recomendado 50+ aleatórios). |
| `DATABASE_URL` | sim | Conexão PostgreSQL, com `?sslmode=require`. |
| `ALLOWED_HOSTS` | sim* | Domínios aceitos no cabeçalho `Host`. *Na Vercel o domínio do projeto entra sozinho. |
| `CORS_ORIGINS` | não | Sites que podem chamar a API pelo navegador (ex.: o site do GPTcode). |
| `TOKEN_MINUTOS` | não | Validade do token (padrão 60). |
| `PROXY_HOPS` | não | Proxies na frente da API (padrão 1 em produção, 0 em desenvolvimento). |
| `DESENVOLVIMENTO` | não | `true` só na máquina local: libera HTTP e gera uma chave temporária. |

Nenhum segredo fica no repositório: `.env` está no `.gitignore` e, em produção, as variáveis ficam no painel da
Vercel.

## Equipe

- Davi Rocha Fortes Bezerra
- Gabriel Azevedo Marques
- Lucas Henrique Ferreira Alves
- Luiz Gustavo Souza Batista

Tecnologia em Sistemas para Internet — IFB, Campus Brasília.
