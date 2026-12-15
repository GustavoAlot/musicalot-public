"""Local-only FastAPI UI; one worker, durable task descriptions, explicit writes."""
from __future__ import annotations

import json
import secrets
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .extractor import export_playlist, playlist_id
from .files import load_playlist, now
from .importer import Importer
from .store import Store
from .youtube import YouTube
from .credentials import client_config, parse_client, private_write
from .auth import BrowserOAuth
from .matching import MATCH_POLICY
from .google_api import ConnectionIssue


class ExportRequest(BaseModel):
    url: str
    transfer: bool = False
    limit: int | None = Field(default=None, ge=1)


class ReviewRequest(BaseModel):
    position: int = Field(ge=1)
    video_id: str | None = None
    skip: bool = False


class ApplyRequest(BaseModel):
    confirm: bool = False
    retry_uncertain: bool = False


def create_app(data_dir: Path = Path("data"), *, store_override=None, shared_executor=None, local_security=True, max_tasks=None, max_tracks=None, max_upload_bytes=100_000_000):
    store = store_override if store_override is not None else Store(data_dir.resolve())
    data_dir = store.directory
    auth_path = data_dir.parent / "secrets" / "oauth.json"
    client_path = auth_path.parent / "client.json"
    browser_oauth = BrowserOAuth(auth_path)
    app = FastAPI(title="Musicalot", docs_url=None, redoc_url=None, openapi_url=None)
    if local_security:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    csrf = secrets.token_urlsafe(32)
    executor = shared_executor if shared_executor is not None else ThreadPoolExecutor(max_workers=1, thread_name_prefix="musicalot")
    active, guards = {}, threading.Lock()
    writing = set()
    auth_state = {"stage": "idle"}
    auth_cancel = threading.Event()

    migrated = {}
    importer = Importer(store, None)
    for job in store.values("imports"):
        if job.get("match_policy") != MATCH_POLICY:
            try:
                report = importer.reclassify(job["id"])
            except ValueError:
                continue  # Another process holds this import; it will update on its next preparation.
            if report.get("match_policy") == MATCH_POLICY:
                migrated[job["id"]] = report
                importer.save_report(job["id"])

    for task in store.values("tasks"):
        if task.get("import_id") in migrated:
            task.update(progress=migrated[task["import_id"]], updated_at=now())
            store.put("tasks", task["id"], task)
        if task["status"] in ("running", "queued"):
            task.update(status="paused", message="Servidor reiniciado. Retome a operação.")
            store.put("tasks", task["id"], task)

    @app.middleware("http")
    async def request_security(request: Request, call_next):
        if local_security and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("X-Musicalot-Token") != csrf:
                return JSONResponse({"detail": "Recarregue a página local para autorizar esta ação."}, status_code=403)
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
                return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    def task_get(identity):
        task = store.get("tasks", identity)
        if not task:
            raise HTTPException(404, "Operação não encontrada.")
        return task

    def patch(identity, **changes):
        task = task_get(identity)
        task.update(changes | {"updated_at": now()})
        store.put("tasks", identity, task)
        return task

    def submit(identity, action="prepare", retry_uncertain=False):
        with guards:
            if identity in active:
                raise ValueError("Operação já está em execução.")
            event = threading.Event()
            active[identity] = event
            if action == "apply":
                writing.add(identity)
            patch(identity, status="queued", message=None)

        def work():
            task = task_get(identity)
            try:
                with store.lock("task-" + identity):
                    patch(identity, status="running")
                    def progress(value):
                        if max_tracks is not None and value.get("total", 0) > max_tracks:
                            raise ValueError(f"O beta público aceita até {max_tracks} faixas por operação.")
                        if event.is_set() and "extracted" in value:
                            raise InterruptedError()
                        updates = {"progress": value}
                        if "id" in value:
                            updates["import_id"] = value["id"]
                        patch(identity, **updates)

                    importer = None
                    if action == "apply":
                        if not has_tokens():
                            raise ValueError("Conecte sua conta do YouTube Music primeiro.")
                        importer = Importer(store, YouTube(store, auth_path), progress, event.is_set)
                        result = importer.apply(task["import_id"], confirmed=True, retry_uncertain=retry_uncertain)
                    else:
                        if task["mode"] in ("export", "transfer") and not task.get("intermediate"):
                            identity_spotify = playlist_id(task["url"])
                            with store.lock("export-" + identity_spotify):
                                intermediate = export_playlist(task["url"], data_dir / "exports" / identity, data_dir, progress)
                            if max_tracks is not None and intermediate["extracted"] > max_tracks:
                                raise ValueError(f"O beta público aceita até {max_tracks} faixas por operação.")
                            task = patch(identity, intermediate=intermediate, source=intermediate["json"])
                        if task["mode"] == "export":
                            patch(identity, status="complete", progress=task["intermediate"])
                            return
                        importer = Importer(store, YouTube(store), progress, event.is_set)
                        result = importer.prepare(Path(task["source"]), task.get("limit"))
                        patch(identity, import_id=result["id"])
                    if importer:
                        importer.save_report(result["id"])
                    patch(identity, status="paused" if result["stage"] == "paused" else ("complete" if result["stage"] == "complete" else "review"), progress=result)
            except InterruptedError:
                patch(identity, status="paused", message="Operação pausada; os dados recuperados foram preservados.")
            except Exception as exc:
                message = str(exc) if isinstance(exc, ValueError) else f"Falha {type(exc).__name__}. Verifique conexão/autenticação e retome a operação."
                patch(identity, status="failed", message=message)
            finally:
                with guards:
                    active.pop(identity, None)
                    writing.discard(identity)
        try:
            executor.submit(work)
        except Exception:
            with guards:
                active.pop(identity, None)
                writing.discard(identity)
            patch(identity, status="paused", message="A fila está cheia. Tente retomar em alguns instantes.")
            raise ValueError("A fila está cheia. Tente novamente em alguns instantes.") from None

    def new_task(**fields):
        if not local_security and active:
            raise ValueError("Aguarde ou pause sua operação atual antes de iniciar outra.")
        if max_tasks is not None and len(store.values("tasks")) >= max_tasks:
            raise ValueError("O histórico atingiu o limite desta instalação. Exclua seus dados antes de iniciar novas operações.")
        identity = uuid.uuid4().hex
        task = {"id": identity, "created_at": now(), "status": "queued", "progress": {}, "message": None} | fields
        store.put("tasks", identity, task)
        submit(identity)
        return task_get(identity)

    @app.get("/api/config")
    def config():
        account = store.get("settings", "google-account")
        credentials = getattr(store, "oauth_config", None) or client_config(client_path)
        authorized = has_tokens()
        return {"csrf": csrf, "oauth_configured": bool(credentials), "oauth_method": credentials["kind"] if credentials else None,
                "connected": authorized and bool(account), "tokens_saved": authorized,
                "account": account if authorized else None, "auth": auth_state}

    def has_tokens():
        token_store = getattr(store, "token_store", None)
        return token_store.exists() if token_store is not None else auth_path.exists()

    def destination_idle():
        with guards:
            if writing:
                raise ValueError("Aguarde ou pause a adição de músicas antes de mudar a conexão Google.")

    def verify_account():
        if not has_tokens():
            raise ValueError("Conecte sua conta com Google primeiro.")
        auth_state.update(stage="verifying")
        try:
            info = YouTube(store, auth_path).account()
            account = {"name": str(info.get("accountName", "Conta YouTube Music")), "handle": info.get("channelHandle"), "checked_at": now()}
            store.put("settings", "google-account", account)
            auth_state.clear()
            auth_state.update(stage="connected")
            return account
        except ConnectionIssue as exc:
            store.put("settings", "google-account", None)
            auth_state.clear()
            auth_state.update(stage="verification_failed", message=str(exc), error_code=exc.code)
            raise ValueError(str(exc)) from None
        except Exception:
            store.put("settings", "google-account", None)
            auth_state.clear()
            auth_state.update(stage="verification_failed", message="Google autorizou o acesso, mas não conseguimos validar a conta no YouTube Music. Tente Verificar conexão ou reconecte.")
            raise ValueError(auth_state["message"]) from None

    @app.post("/api/auth/client")
    async def configure_client(file: UploadFile = File(...)):
        destination_idle()
        try:
            raw = await file.read(65_537)
            if len(raw) > 65_536:
                raise ValueError("O arquivo de configuração Google deve ter no máximo 64 KB.")
            try:
                credentials = parse_client(json.loads(raw.decode("utf-8-sig")))
            except (UnicodeError, json.JSONDecodeError):
                raise ValueError("Selecione o JSON de credenciais OAuth baixado do Google Cloud.") from None
            previous = client_config(client_path)
            browser_oauth.cancel()
            auth_cancel.set()
            if auth_path.exists() and (not previous or any(previous.get(k) != credentials.get(k) for k in ("client_id", "client_secret"))):
                auth_path.unlink(missing_ok=True)
                store.put("settings", "google-account", None)
            private_write(client_path, credentials)
            auth_state.clear()
            auth_state.update(stage="idle")
            return {"oauth_configured": True, "oauth_method": credentials["kind"]}
        finally:
            await file.close()

    @app.post("/api/auth/start")
    def auth_start(request: Request):
        from .auth import start, finish
        destination_idle()
        if auth_state["stage"] == "waiting":
            return auth_state
        credentials_config = client_config(client_path)
        if not credentials_config:
            raise ValueError("Importe o arquivo de configuração Google antes de conectar.")
        if credentials_config["kind"] in ("installed", "web"):
            # Only a validated loopback host reaches this route (TrustedHostMiddleware).
            redirect = str(request.base_url).rstrip("/") + "/api/auth/callback"
            result = browser_oauth.begin(credentials_config, redirect)
            auth_state.clear()
            auth_state.update(result)
            return result
        auth_cancel.clear()
        credentials, code = start()
        auth_state.clear()
        auth_state.update(stage="waiting", method="device", url=code["verification_url"], user_code=code["user_code"])
        def authorize():
            try:
                finish(credentials, code, auth_path, auth_cancel.is_set)
                verify_account()
            except Exception:
                if not auth_cancel.is_set() and auth_state["stage"] != "verification_failed":
                    auth_state.clear()
                    auth_state.update(stage="failed", message="Conexão recusada ou expirada; verifique a configuração Google.")
        threading.Thread(target=authorize, daemon=True).start()
        return auth_state

    @app.get("/api/auth/callback")
    def auth_callback(state: str = "", code: str | None = None, error: str | None = None):
        try:
            browser_oauth.complete(state, code, denied=bool(error))
        except ValueError as exc:
            auth_state.clear()
            auth_state.update(stage="failed", message=str(exc))
            return RedirectResponse("/static/auth-result.html?status=failed", status_code=303)
        try:
            verify_account()
            status = "connected"
        except ValueError:
            status = "verify"
        return RedirectResponse("/static/auth-result.html?status=" + status, status_code=303)

    @app.post("/api/auth/check")
    def check_auth():
        destination_idle()
        return verify_account()

    @app.post("/api/auth/cancel")
    def cancel_auth():
        auth_cancel.set()
        browser_oauth.cancel()
        auth_state.clear()
        auth_state.update(stage="idle")
        return {"ok": True}

    @app.post("/api/auth/disconnect")
    def disconnect():
        destination_idle()
        cancel_auth()
        auth_path.unlink(missing_ok=True)
        store.put("settings", "google-account", None)
        return {"ok": True}

    @app.post("/api/exports")
    def export(body: ExportRequest):
        playlist_id(body.url)
        return new_task(mode="transfer" if body.transfer else "export", url=body.url, limit=body.limit)

    @app.post("/api/imports")
    async def upload(file: UploadFile = File(...)):
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".json", ".csv"):
            raise ValueError("Selecione um CSV ou JSON.")
        path = data_dir / "uploads" / (uuid.uuid4().hex + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        try:
            with path.open("wb") as output:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > max_upload_bytes:
                        raise ValueError("Arquivo excede o limite desta instalação.")
                    output.write(chunk)
            source = load_playlist(path)
            if max_tracks is not None and len(source.tracks) > max_tracks:
                raise ValueError("Playlist excede o limite desta instalação.")
        except Exception as exc:
            path.unlink(missing_ok=True)
            raise ValueError("Arquivo inválido: verifique formato, posições, campos e total de faixas.") from exc
        finally:
            await file.close()
        return new_task(mode="import", source=str(path))

    @app.get("/api/tasks")
    def tasks():
        return sorted(store.values("tasks"), key=lambda task: task["created_at"], reverse=True)

    @app.get("/api/tasks/{identity}")
    def task_detail(identity: str, tracks_revision: str | None = None):
        task = task_get(identity)
        if task.get("import_id"):
            revision = store.revision('tracks:'+task['import_id']) if not local_security else None
            task["report"] = Importer(store, None).report(task["import_id"], detailed=local_security or revision!=tracks_revision)
            if revision is not None:
                task['report']['tracks_revision']=revision
        return task

    @app.post("/api/tasks/{identity}/pause")
    def pause(identity: str):
        task_get(identity)
        with guards:
            if identity in active:
                active[identity].set()
        return {"ok": True}

    @app.post("/api/tasks/{identity}/resume")
    def resume(identity: str):
        task = task_get(identity)
        if task.get("import_id") and Importer(store, None).job(task["import_id"]).get("playlist_id"):
            raise ValueError("Use Importar/retomar e confirme a alteração da playlist de destino.")
        submit(identity)
        return {"ok": True}

    @app.post("/api/tasks/{identity}/review")
    def review(identity: str, body: ReviewRequest):
        task = task_get(identity)
        if not task.get("import_id"):
            raise ValueError("A busca ainda não começou.")
        report = Importer(store, None).review(task["import_id"], body.position, body.video_id, body.skip)
        return patch(identity, progress=report)

    @app.post("/api/tasks/{identity}/apply")
    def apply(identity: str, body: ApplyRequest):
        task = task_get(identity)
        if not body.confirm:
            raise ValueError("Confirme explicitamente a criação/alteração da playlist.")
        if not task.get("import_id") or Importer(store, None).report(task["import_id"])["pending"]:
            raise ValueError("Resolva todas as correspondências pendentes.")
        if not has_tokens() or not store.get("settings", "google-account"):
            raise ValueError("Conecte e verifique sua conta do YouTube Music antes de criar a playlist.")
        submit(identity, "apply", body.retry_uncertain)
        return {"ok": True}

    @app.get("/api/tasks/{identity}/download/{kind}")
    def download(identity: str, kind: str):
        task = task_get(identity)
        if kind in ("csv", "json") and task.get("intermediate"):
            path = Path(task["intermediate"][kind])
        elif kind == "report" and task.get("import_id"):
            path = Importer(store, None).save_report(task["import_id"])
        else:
            raise HTTPException(404, "Arquivo ainda não disponível.")
        return FileResponse(path, filename=(task.get("intermediate", {}).get("name", "playlist") + ("-relatorio.json" if kind == "report" else "." + kind)))

    static = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static), name="static")

    @app.get("/")
    def index():
        return FileResponse(static / "index.html")

    # Expose only useful local internals for integration tests; credentials stay private.
    app.state.store = store
    app.state.executor = executor
    app.state.browser_oauth = browser_oauth
    app.state.config_view = config
    app.state.busy = lambda: bool(active)
    app.state.cancel_all = lambda: [event.set() for event in list(active.values())]
    return app
