import unittest

from saboros.http_security import requisicao_local_valida


class RequisicaoLocalValidaTest(unittest.TestCase):
    def test_accepts_loopback_hosts(self):
        self.assertTrue(requisicao_local_valida("127.0.0.1:8765"))
        self.assertTrue(requisicao_local_valida("localhost:8765"))
        self.assertTrue(requisicao_local_valida("localhost"))

    def test_rejects_external_and_dns_rebinding_hosts(self):
        for host in ("example.com", "127.0.0.1.evil.test", "localhost.evil.test",
                     "user@localhost", "localhost/path", "localhost:99999", "", None):
            with self.subTest(host=host):
                self.assertFalse(requisicao_local_valida(host))

    def test_accepts_same_loopback_origin(self):
        self.assertTrue(requisicao_local_valida("localhost:8765", "http://localhost:8765"))
        self.assertTrue(requisicao_local_valida("127.0.0.1", "http://127.0.0.1"))

    def test_rejects_cross_site_or_mismatched_origin(self):
        for origin in ("https://localhost:8765", "http://evil.test",
                       "http://localhost:9999", "http://user@localhost",
                       "http://localhost/path", "null", ""):
            with self.subTest(origin=origin):
                self.assertFalse(requisicao_local_valida("localhost:8765", origin))

    def test_absent_origin_is_allowed_for_non_browser_clients(self):
        self.assertTrue(requisicao_local_valida("127.0.0.1:8765", None))


if __name__ == "__main__":
    unittest.main()
