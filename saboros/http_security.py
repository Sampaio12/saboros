"""Validação de Host e Origin para o servidor HTTP estritamente local."""
from __future__ import annotations

from urllib.parse import urlparse


def requisicao_local_valida(host: str | None, origin: str | None = None) -> bool:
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



def asset_svg_valido(nome: str) -> bool:
    """Aceita somente nomes simples de ilustrações SVG locais."""
    import re

    return (
        isinstance(nome, str)
        and len(nome) <= 80
        and re.fullmatch(r"[a-z0-9][a-z0-9-]*\.svg", nome) is not None
    )
