"""Testes das validações de onboarding e webhooks de pagamentos."""
import hashlib
import hmac
import unittest

from saboros.payments import (
    RecebedorConectado,
    validar_link_onboarding,
    verificar_assinatura_webhook,
)


class TestRecebedorConectado(unittest.TestCase):
    def test_metadados_sem_dados_bancarios(self):
        recebedor = RecebedorConectado(
            restaurante_id="rest_001",
            provedor="stripe",
            conta_provedor_id="acct_demo_001",
            status="pendente",
            detalhes_mascarados={"conta": "****1234"},
        )
        self.assertEqual(recebedor.status, "pendente")

    def test_recusa_provedor_e_status_desconhecidos(self):
        with self.assertRaises(ValueError):
            RecebedorConectado("rest_001", "outro", "acct_001", "pendente", {})
        with self.assertRaises(ValueError):
            RecebedorConectado("rest_001", "stripe", "acct_001", "pago", {})

    def test_recusa_metadado_nao_textual(self):
        with self.assertRaises(ValueError):
            RecebedorConectado("rest_001", "stripe", "acct_001", "pendente", {"conta": 1234})


class TestOnboardingUrl(unittest.TestCase):
    def test_aceita_hosts_https_dos_provedores(self):
        self.assertEqual(
            validar_link_onboarding("https://connect.stripe.com/setup/demo"),
            "https://connect.stripe.com/setup/demo",
        )
        self.assertEqual(
            validar_link_onboarding("https://auth.mercadopago.com.br/authorization"),
            "https://auth.mercadopago.com.br/authorization",
        )

    def test_recusa_http_host_desconhecido_credenciais_e_fragmento(self):
        urls = [
            "http://connect.stripe.com/setup",
            "https://evil.example/connect",
            "https://usuario:senha@connect.stripe.com/setup",
            "https://connect.stripe.com/setup#token",
            "https://connect.stripe.com.evil.example/setup",
        ]
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validar_link_onboarding(url)


class TestWebhookSignature(unittest.TestCase):
    def test_assinatura_valida(self):
        corpo = b'{"id":"evt_demo","type":"account.updated"}'
        segredo = "segredo-de-teste-com-mais-de-trinta-e-dois-caracteres"
        timestamp = 1_800_000_000
        mensagem = str(timestamp).encode() + b"." + corpo
        digest = hmac.new(segredo.encode(), mensagem, hashlib.sha256).hexdigest()
        self.assertTrue(
            verificar_assinatura_webhook(
                corpo, f"t={timestamp},v1={digest}", segredo, agora=timestamp
            )
        )

    def test_rejeita_corpo_alterado_assinatura_invalida_e_replay(self):
        corpo = b'{"id":"evt_demo"}'
        segredo = "segredo-de-teste-com-mais-de-trinta-e-dois-caracteres"
        timestamp = 1_800_000_000
        mensagem = str(timestamp).encode() + b"." + corpo
        digest = hmac.new(segredo.encode(), mensagem, hashlib.sha256).hexdigest()
        assinatura = f"t={timestamp},v1={digest}"
        self.assertFalse(
            verificar_assinatura_webhook(corpo + b" ", assinatura, segredo, agora=timestamp)
        )
        self.assertFalse(
            verificar_assinatura_webhook(corpo, assinatura, segredo, agora=timestamp + 301)
        )
        self.assertFalse(
            verificar_assinatura_webhook(corpo, "t=1,v1=abc", segredo, agora=timestamp)
        )

    def test_rejeita_segredo_fraco_e_cabecalho_duplicado(self):
        self.assertFalse(verificar_assinatura_webhook(b"x", "t=1,v1=" + "0" * 64, "fraco", agora=1))
        self.assertFalse(
            verificar_assinatura_webhook(
                b"x", "t=1,t=1,v1=" + "0" * 64,
                "segredo-de-teste-com-mais-de-trinta-e-dois-caracteres", agora=1
            )
        )


if __name__ == "__main__":
    unittest.main()
