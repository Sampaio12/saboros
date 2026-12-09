from __future__ import annotations

import os
import unittest
import uuid


class TestPostgresRLSIntegration(unittest.TestCase):
    """Testa o PostgreSQL real usando conexão autenticada como app_role."""

    @classmethod
    def setUpClass(cls):
        admin_dsn = os.environ.get("DATABASE_URL")
        app_dsn = os.environ.get("APP_ROLE_DATABASE_URL")
        if not admin_dsn or not app_dsn:
            raise unittest.SkipTest(
                "Configure DATABASE_URL (admin de teste) e APP_ROLE_DATABASE_URL (app_role)."
            )
        try:
            import psycopg
        except ImportError as exc:
            raise unittest.SkipTest("Instale psycopg[binary].") from exc
        cls.psycopg = psycopg
        cls.admin = psycopg.connect(admin_dsn)
        cls.app = psycopg.connect(app_dsn)
        cls.tenant_a = uuid.uuid4()
        cls.tenant_b = uuid.uuid4()
        cls.comandas_a = [uuid.uuid4() for _ in range(3)]
        cls.comandas_b = [uuid.uuid4() for _ in range(2)]

        # Seed administrativo: cada tenant é criado dentro do próprio contexto
        # transaction-local. Os IDs são aleatórios para permitir CI repetível.
        for tenant, ids, nome in (
            (cls.tenant_a, cls.comandas_a, "RLS Tenant A"),
            (cls.tenant_b, cls.comandas_b, "RLS Tenant B"),
        ):
            with cls.admin.transaction():
                cls.admin.execute(
                    "SELECT set_config('app.restaurante_id', %s, true)", (str(tenant),)
                )
                cls.admin.execute(
                    "INSERT INTO restaurantes(id,nome) VALUES(%s,%s)",
                    (tenant, nome),
                )
                for comanda_id in ids:
                    cls.admin.execute(
                        "INSERT INTO comandas(id,restaurante_id,status) VALUES(%s,%s,'aberta')",
                        (comanda_id, tenant),
                    )

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "app"):
            cls.app.close()
        if hasattr(cls, "admin"):
            cls.admin.close()

    def test_connection_is_app_role(self):
        with self.app.transaction():
            row = self.app.execute("SELECT current_user").fetchone()
            self.assertEqual(row[0], "app_role")

    def test_tenant_a_sees_exactly_three_and_not_b(self):
        with self.app.transaction():
            self.app.execute(f"SET LOCAL app.restaurante_id = '{self.tenant_a}'")
            self.assertEqual(
                self.app.execute("SELECT count(*) FROM comandas").fetchone()[0], 3
            )
            self.assertEqual(
                self.app.execute(
                    "SELECT count(*) FROM comandas WHERE id = %s",
                    (self.comandas_b[0],),
                ).fetchone()[0],
                0,
            )

    def test_same_connection_new_transaction_sees_tenant_b_only(self):
        # A transação anterior terminou. SET LOCAL não pode vazar pelo pool.
        with self.app.transaction():
            self.app.execute(f"SET LOCAL app.restaurante_id = '{self.tenant_b}'")
            self.assertEqual(
                self.app.execute("SELECT count(*) FROM comandas").fetchone()[0], 2
            )
            self.assertEqual(
                self.app.execute(
                    "SELECT count(*) FROM comandas WHERE id = %s",
                    (self.comandas_a[0],),
                ).fetchone()[0],
                0,
            )

    def test_missing_tenant_context_fails_closed(self):
        with self.app.transaction():
            self.assertIsNone(
                self.app.execute(
                    "SELECT NULLIF(current_setting('app.restaurante_id',true),'')"
                ).fetchone()[0]
            )
            self.assertEqual(
                self.app.execute("SELECT count(*) FROM comandas").fetchone()[0], 0
            )

    def test_audit_is_insert_only_for_app_role(self):
        audit_id = None
        with self.app.transaction():
            self.app.execute(f"SET LOCAL app.restaurante_id = '{self.tenant_a}'")
            audit_id = self.app.execute(
                "INSERT INTO auditoria(restaurante_id,acao,entidade) "
                "VALUES(%s,'rls_test','teste') RETURNING id",
                (self.tenant_a,),
            ).fetchone()[0]
        with self.app.transaction():
            self.app.execute(f"SET LOCAL app.restaurante_id = '{self.tenant_a}'")
            with self.app.transaction():
                with self.assertRaises(self.psycopg.errors.InsufficientPrivilege):
                    self.app.execute(
                        "UPDATE auditoria SET acao='alterada' WHERE id=%s", (audit_id,)
                    )
        with self.app.transaction():
            self.app.execute(f"SET LOCAL app.restaurante_id = '{self.tenant_a}'")
            with self.app.transaction():
                with self.assertRaises(self.psycopg.errors.InsufficientPrivilege):
                    self.app.execute("DELETE FROM auditoria WHERE id=%s", (audit_id,))


if __name__ == "__main__":
    unittest.main()
