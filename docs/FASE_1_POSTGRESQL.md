# Fase 1 — PostgreSQL, isolamento multi-tenant e migração

## Estado da entrega

Esta branch contém o schema inicial, papel de execução restrito, mapa reversível de IDs, importador SQLite, backup cifrado com SHA-256 e teste de restauração. A fase permanece em andamento até que os comandos locais e o teste real de RLS sejam executados e seus outputs revisados. O backend SaborOS ainda não foi migrado para PostgreSQL; não configure o backend atual para usar APP_DATABASE_URL.

## Arquivos

- migrations/001_schema_inicial.sql: tabelas, chaves compostas, índices, RLS.
- migrations/002_roles_e_grants.sql: role de runtime app_role e privilégios.
- migrations/003_id_map.sql: mapa reversível de IDs legados, com RLS.
- scripts/migrar_sqlite_para_postgres.py: importador transacional, dry-run padrão.
- scripts/backup.sh: pg_dump, SHA-256 do dump, GPG e upload S3.
- scripts/testar_restauracao.sh: descriptografia, checksum, restore e comparação.
- tests/test_postgres_rls_integration.py: teste usando conexão autenticada app_role.

## Papéis do banco

DATABASE_URL é administrativa e deve ser usada apenas para aplicar migrations, criar backups e operações controladas. Não use essa conexão no servidor web.

app_role é a role de execução. É criada com LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT e NOBYPASSRLS. Ela não é dona das tabelas. Depois de aplicar 002, defina uma senha forte fora do repositório:

    psql "$DATABASE_URL"
    \password app_role
    \q

A aplicação deverá usar APP_DATABASE_URL. O backend atual ainda não implementa pool/transações PostgreSQL; portanto esta variável é apenas configuração futura, não prova de integração concluída.

## Contexto RLS e pool de conexões

Depois de validar o JWT no servidor, a aplicação deve obter restaurante_id da identidade autenticada (nunca do body, query string ou header fornecido pelo cliente). Cada operação protegida precisa ocorrer dentro de uma transação:

    BEGIN;
    SET LOCAL app.restaurante_id = 'UUID_VALIDADO_NO_SERVIDOR';
    -- Todas as consultas e escritas desta requisição
    COMMIT;

Use SET LOCAL, nunca SET. SET LOCAL é transaction-scoped e é limpo ao COMMIT ou ROLLBACK, inclusive quando a conexão retorna ao pool. O PostgreSQL permite alterar SET LOCAL novamente dentro da mesma transação; por isso a aplicação deve impor uma única inicialização do contexto por requisição/transação e não reutilizar a transação para outro tenant. Não se deve escrever um teste esperando que o segundo SET LOCAL gere erro: essa não é a semântica do PostgreSQL.

A política sem contexto compara com NULL e não retorna linhas (fail-closed). RLS não substitui autenticação. A role runtime não pode ser superuser, BYPASSRLS ou proprietária das tabelas.

## Aplicar localmente

1. Instale Docker Engine/Compose, PostgreSQL client, GPG, AWS CLI e Python.
2. Copie o exemplo e substitua placeholders:

    cp .env.example .env
    chmod 600 .env
    nano .env

3. Suba PostgreSQL:

    docker compose up -d postgres
    docker compose ps

4. Carregue as variáveis e aplique as migrations exatamente nesta ordem:

    set -a
    source .env
    set +a
    psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_schema_inicial.sql
    psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/002_roles_e_grants.sql
    psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/003_id_map.sql

5. Defina a senha de app_role com \password app_role em uma sessão psql e configure APP_DATABASE_URL com essa senha. Não grave a senha no Git.
6. Para staging isolado: docker compose --profile staging up -d postgres-staging.

O volume de dados não deve ser apagado para contornar falhas. Migrations já aplicadas não devem ser reaplicadas sem verificar o estado do schema.

## Índices e EXPLAIN ANALYZE

Índices tenant-first incluídos:
- idx_comandas_rest_status (restaurante_id, status)
- idx_itens_comanda_id (comanda_id)
- idx_operacoes_rest (restaurante_id, processado_em)
- Índices adicionais para ordenação por restaurante e data.

Depois de inserir volume representativo de dados e executar ANALYZE, rode:

    EXPLAIN (ANALYZE, BUFFERS)
    SELECT id, status, aberta_em
    FROM comandas
    WHERE restaurante_id = 'UUID_DO_TENANT'
      AND status = 'aberta'
    ORDER BY aberta_em DESC
    LIMIT 50;

O resultado real depende da cardinalidade e estatísticas. Em tabela pequena o planner pode preferir Seq Scan; não declare uso de índice sem colar o plano real. Guarde o output no relatório de validação.

## Migração SQLite

Primeiro rode o dry-run (padrão):

    python scripts/migrar_sqlite_para_postgres.py --sqlite caminho/para/saboros.db --restaurante-id UUID_DO_RESTAURANTE

O script lê SQLite em modo read-only, aborta ao encontrar tabelas com dados sem mapeamento, converte IDs inteiros em UUIDv5 estáveis e registra a relação antigo/novo em _migracao_id_map. A importação é uma transação única e compara a contagem de linhas de cada tabela mapeada antes do COMMIT.

Somente depois de revisar o dry-run, faça backup do SQLite e execute:

    python scripts/migrar_sqlite_para_postgres.py --sqlite caminho/para/saboros.db --restaurante-id UUID_DO_RESTAURANTE --commit

O SQLite original não é apagado nem alterado. A migração deve ser feita com escritas paradas. Não execute duas importações para o mesmo tenant.

## Backup e restauração

O backup requer chave pública GPG disponível e AWS CLI configurada para o bucket S3/compatível. O script gera um dump custom, calcula SHA-256 do dump antes da cifra, cifra com GPG e envia o .dump.gpg e o .sha256 ao storage externo. Configure agendamento diário via cron/systemd e lifecycle/retention de 30 dias no bucket; o script aplica retenção local.

Para validar restauração, configure BACKUP_FILE, BACKUP_SHA256_FILE, RESTORE_ADMIN_URL e SOURCE_DATABASE_URL. Pare gravações no banco de origem desde o backup até o fim da comparação. O script restaura em banco temporário, confere SHA-256 e compara, tabela por tabela, contagem e hash dos registros JSON ordenados. O banco temporário é removido ao terminar.

A comparação contra a origem atual só é válida se ela não mudou desde o backup. Para produção, use uma janela de manutenção ou implemente manifesto de snapshot gerado a partir do mesmo snapshot exportado do pg_dump.

## Testes

O CI instala PostgreSQL 16, aplica as três migrations, configura uma senha temporária exclusiva de teste para app_role e executa pytest. Localmente:

    python -m pip install -r requirements-postgres.txt pytest
    pytest tests/test_postgres_phase1.py tests/test_postgres_rls_integration.py -v

O teste de RLS requer DATABASE_URL administrativa e APP_ROLE_DATABASE_URL apontando para uma conexão real autenticada como app_role. Sem essas variáveis o teste é explicitamente ignorado, não aprovado.

## Limites conhecidos

- A API atual ainda usa SQLite; não está integrada ao PostgreSQL.
- Autenticação JWT e middleware ainda não existem sobre app_role.
- O script de restauração exige origem sem alterações desde o backup para a comparação com o estado original.
- Storage S3, chave GPG, agendamento diário e teste real de restore dependem de configuração local do operador.
- A Fase 1 só será aceita após o usuário executar os comandos e compartilhar os outputs; o status de CI também deve corresponder ao último commit.

## Verificação de segredos

Execute gitleaks localmente antes de aprovar a fase:

    gitleaks detect --source . --no-git

O comando não foi executado neste ambiente; revise também manualmente os arquivos de configuração antes de publicar.
