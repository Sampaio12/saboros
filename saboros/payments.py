"""Contratos e validações para onboarding de recebedores via PSP.

Não coleta dados bancários. O provedor de pagamentos hospeda o formulário
de KYC/conta e devolve uma referência opaca da conta conectada.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit


_ID_RE = re.compile(r"^[A-Za-z0-9_:-]{3,160}$")
_ALLOWED_ONBOARDING_HOSTS = {
    "connect.stripe.com",
    "auth.mercadopago.com.br",
    "www.mercadopago.com.br",
}


@dataclass(frozen=True)
class RecebedorConectado:
    restaurante_id: str
    provedor: str
    conta_provedor_id: str
    status: str
    detalhes_mascarados: dict[str, str]

    def __post_init__(self) -> None:
        if not _ID_RE.fullmatch(self.restaurante_id):
            raise ValueError("Identificador do restaurante inválido.")
        if self.provedor not in {"stripe", "mercadopago"}:
            raise ValueError("Provedor não suportado.")
        if not _ID_RE.fullmatch(self.conta_provedor_id):
            raise ValueError("Referência da conta do provedor inválida.")
        if self.status not in {"pendente", "em_analise", "habilitado", "restrito"}:
            raise ValueError("Estado do recebedor inválido.")
        if not isinstance(self.detalhes_mascarados, dict):
            raise ValueError("Metadados mascarados inválidos.")
        for chave, valor in self.detalhes_mascarados.items():
            if not isinstance(chave, str) or not isinstance(valor, str):
                raise ValueError("Metadados devem conter somente texto mascarado.")
            if len(chave) > 40 or len(valor) > 100:
                raise ValueError("Metadado excede o tamanho permitido.")


def validar_link_onboarding(url: str) -> str:
    """Aceita somente URLs HTTPS dos domínios de onboarding conhecidos."""
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("URL de onboarding inválida.")
    partes = urlsplit(url)
    if (
        partes.scheme != "https"
        or partes.hostname not in _ALLOWED_ONBOARDING_HOSTS
        or partes.username is not None
        or partes.password is not None
        or partes.fragment
    ):
        raise ValueError("URL de onboarding não confiável.")
    return url


def verificar_assinatura_webhook(
    corpo: bytes,
    assinatura: str,
    segredo: str,
    *,
    agora: int | None = None,
    tolerancia_segundos: int = 300,
) -> bool:
    """Verifica HMAC-SHA256 no formato t=<unix>,v1=<hex>; falha fechado."""
    if not isinstance(corpo, bytes) or not isinstance(assinatura, str):
        return False
    if not isinstance(segredo, str) or len(segredo) < 32:
        return False
    if not 1 <= tolerancia_segundos <= 900:
        return False
    campos = {}
    for parte in assinatura.split(","):
        if "=" not in parte:
            return False
        chave, valor = parte.split("=", 1)
        if chave in campos:
            return False
        campos[chave] = valor
    if set(campos) != {"t", "v1"} or not campos["t"].isdigit():
        return False
    if not re.fullmatch(r"[0-9a-f]{64}", campos["v1"]):
        return False
    timestamp = int(campos["t"])
    instante = int(time.time()) if agora is None else int(agora)
    if abs(instante - timestamp) > tolerancia_segundos:
        return False
    mensagem = str(timestamp).encode("ascii") + b"." + corpo
    esperado = hmac.new(segredo.encode("utf-8"), mensagem, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, campos["v1"])


__all__ = [
    "RecebedorConectado",
    "validar_link_onboarding",
    "verificar_assinatura_webhook",
]
