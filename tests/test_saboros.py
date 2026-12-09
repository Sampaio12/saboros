"""Testes do SaborOS — rode com:  python3 -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from saboros import SaborOS  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "teste.db"
        self.s = SaborOS(self.db)
        cat = self.s.adicionar_categoria("Pratos")
        self.pizza = self.s.adicionar_produto("Pizza Calabresa", 45.0, cat)
        self.refri = self.s.adicionar_produto("Refrigerante", 8.0, cat)
        self.s.abrir_caixa(100.0)

    def tearDown(self):
        self.s.fechar_conexao()
        self.tmp.cleanup()

    def comanda_com_itens(self, mesa=1, garcom="Ana"):
        cid = self.s.abrir_comanda(mesa=mesa, garcom=garcom)
        self.s.adicionar_item(cid, self.pizza, 1)
        self.s.adicionar_item(cid, self.refri, 2)
        return cid


class TestaCardapioEComandas(Base):
    def test_cardapio_lista_produtos(self):
        nomes = [p["nome"] for p in self.s.cardapio()]
        self.assertIn("Pizza Calabresa", nomes)
        self.assertIn("Refrigerante", nomes)

    def test_produto_indisponivel_nao_lanca(self):
        self.s.definir_disponibilidade(self.pizza, False)
        cid = self.s.abrir_comanda(mesa=2)
        with self.assertRaises(ValueError):
            self.s.adicionar_item(cid, self.pizza)

    def test_total_da_comanda(self):
        cid = self.comanda_com_itens()
        self.assertEqual(self.s.total_comanda(cid), 61.0)  # 45 + 2*8

    def test_remover_item(self):
        cid = self.s.abrir_comanda(mesa=3)
        item = self.s.adicionar_item(cid, self.refri, 1)
        self.s.remover_item(item)
        self.assertEqual(self.s.total_comanda(cid), 0.0)

    def test_mesa_ocupa_e_libera(self):
        cid = self.comanda_com_itens(mesa=4)
        status = {m["numero"]: m["status"] for m in self.s.mesas()}
        self.assertEqual(status[4], "ocupada")
        self.s.fechar_comanda(cid, [{"forma": "pix", "valor": 61.0}])
        status = {m["numero"]: m["status"] for m in self.s.mesas()}
        self.assertEqual(status[4], "livre")

    def test_delivery_com_taxa(self):
        cid = self.s.abrir_comanda(tipo="delivery", cliente="João",
                                   endereco="Rua X, 10", taxa_entrega=7.5)
        self.s.adicionar_item(cid, self.pizza, 1)
        self.assertEqual(self.s.total_comanda(cid), 52.5)

    def test_pagamento_insuficiente_recusado(self):
        cid = self.comanda_com_itens(mesa=5)
        with self.assertRaises(ValueError):
            self.s.fechar_comanda(cid, [{"forma": "dinheiro", "valor": 10.0}])

    def test_troco(self):
        cid = self.comanda_com_itens(mesa=6)
        r = self.s.fechar_comanda(cid, [{"forma": "dinheiro", "valor": 100.0}])
        self.assertEqual(r["troco"], 39.0)

    def test_pagamento_dividido(self):
        cid = self.comanda_com_itens(mesa=7)
        r = self.s.fechar_comanda(cid, [{"forma": "pix", "valor": 30.0},
                                        {"forma": "cartao_credito", "valor": 31.0}])
        self.assertEqual(r["total"], 61.0)


class TestaCozinha(Base):
    def test_fluxo_de_status(self):
        cid = self.comanda_com_itens(mesa=1)
        fila = self.s.fila_cozinha("recebido")
        self.assertEqual(len(fila), 2)
        item = fila[0]["id"]
        self.s.atualizar_status_cozinha(item, "preparando")
        self.assertEqual(len(self.s.fila_cozinha("preparando")), 1)
        self.s.atualizar_status_cozinha(item, "pronto")
        self.s.atualizar_status_cozinha(item, "entregue")
        self.assertEqual(len(self.s.fila_cozinha("entregue")), 1)

    def test_status_invalido(self):
        cid = self.comanda_com_itens(mesa=1)
        item = self.s.fila_cozinha()[0]["id"]
        with self.assertRaises(ValueError):
            self.s.atualizar_status_cozinha(item, "voando")


class TestaCaixa(Base):
    def test_fechamento_completo(self):
        cid = self.comanda_com_itens(mesa=1)
        self.s.fechar_comanda(cid, [{"forma": "dinheiro", "valor": 61.0}])
        self.s.movimento_caixa("sangria", 20.0, "troco para troco")
        self.s.movimento_caixa("suprimento", 50.0, "moedas")
        rel = self.s.fechar_caixa()
        self.assertEqual(rel["total_vendas"], 61.0)
        self.assertEqual(rel["pagamentos_por_forma"]["dinheiro"], 61.0)
        self.assertEqual(rel["dinheiro_esperado"], 100.0 + 61.0 + 50.0 - 20.0)

    def test_caixa_duplicado_recusado(self):
        with self.assertRaises(ValueError):
            self.s.abrir_caixa(0)

    def test_fluxo_do_dia(self):
        cid = self.comanda_com_itens(mesa=1)
        self.s.fechar_comanda(cid, [{"forma": "pix", "valor": 61.0}])
        from datetime import datetime
        fluxo = self.s.fluxo_do_dia(datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(fluxo["total"], 61.0)
        self.assertEqual(fluxo["por_forma"]["pix"], 61.0)


class TestaEstoque(Base):
    def test_baixa_automatica_e_alerta(self):
        queijo = self.s.adicionar_insumo("Queijo", "kg", quantidade=5, minimo=1)
        self.s.definir_ficha_tecnica(self.pizza, queijo, 0.3)
        cid = self.s.abrir_comanda(mesa=1)
        self.s.adicionar_item(cid, self.pizza, 10)  # baixa 3 kg
        self.s.fechar_comanda(cid, [{"forma": "pix", "valor": 450.0}])
        estoque = {i["nome"]: i["quantidade"] for i in self.s.estoque()}
        self.assertAlmostEqual(estoque["Queijo"], 2.0)
        self.assertEqual(self.s.alertas_estoque(), [])
        self.s.entrada_insumo(queijo, -1.5)  # força abaixo do mínimo p/ testar alerta
        alertas = [a["nome"] for a in self.s.alertas_estoque()]
        self.assertIn("Queijo", alertas)


class TestaRelatorios(Base):
    def test_relatorios(self):
        c1 = self.comanda_com_itens(mesa=1, garcom="Ana")
        self.s.fechar_comanda(c1, [{"forma": "pix", "valor": 61.0}])
        c2 = self.s.abrir_comanda(mesa=2, garcom="Bruno")
        self.s.adicionar_item(c2, self.pizza, 2)
        self.s.fechar_comanda(c2, [{"forma": "dinheiro", "valor": 90.0}])
        rel = self.s.relatorio_vendas("2000-01-01", "2999-12-31")
        self.assertEqual(rel["comandas_fechadas"], 2)
        self.assertEqual(rel["total_vendas"], 151.0)
        self.assertEqual(rel["ticket_medio"], 75.5)
        top = self.s.produtos_mais_vendidos("2000-01-01", "2999-12-31")
        self.assertEqual(top[0]["nome"], "Pizza Calabresa")
        self.assertEqual(top[0]["quantidade"], 3)
        por_garcom = {g["garcom"]: g["total"] for g in self.s.vendas_por_garcom("2000-01-01", "2999-12-31")}
        self.assertEqual(por_garcom["Ana"], 61.0)
        self.assertEqual(por_garcom["Bruno"], 90.0)
        por_mesa = {v["mesa"]: v["total"] for v in self.s.vendas_por_mesa("2000-01-01", "2999-12-31")}
        self.assertEqual(por_mesa[1], 61.0)


class TestaSincronizacao(Base):
    def test_sync_abre_lanca_e_pede_conta(self):
        ops = [
            {"uuid": "op-1", "tipo": "abrir_comanda", "dados": {"mesa": 9, "garcom": "Ana"}},
            {"uuid": "op-2", "tipo": "adicionar_item",
             "dados": {"comanda_ref": "op-1", "produto_id": self.pizza, "qtd": 2, "observacao": "sem cebola"}},
            {"uuid": "op-3", "tipo": "pedir_conta", "dados": {"comanda_ref": "op-1"}},
        ]
        resultados = self.s.aplicar_operacoes(ops)
        self.assertTrue(all(r["ok"] for r in resultados))
        cid = resultados[0]["comanda_id"]
        self.assertEqual(self.s.total_comanda(cid), 90.0)
        status = {m["numero"]: m["status"] for m in self.s.mesas()}
        self.assertEqual(status[9], "conta_pedida")

    def test_sync_idempotente_nao_duplica(self):
        ops = [
            {"uuid": "op-1", "tipo": "abrir_comanda", "dados": {"mesa": 9, "garcom": "Ana"}},
            {"uuid": "op-2", "tipo": "adicionar_item",
             "dados": {"comanda_ref": "op-1", "produto_id": self.pizza, "qtd": 1}},
        ]
        self.s.aplicar_operacoes(ops)
        de_novo = self.s.aplicar_operacoes(ops)  # reenvio da fila inteira
        self.assertTrue(all(r["ok"] for r in de_novo))
        cid = de_novo[0]["comanda_id"]
        self.assertEqual(len(self.s.itens_da_comanda(cid)), 1)  # nada duplicado
        self.assertEqual(self.s.total_comanda(cid), 45.0)

    def test_sync_operacao_invalida_nao_derruba_lote(self):
        ops = [
            {"uuid": "op-x", "tipo": "adicionar_item",
             "dados": {"comanda_ref": "inexistente", "produto_id": self.pizza, "qtd": 1}},
            {"uuid": "op-y", "tipo": "abrir_comanda", "dados": {"mesa": 3, "garcom": "Ana"}},
        ]
        resultados = self.s.aplicar_operacoes(ops)
        self.assertFalse(resultados[0]["ok"])
        self.assertTrue(resultados[1]["ok"])


class TestaBackup(Base):
    def test_backup_cria_arquivo(self):
        destino = self.s.backup(Path(self.tmp.name) / "bkp")
        self.assertTrue(destino.exists())
        self.assertGreater(destino.stat().st_size, 0)
        import sqlite3
        conexao_backup = sqlite3.connect(destino)
        try:
            total = conexao_backup.execute("SELECT COUNT(*) FROM categorias").fetchone()[0]
            self.assertEqual(total, 1)
        finally:
            conexao_backup.close()

    def test_banco_usa_wal_e_timeout(self):
        modo = self.s.conn.execute("PRAGMA journal_mode").fetchone()[0]
        timeout = self.s.conn.execute("PRAGMA busy_timeout").fetchone()[0]
        self.assertEqual(modo.lower(), "wal")
        self.assertEqual(timeout, 30000)


class TestaAPI(unittest.TestCase):
    """Sobe o servidor HTTP de verdade numa porta livre e conversa com ele."""

    @classmethod
    def setUpClass(cls):
        import json as _json
        import threading
        import urllib.request
        from http.server import ThreadingHTTPServer

        cls._json = _json
        cls._urllib = urllib.request
        cls.tmp = tempfile.TemporaryDirectory()
        import api as api_mod
        api_mod.sistema = SaborOS(Path(cls.tmp.name) / "api.db")
        cls.sistema = api_mod.sistema
        cat = cls.sistema.adicionar_categoria("Pratos")
        cls.produto = cls.sistema.adicionar_produto("Pizza", 45.0, cat)
        cls.servidor = ThreadingHTTPServer(("127.0.0.1", 0), api_mod.Handler)
        cls.porta = cls.servidor.server_address[1]
        cls.thread = threading.Thread(target=cls.servidor.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.sistema.fechar_conexao()
        cls.tmp.cleanup()

    def _req(self, metodo, caminho, corpo=None):
        dados = self._json.dumps(corpo).encode() if corpo is not None else None
        req = self._urllib.Request(
            f"http://127.0.0.1:{self.porta}{caminho}", data=dados, method=metodo,
            headers={"Content-Type": "application/json"},
        )
        with self._urllib.urlopen(req, timeout=5) as resp:
            return self._json.loads(resp.read())

    def test_landing_page_e_servida_na_raiz(self):
        with self._urllib.urlopen(f"http://127.0.0.1:{self.porta}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("Sua operação.", html)
            self.assertIn("SaborOS", html)
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertIn("frame-ancestors 'none'", resp.headers.get("Content-Security-Policy", ""))

    def test_painel_web_e_servido(self):
        with self._urllib.urlopen(f"http://127.0.0.1:{self.porta}/painel", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("SaborOS", html)
            self.assertIn("CENTRAL DE OPERAÇÕES", html)

    def test_dashboard_retorna_resumo_operacional(self):
        painel = self._req("GET", "/dashboard")
        self.assertIn("vendas", painel)
        self.assertIn("mesas", painel)
        self.assertIn("cozinha", painel)
        self.assertIn("estoque_alertas", painel)
        self.assertIn("caixa_aberto", painel)

    def test_json_com_chave_duplicada_e_rejeitado(self):
        import urllib.error
        req = self._urllib.Request(
            f"http://127.0.0.1:{self.porta}/comandas",
            data=b'{"mesa": 1, "mesa": 2}', method="POST",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as erro:
            self._urllib.urlopen(req, timeout=5)
        self.assertEqual(erro.exception.code, 400)

    def test_requests_concorrentes_nao_intercalam_sqlite(self):
        from concurrent.futures import ThreadPoolExecutor
        def consultar(_):
            return self._req("GET", "/dashboard")
        with ThreadPoolExecutor(max_workers=8) as pool:
            resultados = list(pool.map(consultar, range(24)))
        self.assertEqual(len(resultados), 24)
        self.assertTrue(all("mesas" in item and "vendas" in item for item in resultados))

    def test_fluxo_http_completo(self):
        cardapio = self._req("GET", "/cardapio")
        self.assertEqual(cardapio[0]["nome"], "Pizza")
        criada = self._req("POST", "/comandas", {"mesa": 5, "garcom": "Ana"})
        cid = criada["comanda_id"]
        lancado = self._req("POST", f"/comandas/{cid}/itens",
                            {"produto_id": self.produto, "qtd": 2, "observacao": "ponto da casa"})
        self.assertEqual(lancado["total"], 90.0)
        detalhe = self._req("GET", f"/comandas/{cid}")
        self.assertEqual(detalhe["itens"][0]["observacao"], "ponto da casa")
        sync = self._req("POST", "/sync", {"operacoes": [
            {"uuid": "http-1", "tipo": "pedir_conta", "dados": {"comanda_ref": str(cid)}},
        ]})
        self.assertTrue(sync["resultados"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
