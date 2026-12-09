import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "migrations" / "001_schema_inicial.sql"
MIGRATOR = ROOT / "scripts" / "migrar_sqlite_para_postgres.py"


class TestPostgresPhase1(unittest.TestCase):
    def test_schema_has_rls_and_tenant_constraints(self):
        sql = SCHEMA.read_text(encoding="utf-8")
        for table in (
            "restaurantes", "usuarios", "mesas", "produtos", "comandas",
            "itens_comanda", "auditoria", "operacoes_offline",
        ):
            self.assertIn(f"CREATE TABLE {table}", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("FORCE ROW LEVEL SECURITY", sql)
        self.assertIn("current_setting('app.restaurante_id',true)", sql)
        self.assertIn("WITH CHECK(restaurante_id=app_restaurante_uuid())", sql)
        self.assertIn("REVOKE UPDATE,DELETE,TRUNCATE ON auditoria", sql)
        self.assertIn("preco_centavos BIGINT", sql)
        self.assertIn("preco_unitario_centavos BIGINT", sql)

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
            conn.execute("CREATE TABLE pagamentos(id INTEGER PRIMARY KEY, valor REAL)")
            conn.execute("INSERT INTO pagamentos VALUES(1, 10.0)")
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
