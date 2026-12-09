# Migração do banco para PostgreSQL

## Decisão técnica

O banco de destino do SaborOS será **PostgreSQL**. Ele oferece controle de usuários e privilégios por objeto, concorrência multiusuário robusta, transações ACID, constraints, backups consistentes e conexões TLS. A segurança efetiva ainda depende de configuração: usuário da aplicação sem privilégios administrativos, senha fora do repositório, TLS para conexões remotas, criptografia do volume/backup, firewall e restauração testada.

SQLite não é considerado inseguro por si só; o problema neste projeto é a conexão compartilhada entre threads (check_same_thread=False), o uso de um único arquivo e a ausência de autenticação/isolamento operacional na API. PostgreSQL é a escolha adequada para o cenário multiusuário pretendido.

## Estado desta branch

**A migração ainda não foi ativada.** O código atual continua usando SQLite. Não configure a aplicação para apontar para PostgreSQL até que o adaptador, as migrações, a importação de dados e os testes de integração estejam concluídos. Esta separação evita uma falsa sensação de segurança e impede que uma configuração parcial torne o sistema indisponível.

## Requisitos para a implementação

1. Usar PostgreSQL suportado e um driver mantido (psycopg 3).
2. Criar schema versionado com ferramenta de migração (Alembic), sem CREATE TABLE implícito durante import.
3. Migrar IDs, chaves estrangeiras, índices, unicidade, valores monetários e timestamps explicitamente.
4. Usar NUMERIC(12,2) para valores monetários; não usar REAL/float para dinheiro.
5. Usar pool de conexões com uma conexão por unidade de trabalho/thread; nunca compartilhar uma conexão psycopg entre requisições.
6. Garantir transação atômica em fechar_comanda, baixa de estoque e sincronização idempotente. A gravação do UUID aplicado e os efeitos da operação precisam confirmar ou reverter juntos.
7. Adicionar constraints e índices para UUIDs, mesas, comandas abertas e consultas de relatórios.
8. Criar ferramenta de migração SQLite → PostgreSQL em modo somente leitura na origem, com contagem por tabela, validação de chaves estrangeiras e comparação de totais antes/depois.
9. Exigir backup verificado antes da migração, permitir ensaio em cópia e documentar rollback. Nunca apagar nem sobrescrever o banco SQLite original.
10. Testar PostgreSQL real em CI (serviço isolado), incluindo concorrência, falha no meio da transação, repetição de UUID, reinício e restauração.

## Configuração de produção esperada

- DATABASE_URL fornecida pelo ambiente de execução, nunca commitada.
- Papel PostgreSQL exclusivo para a aplicação, sem SUPERUSER, CREATEDB ou CREATEROLE.
- TLS com validação de certificado quando a conexão sair do host.
- Acesso de rede limitado por firewall e pg_hba.conf.
- Backups criptografados, retenção definida e teste periódico de restauração.
- Segredos rotacionáveis; não registrar URL, senha ou dados de pagamento nos logs.

## Critério de conclusão

A migração só estará concluída quando o SaborOS iniciar usando PostgreSQL por padrão, os dados de teste e de migração forem verificados, todos os testes existentes e novos passarem contra PostgreSQL, a API estiver autenticada e o procedimento de backup/restauração tiver sido executado com sucesso. Até lá, SQLite permanece apenas como backend legado de desenvolvimento.
