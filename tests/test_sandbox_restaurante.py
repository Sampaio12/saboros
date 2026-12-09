"""Homologação ponta a ponta do restaurante fictício Bistrô Aurora."""
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from saboros.sandbox import (
    DestinoRecebimentoSandbox,
    GatewayPagamentoSandbox,
    criar_restaurante_ficticio,
)


class TesteRestauranteFicticio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "bistro-aurora-demo.db")
        self.sistema, self.gateway = criar_restaurante_ficticio(self.db)
        self.comanda = self.sistema.abrir_comanda(
            mesa=12, garcom="Funcionária Demo", cliente="Cliente de Teste"
        )
        produto_id = self.sistema.cardapio()[0]["id"]
        self.sistema.adicionar_item(self.comanda, produto_id, 2, "sem ingrediente X")

    def tearDown(self):
        self.sistema.fechar_conexao()
        self.tmp.cleanup()

    def test_empresa_ficticia_e_destino_pix_de_demonstracao(self):
        self.assertEqual(self.gateway.destino.ambiente, "sandbox")
        self.assertTrue(self.gateway.destino.identificador.startswith("sandbox:"))
        self.assertEqual(self.sistema.total_comanda(self.comanda), 85.00)

    def test_pagamento_pix_simulado_fecha_comanda_e_identifica_destino(self):
        recibo = self.gateway.pagar_comanda_pix(
            self.sistema, self.comanda, Decimal("85.00"), "pedido-demo-0001"
        )
        self.assertEqual(recibo["status"], "SIMULADO_NAO_TRANSFERIDO")
        self.assertEqual(recibo["destino"], "sandbox:pix:bistro-aurora-demo")
        self.assertIn("Nenhum dinheiro foi movimentado", recibo["aviso"])
        self.assertEqual(self.sistema.relatorio_vendas("2000-01-01", "2999-12-31")["total_vendas"], 85.00)

    def test_reenvio_idempotente_nao_fecha_duas_vezes(self):
        primeiro = self.gateway.pagar_comanda_pix(
            self.sistema, self.comanda, "85.00", "pedido-demo-0002"
        )
        segundo = self.gateway.pagar_comanda_pix(
            self.sistema, self.comanda, "85.00", "pedido-demo-0002"
        )
        self.assertEqual(primeiro, segundo)
        self.assertEqual(self.sistema.relatorio_vendas("2000-01-01", "2999-12-31")["comandas_fechadas"], 1)

    def test_chave_idempotente_nao_pode_mudar_valor(self):
        self.gateway.pagar_comanda_pix(
            self.sistema, self.comanda, "85.00", "pedido-demo-0003"
        )
        with self.assertRaisesRegex(ValueError, "dados diferentes"):
            self.gateway.pagar_comanda_pix(
                self.sistema, self.comanda, "86.00", "pedido-demo-0003"
            )

    def test_nao_aceita_destino_com_dados_reais(self):
        with self.assertRaisesRegex(ValueError, "fictício"):
            DestinoRecebimentoSandbox("Conta real", "123456789")

    def test_valor_invalido_e_recusado(self):
        for valor in ("NaN", "Infinity", "0", "-1"):
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    self.gateway.pagar_comanda_pix(
                        self.sistema, self.comanda, valor, "invalid-" + valor
                    )


if __name__ == "__main__":
    unittest.main()
