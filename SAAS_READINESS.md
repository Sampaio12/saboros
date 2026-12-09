# SaborOS — plano de evolução SaaS e critérios de produção

A interface comercial é estática. Ela não implementa cadastro, cobrança ou provisionamento de contas.

## Estado verificado nesta branch

- Painel web em GET /painel, landing page em / e resumo operacional em GET /dashboard.
- API baseada em http.server, bind em 127.0.0.1, limite de 1 MiB por corpo e limite de 500 operações por lote de sincronização.
- Validação de Host/Origin loopback contra DNS rebinding e requisições cross-site de navegador; isso é defesa adicional, não autenticação.
- Parser rejeita Content-Type incorreto, Content-Length inválido/ausente, corpo incompleto, chaves JSON duplicadas e constantes JSON não padronizadas.
- Respostas incluem CSP, nosniff, anti-frame, Referrer-Policy, Permissions-Policy e Cache-Control no-store.
- Requisições HTTP são serializadas por RLock ao redor da conexão SQLite compartilhada.
- SQLite em WAL, synchronous=FULL, busy_timeout de 30 segundos e snapshot de backup pela API online do SQLite.
- PostgreSQL não foi integrado; SQLite continua sendo o banco ativo.
- Não há autenticação server-side, RBAC, tenant isolation, onboarding persistente, billing, TLS de implantação ou trilha de auditoria HTTP.

## Arquitetura-alvo

1. **API e validação:** migrar para ASGI tipada, contratos OpenAPI versionados em /api/v1, validação de entrada e erros padronizados.
2. **Identidade:** contas individuais, Argon2id, sessões rotativas em cookies HttpOnly/Secure/SameSite, CSRF, recuperação segura e MFA para administradores.
3. **Autorização:** RBAC server-side (proprietário, gerente, caixa, garçom, cozinha), negação por padrão e testes negativos em todas as rotas.
4. **Multi-tenant:** tenant_id obrigatório em todas as tabelas de domínio; resolução do tenant da sessão autenticada, nunca de campo livre enviado pelo cliente; índices/chaves compostos e testes de isolamento cruzado.
5. **Banco:** PostgreSQL como fonte de verdade; migrações versionadas, pool, transações para operação + idempotência, backups e restore ensaiado.
6. **Integração ServeJá:** tokens de dispositivo de curta duração, identidade de funcionário verificada no servidor, idempotência persistente e reconciliação da fila offline.
7. **Operação:** TLS, rate limiting, CORS restritivo, logs estruturados sem dados sensíveis, auditoria, health/readiness, métricas, alertas e retenção.
8. **SaaS:** onboarding de restaurante, convites, configuração, planos e cobrança via provedor; webhooks assinados/idempotentes; suspensão e cancelamento seguros.
9. **Qualidade:** testes E2E, concorrência, falhas de rede, crash/restart, migração/restore, análise de dependências e SAST.

## Critérios de liberação

- [ ] PostgreSQL integrado e migrações reproduzíveis em ambiente limpo.
- [ ] Migração SQLite com prévia, contagem/reconciliação, backup, idempotência e rollback testado.
- [ ] Autenticação e RBAC em todas as rotas, inclusive sincronização.
- [ ] Isolamento entre dois restaurantes demonstrado por testes automatizados.
- [ ] TLS, rate limiting, CORS, CSRF quando aplicável e gestão de segredos.
- [ ] Backup/restore testado e RPO/RTO documentados.
- [ ] Testes E2E ServeJá → SaborOS e concorrência aprovados.
- [ ] Revisão independente de segurança e plano de resposta a incidentes.

## Regra operacional

Até todos os critérios obrigatórios serem aprovados, o produto permanece em desenvolvimento/demonstração local. Não inserir dados reais de clientes nem expor a API publicamente.

## Interface e ativos visuais

- Landing page com ilustração original de prato e identidade SVG própria.
- Rota `GET /assets/{nome}.svg` serve somente nomes SVG validados dentro de `site/assets`; caminhos com separadores ou nomes fora da lista sintática são recusados.
- O painel e os números ilustrativos da landing não são dados de clientes nem métricas comerciais reais.
