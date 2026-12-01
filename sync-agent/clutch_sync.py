#!/usr/bin/env python3
"""
ClutchCS2 Desktop Sync Agent (stdlib only).
Reads real (non-demo) statistics directly from %LocalAppData%\Clutch\clutch.db
via a safe SQLite backup copy (never locks or modifies ClutchCS2) and pushes
a gzipped JSON snapshot to the ClutchCS2 Web API.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def default_clutch_db_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Clutch" / "clutch.db"
    return Path.home() / "AppData" / "Local" / "Clutch" / "clutch.db"


def _copy_db_safely(src_path: Path, dst_path: Path) -> None:
    """Uses sqlite3 online backup API so WAL transactions from running ClutchCS2 are preserved cleanly."""
    if not src_path.is_file():
        raise FileNotFoundError(f"База данных ClutchCS2 не найдена: {src_path}")
    uri = f"file:{src_path.as_posix()}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True, timeout=10.0) as src_conn:
            with sqlite3.connect(dst_path) as dst_conn:
                src_conn.backup(dst_conn)
    except sqlite3.Error:
        shutil.copy2(src_path, dst_path)


def extract_snapshot(db_path: Path) -> dict[str, Any]:
    """Extracts ONLY real data (IsDemoData = 0 and Source != 3) from ClutchCS2 clutch.db."""
    with tempfile.TemporaryDirectory(prefix="clutch_sync_") as tmpdir:
        tmp_db = Path(tmpdir) / "clutch_copy.db"
        _copy_db_safely(db_path, tmp_db)

        conn = sqlite3.connect(tmp_db)
        conn.row_factory = sqlite3.Row
        try:
            tables = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "Matches" not in tables:
                raise RuntimeError("В указанном SQLite-файле отсутствует таблица Matches (не база ClutchCS2).")

            profiles: list[dict[str, Any]] = []
            if "PlayerProfiles" in tables:
                profiles = [
                    dict(r)
                    for r in conn.execute("SELECT * FROM PlayerProfiles WHERE IsDemoData = 0").fetchall()
                ]

            match_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM Matches WHERE IsDemoData = 0 AND Source != 3 ORDER BY PlayedAtUtc ASC"
                ).fetchall()
            ]
            match_ids = [int(m["Id"]) for m in match_rows]

            def group_by_match(table_name: str, extra_order: str = "") -> dict[int, list[dict[str, Any]]]:
                if table_name not in tables or not match_ids:
                    return {}
                out: dict[int, list[dict[str, Any]]] = {}
                order_clause = f" ORDER BY {extra_order}" if extra_order else ""
                rows = conn.execute(f"SELECT * FROM {table_name}{order_clause}").fetchall()
                valid = set(match_ids)
                for r in rows:
                    d = dict(r)
                    mid = int(d["MatchRecordId"])
                    if mid in valid:
                        out.setdefault(mid, []).append(d)
                return out

            pstats_map = group_by_match("MatchPlayerStats")
            rounds_map = group_by_match("Rounds", "RoundNumber ASC")
            c_rounds_map = group_by_match("CoachRounds", "RoundNumber ASC")
            c_kills_map = group_by_match("CoachKills", "RoundNumber ASC, TimeInRound ASC")
            c_grenades_map = group_by_match("CoachGrenades", "RoundNumber ASC, TimeInRound ASC")
            c_tracks_map = group_by_match("CoachTracks", "RoundNumber ASC")
            c_findings_map = group_by_match("CoachFindings", "RoundNumber ASC, TimeInRound ASC")
            c_analyses_map = group_by_match("CoachAnalyses")

            matches_payload: list[dict[str, Any]] = []
            for m in match_rows:
                mid = int(m["Id"])
                m_out = dict(m)
                m_out["PlayerStats"] = pstats_map.get(mid, [])
                m_out["Rounds"] = rounds_map.get(mid, [])

                tracks_encoded = []
                for tr in c_tracks_map.get(mid, []):
                    raw_blob = tr.get("Samples")
                    b64 = base64.b64encode(bytes(raw_blob)).decode("ascii") if raw_blob else ""
                    tracks_encoded.append({
                        "RoundNumber": tr["RoundNumber"],
                        "SteamId": tr["SteamId"],
                        "Side": tr["Side"],
                        "SamplesBase64": b64,
                    })

                coach_obj: dict[str, Any] = {}
                if mid in c_rounds_map:
                    coach_obj["Rounds"] = c_rounds_map[mid]
                if mid in c_kills_map:
                    coach_obj["Kills"] = c_kills_map[mid]
                if mid in c_grenades_map:
                    coach_obj["Grenades"] = c_grenades_map[mid]
                if tracks_encoded:
                    coach_obj["Tracks"] = tracks_encoded
                if mid in c_findings_map:
                    coach_obj["Findings"] = c_findings_map[mid]
                if mid in c_analyses_map and c_analyses_map[mid]:
                    coach_obj["Analysis"] = c_analyses_map[mid][0]

                if coach_obj:
                    m_out["Coach"] = coach_obj
                matches_payload.append(m_out)

            return {
                "schema_version": "1.0",
                "desktop_version": "1.8.0",
                "exported_at_utc": datetime.now(timezone.utc).isoformat(),
                "source_host": platform.node(),
                "profiles": profiles,
                "matches": matches_payload,
            }
        finally:
            conn.close()


def upload_snapshot(api_url: str, sync_key: str, snapshot: dict[str, Any], timeout: int = 45) -> dict[str, Any]:
    endpoint = api_url.rstrip("/") + "/api/sync/upload"
    raw_json = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(raw_json, compresslevel=6)

    req = urllib.request.Request(
        endpoint,
        data=compressed,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Content-Encoding": "gzip",
            "X-Sync-Key": sync_key,
            "User-Agent": "ClutchCS2-SyncAgent/1.8.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                body = gzip.decompress(body)
            return json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} от сервера {endpoint}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Не удалось подключиться к {endpoint}: {exc.reason}") from exc


def load_config(config_path: Path | None) -> dict[str, Any]:
    if not config_path:
        default_cfg = Path(__file__).resolve().parent / "sync_config.json"
        if default_cfg.is_file():
            config_path = default_cfg
    if config_path and config_path.is_file():
        return json.loads(config_path.read_text(encoding="utf-8"))
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="ClutchCS2 Desktop Sync Agent")
    parser.add_argument("--config", help="Путь к sync_config.json")
    parser.add_argument("--db", help="Путь к clutch.db (по умолчанию %%LocalAppData%%\\Clutch\\clutch.db)")
    parser.add_argument("--api-url", help="URL веб-сервера ClutchCS2 (например https://your-api.onrender.com)")
    parser.add_argument("--sync-key", help="Ключ X-Sync-Key")
    parser.add_argument("--once", action="store_true", help="Выполнить разовую синхронизацию и выйти")
    parser.add_argument("--watch", action="store_true", help="Отслеживать изменения clutch.db и синхронизировать автоматически")
    parser.add_argument("--interval", type=int, default=15, help="Интервал проверки файла в секундах (для --watch)")
    parser.add_argument("--export", help="Экспортировать снапшот в локальный JSON-файл без отправки на сервер")
    args = parser.parse_args()

    cfg = load_config(Path(args.config) if args.config else None)
    db_raw = args.db or cfg.get("db_path") or ""
    db_path = Path(os.path.expandvars(db_raw)).expanduser() if db_raw else default_clutch_db_path()
    api_url = (args.api_url or cfg.get("api_url") or "").strip()
    sync_key = (args.sync_key or cfg.get("sync_key") or "").strip()
    interval = max(5, int(args.interval or cfg.get("poll_interval_seconds", 15)))

    if args.export:
        snap = extract_snapshot(db_path)
        out_path = Path(args.export)
        out_path.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"[OK] Экспортировано реальных матчей: {len(snap['matches'])}, профилей: {len(snap['profiles'])} -> {out_path}"
        )
        return 0

    if not api_url or not sync_key:
        print(
            "Ошибка: укажите api_url и sync_key в sync_config.json или через аргументы --api-url и --sync-key.",
            file=sys.stderr,
        )
        return 2

    def run_sync_once() -> None:
        snap = extract_snapshot(db_path)
        res = upload_snapshot(api_url, sync_key, snap)
        ts = datetime.now().strftime("%H:%M:%S")
        print(
            f"[{ts}] Синхронизация OK | новых матчей: {res.get('matches_imported')}, "
            f"обновлено: {res.get('matches_updated')}, с разбором .dem: {res.get('coach_matches_synced')}, "
            f"профилей: {res.get('profiles_upserted')}"
        )

    if args.watch and not args.once:
        print(f"ClutchCS2 Sync Agent запущен в режиме наблюдения за: {db_path}")
        print(f"Сервер: {api_url} | Интервал проверки: {interval} с. Нажмите Ctrl+C для остановки.")
        last_sig: tuple[int, int] | None = None
        while True:
            try:
                if db_path.is_file():
                    st = db_path.stat()
                    wal_path = Path(str(db_path) + "-wal")
                    wal_mtime = wal_path.stat().st_mtime_ns if wal_path.is_file() else 0
                    sig = (st.st_mtime_ns + wal_mtime, st.st_size)
                    if sig != last_sig:
                        run_sync_once()
                        last_sig = sig
                else:
                    print(f"[Ожидание] Файл {db_path} ещё не создан...")
            except KeyboardInterrupt:
                print("\nОстановка синхронизации.")
                return 0
            except Exception as exc:
                print(f"[Ошибка синхронизации] {exc}", file=sys.stderr)
            time.sleep(interval)
    else:
        run_sync_once()
        return 0


if __name__ == "__main__":
    sys.exit(main())
