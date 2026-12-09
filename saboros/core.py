"""Núcleo do SaborOS: dados (SQLite) + regras de negócio.

Tudo com a biblioteca padrão do Python — sem dependências externas.
O sistema é 100% local (offline por design): o banco é um arquivo SQLite
e a integração com o app do garçom (ServeJá) acontece por uma API local
com fila e confirmação, sem perda de pedidos.

Decisões anti-reclamação (ver README):
- Sincronização idempotente por UUID de operação: reenviar não duplica item.
- Backup automático do banco ao fechar o caixa.
- Sem módulos pagos: cardápio, comandas, cozinha, caixa, estoque,
  financeiro e relatórios já vêm juntos.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

FORMAS_PAGAMENTO = ("dinheiro", "pix", "cartao_credito", "cartao_debito")
STATUS_COZINHA = ("recebido", "preparando", "pronto", "entregue")


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


class SaborOS:
    """Sistema de gestão de restaurante sobre um arquivo SQLite."""

    def __init__(self, db_path: str | Path = "saboros.db"):
        self.db_path = Path(db_path)
        # A API usa ThreadingHTTPServer; serializamos operações sobre a conexão
        # compartilhada para impedir interleaving de transações entre requests.
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(
            self.db_path, timeout=30, check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 30000")
        self.conn.execute("PRAGMA synchronous = FULL")
        if str(self.db_path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self._criar_tabelas()

    # ------------------------------------------------------------------
    # Estrutura do banco
    # ------------------------------------------------------------------
    def _criar_tabelas(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS categorias (
                id INTEGER PRIMARY KEY,
                nome TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS produtos (
                id INTEGER PRIMARY KEY,
                categoria_id INTEGER REFERENCES categorias(id),
                nome TEXT NOT NULL,
                preco REAL NOT NULL,
                disponivel INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS mesas (
                id INTEGER PRIMARY KEY,
                numero INTEGER UNIQUE NOT NULL,
                status TEXT NOT NULL DEFAULT 'livre'
            );
            CREATE TABLE IF NOT EXISTS comandas (
                id INTEGER PRIMARY KEY,
                mesa_id INTEGER REFERENCES mesas(id),
                tipo TEXT NOT NULL DEFAULT 'mesa',  -- mesa | balcao | delivery
                cliente TEXT,
                endereco TEXT,
                taxa_entrega REAL NOT NULL DEFAULT 0,
                garcom TEXT,
                status TEXT NOT NULL DEFAULT 'aberta',  -- aberta | fechada
                conta_pedida INTEGER NOT NULL DEFAULT 0,
                aberta_em TEXT NOT NULL,
                fechada_em TEXT,
                total REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS comanda_itens (
                id INTEGER PRIMARY KEY,
                comanda_id INTEGER NOT NULL REFERENCES comandas(id),
                produto_id INTEGER REFERENCES produtos(id),
                nome TEXT NOT NULL,
                preco_unit REAL NOT NULL,
                qtd INTEGER NOT NULL DEFAULT 1,
                observacao TEXT DEFAULT '',
                status_cozinha TEXT NOT NULL DEFAULT 'recebido'
            );
            CREATE TABLE IF NOT EXISTS caixa_sessoes (
                id INTEGER PRIMARY KEY,
                aberta_em TEXT NOT NULL,
                fechada_em TEXT,
                valor_abertura REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pagamentos (
                id INTEGER PRIMARY KEY,
                comanda_id INTEGER NOT NULL REFERENCES comandas(id),
                sessao_id INTEGER REFERENCES caixa_sessoes(id),
                forma TEXT NOT NULL,
                valor REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS caixa_movimentos (
                id INTEGER PRIMARY KEY,
                sessao_id INTEGER NOT NULL REFERENCES caixa_sessoes(id),
                tipo TEXT NOT NULL,  -- sangria | suprimento
                valor REAL NOT NULL,
                motivo TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS insumos (
                id INTEGER PRIMARY KEY,
                nome TEXT NOT NULL,
                unidade TEXT NOT NULL DEFAULT 'un',
                quantidade REAL NOT NULL DEFAULT 0,
                minimo REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS ficha_tecnica (
                produto_id INTEGER NOT NULL REFERENCES produtos(id),
                insumo_id INTEGER NOT NULL REFERENCES insumos(id),
                quantidade REAL NOT NULL,
                PRIMARY KEY (produto_id, insumo_id)
            );
            -- Idempotência da sincronização com o ServeJá:
            CREATE TABLE IF NOT EXISTS operacoes_aplicadas (
                uuid TEXT PRIMARY KEY,
                resultado TEXT NOT NULL,
                aplicada_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sync_refs (
                ref TEXT PRIMARY KEY,
                comanda_id INTEGER NOT NULL
            );
            """
        )
        self.conn.commit()

    def fechar_conexao(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------
    # Backup automático
    # ------------------------------------------------------------------
    def backup(self, pasta: str | Path = "backups") -> Path:
        """Copia o arquivo do banco com carimbo de data/hora."""
        destino_dir = Path(pasta)
        destino_dir.mkdir(parents=True, exist_ok=True)
        carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
        destino = destino_dir / f"saboros-{carimbo}.db"
        # A API de backup do SQLite produz um snapshot consistente mesmo com
        # WAL ativo; copiar o arquivo principal pode omitir transações no WAL.
        with self._lock:
            destino_conn = sqlite3.connect(destino)
            try:
                self.conn.backup(destino_conn)
            finally:
                destino_conn.close()
        try:
            destino.chmod(0o600)
        except OSError:
            pass
        return destino

    # ------------------------------------------------------------------
    # Cardápio
    # ------------------------------------------------------------------
    def adicionar_categoria(self, nome: str) -> int:
        cur = self.conn.execute("INSERT INTO categorias (nome) VALUES (?)", (nome,))
        self.conn.commit()
        return cur.lastrowid

    def adicionar_produto(self, nome: str, preco: float, categoria_id: int | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO produtos (nome, preco, categoria_id) VALUES (?, ?, ?)",
            (nome, round(preco, 2), categoria_id),
        )
        self.conn.commit()
        return cur.lastrowid

    def definir_disponibilidade(self, produto_id: int, disponivel: bool) -> None:
        self.conn.execute(
            "UPDATE produtos SET disponivel = ? WHERE id = ?", (1 if disponivel else 0, produto_id)
        )
        self.conn.commit()

    def cardapio(self, somente_disponiveis: bool = False) -> list[dict]:
        sql = (
            "SELECT p.id, p.nome, p.preco, p.disponivel, c.nome AS categoria "
            "FROM produtos p LEFT JOIN categorias c ON c.id = p.categoria_id"
        )
        if somente_disponiveis:
            sql += " WHERE p.disponivel = 1"
        sql += " ORDER BY c.nome, p.nome"
        return [dict(r) for r in self.conn.execute(sql)]

    def _produto(self, produto_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
        if row is None:
            raise ValueError(f"Produto {produto_id} não existe.")
        return row

    # ------------------------------------------------------------------
    # Mesas
    # ------------------------------------------------------------------
    def adicionar_mesa(self, numero: int) -> int:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO mesas (numero) VALUES (?)", (numero,)
        )
        self.conn.commit()
        row = self.conn.execute("SELECT id FROM mesas WHERE numero = ?", (numero,)).fetchone()
        return row["id"]

    def _mesa_por_numero(self, numero: int) -> sqlite3.Row:
        self.adicionar_mesa(numero)  # cria sob demanda: menos atrito no salão
        return self.conn.execute("SELECT * FROM mesas WHERE numero = ?", (numero,)).fetchone()

    def _set_status_mesa(self, mesa_id: int, status: str) -> None:
        self.conn.execute("UPDATE mesas SET status = ? WHERE id = ?", (status, mesa_id))

    def mesas(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM mesas ORDER BY numero")]

    # ------------------------------------------------------------------
    # Comandas
    # ------------------------------------------------------------------
    def abrir_comanda(
        self,
        mesa: int | None = None,
        tipo: str = "mesa",
        garcom: str | None = None,
        cliente: str | None = None,
        endereco: str | None = None,
        taxa_entrega: float = 0.0,
    ) -> int:
        mesa_id = None
        if mesa is not None:
            mesa_id = self._mesa_por_numero(mesa)["id"]
        cur = self.conn.execute(
            "INSERT INTO comandas (mesa_id, tipo, cliente, endereco, taxa_entrega, garcom, aberta_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (mesa_id, tipo, cliente, endereco, round(taxa_entrega, 2), garcom, _agora()),
        )
        self.conn.commit()
        if mesa_id is not None:
            self._set_status_mesa(mesa_id, "ocupada")
            self.conn.commit()
        return cur.lastrowid

    def _comanda(self, comanda_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM comandas WHERE id = ?", (comanda_id,)).fetchone()
        if row is None:
            raise ValueError(f"Comanda {comanda_id} não existe.")
        return row

    def _comanda_aberta(self, comanda_id: int) -> sqlite3.Row:
        row = self._comanda(comanda_id)
        if row["status"] != "aberta":
            raise ValueError(f"Comanda {comanda_id} já está fechada.")
        return row

    def adicionar_item(
        self, comanda_id: int, produto_id: int, qtd: int = 1, observacao: str = ""
    ) -> int:
        self._comanda_aberta(comanda_id)
        prod = self._produto(produto_id)
        if not prod["disponivel"]:
            raise ValueError(f"Produto '{prod['nome']}' está indisponível.")
        if qtd < 1:
            raise ValueError("Quantidade deve ser pelo menos 1.")
        cur = self.conn.execute(
            "INSERT INTO comanda_itens (comanda_id, produto_id, nome, preco_unit, qtd, observacao) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (comanda_id, produto_id, prod["nome"], prod["preco"], qtd, observacao),
        )
        self.conn.commit()
        return cur.lastrowid

    def remover_item(self, item_id: int) -> None:
        row = self.conn.execute(
            "SELECT comanda_id FROM comanda_itens WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Item {item_id} não existe.")
        self._comanda_aberta(row["comanda_id"])
        self.conn.execute("DELETE FROM comanda_itens WHERE id = ?", (item_id,))
        self.conn.commit()

    def itens_da_comanda(self, comanda_id: int) -> list[dict]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM comanda_itens WHERE comanda_id = ? ORDER BY id", (comanda_id,)
            )
        ]

    def total_comanda(self, comanda_id: int) -> float:
        comanda = self._comanda(comanda_id)
        soma = self.conn.execute(
            "SELECT COALESCE(SUM(preco_unit * qtd), 0) AS s FROM comanda_itens WHERE comanda_id = ?",
            (comanda_id,),
        ).fetchone()["s"]
        return round(soma + comanda["taxa_entrega"], 2)

    def pedir_conta(self, comanda_id: int) -> None:
        comanda = self._comanda_aberta(comanda_id)
        self.conn.execute("UPDATE comandas SET conta_pedida = 1 WHERE id = ?", (comanda_id,))
        if comanda["mesa_id"] is not None:
            self._set_status_mesa(comanda["mesa_id"], "conta_pedida")
        self.conn.commit()

    def fechar_comanda(self, comanda_id: int, pagamentos: list[dict]) -> dict:
        """Fecha a comanda registrando os pagamentos.

        pagamentos: [{"forma": "pix", "valor": 50.0}, ...]
        Retorna {"total": ..., "pago": ..., "troco": ...}.
        Também dá baixa no estoque via ficha técnica e libera a mesa.
        """
        comanda = self._comanda_aberta(comanda_id)
        total = self.total_comanda(comanda_id)
        pago = 0.0
        for pag in pagamentos:
            if pag["forma"] not in FORMAS_PAGAMENTO:
                raise ValueError(f"Forma de pagamento inválida: {pag['forma']}")
            pago += float(pag["valor"])
        pago = round(pago, 2)
        if pago < total:
            raise ValueError(f"Pagamento insuficiente: total R$ {total:.2f}, pago R$ {pago:.2f}.")

        sessao_id = self._sessao_aberta_id()
        for pag in pagamentos:
            self.conn.execute(
                "INSERT INTO pagamentos (comanda_id, sessao_id, forma, valor) VALUES (?, ?, ?, ?)",
                (comanda_id, sessao_id, pag["forma"], round(float(pag["valor"]), 2)),
            )
        self.conn.execute(
            "UPDATE comandas SET status = 'fechada', fechada_em = ?, total = ? WHERE id = ?",
            (_agora(), total, comanda_id),
        )
        self._baixar_estoque(comanda_id)
        if comanda["mesa_id"] is not None:
            self._set_status_mesa(comanda["mesa_id"], "livre")
        self.conn.commit()
        return {"total": total, "pago": pago, "troco": round(pago - total, 2)}

    # ------------------------------------------------------------------
    # Cozinha
    # ------------------------------------------------------------------
    def fila_cozinha(self, status: str | None = None) -> list[dict]:
        sql = (
            "SELECT i.*, c.mesa_id, m.numero AS mesa, c.tipo "
            "FROM comanda_itens i JOIN comandas c ON c.id = i.comanda_id "
            "LEFT JOIN mesas m ON m.id = c.mesa_id WHERE c.status = 'aberta'"
        )
        params: tuple = ()
        if status:
            if status not in STATUS_COZINHA:
                raise ValueError(f"Status inválido: {status}")
            sql += " AND i.status_cozinha = ?"
            params = (status,)
        sql += " ORDER BY i.id"
        return [dict(r) for r in self.conn.execute(sql, params)]

    def atualizar_status_cozinha(self, item_id: int, status: str) -> None:
        if status not in STATUS_COZINHA:
            raise ValueError(f"Status inválido: {status}")
        cur = self.conn.execute(
            "UPDATE comanda_itens SET status_cozinha = ? WHERE id = ?", (status, item_id)
        )
        if cur.rowcount == 0:
            raise ValueError(f"Item {item_id} não existe.")
        self.conn.commit()

    # ------------------------------------------------------------------
    # Caixa
    # ------------------------------------------------------------------
    def _sessao_aberta_id(self) -> int | None:
        row = self.conn.execute(
            "SELECT id FROM caixa_sessoes WHERE fechada_em IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row["id"] if row else None

    def abrir_caixa(self, valor_abertura: float = 0.0) -> int:
        if self._sessao_aberta_id() is not None:
            raise ValueError("Já existe um caixa aberto.")
        cur = self.conn.execute(
            "INSERT INTO caixa_sessoes (aberta_em, valor_abertura) VALUES (?, ?)",
            (_agora(), round(valor_abertura, 2)),
        )
        self.conn.commit()
        return cur.lastrowid

    def _sessao_aberta(self) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM caixa_sessoes WHERE fechada_em IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            raise ValueError("Não há caixa aberto.")
        return row

    def movimento_caixa(self, tipo: str, valor: float, motivo: str = "") -> None:
        if tipo not in ("sangria", "suprimento"):
            raise ValueError("Tipo deve ser 'sangria' ou 'suprimento'.")
        sessao = self._sessao_aberta()
        self.conn.execute(
            "INSERT INTO caixa_movimentos (sessao_id, tipo, valor, motivo) VALUES (?, ?, ?, ?)",
            (sessao["id"], tipo, round(valor, 2), motivo),
        )
        self.conn.commit()

    def fechar_caixa(self) -> dict:
        """Fecha a sessão e devolve o relatório de fechamento."""
        sessao = self._sessao_aberta()
        sid = sessao["id"]
        por_forma = {
            r["forma"]: round(r["s"], 2)
            for r in self.conn.execute(
                "SELECT forma, SUM(valor) AS s FROM pagamentos WHERE sessao_id = ? GROUP BY forma",
                (sid,),
            )
        }
        movs = {
            r["tipo"]: round(r["s"], 2)
            for r in self.conn.execute(
                "SELECT tipo, SUM(valor) AS s FROM caixa_movimentos WHERE sessao_id = ? GROUP BY tipo",
                (sid,),
            )
        }
        suprimentos = movs.get("suprimento", 0.0)
        sangrias = movs.get("sangria", 0.0)
        dinheiro = por_forma.get("dinheiro", 0.0)
        relatorio = {
            "sessao_id": sid,
            "abertura": sessao["valor_abertura"],
            "pagamentos_por_forma": por_forma,
            "total_vendas": round(sum(por_forma.values()), 2),
            "suprimentos": suprimentos,
            "sangrias": sangrias,
            "dinheiro_esperado": round(sessao["valor_abertura"] + dinheiro + suprimentos - sangrias, 2),
        }
        self.conn.execute(
            "UPDATE caixa_sessoes SET fechada_em = ? WHERE id = ?", (_agora(), sid)
        )
        self.conn.commit()
        self.backup()  # backup automático a cada fechamento de caixa
        return relatorio

    # ------------------------------------------------------------------
    # Estoque e ficha técnica
    # ------------------------------------------------------------------
    def adicionar_insumo(self, nome: str, unidade: str = "un", quantidade: float = 0, minimo: float = 0) -> int:
        cur = self.conn.execute(
            "INSERT INTO insumos (nome, unidade, quantidade, minimo) VALUES (?, ?, ?, ?)",
            (nome, unidade, quantidade, minimo),
        )
        self.conn.commit()
        return cur.lastrowid

    def entrada_insumo(self, insumo_id: int, quantidade: float) -> None:
        self.conn.execute(
            "UPDATE insumos SET quantidade = quantidade + ? WHERE id = ?", (quantidade, insumo_id)
        )
        self.conn.commit()

    def definir_ficha_tecnica(self, produto_id: int, insumo_id: int, quantidade: float) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO ficha_tecnica (produto_id, insumo_id, quantidade) VALUES (?, ?, ?)",
            (produto_id, insumo_id, quantidade),
        )
        self.conn.commit()

    def _baixar_estoque(self, comanda_id: int) -> None:
        """Baixa automática dos insumos conforme a ficha técnica dos itens vendidos."""
        linhas = self.conn.execute(
            "SELECT f.insumo_id, SUM(f.quantidade * i.qtd) AS baixa "
            "FROM comanda_itens i JOIN ficha_tecnica f ON f.produto_id = i.produto_id "
            "WHERE i.comanda_id = ? GROUP BY f.insumo_id",
            (comanda_id,),
        ).fetchall()
        for linha in linhas:
            self.conn.execute(
                "UPDATE insumos SET quantidade = quantidade - ? WHERE id = ?",
                (linha["baixa"], linha["insumo_id"]),
            )

    def estoque(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM insumos ORDER BY nome")]

    def alertas_estoque(self) -> list[dict]:
        """Insumos no nível mínimo ou abaixo dele."""
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM insumos WHERE quantidade <= minimo ORDER BY nome"
            )
        ]

    # ------------------------------------------------------------------
    # Financeiro e relatórios
    # ------------------------------------------------------------------
    def fluxo_do_dia(self, data: str | None = None) -> dict:
        """Entradas do dia (por forma de pagamento) a partir das comandas fechadas."""
        data = data or datetime.now().strftime("%Y-%m-%d")
        por_forma = {
            r["forma"]: round(r["s"], 2)
            for r in self.conn.execute(
                "SELECT p.forma, SUM(p.valor) AS s FROM pagamentos p "
                "JOIN comandas c ON c.id = p.comanda_id "
                "WHERE substr(c.fechada_em, 1, 10) = ? GROUP BY p.forma",
                (data,),
            )
        }
        return {"data": data, "por_forma": por_forma, "total": round(sum(por_forma.values()), 2)}

    def _vendas_periodo(self, inicio: str, fim: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM comandas WHERE status = 'fechada' "
            "AND substr(fechada_em, 1, 10) BETWEEN ? AND ? ORDER BY fechada_em",
            (inicio, fim),
        ).fetchall()

    def relatorio_vendas(self, inicio: str, fim: str) -> dict:
        vendas = self._vendas_periodo(inicio, fim)
        total = round(sum(v["total"] for v in vendas), 2)
        qtd = len(vendas)
        return {
            "inicio": inicio,
            "fim": fim,
            "comandas_fechadas": qtd,
            "total_vendas": total,
            "ticket_medio": round(total / qtd, 2) if qtd else 0.0,
        }

    def produtos_mais_vendidos(self, inicio: str, fim: str, limite: int = 10) -> list[dict]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT i.nome, SUM(i.qtd) AS quantidade, SUM(i.qtd * i.preco_unit) AS receita "
                "FROM comanda_itens i JOIN comandas c ON c.id = i.comanda_id "
                "WHERE c.status = 'fechada' AND substr(c.fechada_em, 1, 10) BETWEEN ? AND ? "
                "GROUP BY i.nome ORDER BY quantidade DESC LIMIT ?",
                (inicio, fim, limite),
            )
        ]

    def vendas_por_mesa(self, inicio: str, fim: str) -> list[dict]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT m.numero AS mesa, COUNT(*) AS comandas, SUM(c.total) AS total "
                "FROM comandas c JOIN mesas m ON m.id = c.mesa_id "
                "WHERE c.status = 'fechada' AND substr(c.fechada_em, 1, 10) BETWEEN ? AND ? "
                "GROUP BY m.numero ORDER BY total DESC",
                (inicio, fim),
            )
        ]

    def vendas_por_garcom(self, inicio: str, fim: str) -> list[dict]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT COALESCE(garcom, '(sem garçom)') AS garcom, COUNT(*) AS comandas, "
                "SUM(total) AS total FROM comandas "
                "WHERE status = 'fechada' AND substr(fechada_em, 1, 10) BETWEEN ? AND ? "
                "GROUP BY garcom ORDER BY total DESC",
                (inicio, fim),
            )
        ]

    # ------------------------------------------------------------------
    # Sincronização com o ServeJá (fila + confirmação + idempotência)
    # ------------------------------------------------------------------
    def _resolver_comanda_ref(self, ref) -> int | None:
        """Aceita id numérico ou a referência (UUID) da operação de abertura."""
        if ref is None:
            return None
        texto = str(ref)
        if texto.isdigit():
            return int(texto)
        row = self.conn.execute(
            "SELECT comanda_id FROM sync_refs WHERE ref = ?", (texto,)
        ).fetchone()
        return row["comanda_id"] if row else None

    def aplicar_operacoes(self, operacoes: list[dict]) -> list[dict]:
        """Aplica um lote de operações do ServeJá.

        Cada operação tem um UUID. Se o UUID já foi aplicado, o resultado
        guardado é devolvido SEM aplicar de novo (idempotência — reenviar
        a fila nunca duplica item). Operações suportadas:
        - abrir_comanda  {mesa, garcom}        -> resultado traz comanda_id
        - adicionar_item {comanda_ref, produto_id, qtd, observacao}
        - pedir_conta    {comanda_ref}
        """
        resultados = []
        for op in operacoes:
            uuid = op.get("uuid")
            if not uuid:
                resultados.append({"uuid": None, "ok": False, "erro": "operação sem UUID"})
                continue
            ja = self.conn.execute(
                "SELECT resultado FROM operacoes_aplicadas WHERE uuid = ?", (uuid,)
            ).fetchone()
            if ja:
                resultados.append(json.loads(ja["resultado"]))
                continue
            resultado = {"uuid": uuid, "ok": True}
            try:
                tipo = op.get("tipo")
                dados = op.get("dados", {})
                if tipo == "abrir_comanda":
                    comanda_id = self.abrir_comanda(
                        mesa=dados.get("mesa"), garcom=dados.get("garcom")
                    )
                    self.conn.execute(
                        "INSERT OR REPLACE INTO sync_refs (ref, comanda_id) VALUES (?, ?)",
                        (uuid, comanda_id),
                    )
                    self.conn.commit()
                    resultado["comanda_id"] = comanda_id
                elif tipo == "adicionar_item":
                    comanda_id = self._resolver_comanda_ref(dados.get("comanda_ref"))
                    if comanda_id is None:
                        raise ValueError("comanda_ref não encontrada")
                    item_id = self.adicionar_item(
                        comanda_id,
                        dados["produto_id"],
                        int(dados.get("qtd", 1)),
                        dados.get("observacao", ""),
                    )
                    resultado["item_id"] = item_id
                    resultado["comanda_id"] = comanda_id
                elif tipo == "pedir_conta":
                    comanda_id = self._resolver_comanda_ref(dados.get("comanda_ref"))
                    if comanda_id is None:
                        raise ValueError("comanda_ref não encontrada")
                    self.pedir_conta(comanda_id)
                    resultado["comanda_id"] = comanda_id
                else:
                    raise ValueError(f"tipo de operação desconhecido: {tipo}")
            except Exception as exc:  # operação inválida não derruba o lote
                resultado = {"uuid": uuid, "ok": False, "erro": str(exc)}
            self.conn.execute(
                "INSERT OR REPLACE INTO operacoes_aplicadas (uuid, resultado, aplicada_em) "
                "VALUES (?, ?, ?)",
                (uuid, json.dumps(resultado), _agora()),
            )
            self.conn.commit()
            resultados.append(resultado)
        return resultados
