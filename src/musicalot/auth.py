"""Google browser OAuth with PKCE, plus legacy device authorization for the CLI."""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse

from .credentials import private_write
from .youtube import oauth_credentials


def normalize_token(raw: dict) -> dict:
    if not all(raw.get(k) for k in ("access_token", "refresh_token", "scope", "token_type", "expires_in")):
        raise ValueError("O Google não retornou a autorização completa. Reconecte e conceda acesso ao YouTube.")
    if "https://www.googleapis.com/auth/youtube" not in raw["scope"].split():
        raise ValueError("A permissão para gerenciar playlists do YouTube não foi concedida.")
    token = {k: raw[k] for k in ("access_token", "refresh_token", "scope", "token_type", "expires_in")}
    token["expires_at"] = int(time.time()) + int(raw["expires_in"])
    return token


def save_token(raw: dict, path: Path):
    private_write(path, normalize_token(raw))


class BrowserOAuth:
    def __init__(self, token_path: Path, session=None):
        from .youtube import TimeoutSession
        self.token_path = token_path
        self.session = session or TimeoutSession()
        self.pending = None
        self.lock = threading.Lock()
        self.generation = 0

    def begin(self, config: dict, redirect_uri: str):
        parsed = urlparse(redirect_uri)
        if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost") or parsed.path != "/api/auth/callback":
            raise ValueError("Endereço local de retorno OAuth inválido.")
        if config["kind"] == "web" and redirect_uri not in config.get("redirect_uris", []):
            raise ValueError("Cadastre este endereço de retorno no cliente Web do Google: " + redirect_uri)
        verifier = secrets.token_urlsafe(64)
        state = secrets.token_urlsafe(32)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        with self.lock:
            self.generation += 1
            self.pending = {"state": state, "verifier": verifier, "config": config, "redirect": redirect_uri,
                            "expires": time.monotonic() + 600, "generation": self.generation}
        query = {"client_id": config["client_id"], "redirect_uri": redirect_uri, "response_type": "code",
                 "scope": "https://www.googleapis.com/auth/youtube", "access_type": "offline",
                 "prompt": "consent select_account", "state": state, "code_challenge": challenge,
                 "code_challenge_method": "S256"}
        return {"stage": "waiting", "method": "browser", "url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(query)}

    def complete(self, state: str, code: str | None, denied=False):
        with self.lock:
            flow = self.pending
            if not flow or not secrets.compare_digest(state, flow["state"]):
                raise ValueError("A resposta Google não corresponde à conexão iniciada. Tente conectar novamente.")
            self.pending = None  # A state/code can be consumed only once, including failures.
        if time.monotonic() >= flow["expires"]:
            raise ValueError("A conexão com Google expirou. Clique em Conectar novamente.")
        if denied or not code:
            raise ValueError("Você cancelou a autorização Google. Sua conta não foi conectada.")
        try:
            response = self.session.post("https://oauth2.googleapis.com/token", data={
                "client_id": flow["config"]["client_id"], "client_secret": flow["config"]["client_secret"],
                "code": code, "code_verifier": flow["verifier"], "redirect_uri": flow["redirect"],
                "grant_type": "authorization_code",
            })
            if response.status_code != 200:
                raise ValueError("Google recusou a conexão. Confira o cliente OAuth e tente novamente.")
            raw = response.json()
            with self.lock:
                if flow["generation"] != self.generation:
                    raise ValueError("A conexão foi cancelada. Nenhuma nova credencial foi salva.")
                save_token(raw, self.token_path)
        except ValueError:
            raise
        except Exception:
            raise ValueError("Não foi possível concluir a conexão com Google. Tente novamente.") from None

    def cancel(self):
        with self.lock:
            self.generation += 1
            self.pending = None


def start():
    credentials = oauth_credentials()
    code = credentials.get_code()
    if not all(k in code for k in ("verification_url", "user_code", "device_code", "expires_in")):
        raise ValueError("Google recusou a configuração OAuth; verifique o cliente TV e os usuários de teste.")
    return credentials, code


def finish(credentials, code, path: Path, cancelled=lambda: False):
    deadline = time.monotonic() + code["expires_in"]
    interval = max(5, code.get("interval", 5))
    while time.monotonic() < deadline and not cancelled():
        time.sleep(interval)
        raw = credentials.token_from_code(code["device_code"])
        error = raw.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        if error or not raw.get("refresh_token"):
            raise ValueError("Autorização Google recusada ou expirada. Inicie a conexão novamente.")
        if cancelled():
            raise ValueError("Autorização interrompida.")
        save_token(raw, path)
        return
    raise ValueError("Autorização interrompida ou expirada.")
