# Fase 1 — PostgreSQL e isolamento multi-tenant

## Estado
Esta entrega cria o schema PostgreSQL e utilitários operacionais sem trocar o
backend ativo. A API SaborOS ainda usa SQLite; não aponte DATABASE_URL para ela.
O ServeJá ainda mantém a fila offline local.

## Contexto do tenant
Após autenticar a identidade no servidor, cada unidade de trabalho deve abrir
uma transação e executar SELECT set_config('app.restaurante_id', '<UUID>', true).
O UUID deve vir da identidade validada no servidor, nunca do cliente HTTP.
Use contexto transaction-local em toda conexão de pool. O papel runtime não
pode ser SUPERUSER, BYPASSRLS ou dono das tabelas. RLS não substitui autenticação.

## Schema
migrations/001_schema_inicial.sql cria restaurantes, usuários, mesas, produtos,
comandas, itens, auditoria append-only, operações offline e tabelas de caixa/
estoque complementares. Chaves estrangeiras compostas impedem referências
cruzadas entre restaurantes. Dinheiro é armazenado em centavos inteiros;
quantidades de estoque usam NUMERIC.

## Desenvolvimento
1. Copie .env.example para .env e substitua todos os placeholders.
2. docker compose up -d postgres
3. psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_schema_inicial.sql
Para staging: docker compose --profile staging up -d postgres-staging.
Aplique a migration explicitamente uma única vez após o healthcheck do banco.
Registre o SHA/checksum da migration aplicada; nunca reaplique manualmente sem
verificar o estado do schema. Nunca apague volumes para contornar falhas.

## Migração
scripts/migrar_sqlite_para_postgres.py abre SQLite em modo somente leitura,
usa dry-run por padrão e gera UUIDv5 estável para entidades antigas com ID
inteiro. UUIDs válidos de operações offline são preservados.
O importador atual cobre catálogo, mesas, comandas/itens e referências de
sincronização. Ele aborta se encontrar dados em caixa, pagamentos ou estoque,
pois esses mapeamentos ainda precisam ser concluídos. Não declare migração
integral enquanto houver tabelas não mapeadas.

## Backup e restauração
backup.sh requer pg_dump, gpg e AWS CLI configurado para storage S3 compatível.
Configure timer diário e lifecycle/retention de 30 dias no bucket. O script
cifra o dump e envia para storage externo. testar_restauracao.sh exige a chave
GPG privada no ambiente seguro e URL administrativa para banco temporário;
compare as estatísticas de tabelas com as contagens esperadas.

## Bloqueios de aceite
- Backend API PostgreSQL e pool por transação ainda não foram implementados.
- Importação de caixa, pagamentos e estoque legados ainda não está mapeada.
- Storage externo, cron/systemd, chave GPG e teste real de restauração dependem
  de infraestrutura do operador.
- Não há serviço API no Compose: iniciar api.py agora executaria SQLite legado.
- Testar RLS com role runtime não proprietária, sem BYPASSRLS, em dois tenants.

Esta é uma base versionada, não uma Fase 1 concluída para produção. Só marcar
concluída após aplicar em PostgreSQL real, testar isolamento RLS entre tenants,
terminar migração integral, executar backup/restore e validar CI.
