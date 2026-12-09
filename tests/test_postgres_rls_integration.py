import os
import unittest
import uuid


class TestPostgresRLSIntegration(unittest.TestCase):
    """Executed in CI against PostgreSQL 16; skipped in a plain SQLite-only run."""

    @classmethod
    def setUpClass(cls):
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            raise unittest.SkipTest("DATABASE_URL não configurada; teste PostgreSQL real é executado no CI")
        try:
            import psycopg
        except ImportError as exc:
            raise unittest.SkipTest("psycopg não instalado") from exc
        cls.psycopg = psycopg
        cls.conn = psycopg.connect(dsn)
        with cls.conn.transaction():
            cls.conn.execute("""
                DO $$ BEGIN
                  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='saboros_runtime_test') THEN
                    CREATE ROLE saboros_runtime_test NOLOGIN NOSUPERUSER NOBYPASSRLS;
                  END IF;
                END $$
            """)
            cls.conn.execute("GRANT USAGE ON SCHEMA public TO saboros_runtime_test")
            cls.conn.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO saboros_runtime_test")
            cls.conn.execute("REVOKE UPDATE,DELETE,TRUNCATE ON auditoria FROM saboros_runtime_test")
            cls.conn.execute("GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO saboros_runtime_test")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "conn"):
            cls.conn.close()

    def test_tenant_isolation_and_write_check(self):
        tenant_a, tenant_b = str(uuid.uuid4()), str(uuid.uuid4())
        product_a, product_b = str(uuid.uuid4()), str(uuid.uuid4())
        with self.conn.transaction():
            self.conn.execute("INSERT INTO restaurantes(id,nome) VALUES(%s,'Tenant A'),(%s,'Tenant B')", (tenant_a, tenant_b))
            self.conn.execute(
                "INSERT INTO produtos(id,restaurante_id,nome,preco_centavos) VALUES(%s,%s,'Produto A',100),(%s,%s,'Produto B',200)",
                (product_a, tenant_a, product_b, tenant_b),
            )
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE saboros_runtime_test")
            self.conn.execute("SELECT set_config('app.restaurante_id',%s,true)", (tenant_a,))
            self.assertEqual(self.conn.execute("SELECT count(*) FROM restaurantes").fetchone()[0], 1)
            self.assertEqual(self.conn.execute("SELECT count(*) FROM produtos").fetchone()[0], 1)
            self.assertEqual(self.conn.execute("SELECT nome FROM produtos").fetchone()[0], "Produto A")
            with self.assertRaises(self.psycopg.errors.InsufficientPrivilege):
                with self.conn.transaction():
                    self.conn.execute(
                        "INSERT INTO produtos(restaurante_id,nome,preco_centavos) VALUES(%s,'Invasao',1)",
                        (tenant_b,),
                    )

    def test_audit_is_append_only_for_runtime_role(self):
        tenant = str(uuid.uuid4())
        with self.conn.transaction():
            self.conn.execute("INSERT INTO restaurantes(id,nome) VALUES(%s,'Audit tenant')", (tenant,))
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE saboros_runtime_test")
            self.conn.execute("SELECT set_config('app.restaurante_id',%s,true)", (tenant,))
            row = self.conn.execute(
                "INSERT INTO auditoria(restaurante_id,acao,entidade) VALUES(%s,'teste','teste') RETURNING id",
                (tenant,),
            ).fetchone()
            with self.assertRaises(self.psycopg.errors.InsufficientPrivilege):
                with self.conn.transaction():
                    self.conn.execute("UPDATE auditoria SET acao='alterada' WHERE id=%s", (row[0],))


if __name__ == "__main__":
    unittest.main()
