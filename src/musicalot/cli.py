from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="musicalot", description="Playlists por arquivos CSV/JSON, gratuitamente e localmente.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    subs = parser.add_subparsers(dest="command", required=True)
    export = subs.add_parser("export", help="Extrair uma playlist pública do Spotify sem login.")
    export.add_argument("url")
    export.add_argument("--output", type=Path, default=Path("exports/playlist"))
    prepare = subs.add_parser("prepare", help="Buscar correspondências sem modificar contas; pode retomar.")
    prepare.add_argument("file", type=Path)
    prepare.add_argument("--limit", type=int)
    review = subs.add_parser("review", help="Revisar uma posição duvidosa.")
    review.add_argument("job")
    review.add_argument("position", type=int)
    choice = review.add_mutually_exclusive_group(required=True)
    choice.add_argument("--video-id")
    choice.add_argument("--skip", action="store_true")
    apply = subs.add_parser("apply", help="Criar playlist privada e adicionar faixas aprovadas; pode retomar.")
    apply.add_argument("job")
    apply.add_argument("--auth", type=Path, default=Path("secrets/oauth.json"))
    apply.add_argument("--confirm", action="store_true")
    apply.add_argument("--retry-uncertain", action="store_true")
    report = subs.add_parser("report", help="Mostrar relatório com todos os candidatos.")
    report.add_argument("job")
    attach = subs.add_parser("attach", help="Recuperar ID de uma criação sem resposta.")
    attach.add_argument("job")
    attach.add_argument("playlist_id")
    attach.add_argument("--auth", type=Path, default=Path("secrets/oauth.json"))
    auth = subs.add_parser("auth", help="Conectar conta pelo site oficial do Google.")
    auth.add_argument("--output", type=Path, default=Path("secrets/oauth.json"))
    transfer = subs.add_parser("transfer", help="Exportar, salvar os arquivos e preparar importação; exige apply separado.")
    transfer.add_argument("url")
    transfer.add_argument("--output", type=Path, default=Path("exports/playlist"))
    transfer.add_argument("--limit", type=int)
    serve = subs.add_parser("serve", help="Iniciar o servidor; MUSICALOT_ENV escolhe local (padrão) ou production.")
    serve.add_argument("--port", type=int)
    production = subs.add_parser("production", help="Atalho para iniciar explicitamente o modo production.")
    production.add_argument("--port", type=int)
    args = parser.parse_args(argv)
    try:
        mode = os.getenv("MUSICALOT_ENV", "local").strip().lower() if args.command == "serve" else None
        if args.command == "serve" and mode not in ("local", "production"):
            raise ValueError("MUSICALOT_ENV deve ser local ou production.")
        if args.command == "production" or args.command == "serve" and mode == "production":
            import uvicorn
            port = args.port if args.port is not None else int(os.getenv("PORT", "10000"))
            if not 1 <= port <= 65535:
                raise ValueError("Porta de produção inválida.")
            uvicorn.run("musicalot.public:create_public_app",factory=True,host="0.0.0.0",port=port,
                        workers=1,access_log=False,proxy_headers=True,
                        forwarded_allow_ips=os.getenv("FORWARDED_ALLOW_IPS","127.0.0.1"),
                        timeout_graceful_shutdown=90)
            return 0
        if args.command == "serve":
            import uvicorn
            from .web import create_app
            port = args.port if args.port is not None else 8765
            if not 1 <= port <= 65535:
                raise ValueError("Porta local inválida.")
            uvicorn.run(create_app(args.data_dir), host="127.0.0.1", port=port, access_log=False)
            return 0
        if args.command == "auth":
            from .auth import start, finish
            import webbrowser
            credentials, code = start()
            print(f"Abra {code['verification_url']} e informe o código {code['user_code']}. A senha é fornecida somente ao Google.", flush=True)
            webbrowser.open(code["verification_url"])
            finish(credentials, code, args.output)
            print("Conta conectada; credenciais salvas localmente em secrets/.")
            return 0
        if args.command in ("export", "transfer"):
            from .extractor import export_playlist
            result = export_playlist(args.url, args.output, args.data_dir, lambda e: print(json.dumps(e, ensure_ascii=True), flush=True))
            if args.command == "export":
                print(json.dumps(result, ensure_ascii=True, indent=2))
                return 0
            args.file = Path(result["json"])
        from .store import Store
        from .importer import Importer
        from .youtube import YouTube
        store = Store(args.data_dir)
        youtube = YouTube(store, args.auth) if args.command in ("apply", "attach") else (YouTube(store) if args.command in ("prepare", "transfer") else None)
        importer = Importer(store, youtube, lambda e: print(json.dumps(e, ensure_ascii=True), flush=True))
        if args.command in ("prepare", "transfer"):
            result = importer.prepare(args.file, args.limit)
            importer.save_report(result["id"])
        elif args.command == "review":
            result = importer.review(args.job, args.position, args.video_id, args.skip)
            importer.save_report(args.job)
        elif args.command == "apply":
            result = importer.apply(args.job, args.confirm, args.retry_uncertain)
        elif args.command == "attach":
            importer.attach(args.job, args.playlist_id)
            result = importer.report(args.job)
        else:
            result = importer.report(args.job, detailed=True)
            importer.save_report(args.job)
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except KeyboardInterrupt:
        print("Interrompido; progresso preservado para retomada.", file=sys.stderr)
        return 130
    except Exception as exc:
        # Exception strings from HTTP libraries may contain sensitive headers/URLs.
        message = str(exc) if isinstance(exc, (ValueError, FileNotFoundError)) else f"Falha {type(exc).__name__}; verifique conexão e autenticação local."
        print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
