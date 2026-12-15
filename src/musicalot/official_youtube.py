"""Official YouTube Data API adapter. Authenticated operations never use web cookies."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from pathlib import Path

import requests

from .credentials import client_config
from .google_api import ConnectionIssue, RequestRejected, account_profile, parse_response


class OfficialYouTube:
    batch_size = 1
    explicit_positions = True
    provider_name = "youtube_data_api"
    base_url = "https://www.googleapis.com/youtube/v3/"

    def __init__(self, auth_path: Path, session, *, token_store=None, config=None):
        self.auth_path, self.session = auth_path, session
        self.token_store, self._token = token_store, None
        self.config = config or client_config(auth_path.parent / "client.json")
        if not self.config:
            raise ConnectionIssue("client_missing", "Configure o cliente Google antes de conectar sua conta.")
        self._token_lock = threading.Lock()
        self._request_lock = threading.Lock()
        self._last = 0.0

    def _authorization(self):
        with self._token_lock:
            try:
                token = (self._token or self.token_store.load()) if self.token_store is not None else json.loads(self.auth_path.read_text(encoding="utf-8"))
                if not token.get("access_token") or not token.get("refresh_token"):
                    raise ValueError()
                expires_at = int(token.get("expires_at", 0))
            except (OSError, ValueError, AttributeError):
                raise ConnectionIssue("authorization_missing", "Reconecte sua conta pelo Google.") from None
            if expires_at <= time.time() + 60:
                response = self.session.post("https://oauth2.googleapis.com/token", data={
                    "client_id": self.config["client_id"], "client_secret": self.config["client_secret"],
                    "refresh_token": token["refresh_token"], "grant_type": "refresh_token",
                }, timeout=30)
                try:
                    fresh = response.json()
                    if response.status_code != 200 or not fresh.get("access_token") or fresh.get("error"):
                        raise ValueError()
                    from .auth import normalize_token, save_token
                    token.update(fresh)
                    if self.token_store is None:
                        save_token(token, self.auth_path)
                    else:
                        token = normalize_token(token)
                        self.token_store.save(token)
                except (ValueError, AttributeError):
                    raise ConnectionIssue("authorization_expired", "Não foi possível renovar a autorização Google. Reconecte sua conta.") from None
            self._token = token
            return "Bearer " + token["access_token"]

    def _request(self, method, resource, *, params=None, body=None, write=False):
        with self._request_lock:
            for attempt in range(5):
                authorization = self._authorization()
                if write and self.token_store is not None:
                    self.token_store.assert_owner()
                time.sleep(max(0, 0.25 - (time.monotonic() - self._last)))
                self._last = time.monotonic()
                try:
                    response = self.session.request(method, self.base_url + resource,
                        params=params, json=body, headers={"Authorization": authorization}, timeout=30)
                except (requests.Timeout, requests.ConnectionError):
                    if write or attempt == 4:
                        raise ConnectionIssue("request_unconfirmed", "Não recebemos confirmação do YouTube. O progresso foi salvo; a retomada verificará a playlist antes de repetir qualquer adição.") from None
                    time.sleep(min(30, 2 ** attempt) + random.random())
                    continue
                if not write and response.status_code >= 500 and attempt < 4:
                    try:
                        delay = float(response.headers.get("Retry-After", 0))
                    except ValueError:
                        delay = 0
                    if delay > 120:
                        raise ConnectionIssue("google_api_unavailable", "O YouTube solicitou uma espera longa. Tente novamente mais tarde.")
                    time.sleep(max(delay, min(30, 2 ** attempt) + random.random()))
                    continue
                return parse_response(response)

    def _pages(self, resource, params):
        params = dict(params) | {"maxResults": 50}
        seen = set()
        while True:
            data = self._request("GET", resource, params=params)
            yield from data.get("items", [])
            cursor = data.get("nextPageToken")
            if not cursor:
                return
            if cursor in seen:
                raise ConnectionIssue("pagination_failed", "O YouTube repetiu uma página. A operação foi interrompida para preservar a ordem.")
            seen.add(cursor)
            params["pageToken"] = cursor

    def account(self):
        return account_profile(self._request("GET", "channels", params={"part": "id,snippet", "mine": "true"}))

    def create(self, title, description):
        data = self._request("POST", "playlists", params={"part": "snippet,status"}, body={
            "snippet": {"title": title, "description": description}, "status": {"privacyStatus": "private"},
        }, write=True)
        identity = data.get("id")
        if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", identity):
            raise ConnectionIssue("creation_unconfirmed", "O YouTube não retornou o ID da playlist. Retome para recuperar a criação antes de tentar novamente.")
        return identity

    def add(self, playlist_id, videos, position=None):
        if len(videos) != 1 or position is None or position < 0:
            raise ValueError("A API oficial adiciona uma faixa por vez, com posição explícita e progresso salvo.")
        data = self._request("POST", "playlistItems", params={"part": "snippet"}, body={"snippet": {
            "playlistId": playlist_id, "position": position,
            "resourceId": {"kind": "youtube#video", "videoId": videos[0]},
        }}, write=True)
        if not data.get("id") or data.get("snippet", {}).get("resourceId", {}).get("videoId") != videos[0]:
            raise ConnectionIssue("addition_unconfirmed", "A adição não foi confirmada pelo YouTube; retome para verificar o resultado antes de repetir.")
        return data

    def playlist(self, identity):
        data = self._request("GET", "playlists", params={"part": "snippet,status,contentDetails", "id": identity})
        if not data.get("items"):
            raise RequestRejected("playlist_missing", "A playlist não foi encontrada nesta conta do YouTube.")
        metadata = data["items"][0]
        items = list(self._pages("playlistItems", {"part": "snippet,contentDetails", "playlistId": identity}))
        positions = [item.get("snippet", {}).get("position") for item in items]
        if positions != list(range(len(items))):
            raise ConnectionIssue("playlist_order_changed", "A ordem da playlist remota mudou durante a leitura. Retome para conferir novamente.")
        expected = metadata.get("contentDetails", {}).get("itemCount")
        if expected is not None and expected != len(items):
            raise ConnectionIssue("playlist_count_changed", "A quantidade de músicas mudou durante a leitura. Retome para conferir novamente.")
        return {"id": identity, "title": metadata.get("snippet", {}).get("title"),
                "description": metadata.get("snippet", {}).get("description", ""),
                "tracks": [{"videoId": item.get("contentDetails", {}).get("videoId") or item.get("snippet", {}).get("resourceId", {}).get("videoId")} for item in items]}

    def library(self):
        return [{"playlistId": item["id"], "title": item.get("snippet", {}).get("title", "")}
                for item in self._pages("playlists", {"part": "snippet", "mine": "true"})]
