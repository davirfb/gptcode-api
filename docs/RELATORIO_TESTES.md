# Relatório de testes da API GPTcode

Os testes foram feitos em duas frentes:

1. **Testes automatizados (pytest)**: 86 testes em `tests/`, rodando contra um **PostgreSQL real** criado
   só para a execução (pgserver), com o conteúdo inicial do site e duas contas: `admin` e `editor`. A aplicação
   roda com a **configuração de produção** (sem modo de desenvolvimento, HTTPS e `ALLOWED_HOSTS`).
   Comando: `python -m pytest`. Saída completa: [evidencias/pytest-local.txt](evidencias/pytest-local.txt).
2. **Testes no ambiente hospedado**: `scripts/testar_producao.py <URL>` faz requisições reais à URL pública da
   Vercel e grava a tabela esperado × obtido em `evidencias/producao-<data>.md` (seção 8).

Resultado da última execução local: **86 de 86 aprovados**.

Convenções das tabelas: `admin` e `editor` são clientes autenticados com `Authorization: Bearer <token>` do
respectivo perfil; `anônimo` não envia token. Todas as requisições com corpo usam
`Content-Type: application/json`.

---

## 1. CRUD (seção 3.1)

| ID | Finalidade | Método e endpoint | Entrada | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|---|
| C01 | Criar projeto | `POST /api/v1/projetos` (editor) | `{"titulo": "Realidade Aumentada no combate ao tabagismo", "modalidade": "TCC", "ano_inicio": 2026, "orientador_id": 1, "participantes": [{"membro_id": 5}, {"nome": "Pessoa Externa", "papel": "colaborador"}]}` | 201, `Location` com o novo id, `status` padrão `em_andamento`, registro gravado no banco | 201, `Location: /api/v1/projetos/10`, `status: em_andamento`, linha encontrada na tabela `projeto` | `test_criar_projeto` | Aprovado |
| C02 | Listar coleção | `GET /api/v1/projetos` (anônimo) | (sem corpo) | 200 com `count` igual ao total do banco, `next`, `previous`, `results` | 200, `count: 9` (= banco), metadados presentes | `test_listar_projetos` | Aprovado |
| C03 | Consultar registro | `GET /api/v1/projetos/1` | (sem corpo) | 200 com o projeto 1 | 200, `id: 1` | `test_consultar_projeto` | Aprovado |
| C04 | Atualização completa | `PUT /api/v1/projetos/1` (editor) | `{"titulo": "Título totalmente novo", "modalidade": "PIBITI", "status": "concluido", "ano_inicio": 2024, "ano_fim": 2025}` | 200; campos enviados gravados; omitidos viram `null`/vazio | 200, `descricao: null`, `participantes: []` | `test_put_substitui_o_registro` | Aprovado |
| C05 | Atualização parcial | `PATCH /api/v1/projetos/1` (editor) | `{"descricao": "Nova descrição"}` | 200; só a descrição muda (título e participantes iguais, inclusive os ids) | 200, demais campos idênticos | `test_patch_altera_so_o_campo_enviado` | Aprovado (após correção F2) |
| C06 | Excluir | `DELETE /api/v1/publicacoes/1` (admin) | (sem corpo) | 204; depois `GET` → 404 | 204 e 404 | `test_excluir_publicacao` | Aprovado |
| C07 | Registro inexistente | `GET`, `PUT`, `PATCH`, `DELETE /api/v1/projetos/9999` (admin) | (sem corpo) | 404 `{"erro": "Projeto não encontrado."}` | 404 nos quatro métodos | `test_registro_inexistente` | Aprovado |
| C08 | Id fora do limite | `GET /api/v1/projetos/99999999999999999999999` | (sem corpo) | 404 (sem erro 500) | 404 | `test_id_gigante_responde_404` | Aprovado |
| C09 | CRUD completo de categoria | `POST`, `PATCH`, `DELETE /api/v1/categorias` (admin) | `{"titulo": "Pós-graduação"}` | 201 com `slug: pos-graduacao`; PATCH 200; DELETE 204 | conforme esperado | `test_crud_completo_de_categoria` | Aprovado |
| C10 | Registro em uso | `DELETE /api/v1/categorias/1` (admin) | (sem corpo) | 409: categoria tem membros | 409 `"A categoria possui 3 membro(s)..."` | `test_categoria_com_membros_nao_pode_ser_excluida` | Aprovado |
| C11 | Orientador não pode sumir | `DELETE /api/v1/membros/1` (admin) | (sem corpo) | 409 | 409 | `test_orientador_nao_pode_ser_excluido` | Aprovado |
| C12 | Histórico preservado | `DELETE /api/v1/membros/{participante}` (admin) | (sem corpo) | 204; no projeto, o participante vira externo com o mesmo nome | 204; `membro_id: null`, nome mantido | `test_excluir_membro_preserva_participacao` | Aprovado |
| C13 | Membro com tags e links | `POST /api/v1/membros` (editor) | `{"categoria_id": 2, "nome": "Nova Integrante", "github_url": "novaintegrante", "lattes_url": "1234567890123456", "tags": ["IA", "ia", "Web"]}` | 201; tags sem duplicata; URLs normalizadas | `tags: ["IA", "Web"]`, `https://github.com/novaintegrante`, `http://lattes.cnpq.br/1234567890123456` | `test_membro_com_tags_e_links_normalizados` | Aprovado |
| C14 | Publicação com autores | `POST /api/v1/publicacoes` (editor) | DOI `https://doi.org/10.5753/sbie.2026.1234` e 2 autores | 201; DOI normalizado; autores na ordem 1, 2 | `doi: 10.5753/sbie.2026.1234`, ordens `[1, 2]` | `test_publicacao_com_autores_e_doi_normalizado` | Aprovado |
| C15 | Contato de e-mail | `POST /api/v1/contatos` (editor) | `{"tipo": "email", "titulo": "Secretaria", "valor": "Sec@IFB.edu.br"}` | 201 com e-mail em minúsculas, `link mailto:` e ícone padrão | `sec@ifb.edu.br`, `mailto:sec@ifb.edu.br`, `bi-envelope-fill` | `test_contato_email_ganha_link_e_icone` | Aprovado |
| C16 | Formulário de contato | `POST /api/v1/mensagens` (anônimo), `PATCH /mensagens/{id}` (editor) | mensagem válida; depois `{"lida": true}` | 201 só com `id` e `recebida_em`; PATCH 200 `lida: true`; filtro `?lida=true` encontra 1 | conforme esperado | `test_mensagem_publica_e_moderacao` | Aprovado |
| C17 | Reenvio não duplica | `POST /api/v1/mensagens` 2× (anônimo) | mesma mensagem | mesmo `id` nas duas respostas; 1 mensagem gravada | conforme esperado | `test_mensagem_repetida_nao_duplica` | Aprovado |
| C18 | Recurso somente leitura | `POST /api/v1/tags` (editor) | `{"nome": "x"}` | 405 | 405 | `test_tags_somente_leitura` | Aprovado |

## 2. Validação dos dados (seção 3.2)

| ID | Finalidade | Método e endpoint | Entrada | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|---|
| V01 | Campos obrigatórios ausentes | `POST /api/v1/projetos` | `{}` | 422, `campos: {titulo: "Campo obrigatório.", modalidade: "Campo obrigatório."}` | idêntico | `test_campos_obrigatorios_ausentes` | Aprovado |
| V02 | Tipo incorreto (4 casos) | `POST /api/v1/projetos` | `ano_inicio: "dois mil"`, `ano_inicio: 2025.5`, `titulo: ["lista"]`, `orientador_id: true` | 422 com o campo em `campos` | 422 nos 4 casos | `test_tipo_de_dado_incorreto` | Aprovado |
| V03 | Fora dos limites (4 casos) | `POST /api/v1/projetos` | `ano_inicio: 1999` / `2101`; `titulo: "abc"` / 201 caracteres | 422 com "O valor mínimo é 2000.", "O valor máximo é 2100.", "Informe ao menos 5 caracteres.", "Máximo de 200 caracteres." | mensagens idênticas | `test_valor_fora_dos_limites` | Aprovado |
| V04 | Opção não permitida | `POST /api/v1/projetos` | `modalidade: "MESTRADO"`, `status: "arquivado"` | 422 listando as opções válidas | `"Valor inválido. Use um de: PIBIC, PIBITI, TCC, EXTENSAO, OUTRO."` | `test_opcao_nao_permitida` | Aprovado |
| V05 | Regras entre campos | `POST /api/v1/projetos` | `ano_fim < ano_inicio`; `status: concluido` sem `ano_fim` | 422 com a regra violada | mensagens corretas | `test_regras_entre_campos` | Aprovado |
| V06 | PATCH considera o salvo | `PATCH /api/v1/projetos/{id sem ano_fim}` | `{"status": "concluido"}` | 422 em `ano_fim` | 422 | `test_patch_considera_o_valor_ja_salvo` | Aprovado |
| V07 | Chave estrangeira inexistente | `POST /api/v1/projetos` | `orientador_id: 999` | 422 "Orientador inexistente." | idêntico | `test_chave_estrangeira_inexistente` | Aprovado |
| V08 | Duplicidade (maiúsculas) | `POST /api/v1/projetos` | título existente em MAIÚSCULAS | 409 "Já existe um projeto com este título." | idêntico | `test_titulo_duplicado_sem_diferenciar_maiusculas` | Aprovado |
| V09 | Unicidade composta | `POST /api/v1/publicacoes` 3× | mesmo título no mesmo ano; depois outro ano | 201, 409, 201 | idêntico | `test_publicacao_duplicada_no_mesmo_ano` | Aprovado |
| V10 | Lista vazia e formato | `POST /api/v1/publicacoes` | `autores: []`, `doi: "abc"` | 422 em `autores` e `doi` | idêntico | `test_publicacao_sem_autores_e_doi_invalido` | Aprovado |
| V11 | Formulário inválido | `POST /api/v1/mensagens` (anônimo) | nome de 1 letra, e-mail inválido, mensagem curta | 422 nos 3 campos | idêntico | `test_mensagem_invalida` | Aprovado |
| V12 | URLs e e-mail | `POST /api/v1/membros` | `email: "x@"`, Lattes fora do domínio cnpq.br, `foto: "ftp://x"` | 422 nos 3 campos | idêntico | `test_url_e_email_invalidos_no_membro` | Aprovado |
| V13 | Duplicidade de contato | `POST /api/v1/contatos` 2× | mesmo tipo + valor | 201 e 409 | idêntico | `test_contato_duplicado` | Aprovado |
| V14 | JSON malformado | `POST /api/v1/projetos` | `{titulo: sem aspas` | 400 "JSON malformado." | idêntico | `test_json_malformado` | Aprovado |
| V15 | Corpo que não é objeto | `POST /api/v1/projetos` | `["lista"]`; formulário `titulo=x` | 400 | 400 | `test_corpo_que_nao_e_objeto_ou_nao_e_json` | Aprovado |
| V16 | Filtro inválido | `GET /api/v1/publicacoes?ano=abc` | (sem corpo) | 422 em `ano` | 422 | `test_filtro_com_valor_invalido` | Aprovado |
| V17 | Corpo grande demais | `POST /api/v1/projetos` | 1 MB + 1 byte | 413 | 413 | `test_corpo_grande_demais` | Aprovado |

## 3. Autenticação (seção 3.3)

| ID | Finalidade | Método e endpoint | Entrada | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|---|
| A01 | Leitura pública | `GET /api/v1/projetos` (anônimo) | (sem corpo) | 200 | 200 | `test_leitura_publica_sem_token` | Aprovado |
| A02 | Endpoint protegido sem token | `POST /api/v1/categorias` (anônimo) | `{"titulo": "Categoria de teste"}` | 401 com `WWW-Authenticate: Bearer` e instrução de uso | idêntico | `test_escrita_sem_autenticacao` | Aprovado |
| A03 | Senha errada | `POST /api/v1/auth/login` | e-mail do editor + senha errada | 401 "E-mail ou senha incorretos." | idêntico | `test_login_com_senha_errada` | Aprovado |
| A04 | E-mail inexistente | `POST /api/v1/auth/login` | e-mail não cadastrado | mesma resposta de A03 (não revela quem tem conta) | idêntico | `test_login_com_email_inexistente_tem_a_mesma_resposta` | Aprovado |
| A05 | Login válido | `POST /api/v1/auth/login`, depois `GET /auth/me` e `POST /categorias` com o token | credenciais do editor | 200 com `access_token`, `token_type: Bearer`, `expires_in: 3600`, sem hash de senha; token aceito | idêntico; `/auth/me` 200, criação 201 | `test_login_valido_e_uso_do_token` | Aprovado |
| A06 | Token inválido | `POST /api/v1/categorias` | `Bearer token-falso`, `Basic ...`, `Bearer` vazio, token assinado com outra chave | 401 em todos | 401; "Token inválido." | `test_token_invalido_ou_mal_formatado` | Aprovado |
| A07 | Token expirado | `GET /api/v1/auth/me` | token com `exp` no passado | 401 "Token expirado..." | idêntico | `test_token_expirado` | Aprovado |
| A08 | Logout revoga | `POST /auth/logout`, depois `GET /auth/me` com o mesmo token | (sem corpo) | 204 e depois 401 | idêntico | `test_logout_revoga_o_token` | Aprovado |
| A09 | Força bruta | `POST /api/v1/auth/login` 5× com senha errada, depois a certa | (sem corpo) | 401 ×4, 429; a senha certa também recebe 429; outra conta entra normalmente | idêntico | `test_bloqueio_apos_5_senhas_erradas` | Aprovado |

## 4. Autorização (seção 3.3)

| ID | Finalidade | Método e endpoint | Entrada | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|---|
| Z01 | Editor cria e altera, mas não exclui | `POST`, `PATCH`, `DELETE /api/v1/categorias` (editor) | `{"titulo": "Categoria de teste"}` | 201, 200 e **403** "Apenas administradores..." | idêntico | `test_editor_cria_e_altera_mas_nao_exclui` | Aprovado |
| Z02 | Admin exclui | `DELETE /api/v1/categorias/{id}` (admin) | (sem corpo) | 204 | 204 | `test_admin_exclui` | Aprovado |
| Z03 | Usuários só para admin | `GET /api/v1/usuarios` | anônimo / editor / admin | 401 / 403 / 200 sem `senha_hash` | idêntico | `test_usuarios_so_para_admin` | Aprovado |
| Z04 | Admin cria conta (senha forte) | `POST /api/v1/usuarios` (admin) | senha `123`, depois `OutraSenha42` | 422 e depois 201; a nova conta consegue logar | idêntico | `test_admin_cria_usuario_com_senha_forte` | Aprovado |
| Z05 | Admin não tira o próprio acesso | `PATCH /api/v1/usuarios/1` (o próprio admin) | `{"perfil": "editor"}` | 409 | 409 | `test_admin_nao_remove_o_proprio_acesso` | Aprovado |
| Z06 | Conta desativada | `PATCH /usuarios/2 {"ativo": false}` (admin); depois `GET /auth/me` (editor) | (sem corpo) | o token do editor passa a dar 401; login dele também 401 | idêntico | `test_conta_desativada_perde_o_acesso` | Aprovado |
| Z07 | Mensagens privadas | `GET /api/v1/mensagens` | anônimo / editor | 401 / 200 | idêntico | `test_mensagens_privadas` | Aprovado |
| Z08 | Dados privados de membros | `GET /api/v1/membros/2` | membro inativo; depois ativo com e-mail | anônimo: 404 e sem `email`; editor vê o e-mail | idêntico | `test_publico_nao_ve_email_nem_inativos` | Aprovado |
| Z09 | Limite do formulário público | `POST /api/v1/mensagens` 6× (mesmo IP) | mensagens diferentes | 201 ×5 e 429 | idêntico | `test_limite_de_mensagens_por_ip` | Aprovado |

## 5. Filtros, busca e ordenação (seção 3.4)

| ID | Finalidade | Método e endpoint | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|
| F01 | Filtro por campo | `GET /api/v1/publicacoes?tipo=artigo` | só artigos; `count` = total do banco | idêntico | `test_filtro_por_campo` | Aprovado |
| F02 | Busca textual | `GET /api/v1/membros?search=DAUSTER` | 1 resultado, sem diferenciar maiúsculas | idêntico | `test_busca_textual_sem_diferenciar_maiusculas` | Aprovado |
| F03 | Busca em listas relacionadas | `GET /api/v1/publicacoes?search=<nome de autor>` | publicações daquele autor | idêntico | `test_busca_em_participantes_e_autores` | Aprovado |
| F04 | Curinga tratado como texto | `GET /api/v1/projetos?search=%` | 0 resultados (o `%` não vira "qualquer coisa") | idêntico | `test_busca_trata_curingas_como_texto` | Aprovado |
| F05 | Ordenação crescente e decrescente | `GET /api/v1/publicacoes?ordering=ano` e `?ordering=-ano` | anos em ordem crescente / decrescente | idêntico | `test_ordenacao_crescente_e_decrescente` | Aprovado |
| F06 | Ordenação por texto | `GET /api/v1/projetos?ordering=titulo` | títulos em ordem alfabética | idêntico | `test_ordenacao_por_texto` | Aprovado |
| F07 | Ordenação inválida | `GET /api/v1/projetos?ordering=senha` | 422 listando os campos permitidos | idêntico | `test_ordenacao_invalida` | Aprovado |
| F08 | Filtros combinados | `GET /api/v1/projetos?status=em_andamento&modalidade=pibic&ordering=-ano_inicio` | todos em andamento e PIBIC | idêntico | `test_filtros_combinados` | Aprovado |
| F09 | Intervalo | `GET /api/v1/publicacoes?ano_min=2019&ano_max=2021` | só anos de 2019 a 2021 | idêntico | `test_filtro_por_intervalo_de_anos` | Aprovado |
| F10 | Sem resultados | `GET /api/v1/projetos?search=xyzinexistente` | 200, `count: 0`, `results: []`, `next: null` | idêntico | `test_consulta_sem_resultados` | Aprovado |
| F11 | Tag e categoria | `GET /api/v1/membros?tag=<TAG>` e `?categoria=professores` | só membros com a tag / da categoria | idêntico | `test_filtro_por_tag_e_categoria` | Aprovado |

## 6. Paginação (seção 3.5)

| ID | Finalidade | Método e endpoint | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|
| P01 | Quantidade por página e metadados | `GET /api/v1/membros?page_size=5` | 5 itens, `count` = total, `page: 1`, `previous: null`, `next` com `page=2&page_size=5` em HTTPS, `total_pages` correto | idêntico | `test_paginacao` | Aprovado |
| P02 | Navegação | `GET` no endereço de `next` | `previous` preenchido; nenhum item repetido entre as páginas | idêntico | `test_paginacao` | Aprovado |
| P03 | Última página e página inexistente | `GET /api/v1/projetos?page_size=4&page=<última>` e `?page=999` | última com `next: null` e o restante dos itens; página 999 → 404 | idêntico | `test_ultima_pagina_e_pagina_inexistente` | Aprovado |
| P04 | Limites | `?page_size=101` e `?page=0` | 422 | 422 | `test_tamanho_de_pagina_fora_do_limite` | Aprovado |

## 7. Segurança e configuração de produção

| ID | Finalidade | Verificação | Resultado esperado | Resultado obtido | Evidência | Situação |
|---|---|---|---|---|---|---|
| S01 | Cabeçalhos de segurança | `GET /api/v1/projetos` | HSTS, `nosniff`, `X-Frame-Options: DENY`, CSP | presentes | `test_cabecalhos_de_seguranca` | Aprovado |
| S02 | Sem cache de dados privados | `GET /api/v1/mensagens` (editor) | `Cache-Control: no-store` | idêntico | `test_resposta_autenticada_nao_fica_em_cache` | Aprovado |
| S03 | `ALLOWED_HOSTS` | requisição com `Host: site-falso.com` | 400 | 400 | `test_host_nao_permitido_e_recusado` | Aprovado |
| S04 | HTTPS obrigatório | `GET http://.../api/v1/projetos?page=2` | 308 para o mesmo endereço em `https://` | idêntico | `test_http_redireciona_para_https` | Aprovado |
| S05 | Produção exige segredos | `criar_app()` sem `SECRET_KEY` forte ou sem `ALLOWED_HOSTS` | a aplicação não sobe | `RuntimeError` | `test_producao_exige_segredos` | Aprovado |
| S06 | `DEBUG` desligado | rota que lança exceção com "senha", tabela e caminho na mensagem | 500 com mensagem genérica, sem nenhum detalhe | idêntico | `test_erro_interno_nao_expoe_detalhes` | Aprovado |
| S07 | Erros HTTP em JSON | rota inexistente; `PUT /projetos` | 404 JSON; 405 com `Allow` | idêntico | `test_erros_http_em_json` | Aprovado |
| S08 | Banco não exposto | violação de restrição `CHECK` | mensagem genérica, sem nome de tabela ou coluna | idêntico | `test_violacao_de_restricao_nao_expoe_o_banco` | Aprovado |
| S09 | Comunicação com o banco | `GET /api/v1/saude` | `{"status": "ok", "banco_de_dados": "ok"}` | idêntico | `test_saude_confirma_o_banco` | Aprovado |
| S10 | Documentação publicada | `GET /api/docs`, `/api/openapi.yaml`, `/` | 200 (Swagger), 200 (YAML), `/` redireciona para a documentação | idêntico | `test_documentacao_publicada` | Aprovado |
| S11 | Documentação completa e válida | validação OpenAPI + comparação com as rotas do Flask | especificação válida; toda rota documentada e nada documentado que não exista | idêntico | `test_especificacao_openapi_valida_e_completa` | Aprovado |
| S12 | Domínios da Vercel | `criar_app()` com `VERCEL_PROJECT_PRODUCTION_URL` | domínio incluído em `ALLOWED_HOSTS` | idêntico | `test_dominios_da_vercel_entram_em_allowed_hosts` | Aprovado |
| S13 | Bloqueio volta a funcionar | 3 tentativas → bloqueio; bloqueio vence; mais 3 tentativas | a chave é bloqueada de novo | idêntico | `test_bloqueio_vencido_pode_voltar_a_bloquear` | Aprovado (após correção F1) |

## 8. Ambiente hospedado (seção 3.6)

URL: <https://gptcode-api.vercel.app> (função na Vercel + PostgreSQL no Neon, AWS sa-east-1 São Paulo).
Executado em 27/11/2026 com `python scripts/testar_producao.py https://gptcode-api.vercel.app`, que faz
requisições reais pela internet. A tabela completa, com a resposta e o tempo de cada requisição, está em
[evidencias/producao-2026-11-27-1459.md](evidencias/producao-2026-11-27-1459.md). Depois houve um novo deploy
(commit `aa9bd9f`) e o script foi executado de novo às 15:05
([evidencias/producao-2026-11-27-1505.md](evidencias/producao-2026-11-27-1505.md)), com todos os testes aprovados.

| ID | Finalidade | Requisição | Resultado esperado | Resultado obtido | Situação |
|---|---|---|---|---|---|
| H01 | Documentação publicada | `GET /api/docs` | 200 com o Swagger | 200, página do Swagger | Aprovado |
| H02 | Especificação acessível | `GET /api/openapi.yaml` | 200 | 200, `openapi: 3.0.3` | Aprovado |
| H03 | HTTPS com HSTS | cabeçalho `Strict-Transport-Security` | presente | `max-age=31536000; includeSubDomains` | Aprovado |
| H04 | API ↔ banco | `GET /api/v1/saude` | `banco_de_dados: ok` | `{"status": "ok", "banco_de_dados": "ok"}` | Aprovado |
| H05 | Listagem pública paginada | `GET /api/v1/projetos?page_size=3` | 200 com `count`, `next`, `results` | 200, `count=9`, 3 itens | Aprovado |
| H06 | Registro inexistente | `GET /api/v1/projetos/999999` | 404 | 404, "Projeto não encontrado." | Aprovado |
| H07 | `DEBUG` desligado | `GET /api/v1/rota-que-nao-existe` | 404 JSON sem detalhes | 404, `{"erro": "Recurso não encontrado."}` | Aprovado |
| H08 | Sem autenticação | `POST /api/v1/categorias` sem token | 401 | 401, "Autenticação necessária..." | Aprovado |
| H09 | Credenciais inválidas | `POST /api/v1/auth/login` com senha errada | 401 | 401, "E-mail ou senha incorretos." | Aprovado |
| H10 | Credenciais válidas | `POST /api/v1/auth/login` | 200 com token | 200, token recebido | Aprovado |
| H11 | Criar (POST) | `POST /api/v1/categorias` | 201 com `Location` | 201, `Location: /api/v1/categorias/5` | Aprovado |
| H12 | Consultar o criado | `GET /api/v1/categorias/5` | 200 com o mesmo título | 200 | Aprovado |
| H13 | Atualização parcial | `PATCH /api/v1/categorias/5` | 200, `ordem_exibicao=99` | 200, `ordem_exibicao=99` | Aprovado |
| H14 | Atualização completa | `PUT /api/v1/categorias/5` | 200 com o novo título | 200 | Aprovado |
| H15 | Duplicidade | `POST /api/v1/categorias` (mesmo título) | 409 | 409, "Já existe uma categoria com este título." | Aprovado |
| H16 | Validação | `POST /api/v1/projetos` inválido | 422 com `campos` | 422, erros em `titulo` e `modalidade` | Aprovado |
| H17 | Editor excluindo | `DELETE /api/v1/categorias/5` como editor | 403 | 403, "Apenas administradores..." | Aprovado |
| H18 | Editor em `/usuarios` | `GET /api/v1/usuarios` como editor | 403 | 403 | Aprovado |
| H19 | Conta desativada | `GET /auth/me` com o token do editor desativado | 401 | 401, "Token revogado ou conta desativada." | Aprovado |
| H20 | Excluir como admin | `DELETE /api/v1/categorias/5` | 204 | 204, sem corpo | Aprovado |
| H21 | Excluído não existe | `GET /api/v1/categorias/5` | 404 | 404, "Categoria não encontrada." | Aprovado |
| P01 | Persistência | contato "Teste de persistência" criado na execução anterior | continua no banco após novo deploy | 200, contato encontrado na execução de 15:05, após o novo deploy | Aprovado |

**Resultado: 22 de 22 aprovados.**

Verificação da configuração com os valores reais de produção (`flask --app app verificar-deploy`): **10 de 10
itens OK** ([evidencias/verificar-deploy-producao.txt](evidencias/verificar-deploy-producao.txt)).

## 9. Falhas identificadas e correções

| # | Falha | Como foi descoberta | Correção |
|---|---|---|---|
| F1 | **Bloqueio que não voltava** (herdada do PI III): depois que um bloqueio de login/contato vencia, o contador recomeçava em 1 a cada tentativa e a chave nunca mais era bloqueada. | Revisão do código ao portar `reservar_tentativa` para o PostgreSQL. | Uma janela nova limpa o bloqueio vencido (`gptcode/repositorio.py`). Teste S13. |
| F2 | **PATCH recriava as listas**: um `PATCH` que não enviava `participantes`, `autores` ou `tags` apagava e recriava esses vínculos, mudando os ids dos participantes. | Teste C05 falhou na primeira execução. | As listas só são regravadas no `PUT` ou quando vêm no corpo do `PATCH`. |
| F3 | **SQLite perderia os dados na Vercel**: funções serverless não têm disco persistente. | Análise da hospedagem. | Banco portado para PostgreSQL (Neon). O limite de tentativas também passou para o banco, já que as instâncias não compartilham memória. |
| F4 | **Um único token compartilhado** (`API_TOKEN`) no PI III: não dava para testar credenciais inválidas, perfis nem revogar o acesso de uma pessoa. | Requisitos de autenticação do enunciado. | Login por usuário com JWT, perfis `admin`/`editor` e revogação no logout ou na desativação. |
| F5 | **Documentação quebrada**: descrições com vírgula dentro de `{...}` no YAML viravam campos soltos, e uma resposta reaproveitada usava `$ref` onde o OpenAPI não permite. | Teste S11 (validação da especificação). | Descrições entre aspas e respostas reaproveitadas com âncoras YAML. |
| F6 | **Teste com dado inexistente**: o teste de intervalo de anos usava 2024 a 2025, mas a semente só tem publicações até 2023. | Teste F09 falhou. | Teste ajustado para 2019 a 2021 (não era falha da API). |
| F7 | **API não subia na Vercel** (`FUNCTION_INVOCATION_FAILED` em todas as rotas). O log mostrava `RuntimeError: Defina SECRET_KEY...`: o valor da variável ficou vazio ao colar o `.env` inteiro no painel. | Primeiro acesso à URL pública e log da função na Vercel. | Valores de `SECRET_KEY` e `DATABASE_URL` cadastrados de novo, um a um, e novo deploy. A falha mostra que a proteção funciona: sem chave forte, a API se recusa a subir em produção. |
| F8 | **Primeira execução online parou no H10** (9 de 10): a senha do administrador foi digitada diferente da cadastrada. As 2 tentativas erradas foram contadas pelo limite de login. | `scripts/testar_producao.py` ([evidencias/producao-2026-11-27-1456.md](evidencias/producao-2026-11-27-1456.md)). | Senha do administrador redefinida com `criar-admin`; nova execução com 21 de 22 aprovados. Não era falha da API. |
| F9 | **Exemplos errados no Swagger**: o exemplo de usuário mostrava `perfil: admin` com `perfil_rotulo: Editor`, e o cabeçalho `Location` de qualquer recurso tinha como exemplo `/api/v1/projetos/10`. Além disso, os acentos chegavam escapados (`não`) ao abrir a API no navegador. | Revisão das capturas de tela (seção 10). | Exemplos corrigidos em `docs/openapi.yaml` e respostas JSON com UTF-8 direto (`ensure_ascii = False`). As capturas 10.4 e 10.9 são anteriores à correção. |

## 10. Capturas de tela

Capturas feitas em 27/11/2026 no Swagger UI publicado em <https://gptcode-api.vercel.app/api/docs>. A conta usada
nas capturas (`teste@gmail.com`) foi criada só para elas e desativada em seguida, o que revoga o token que aparece
nas imagens.

### 10.1 Documentação publicada com HTTPS

![Swagger UI na URL pública, com HTTPS](evidencias/prints/01-swagger-https.png)

### 10.2 Login com credenciais válidas (200 + token JWT) (teste H10)

![POST /auth/login com resposta 200 e access_token](evidencias/prints/02-login-200.png)

### 10.3 Token cadastrado no botão Authorize

![Janela Available authorizations com o token autorizado](evidencias/prints/03a-authorize.png)

### 10.4 Requisição autenticada (200) e cabeçalhos de segurança

`GET /auth/me` com `Authorization: Bearer <token>`: a API reconhece a conta e o perfil `admin`. Nos cabeçalhos da
resposta aparecem `strict-transport-security`, `content-security-policy`, `x-frame-options: DENY`,
`x-content-type-options: nosniff` e `cache-control: no-store`.

![GET /auth/me com resposta 200 e cabeçalhos de segurança](evidencias/prints/03b-auth-me-200.png)

### 10.5 Criar registro (201 + Location) (teste H11)

![POST /categorias com resposta 201 e cabeçalho location](evidencias/prints/04-post-categoria-201.png)

### 10.6 Duplicidade recusada (409) (teste H15)

O mesmo título enviado duas vezes: a segunda requisição recebe 409 com a mensagem por campo, sem expor o banco.

![POST /categorias repetido com resposta 409](evidencias/prints/05-post-duplicado-409.png)

### 10.7 Credenciais inválidas (401) (teste H09)

![POST /auth/login com senha errada e resposta 401](evidencias/prints/06-login-invalido-401.png)

### 10.8 Escrita sem token (401) (teste H08)

Depois do *Logout* no Swagger, a requisição sai sem `Authorization` e é recusada; a resposta traz
`www-authenticate: Bearer`.

![POST /categorias sem token com resposta 401](evidencias/prints/07-sem-token-401.png)

### 10.9 Erro sem detalhes internos (`DEBUG` desligado) (teste H07)

Rota inexistente aberta direto no navegador: só o JSON genérico, sem página de depuração nem pilha de erro.
(`\u00e3` é o "ã" escapado no JSON.)

![GET /api/v1/rota-inexistente com o JSON de 404](evidencias/prints/08-erro-sem-detalhes-404.png)

### 10.10 Variáveis de ambiente na Vercel

`SECRET_KEY`, `DATABASE_URL` e `CORS_ORIGINS` ficam só no painel da Vercel, como segredos (o valor não pode ser
lido depois de salvo). Nenhuma delas está no repositório.

![Variáveis de ambiente da Vercel com valores ocultos](evidencias/prints/09-vercel-variaveis.jpg)

### 10.11 Deploys em produção na Vercel

Cada `git push` na branch `main` gera um deploy de produção (commits `88b39cc`, `aa9bd9f` e `274c583`); os dois
*Redeploy* são da correção da falha F7.

![Lista de deploys da Vercel com status Ready](evidencias/prints/10-vercel-deployments.png)

### 10.12 Banco de dados no Neon (São Paulo)

![Projeto gptcode-api no Neon, região AWS South America East 1](evidencias/prints/11-neon-sao-paulo.png)

### 10.13 Testes no terminal

Final da execução de `scripts/testar_producao.py` contra a URL pública (**22/22 aprovados**) e de
`python -m pytest` (**86 passed**).

![Terminal com 22/22 aprovados e 86 passed](evidencias/prints/12-terminal-testes.png)
