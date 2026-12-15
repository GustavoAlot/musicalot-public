"""Safe response classification shared by official YouTube reads and writes."""
from __future__ import annotations


class ConnectionIssue(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RequestRejected(ConnectionIssue):
    """The API explicitly rejected this request; its mutation was not performed."""


class PlaylistConflict(RequestRejected):
    """A conflict must be reconciled with the remote sequence before any retry."""


def parse_response(response) -> dict:
    try:
        data = response.json()
    except ValueError:
        raise ConnectionIssue("invalid_response", "O Google retornou uma resposta inesperada. Tente Verificar conexão novamente.") from None
    if not isinstance(data, dict):
        raise ConnectionIssue("invalid_response", "O Google retornou uma resposta inesperada. Tente novamente.")
    error = data.get("error", {})
    if not isinstance(error, dict):
        error = {}
    reasons = {item.get("reason") for item in error.get("errors", []) if isinstance(item, dict)}
    reasons.update(item.get("reason") for item in error.get("details", []) if isinstance(item, dict))
    if reasons & {"accessNotConfigured", "SERVICE_DISABLED"}:
        raise RequestRejected("youtube_api_disabled", "A YouTube Data API v3 está desativada no projeto Google deste cliente OAuth. Ative-a no Google Cloud e depois clique em Verificar conexão. A autorização já está salva; não é necessário importar o JSON novamente.")
    if response.status_code == 401:
        raise RequestRejected("authorization_expired", "A autorização Google expirou ou foi revogada. Reconecte sua conta.")
    if reasons & {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}:
        raise RequestRejected("permission_missing", "A permissão de acesso ao YouTube não foi concedida. Reconecte e permita o acesso solicitado.")
    if reasons & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"} or response.status_code == 429:
        raise RequestRejected("google_rate_limit", "O Google atingiu o limite de requisições deste projeto. O progresso foi preservado; retome quando a cota estiver disponível. Reconectar a conta não aumenta essa cota.")
    if "videoAlreadyInPlaylist" in reasons:
        raise PlaylistConflict("video_already_in_playlist", "O YouTube recusou uma ocorrência repetida desta versão. A importação foi pausada para preservar a faixa; nenhuma ocorrência foi pulada automaticamente.")
    if response.status_code == 409:
        raise PlaylistConflict("playlist_conflict", "O YouTube informou um conflito ao atualizar a playlist. O progresso foi salvo e o conteúdo será conferido antes de continuar. Aguarde alguns instantes e use Continuar importação.")
    if response.status_code == 404:
        raise RequestRejected("resource_missing", "A playlist ou música não está disponível para esta conta no YouTube.")
    if 400 <= response.status_code < 500:
        raise RequestRejected("google_request_rejected", f"O Google recusou a operação (HTTP {response.status_code}). Confira o acesso à playlist e os dados selecionados.")
    if not 200 <= response.status_code < 300:
        raise ConnectionIssue("google_api_unavailable", "Não foi possível verificar a conta na API do YouTube. Tente novamente em alguns instantes.")
    return data


def account_profile(data: dict) -> dict:
    items = data.get("items", [])
    if not items:
        raise ConnectionIssue("youtube_channel_missing", "Nenhum canal YouTube foi encontrado nesta conta. Abra o YouTube com essa conta e conclua sua configuração antes de verificar novamente.")
    snippet = items[0].get("snippet", {})
    handle = snippet.get("customUrl")
    profile = {"accountName": snippet.get("title") or "Conta YouTube", "channelHandle": handle if isinstance(handle, str) and handle.startswith("@") else None}
    if isinstance(items[0].get("id"), str):
        profile["channelId"] = items[0]["id"]
    return profile


def read_account(authorization: str, session) -> dict:
    if not authorization.startswith("Bearer "):
        raise ConnectionIssue("authorization_missing", "Reconecte sua conta pelo Google antes de verificar o YouTube Music.")
    response = session.get(
        "https://www.googleapis.com/youtube/v3/channels",
        params={"part": "id,snippet", "mine": "true"},
        headers={"Authorization": authorization}, timeout=30,
    )
    return account_profile(parse_response(response))
