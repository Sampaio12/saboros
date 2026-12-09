"""Ambiente de demonstração isolado para homologação do SaborOS.

Este módulo NÃO integra bancos, PSPs ou o sistema Pix real. Ele permite
ensaiar o fluxo comercial com dados fictícios sem movimentar dinheiro.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from .core import SaborOS


@dataclass(frozen=True)
class DestinoRecebimentoSandbox:
    """Destino fictício; nunca representa uma conta ou chave Pix real."""

    nome: str
    identificador: str
    tipo: str = "pix"
    ambiente: str = "sandbox"

    def __post_init__(self) -> None:
        if self.ambiente != "sandbox":
            raise ValueError("Este adaptador aceita somente destinos sandbox.")
        if self.tipo not in {"pix", "bancario"}:
            raise ValueError("Tipo de destino inválido.")
        if not self.nome.strip() or not self.identificador.startswith("sandbox:"):
            raise ValueError("Use um identificador fictício iniciado por 'sandbox:'.")


class GatewayPagamentoSandbox:
    """Simula cobrança e repasse; não envia Pix nem transfere valores."""

    def __init__(self, destino: DestinoRecebimentoSandbox):
        self.destino = destino
        self._operacoes: dict[str, dict[str, Any]] = {}

    def pagar_comanda_pix(
        self, sistema: SaborOS, comanda_id: int, valor: Decimal | str | float,
        idempotency_key: str,
    ) -> dict[str, Any]:
        if not idempotency_key or len(idempotency_key) > 128:
            raise ValueError("Chave de idempotência inválida.")
        try:
            quantia = Decimal(str(valor)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise ValueError("Valor inválido.") from None
        if not quantia.is_finite() or quantia <= 0:
            raise ValueError("O valor deve ser positivo e finito.")

        anterior = self._operacoes.get(idempotency_key)
        if anterior:
            if anterior["comanda_id"] != comanda_id or anterior["valor"] != str(quantia):
                raise ValueError("Chave de idempotência reutilizada com dados diferentes.")
            return dict(anterior)

        # Registra a venda no caixa local para testar relatórios. Isso NÃO
        # confirma pagamento bancário nem produz transferência real.
        resultado = sistema.fechar_comanda(
            comanda_id, [{"forma": "pix", "valor": float(quantia)}]
        )
        recibo = {
            "id": "sandbox-" + idempotency_key,
            "comanda_id": comanda_id,
            "valor": str(quantia),
            "forma": "pix",
            "status": "SIMULADO_NAO_TRANSFERIDO",
            "destino": self.destino.identificador,
            "resultado_local": resultado,
            "aviso": "Pagamento e repasse fictícios. Nenhum dinheiro foi movimentado.",
        }
        self._operacoes[idempotency_key] = recibo
        return dict(recibo)


def criar_restaurante_ficticio(db_path: str) -> tuple[SaborOS, GatewayPagamentoSandbox]:
    """Cria uma operação demonstrativa chamada Bistrô Aurora (fictício)."""
    sistema = SaborOS(db_path)
    categoria = sistema.adicionar_categoria("Pratos principais")
    produto = sistema.adicionar_produto("Risoto de cogumelos (demo)", 42.50, categoria)
    sistema.abrir_caixa(100.00)
    destino = DestinoRecebimentoSandbox(
        nome="Bistrô Aurora — conta de demonstração",
        identificador="sandbox:pix:bistro-aurora-demo",
    )
    return sistema, GatewayPagamentoSandbox(destino)


__all__ = [
    "DestinoRecebimentoSandbox",
    "GatewayPagamentoSandbox",
    "criar_restaurante_ficticio",
]
