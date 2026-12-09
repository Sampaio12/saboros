"""API HTTP JSON do SaborOS (somente biblioteca padrão).

Sobe um servidor local que o ServeJá (app do garçom) e outras integrações
consomem. Rotas:

  GET  /cardapio                     cardápio (somente disponíveis)
  GET  /mesas                        mapa de mesas com status
  GET  /cozinha?status=recebido      fila da cozinha
  POST /cozinha/<item_id>/status     {"status": "preparando"}
  POST /comandas                     {mesa, tipo, garcom, cliente, endereco, taxa_entrega}
  GET  /comandas/<id>                detalhe + itens + total
  POST /comandas/<id>/itens         {produto_id, qtd, observacao}
  POST /comandas/<id>/pedir-conta    {}
  POST /comandas/<id>/fechar        {pagamentos: [{forma, valor}]}
  POST /sync                         {operacoes: [...]}  (lote do ServeJá, idempotente)
  GET  /relatorios/vendas?inicio=AAAA-MM-DD&fim=AAAA-MM-DD
  GET  /serveja                      interface web do garçom (se o ServeJá estiver ao lado)

Uso:  python3 api.py [porta] [banco.db]     (padrão: porta 8765, saboros.db)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from saboros import SaborOS

sistema = SaborOS(sys.argv[2] if len(sys.argv) > 2 else "saboros.db")
MAX_BODY_BYTES = 1024 * 1024
MAX_SYNC_OPERATIONS = 500


def _requisicao_local_valida(host: str | None, origin: str | None = None) -> bool:
    """Bloqueia Host externo/DNS rebinding e Origins cross-site no servidor local."""
    if not isinstance(host, str) or not host or len(host) > 255:
        return False
    try:
        parsed_host = urlparse("//" + host)
        hostname = (parsed_host.hostname or "").lower()
        port = parsed_host.port
    except ValueError:
        return False
    if parsed_host.username or parsed_host.password or parsed_host.path or parsed_host.query or parsed_host.fragment:
        return False
    if hostname not in {"127.0.0.1", "localhost"}:
        return False
    if port is not None and not (1 <= port <= 65535):
        return False
    if origin is None:
        return True
    if not isinstance(origin, str) or len(origin) > 512:
        return False
    try:
        parsed_origin = urlparse(origin)
        origin_host = (parsed_origin.hostname or "").lower()
        origin_port = parsed_origin.port
    except ValueError:
        return False
    if parsed_origin.scheme != "http" or parsed_origin.username or parsed_origin.password:
        return False
    if parsed_origin.path or parsed_origin.query or parsed_origin.fragment:
        return False
    if origin_host not in {"127.0.0.1", "localhost"}:
        return False
    return origin_host == hostname and origin_port == port




def _json(handler, obj, status=200):
    corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(corpo)))
    _cabecalhos_seguranca(handler)
    handler.end_headers()
    handler.wfile.write(corpo)


def _cabecalhos_seguranca(handler):
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
        "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
    )


def _corpo(handler) -> dict:
    tipo = (handler.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
    if tipo != "application/json":
        raise ValueError("Content-Type deve ser application/json.")
    bruto = handler.headers.get("Content-Length")
    if bruto is None or not bruto.isdigit():
        raise ValueError("Content-Length ausente ou inválido.")
    tamanho = int(bruto)
    if tamanho > MAX_BODY_BYTES:
        raise ValueError(f"Corpo excede o limite de {MAX_BODY_BYTES} bytes.")
    if tamanho == 0:
        return {}
    bruto_json = handler.rfile.read(tamanho)
    if len(bruto_json) != tamanho:
        raise ValueError("Corpo da requisição incompleto.")

    def _objeto_sem_duplicatas(pares):
        resultado = {}
        for chave, valor in pares:
            if chave in resultado:
                raise ValueError(f"Chave JSON duplicada: {chave}")
            resultado[chave] = valor
        return resultado

    def _constante_json_invalida(valor):
        raise ValueError(f"Constante JSON não permitida: {valor}")

    dados = json.loads(
        bruto_json.decode("utf-8"),
        object_pairs_hook=_objeto_sem_duplicatas,
        parse_constant=_constante_json_invalida,
    )
    if not isinstance(dados, dict):
        raise ValueError("O corpo JSON deve ser um objeto.")
    return dados


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silencia o log padrão
        pass

    def do_GET(self):
        if not _requisicao_local_valida(self.headers.get("Host"), self.headers.get("Origin")):
            return _json(self, {"erro": "Origem não permitida para a API local."}, 403)
        # SQLite compartilha uma conexão entre as threads HTTP. O lock cobre
        # a requisição inteira, inclusive sequências de leitura relacionadas.
        with sistema._lock:
            return self._do_GET()

    def _do_GET(self):
        url = urlparse(self.path)
        partes = [p for p in url.path.split("/") if p]
        qs = parse_qs(url.query)
        try:
            if url.path == "/":
                return self._arquivo_web("site/index.html", "text/html; charset=utf-8")
            if url.path == "/produto/serveja":
                return self._arquivo_externo(
                    Path(__file__).parent.parent / "serveja" / "site" / "index.html",
                    "text/html; charset=utf-8",
                    "Landing page do ServeJá não encontrada ao lado do SaborOS",
                )
            if url.path == "/dashboard":
                hoje = datetime.now().strftime("%Y-%m-%d")
                return _json(self, {
                    "data": hoje,
                    "vendas": sistema.relatorio_vendas(hoje, hoje),
                    "fluxo": sistema.fluxo_do_dia(hoje),
                    "mesas": sistema.mesas(),
                    "cozinha": sistema.fila_cozinha(),
                    "estoque_alertas": sistema.alertas_estoque(),
                    "cardapio": sistema.cardapio(somente_disponiveis=True),
                    "caixa_aberto": sistema._sessao_aberta_id() is not None,
                })
            if url.path == "/cardapio":
                return _json(self, sistema.cardapio(somente_disponiveis=True))
            if url.path == "/mesas":
                return _json(self, sistema.mesas())
            if url.path == "/cozinha":
                status = (qs.get("status") or [None])[0]
                return _json(self, sistema.fila_cozinha(status))
            if url.path == "/relatorios/vendas":
                inicio = (qs.get("inicio") or ["2000-01-01"])[0]
                fim = (qs.get("fim") or ["2999-12-31"])[0]
                return _json(self, sistema.relatorio_vendas(inicio, fim))
            if len(partes) == 2 and partes[0] == "comandas" and partes[1].isdigit():
                cid = int(partes[1])
                detalhe = dict(sistema._comanda(cid))
                detalhe["itens"] = sistema.itens_da_comanda(cid)
                detalhe["total"] = sistema.total_comanda(cid)
                return _json(self, detalhe)
            if url.path == "/painel":
                return self._arquivo_web("dashboard.html", "text/html; charset=utf-8")
            if url.path == "/serveja":
                return self._serveja()
            return _json(self, {"erro": "rota não encontrada"}, 404)
        except ValueError as exc:
            return _json(self, {"erro": str(exc)}, 400)

    def _arquivo_web(self, nome, tipo):
        caminho = Path(__file__).parent / nome
        if not caminho.exists():
            return _json(self, {"erro": "Interface não encontrada"}, 404)
        corpo = caminho.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        _cabecalhos_seguranca(self)
        self.end_headers()
        self.wfile.write(corpo)

    def _arquivo_externo(self, caminho, tipo, mensagem):
        if not caminho.is_file():
            return _json(self, {"erro": mensagem}, 404)
        corpo = caminho.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        _cabecalhos_seguranca(self)
        self.end_headers()
        self.wfile.write(corpo)

    def _serveja(self):
        candidatos = [
            Path(__file__).parent.parent / "serveja" / "serveja" / "app.html",
            Path(__file__).parent / "serveja" / "app.html",
        ]
        for caminho in candidatos:
            if caminho.exists():
                corpo = caminho.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                _cabecalhos_seguranca(self)
                self.end_headers()
                self.wfile.write(corpo)
                return
        return _json(self, {"erro": "ServeJá não encontrado ao lado do SaborOS"}, 404)

    def do_POST(self):
        if not _requisicao_local_valida(self.headers.get("Host"), self.headers.get("Origin")):
            return _json(self, {"erro": "Origem não permitida para a API local."}, 403)
        with sistema._lock:
            return self._do_POST()

    def _do_POST(self):
        url = urlparse(self.path)
        partes = [p for p in url.path.split("/") if p]
        try:
            dados = _corpo(self)
            if url.path == "/sync":
                operacoes = dados.get("operacoes", [])
                if not isinstance(operacoes, list) or len(operacoes) > MAX_SYNC_OPERATIONS:
                    raise ValueError(f"operacoes deve ser uma lista com no máximo {MAX_SYNC_OPERATIONS} itens.")
                if any(not isinstance(op, dict) for op in operacoes):
                    raise ValueError("Cada operação de sincronização deve ser um objeto JSON.")
                return _json(self, {"resultados": sistema.aplicar_operacoes(operacoes)})
            if url.path == "/comandas":
                cid = sistema.abrir_comanda(
                    mesa=dados.get("mesa"),
                    tipo=dados.get("tipo", "mesa"),
                    garcom=dados.get("garcom"),
                    cliente=dados.get("cliente"),
                    endereco=dados.get("endereco"),
                    taxa_entrega=float(dados.get("taxa_entrega", 0)),
                )
                return _json(self, {"comanda_id": cid}, 201)
            if len(partes) == 3 and partes[0] == "comandas" and partes[1].isdigit():
                cid = int(partes[1])
                if partes[2] == "itens":
                    item_id = sistema.adicionar_item(
                        cid, int(dados["produto_id"]), int(dados.get("qtd", 1)), dados.get("observacao", "")
                    )
                    return _json(self, {"item_id": item_id, "total": sistema.total_comanda(cid)}, 201)
                if partes[2] == "pedir-conta":
                    sistema.pedir_conta(cid)
                    return _json(self, {"ok": True})
                if partes[2] == "fechar":
                    return _json(self, sistema.fechar_comanda(cid, dados.get("pagamentos", [])))
            if len(partes) == 3 and partes[0] == "cozinha" and partes[1].isdigit() and partes[2] == "status":
                sistema.atualizar_status_cozinha(int(partes[1]), dados["status"])
                return _json(self, {"ok": True})
            return _json(self, {"erro": "rota não encontrada"}, 404)
        except (ValueError, KeyError) as exc:
            return _json(self, {"erro": str(exc)}, 400)


def main():
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    # Sem autenticação/TLS configurados ainda: nunca expor a API na rede.
    # Para acesso multi-dispositivo, configurar proxy TLS + autenticação antes
    # de ampliar a interface de rede em uma etapa própria.
    host = "127.0.0.1"
    servidor = ThreadingHTTPServer((host, porta), Handler)
    print(f"SaborOS ouvindo apenas em http://{host}:{porta}  (Ctrl+C para parar)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando.")


if __name__ == "__main__":
    main()
