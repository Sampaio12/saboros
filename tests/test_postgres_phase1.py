import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "migrations" / "001_schema_inicial.sql"
ROLES = ROOT / "migrations" / "002_roles_e_grants.sql"
ID_MAP = ROOT / "migrations" / "003_id_map.sql"
MIGRATOR = ROOT / "scripts" / "migrar_sqlite_para_postgres.py"
BACKUP = ROOT / "scripts" / "backup.sh"
RESTORE = ROOT / "scripts" / "testar_restauracao.sh"


class TestPostgresPhase1(unittest.TestCase):
    def test_schema_has_rls_audit_and_tenant_indexes(self):
        sql = SCHEMA.read_text(encoding="utf-8")
        for table in (
            "restaurantes", "usuarios", "mesas", "categorias", "produtos",
            "comandas", "itens_comanda", "auditoria", "operacoes_offline",
            "sessoes_caixa", "pagamentos", "movimentos_caixa", "insumos",
            "fichas_tecnicas", "sync_refs",
        ):
            self.assertIn(f"CREATE TABLE {table}", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("FORCE ROW LEVEL SECURITY", sql)
        self.assertIn("current_setting('app.restaurante_id',true)", sql)
        self.assertIn("CREATE POLICY auditoria_select_tenant", sql)
        self.assertIn("REVOKE UPDATE,DELETE,TRUNCATE ON auditoria", sql)
        self.assertIn("CREATE TRIGGER auditoria_sem_update_delete", sql)
        self.assertIn("idx_comandas_rest_status", sql)
        self.assertIn("idx_itens_comanda_id", sql)
        self.assertIn("idx_operacoes_rest", sql)
        self.assertIn("preco_centavos BIGINT", sql)
        self.assertIn("preco_unitario_centavos BIGINT", sql)

    def test_runtime_role_is_not_owner_or_rls_bypass(self):
        sql = ROLES.read_text(encoding="utf-8")
        self.assertIn("CREATE ROLE app_role LOGIN", sql)
        self.assertIn("NOSUPERUSER", sql)
        self.assertIn("NOBYPASSRLS", sql)
        self.assertIn("NOCREATEDB", sql)
        self.assertIn("NOCREATEROLE", sql)
        self.assertIn("CREATE POLICY auditoria_insert_app_role ON auditoria FOR INSERT TO app_role", sql)
        self.assertIn("REVOKE UPDATE, DELETE, TRUNCATE ON auditoria FROM app_role", sql)

    def test_legacy_id_map_is_tenant_scoped_and_immutable(self):
        sql = ID_MAP.read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS _migracao_id_map", sql)
        self.assertIn("id_antigo BIGINT NOT NULL", sql)
        self.assertIn("id_novo UUID NOT NULL", sql)
        self.assertIn("PRIMARY KEY (restaurante_id, tabela, id_antigo)", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("impedir_mutacao_mapa_migracao", sql)

    def test_backup_and_restore_scripts_use_sha256(self):
        self.assertIn("sha256sum", BACKUP.read_text(encoding="utf-8"))
        self.assertIn("BACKUP_S3_URI", BACKUP.read_text(encoding="utf-8"))
        restore = RESTORE.read_text(encoding="utf-8")
        self.assertIn("sha256sum", restore)
        self.assertIn("SOURCE_DATABASE_URL", restore)
        self.assertIn("diff -u", restore)
        self.assertIn("pg_restore", restore)

    def test_migration_dry_run_does_not_write_and_is_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE categorias(id INTEGER PRIMARY KEY,nome TEXT)")
            conn.execute("INSERT INTO categorias VALUES(1,'Bebidas')")
            conn.commit()
            conn.close()
            result = subprocess.run(
                [sys.executable, str(MIGRATOR), "--sqlite", str(db),
                 "--restaurante-id", "11111111-1111-4111-8111-111111111111"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Dry-run", result.stdout)
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM categorias").fetchone()[0], 1)
            conn.close()

    def test_migration_aborts_when_populated_table_is_unmapped(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE pagamentos_antigos(id INTEGER PRIMARY KEY, valor REAL)")
            conn.execute("INSERT INTO pagamentos_antigos VALUES(1, 10.0)")
            conn.commit()
            conn.close()
            result = subprocess.run(
                [sys.executable, str(MIGRATOR), "--sqlite", str(db),
                 "--restaurante-id", "11111111-1111-4111-8111-111111111111"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("ABORTADO", result.stderr)


if __name__ == "__main__":
    unittest.main()
