from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

from werkzeug.serving import run_simple

from .config import Settings
from .db import Database
from .server import create_app


def main() -> int:
    parser = argparse.ArgumentParser(prog="clutch-web", description="ClutchCS2 Web Backend CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Запустить HTTP-сервер API")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("--direct-db", default=None, help="Путь к локальному %LocalAppData%\\Clutch\\clutch.db")
    p_serve.add_argument("--frontend-dir", default=None, help="Папка со статическим фронтендом")

    p_user = sub.add_parser("init-user", help="Создать или обновить пользователя для входа с телефона")
    p_user.add_argument("--username", required=True)
    p_user.add_argument("--password", required=True)

    p_key = sub.add_parser("rotate-sync-key", help="Сгенерировать новый X-Sync-Key для десктопного агента")
    p_key.add_argument("--key", default=None, help="Задать ключ вручную (иначе сгенерируется случайный)")

    args = parser.parse_args()
    settings = Settings.from_env()

    if args.cmd == "init-user":
        db = Database(settings)
        db.upsert_user(args.username, args.password)
        print(f"OK: пользователь '{args.username}' создан/обновлён в {settings.db_path}")
        return 0

    if args.cmd == "rotate-sync-key":
        db = Database(settings)
        raw_key = args.key or f"clutch_sync_{secrets.token_urlsafe(24)}"
        db.set_sync_key(raw_key)
        print("Новый X-Sync-Key (сохраните в sync_config.json, в БД хранится только SHA-256):")
        print(raw_key)
        return 0

    if args.cmd == "serve":
        if args.host:
            settings.host = args.host
        if args.port:
            settings.port = args.port
        if args.direct_db:
            settings.direct_db_path = args.direct_db
        if args.frontend_dir:
            settings.serve_frontend_dir = str(Path(args.frontend_dir).resolve())
        app = create_app(settings)
        print(f"ClutchCS2 Web API запущен на http://{settings.host}:{settings.port} (режим: {'direct' if settings.is_direct_mode else 'cloud'})")
        run_simple(settings.host, settings.port, app, threaded=True, use_reloader=False)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
