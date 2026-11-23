# Implantação, configurações de produção e segurança

Infraestrutura escolhida:

- **Vercel**: hospeda a API como função Python serverless, com HTTPS automático e deploy a cada `git push`.
- **Neon**: PostgreSQL gerenciado, com plano gratuito que não expira.

> **Por que não SQLite?** No Projeto Integrador III o banco era um arquivo SQLite. Na Vercel cada requisição pode
> rodar numa instância nova, sem disco persistente, e os dados se perderiam a cada reinício. Por isso a API foi
> portada para PostgreSQL, num serviço separado (Neon). Os dados persistem e a API conecta por uma
> `DATABASE_URL` criptografada.

| Item | Valor |
|---|---|
| URL pública da API | `https://<projeto>.vercel.app/api/v1/` *(preencher)* |
| Documentação | `https://<projeto>.vercel.app/api/docs` *(preencher)* |
| Região do banco (Neon) | *(preencher, ex.: AWS sa-east-1 São Paulo)* |
| Região da função (Vercel) | *(preencher, ex.: gru1 São Paulo)* |

---

## 1. Passo a passo

### 1.1 Banco de dados (Neon)

1. Crie uma conta em <https://neon.tech> (ou, na Vercel, em **Storage → Create → Neon**) e um projeto PostgreSQL.
   Escolha a região mais próxima da região da função na Vercel.
2. Em **Connection Details**, copie a *connection string* do dono do banco (`neondb_owner`). Ela só é usada uma
   vez, na sua máquina, para criar as tabelas.
3. Na sua máquina, com essa string no `.env` (`DATABASE_URL=...?sslmode=require`, **sem** `DESENVOLVIMENTO`):

   ```powershell
   flask --app app criar-banco
   flask --app app criar-admin --email coordenacao@exemplo.com
   ```

4. Crie um **usuário próprio da aplicação**, sem permissão para alterar a estrutura do banco. No **SQL Editor** do
   Neon, troque `<senha-forte>` por uma senha gerada (ex.: `python -c "import secrets; print(secrets.token_urlsafe(24))"`):

   ```sql
   CREATE ROLE gptcode_app WITH LOGIN PASSWORD '<senha-forte>';
   GRANT CONNECT ON DATABASE neondb TO gptcode_app;
   GRANT USAGE ON SCHEMA public TO gptcode_app;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gptcode_app;
   GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gptcode_app;
   ```

5. Monte a `DATABASE_URL` da API com esse usuário e o host **pooled** (com `-pooler` no nome), mais
   `?sslmode=require`. Ela vai para a Vercel no passo seguinte. Apague o `.env` com a senha do dono do banco
   (ou troque essa senha no Neon).

### 1.2 API (Vercel)

1. Envie este repositório para o GitHub.
2. Em <https://vercel.com>, clique em **Add New → Project** e importe o repositório. A Vercel reconhece o Flask
   pelo `app.py` e instala o `requirements.txt`.
3. Em **Settings → Environment Variables** (ambiente *Production*), cadastre:

   | Variável | Valor |
   |---|---|
   | `SECRET_KEY` | saída de `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
   | `DATABASE_URL` | a string do usuário `gptcode_app` (passo 1.1.5) |
   | `ALLOWED_HOSTS` | domínio extra, se houver (o `*.vercel.app` do projeto entra sozinho) |
   | `CORS_ORIGINS` | `https://gptcode-ifb.onrender.com` (site que consome a API) |

   **Não** cadastre `DESENVOLVIMENTO`.
4. Clique em **Deploy**. Ao final, abra `https://<projeto>.vercel.app/api/docs` e `.../api/v1/saude`.
5. Opcional: em **Settings → Functions → Region**, use a mesma região do banco para diminuir a latência.

### 1.3 Conferência após o deploy

```powershell
python scripts/testar_producao.py https://<projeto>.vercel.app
```

O script faz requisições reais à URL pública (documentação, CRUD, validação, autenticação, autorização, HTTPS e
persistência). Ele grava a tabela de resultados em `docs/evidencias/producao-<data>.md`. Rode de novo depois de
um novo deploy: o teste **P01** confere que o dado criado na execução anterior continua no banco.

---

## 2. Configurações de produção adotadas

| Recomendação do enunciado | Como foi atendida |
|---|---|
| `DEBUG = False` | A API nunca liga o depurador em produção. Sem `DESENVOLVIMENTO=true`, `criar_app()` exige `SECRET_KEY` e `ALLOWED_HOSTS`, e recusa subir sem eles. Todo erro vira JSON genérico: um erro 500 responde só `{"erro": "Erro interno do servidor..."}`, e o detalhe vai para o log da Vercel (teste `test_erro_interno_nao_expoe_detalhes`). |
| `SECRET_KEY` protegida | Vem da variável de ambiente `SECRET_KEY`, cadastrada na Vercel (nunca no código). Ela assina os tokens JWT. |
| `ALLOWED_HOSTS` | Flask 3.1 `TRUSTED_HOSTS`, preenchido por `ALLOWED_HOSTS` mais os domínios que a Vercel informa (`VERCEL_PROJECT_PRODUCTION_URL`, `VERCEL_URL`). `Host` falso → 400 (teste `test_host_nao_permitido_e_recusado`). |
| Credenciais fora do repositório | `.env` no `.gitignore`. O repositório só tem o `.env.example`, sem valores. Senhas de usuários são gravadas apenas como hash PBKDF2-SHA256 (600 mil iterações). |
| HTTPS | A Vercel serve só HTTPS (certificado automático) e redireciona HTTP. A API também redireciona HTTP → HTTPS (308) e envia `Strict-Transport-Security: max-age=31536000; includeSubDomains`. |
| Autenticação e permissões | JWT com validade de 60 min. Leitura do conteúdo é pública; criar e alterar exige login; `DELETE` e `/usuarios` exigem administrador (403 para editor). Logout, troca de senha e desativação da conta revogam os tokens no servidor. Login bloqueado após 5 erros (429). |
| Cookies seguros e CSRF | A API não usa cookies: o token vai no cabeçalho `Authorization`, que um site de terceiros não consegue enviar pelo navegador da vítima. Por isso não há sessão nem CSRF a proteger. |
| CORS | Desligado por padrão. Só as origens de `CORS_ORIGINS` (ex.: o site do GPTcode) podem chamar a API pelo navegador, e apenas com os cabeçalhos `Authorization` e `Content-Type`. |
| Cabeçalhos de segurança | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Content-Security-Policy: default-src 'none'` (a página do Swagger libera só o CDN dele) e `Cache-Control: no-store` em respostas autenticadas. |
| Dependências | Versões fixas e atuais no `requirements.txt` (Flask 3.1.3, psycopg 3.3.9, PyJWT 2.15.1, flask-cors 6.0.5, python-dotenv 1.2.4). Bibliotecas de teste ficam só no `requirements-dev.txt` e não vão para produção. |
| Tratamento de erros | Erros do banco (restrições, chaves) viram mensagens amigáveis, sem nomes de tabelas nem SQL (teste `test_violacao_de_restricao_nao_expoe_o_banco`). 404 e 405 também respondem em JSON. |
| Banco de dados | Conexão criptografada (`sslmode=require`). Usuário próprio da aplicação, só com `SELECT/INSERT/UPDATE/DELETE` (não cria nem apaga tabelas). O banco do Neon não fica exposto além da string de conexão com senha. Toda consulta usa parâmetros (`%s`), nunca texto do cliente concatenado no SQL. A ordenação passa por uma lista fixa de colunas. |
| Abuso | Corpo limitado a 1 MB (413), formulário de contato limitado a 5 mensagens a cada 10 minutos por IP (429) e paginação com no máximo 100 itens por página. |

---

## 3. Verificação da configuração (`check --deploy`)

O `python manage.py check --deploy` é do Django. Como a API é Flask, foi criado o comando equivalente
`flask --app app verificar-deploy` ([gptcode/comandos.py](../gptcode/comandos.py)). Ele confere os mesmos pontos e
termina com erro (código 1) se houver avisos, o que permite usá-lo antes de cada deploy.

**Primeira execução**, com uma configuração "ingênua" (chave fraca, `*` em hosts e CORS, banco sem SSL e com o
dono do banco):

```
Verificação da configuração de produção:
  [OK   ] GPT.D001 modo de produção
  [AVISO] GPT.S001 SECRET_KEY -> use ao menos 50 caracteres aleatórios (...)
  [AVISO] GPT.H001 ALLOWED_HOSTS -> liste só os domínios da API (sem '*').
  [OK   ] GPT.B001 banco remoto
  [AVISO] GPT.B002 conexão criptografada -> acrescente ?sslmode=require à DATABASE_URL.
  [AVISO] GPT.B003 usuário próprio da aplicação -> a API usa o dono do banco; crie um usuário só com SELECT/INSERT/UPDATE/DELETE (docs/DEPLOY.md).
  [AVISO] GPT.C001 CORS -> CORS_ORIGINS deve listar só origens https:// confiáveis (nunca '*').
  [AVISO] GPT.T001 validade do token -> tokens com mais de 2 h aumentam o risco se vazarem.
  [AVISO] GPT.P001 proxy HTTPS -> atrás da Vercel use PROXY_HOPS=1 (IP real do cliente e detecção de HTTPS).
  [OK   ] GPT.G001 .env fora do Git

7 aviso(s).
```

**Ajustes feitos**:

| Aviso | Ajuste |
|---|---|
| GPT.S001 | `SECRET_KEY` trocada por 50 caracteres de `secrets.token_urlsafe`. |
| GPT.H001 | `ALLOWED_HOSTS` só com o domínio da API. |
| GPT.B002 | `?sslmode=require` na `DATABASE_URL`. |
| GPT.B003 | Criado o usuário `gptcode_app` com permissões mínimas (passo 1.1.4). |
| GPT.C001 | `CORS_ORIGINS` só com o site do GPTcode, em HTTPS. |
| GPT.T001 | `TOKEN_MINUTOS` = 60. |
| GPT.P001 | `PROXY_HOPS` = 1 (padrão em produção). |

**Depois dos ajustes**:

```
Verificação da configuração de produção:
  [OK   ] GPT.D001 modo de produção
  [OK   ] GPT.S001 SECRET_KEY
  [OK   ] GPT.H001 ALLOWED_HOSTS
  [OK   ] GPT.B001 banco remoto
  [OK   ] GPT.B002 conexão criptografada
  [OK   ] GPT.B003 usuário próprio da aplicação
  [OK   ] GPT.C001 CORS
  [OK   ] GPT.T001 validade do token
  [OK   ] GPT.P001 proxy HTTPS
  [OK   ] GPT.G001 .env fora do Git

Nenhum problema encontrado.
```

Para repetir com as variáveis de produção (sem gravá-las em arquivo), no PowerShell:

```powershell
$env:SECRET_KEY="..."; $env:DATABASE_URL="..."; $env:ALLOWED_HOSTS="<projeto>.vercel.app"; flask --app app verificar-deploy
```

---

## 4. Evidências a anexar na entrega

- [ ] Print de `https://<projeto>.vercel.app/api/docs` (Swagger) com o cadeado do HTTPS no navegador.
- [ ] Print de `GET /api/v1/rota-inexistente` mostrando o JSON genérico, sem página de depuração (`DEBUG` desligado).
- [ ] Print das variáveis de ambiente na Vercel, com os **valores ocultos**.
- [ ] Saída de `flask --app app verificar-deploy` (seção 3).
- [ ] Arquivo `docs/evidencias/producao-<data>.md` gerado por `scripts/testar_producao.py` (duas execuções: antes e
  depois de um novo deploy, para a persistência).
- [ ] Opcional: `curl -I http://<projeto>.vercel.app` mostrando o redirecionamento para HTTPS.
