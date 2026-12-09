# SaborOS — plano de evolução SaaS e critérios de produção

Este documento diferencia a experiência demonstrativa já existente de uma plataforma SaaS segura. A interface de marketing em `site/index.html` é estática e não representa cadastro, cobrança ou provisionamento automático.

## Estado verificado nesta branch

- Painel web servido por `GET /painel` e dados agregados por `GET /dashboard`.
- API HTTP baseada em `http.server`, com validação básica de Content-Type, Content-Length e limite de corpo.
- Bind local em `127.0.0.1` por padrão.
- Persistência de negócio ainda baseada no núcleo atual; PostgreSQL não foi integrado nesta entrega.
- A API ainda não possui autenticação server-side nem RBAC; não expor em rede não confiável.
- Não há isolamento multi-tenant, cobrança SaaS, onboarding persistente ou gestão de assinaturas.
- A interface do garçom continua com login demonstrativo; não considerar identidade verificada.

## Arquitetura-alvo (não declarar concluída antes dos testes)

1. **API e validação:** migrar a camada HTTP para uma aplicação ASGI tipada, contratos OpenAPI versionados em `/api/v1`, validação de entrada e erros padronizados.
2. **Identidade:** contas individuais, Argon2id para senhas, sessões rotativas em cookies HttpOnly/Secure/SameSite, proteção CSRF, recuperação segura e MFA para administradores.
3. **Autorização:** RBAC no servidor (proprietário, gerente, caixa, garçom, cozinha), negação por padrão e testes negativos em todas as rotas de escrita.
4. **Multi-tenant:** tenant_id obrigatório em todas as tabelas de domínio; resolução do tenant a partir da sessão autenticada, nunca de um campo livre enviado pelo cliente; chaves e índices compostos; testes de isolamento cruzado.
5. **Banco:** PostgreSQL como fonte de verdade; migrações versionadas e revisadas; pool de conexões; transações para operação + idempotência; backups criptografados e ensaio de restauração.
6. **Integração ServeJá:** tokens de dispositivo de curta duração, identidade de funcionário no servidor, idempotência persistente e reconciliação segura da fila offline.
7. **Operação:** TLS por proxy reverso, rate limiting, limites de payload, logs estruturados sem dados sensíveis, auditoria, health/readiness, métricas, alertas e política de retenção.
8. **SaaS:** onboarding de restaurante, convite de equipe, configuração, planos e cobrança via provedor; webhooks assinados e idempotentes; suspensão e cancelamento sem perda indevida de dados.
9. **Qualidade:** testes de integração e E2E, concorrência, falhas de rede, crash/restart, migração e restore; análise de dependências e SAST.

## Critérios de liberação

- [ ] PostgreSQL integrado e migrações reproduzíveis em ambiente limpo.
- [ ] Migração SQLite com prévia, contagem/reconciliação, backup, execução idempotente e rollback testado.
- [ ] Autenticação e RBAC aplicados em todas as rotas, incluindo sincronização.
- [ ] Isolamento entre dois restaurantes demonstrado por testes automatizados.
- [ ] TLS, rate limiting, CORS restritivo, CSRF quando aplicável e segredos fora do repositório.
- [ ] Backup/restore testado e RPO/RTO documentados.
- [ ] Testes E2E ServeJá → SaborOS e concorrência aprovados.
- [ ] Revisão independente de segurança e plano de resposta a incidentes.

## Regra operacional

Até que todos os critérios obrigatórios sejam aprovados, o produto permanece em desenvolvimento/demonstração local. Não utilizar dados reais de clientes nem expor a API publicamente.