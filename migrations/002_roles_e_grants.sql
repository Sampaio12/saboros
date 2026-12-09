BEGIN;

-- app_role é a identidade de execução da aplicação. Não é dona das tabelas,
-- não é superuser e não pode ignorar políticas RLS. Defina a senha fora do
-- repositório após aplicar esta migration (ver docs/FASE_1_POSTGRESQL.md).
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_role') THEN
    CREATE ROLE app_role LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
END
$$;

ALTER ROLE app_role LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
DO $$ BEGIN
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO app_role', current_database());
END $$;
GRANT USAGE ON SCHEMA public TO app_role;

GRANT SELECT, INSERT, UPDATE, DELETE ON
  restaurantes, usuarios, mesas, categorias, produtos, comandas, itens_comanda,
  operacoes_offline, sessoes_caixa, pagamentos, movimentos_caixa,
  insumos, fichas_tecnicas, sync_refs
TO app_role;

-- Auditoria é leitura + inserção apenas. UPDATE/DELETE também são bloqueados
-- por trigger no schema inicial.
GRANT SELECT, INSERT ON auditoria TO app_role;
DROP POLICY IF EXISTS auditoria_insert_app_role ON auditoria;
CREATE POLICY auditoria_insert_app_role ON auditoria FOR INSERT TO app_role
  WITH CHECK (restaurante_id = app_restaurante_uuid());
REVOKE UPDATE, DELETE, TRUNCATE ON auditoria FROM app_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_role;

COMMIT;
