"""Local OAuth client configuration. Never return client secrets through the API."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .files import atomic_write


def private_write(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        path.parent.chmod(0o700)
    atomic_write(path, json.dumps(value))
    if os.name != "nt":
        path.chmod(0o600)


def parse_client(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Escolha o JSON de cliente OAuth baixado do Google Cloud.")
    kind = "installed" if "installed" in data else "web" if "web" in data else None
    value = data.get(kind) if kind else None
    if not isinstance(value, dict):
        raise ValueError("Use um cliente OAuth do tipo App para computador (recomendado) ou Aplicativo da Web. Chaves de API e contas de serviço não servem.")
    identity, secret = value.get("client_id"), value.get("client_secret")
    if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", identity):
        raise ValueError("O arquivo não contém um client_id válido do Google.")
    if not isinstance(secret, str) or not secret or len(secret) > 4096 or any(c.isspace() for c in secret):
        raise ValueError("O arquivo não contém o segredo do cliente OAuth.")
    redirects = value.get("redirect_uris", [])
    if not isinstance(redirects, list) or any(not isinstance(u, str) for u in redirects):
        raise ValueError("Lista de endereços de retorno inválida no arquivo OAuth.")
    # Ignore auth/token endpoints in uploaded JSON. Only Google's fixed HTTPS endpoints are used.
    return {"kind": kind, "client_id": identity, "client_secret": secret, "redirect_uris": redirects}


def client_config(path: Path | None = None) -> dict | None:
    if path and path.exists():
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not all(value.get(k) for k in ("kind", "client_id", "client_secret")):
            raise ValueError("Configuração OAuth local inválida. Importe o JSON novamente.")
        return value
    identity, secret = os.getenv("YTMUSIC_CLIENT_ID"), os.getenv("YTMUSIC_CLIENT_SECRET")
    if identity and secret:
        kind = os.getenv("YTMUSIC_CLIENT_TYPE", "device")
        if kind not in ("installed", "web", "device"):
            raise ValueError("YTMUSIC_CLIENT_TYPE deve ser installed, web ou device.")
        config = {"kind": kind, "client_id": identity, "client_secret": secret}
        if kind == "web":
            redirect = os.getenv("YTMUSIC_REDIRECT_URI")
            config["redirect_uris"] = [redirect] if redirect else []
        return config
    return None
