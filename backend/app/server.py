from __future__ import annotations

import gzip
import json
import mimetypes
from pathlib import Path
from typing import Any

from werkzeug.exceptions import HTTPException
from werkzeug.routing import Map, Rule
from werkzeug.wrappers import Request, Response

from .analytics import (
    SIDE_LABELS,
    build_statistical_coach_report,
    calculate_map_stats,
    calculate_overview,
    calculate_progress_series,
    calculate_recent_comparison,
    calculate_side_split,
    calculate_weak_spots,
    serialize_match_summary,
)
from .auth import create_access_token, verify_access_token, verify_password, verify_sync_key
from .coach_engine import (
    analyze_demo_timeline,
    build_personal_training_plan,
    build_radar_payload,
)
from .config import Settings
from .db import Database, parse_iso_dt
from .maps_meta import format_map_name, normalize_map_key
from .sync_service import ingest_snapshot


class ClutchWebApp:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        self.db = Database(self.settings)
        self._coach_cache_rev: int | None = None
        self._coach_cache_data: dict[str, Any] | None = None
        self._frontend_dir = (
            Path(self.settings.serve_frontend_dir).resolve()
            if self.settings.serve_frontend_dir
            else None
        )
        self.url_map = Map([
            Rule("/api/health", endpoint="health", methods=["GET"]),
            Rule("/api/auth/status", endpoint="auth_status", methods=["GET"]),
            Rule("/api/auth/login", endpoint="auth_login", methods=["POST"]),
            Rule("/api/auth/me", endpoint="auth_me", methods=["GET"]),
            Rule("/api/sync/status", endpoint="sync_status", methods=["GET"]),
            Rule("/api/sync/upload", endpoint="sync_upload", methods=["POST"]),
            Rule("/api/dashboard", endpoint="dashboard", methods=["GET"]),
            Rule("/api/matches", endpoint="matches_list", methods=["GET"]),
            Rule("/api/matches/<int:match_id>", endpoint="match_detail", methods=["GET"]),
            Rule("/api/clutches", endpoint="clutches", methods=["GET"]),
            Rule("/api/maps", endpoint="maps", methods=["GET"]),
            Rule("/api/progress", endpoint="progress", methods=["GET"]),
            Rule("/api/coach", endpoint="coach", methods=["GET"]),
        ])

    def _cors_headers(self, request: Request) -> dict[str, str]:
        origin = (request.headers.get("Origin") or "").rstrip("/")
        allowed = self.settings.cors_origins
        allow_origin = "*"
        if "*" not in allowed:
            if origin and origin in allowed:
                allow_origin = origin
            elif allowed:
                allow_origin = allowed[0]
        return {
            "Access-Control-Allow-Origin": allow_origin,
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, Content-Encoding, X-Sync-Key",
            "Access-Control-Max-Age": "86400",
            "Vary": "Origin",
        }

    def _json(self, request: Request, data: Any, status: int = 200) -> Response:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = self._cors_headers(request)
        headers["Cache-Control"] = "no-store"
        if "gzip" in (request.headers.get("Accept-Encoding") or "").lower() and len(body) > 1024:
            body = gzip.compress(body, compresslevel=5)
            headers["Content-Encoding"] = "gzip"
        return Response(body, status=status, mimetype="application/json", headers=headers)

    def _error(self, request: Request, message: str, status: int = 400, code: str = "error") -> Response:
        return self._json(request, {"error": message, "code": code}, status=status)

    def _read_json_body(self, request: Request) -> dict[str, Any]:
        max_bytes = self.settings.max_upload_mb * 1024 * 1024
        raw = request.get_data(cache=False)
        if len(raw) > max_bytes:
            raise ValueError(f"Превышен лимит размера запроса ({self.settings.max_upload_mb} МБ).")
        if (request.headers.get("Content-Encoding") or "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Некорректный JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("Тело запроса должно быть JSON-объектом.")
        return data

    def _get_auth_user(self, request: Request) -> str | None:
        auth_header = request.headers.get("Authorization") or ""
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            payload = verify_access_token(token, self.settings.jwt_secret)
            if payload:
                return str(payload["sub"])
        return None

    def _require_read_auth(self, request: Request) -> tuple[str | None, Response | None]:
        if self.settings.public_read:
            return "public", None
        user = self._get_auth_user(request)
        if not user:
            return None, self._error(request, "Требуется авторизация.", status=401, code="unauthorized")
        return user, None

    def _require_sync_auth(self, request: Request) -> Response | None:
        sync_key = (request.headers.get("X-Sync-Key") or "").strip()
        expected_hash = self.db.get_sync_key_hash()
        if sync_key and expected_hash and verify_sync_key(sync_key, expected_hash):
            return None
        if self._get_auth_user(request):
            return None
        return self._error(request, "Неверный или отсутствующий X-Sync-Key.", status=401, code="invalid_sync_key")

    def _get_coach_computed(self) -> dict[str, Any]:
        rev = self.db.get_revision()
        if self._coach_cache_rev == rev and self._coach_cache_data is not None:
            return self._coach_cache_data

        raw = self.db.get_all_coach_data()
        analyses = raw["analyses"]
        findings = raw["findings"]
        timelines = raw["timelines"]

        all_clutches: list[dict[str, Any]] = []
        all_grenades: list[dict[str, Any]] = []
        computed_findings: list[dict[str, Any]] = []
        computed_analyses: list[dict[str, Any]] = []
        per_match_reports: dict[int, dict[str, Any]] = {}

        for item in timelines:
            m = item["match"]
            mid = int(m["Id"])
            tl = item["timeline"]
            rep = analyze_demo_timeline(
                match_id=mid,
                map_key=m.get("MapName", ""),
                tracked_steam_id=tl["tracked_steam_id"],
                timeline=tl,
                names=item["names"],
            )
            per_match_reports[mid] = rep
            played_at = m.get("PlayedAtUtc", "")
            for cl in rep["clutches"]:
                cl["played_at_utc"] = played_at
                all_clutches.append(cl)
            for gr in rep["grenades"]:
                gr["played_at_utc"] = played_at
                all_grenades.append(gr)
            computed_findings.extend(rep["findings"])
            computed_analyses.append({
                "MatchRecordId": mid,
                "MapKey": normalize_map_key(m.get("MapName")),
                "PlayedAtUtc": played_at,
                "Score": rep["score"],
                "Mistakes": sum(1 for f in rep["findings"] if f["kind"] == 0),
                "GoodPlays": sum(1 for f in rep["findings"] if f["kind"] == 1),
                "Rounds": len(tl["rounds"]),
            })

        # Prefer stored CoachAnalyses / CoachFindings if desktop already ran CoachEngine, else computed
        eff_analyses = analyses if analyses else computed_analyses
        eff_findings = (
            findings
            if findings
            else [
                {
                    "MatchRecordId": f["match_record_id"],
                    "RoundNumber": f["round_number"],
                    "TimeInRound": f["time_in_round"],
                    "Code": f["code"],
                    "Kind": f["kind"],
                    "Severity": f["severity"],
                    "Side": f["side"],
                    "MapKey": f["map_key"],
                    "Title": f["title"],
                    "WhatHappened": f["what_happened"],
                    "WhyItMatters": f["why_it_matters"],
                    "BetterPlay": f["better_play"],
                    "Alternative": f["alternative"],
                }
                for f in computed_findings
            ]
        )

        all_clutches.sort(key=lambda c: (parse_iso_dt(c.get("played_at_utc")), c["round_number"]), reverse=True)
        all_grenades.sort(key=lambda g: (parse_iso_dt(g.get("played_at_utc")), g["round_number"]), reverse=True)

        training_plan = build_personal_training_plan(eff_analyses, eff_findings)

        data = {
            "clutches": all_clutches,
            "grenades": all_grenades,
            "analyses": eff_analyses,
            "findings": eff_findings,
            "training_plan": training_plan,
            "per_match_reports": per_match_reports,
        }
        self._coach_cache_rev = rev
        self._coach_cache_data = data
        return data

    # --- Endpoint Handlers ---

    def handle_health(self, request: Request) -> Response:
        status = self.db.get_sync_status()
        return self._json(request, {
            "status": "ok",
            "service": "ClutchCS2 Web API",
            "version": "1.8.0-web",
            "mode": status["mode"],
            "auth_required": not self.settings.public_read,
            "has_users": self.db.has_any_user(),
            "total_matches": status["total_matches"],
            "last_synced_utc": status["last_synced_utc"],
        })

    def handle_auth_status(self, request: Request) -> Response:
        user = self._get_auth_user(request)
        return self._json(request, {
            "auth_required": not self.settings.public_read,
            "authenticated": bool(user) or self.settings.public_read,
            "username": user or ("public" if self.settings.public_read else None),
            "mode": "direct" if self.settings.is_direct_mode else "cloud",
        })

    def handle_auth_login(self, request: Request) -> Response:
        body = self._read_json_body(request)
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not username or not password:
            return self._error(request, "Укажите логин и пароль.", status=400)
        user = self.db.get_user(username)
        if not user or not verify_password(password, user["PasswordHash"]):
            return self._error(request, "Неверный логин или пароль.", status=401, code="invalid_credentials")
        token, exp = create_access_token(user["Username"], self.settings.jwt_secret, self.settings.token_ttl_hours)
        return self._json(request, {
            "access_token": token,
            "token_type": "bearer",
            "expires_at": exp,
            "username": user["Username"],
        })

    def handle_auth_me(self, request: Request) -> Response:
        user, err = self._require_read_auth(request)
        if err:
            return err
        return self._json(request, {"username": user, "mode": "direct" if self.settings.is_direct_mode else "cloud"})

    def handle_sync_status(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        return self._json(request, self.db.get_sync_status())

    def handle_sync_upload(self, request: Request) -> Response:
        err = self._require_sync_auth(request)
        if err:
            return err
        payload = self._read_json_body(request)
        result = ingest_snapshot(self.db, payload)
        self._coach_cache_rev = None
        return self._json(request, result)

    def handle_dashboard(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        matches = self.db.get_real_matches(include_rounds=True)
        profile = self.db.get_latest_profile()
        overview = calculate_overview(matches)
        comparison = calculate_recent_comparison(matches, 5)
        weak_spots = calculate_weak_spots(matches, max_items=3)
        progress = calculate_progress_series(matches, last_n=12)
        recent_matches = [
            serialize_match_summary(m)
            for m in sorted(matches, key=lambda x: parse_iso_dt(x.get("PlayedAtUtc")), reverse=True)[:8]
        ]

        coach_data = self._get_coach_computed()
        clutches = coach_data["clutches"]
        clutch_wins = sum(1 for c in clutches if c["won"])
        clutch_summary = {
            "total": len(clutches),
            "wins": clutch_wins,
            "losses": len(clutches) - clutch_wins,
            "win_rate": round(clutch_wins / len(clutches) * 100.0, 1) if clutches else 0.0,
        }

        profile_out = None
        if profile:
            profile_out = {
                "steam_id64": profile.get("SteamId64"),
                "persona_name": profile.get("PersonaName"),
                "avatar_url": profile.get("AvatarUrl"),
                "profile_url": profile.get("ProfileUrl"),
                "country_code": profile.get("CountryCode"),
                "cs2_playtime_hours": profile.get("Cs2PlaytimeHours"),
                "premier_rating": profile.get("PremierRating"),
                "competitive_rank": profile.get("CompetitiveRankLabel"),
                "faceit_level": profile.get("FaceitLevelLabel"),
                "leetify": {
                    "aim": profile.get("LeetifyAimRating"),
                    "positioning": profile.get("LeetifyPositioningRating"),
                    "utility": profile.get("LeetifyUtilityRating"),
                    "clutch": profile.get("LeetifyClutchRating"),
                    "opening": profile.get("LeetifyOpeningRating"),
                    "overall": profile.get("LeetifyOverallRating"),
                },
                "last_synced_utc": profile.get("LastSyncedUtc"),
            }

        return self._json(request, {
            "profile": profile_out,
            "overview": overview,
            "comparison": comparison,
            "weak_spots": weak_spots,
            "progress_recent": progress,
            "recent_matches": recent_matches,
            "clutch_summary": clutch_summary,
            "sync_status": self.db.get_sync_status(),
        })

    def handle_matches_list(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        matches = self.db.get_real_matches(include_rounds=True)
        items = [serialize_match_summary(m) for m in matches]

        map_filter = (request.args.get("map") or "").strip()
        outcome_filter = (request.args.get("outcome") or "").strip().lower()
        search = (request.args.get("search") or "").strip().lower()
        sort_by = (request.args.get("sort") or "date").strip().lower()
        order = (request.args.get("order") or "desc").strip().lower()

        available_maps = sorted(
            {(i["map_key"], i["map_name"]) for i in items},
            key=lambda pair: pair[1],
        )

        if map_filter and map_filter not in ("all", "все карты"):
            norm = normalize_map_key(map_filter)
            items = [i for i in items if i["map_key"] == norm]

        if outcome_filter in ("win", "0"):
            items = [i for i in items if i["outcome"] == 0]
        elif outcome_filter in ("loss", "1"):
            items = [i for i in items if i["outcome"] == 1]
        elif outcome_filter in ("tie", "2"):
            items = [i for i in items if i["outcome"] == 2]

        if search:
            items = [
                i for i in items
                if search in i["map_name"].lower()
                or search in i["map_key"].lower()
                or search in i["game_mode"].lower()
                or search in i["score_display"].lower()
                or search in i["external_match_id"].lower()
            ]

        sort_keys = {
            "date": lambda i: parse_iso_dt(i["played_at_utc"]),
            "kd": lambda i: i["kd_ratio"],
            "adr": lambda i: i["adr"],
            "kast": lambda i: i["kast"],
            "hs": lambda i: i["hs_percentage"],
            "kills": lambda i: i["kills"],
            "rating": lambda i: i["rating"],
        }
        key_fn = sort_keys.get(sort_by, sort_keys["date"])
        items.sort(key=key_fn, reverse=(order != "asc"))

        return self._json(request, {
            "total": len(items),
            "available_maps": [{"key": k, "name": n} for k, n in available_maps],
            "matches": items,
        })

    def handle_match_detail(self, request: Request, match_id: int) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        details = self.db.get_match_details(match_id)
        if not details:
            return self._error(request, "Матч не найден.", status=404, code="not_found")

        match = details["match"]
        match["Rounds"] = details["rounds"]
        match["HasCoachData"] = details["timeline"] is not None or details["coach_analysis"] is not None
        summary = serialize_match_summary(match)
        side_split = calculate_side_split(details["rounds"])

        rounds_out = [
            {
                "round_number": int(r["RoundNumber"]),
                "player_side": SIDE_LABELS.get(int(r.get("PlayerSide", 0)), "—"),
                "winner_side": SIDE_LABELS.get(int(r.get("WinnerSide", 0)), "—"),
                "won": bool(r.get("DidTrackedTeamWin", 0)),
                "end_reason": r.get("EndReason", ""),
                "kills": int(r.get("PlayerKillsInRound", 0)),
                "damage": int(r.get("PlayerDamageInRound", 0)),
                "survived": bool(r.get("PlayerSurvived", 0)),
                "kast": bool(r.get("PlayerGotKast", 0)),
            }
            for r in details["rounds"]
        ]

        scoreboard_out = [
            {
                "steam_id64": p.get("SteamId64", ""),
                "player_name": p.get("PlayerName", ""),
                "starting_side": SIDE_LABELS.get(int(p.get("StartingSide", 0)), "—"),
                "is_tracked_team": bool(p.get("IsTrackedPlayerTeam", 0)),
                "is_tracked_player": bool(p.get("IsTrackedPlayer", 0)),
                "kills": int(p.get("Kills", 0)),
                "deaths": int(p.get("Deaths", 0)),
                "assists": int(p.get("Assists", 0)),
                "kd_ratio": (
                    float(int(p.get("Kills", 0)))
                    if int(p.get("Deaths", 0)) == 0
                    else round(int(p.get("Kills", 0)) / int(p.get("Deaths", 0)), 2)
                ),
                "headshots": int(p.get("Headshots", 0)),
                "hs_percentage": round(float(p.get("HeadshotPercentage", 0) or 0), 1),
                "damage": int(p.get("TotalDamage", 0)),
                "adr": round(float(p.get("Adr", 0) or 0), 1),
                "kast": round(float(p.get("Kast", 0) or 0), 1),
                "rating": round(float(p.get("Rating", 0) or 0), 2),
                "mvps": int(p.get("Mvps", 0)),
                "opening_kills": int(p.get("OpeningKills", 0)),
                "opening_deaths": int(p.get("OpeningDeaths", 0)),
            }
            for p in details["player_stats"]
        ]

        coach_report = None
        radar = None
        if details["timeline"]:
            names = {}
            for p in details["player_stats"]:
                try:
                    names[int(p["SteamId64"])] = p["PlayerName"]
                except (ValueError, TypeError):
                    pass
            coach_report = analyze_demo_timeline(
                match_id=match_id,
                map_key=match.get("MapName", ""),
                tracked_steam_id=details["timeline"]["tracked_steam_id"],
                timeline=details["timeline"],
                names=names,
            )
            radar = build_radar_payload(
                map_key=match.get("MapName", ""),
                tracked_steam_id=details["timeline"]["tracked_steam_id"],
                timeline=details["timeline"],
                zones=coach_report["zones"],
            )
            # If Rounds table was empty but CoachRounds exists, enrich rounds list from CoachRounds
            if not rounds_out and details["timeline"]["rounds"]:
                for cr in details["timeline"]["rounds"]:
                    rounds_out.append({
                        "round_number": int(cr["RoundNumber"]),
                        "player_side": "—",
                        "winner_side": SIDE_LABELS.get(int(cr.get("WinnerSide", 0)), "—"),
                        "won": False,
                        "end_reason": f"Бомба: {int(cr['BombPlantedAt'])}с" if float(cr.get("BombPlantedAt", -1)) >= 0 else "из .dem",
                        "kills": 0,
                        "damage": 0,
                        "survived": False,
                        "kast": False,
                        "from_coach_timeline": True,
                    })

        return self._json(request, {
            "match": summary,
            "side_split": side_split,
            "rounds": rounds_out,
            "scoreboard": scoreboard_out,
            "coach_analysis": details["coach_analysis"],
            "coach_report": coach_report,
            "radar": radar,
        })

    def handle_clutches(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        coach_data = self._get_coach_computed()
        all_clutches = coach_data["clutches"]
        profile = self.db.get_latest_profile()

        breakdown = []
        for n in range(1, 6):
            bucket = [c for c in all_clutches if min(5, max(1, int(c["enemies_at_start"]))) == n]
            wins = sum(1 for c in bucket if c["won"])
            losses = len(bucket) - wins
            breakdown.append({
                "type": f"1v{n}",
                "enemies": n,
                "attempts": len(bucket),
                "wins": wins,
                "losses": losses,
                "win_rate": round(wins / len(bucket) * 100.0, 1) if bucket else 0.0,
            })

        total = len(all_clutches)
        total_wins = sum(1 for c in all_clutches if c["won"])

        # Optional filters for history
        f_type = (request.args.get("type") or "").strip().lower()
        f_result = (request.args.get("result") or "").strip().lower()
        f_map = (request.args.get("map") or "").strip().lower()

        filtered = all_clutches
        if f_type in ("1v1", "1v2", "1v3", "1v4", "1v5"):
            filtered = [c for c in filtered if c["clutch_type"] == f_type]
        if f_result == "won":
            filtered = [c for c in filtered if c["won"]]
        elif f_result == "lost":
            filtered = [c for c in filtered if not c["won"]]
        if f_map and f_map != "all":
            norm = normalize_map_key(f_map)
            filtered = [c for c in filtered if c["map_key"] == norm]

        return self._json(request, {
            "has_demo_data": len(coach_data["per_match_reports"]) > 0,
            "analyzed_demo_matches": len(coach_data["per_match_reports"]),
            "leetify_clutch_rating": profile.get("LeetifyClutchRating") if profile else None,
            "summary": {
                "attempts": total,
                "wins": total_wins,
                "losses": total - total_wins,
                "win_rate": round(total_wins / total * 100.0, 1) if total else 0.0,
            },
            "breakdown": breakdown,
            "history": filtered,
        })

    def handle_maps(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        matches = self.db.get_real_matches(include_rounds=True)
        map_stats = calculate_map_stats(matches)
        qualified = [m for m in map_stats if m["matches_played"] >= 2]
        pool = qualified if qualified else map_stats
        strongest = sorted(pool, key=lambda x: (-x["win_rate"], -x["kd_ratio"]))[:3]
        weakest = sorted(pool, key=lambda x: (x["win_rate"], x["kd_ratio"]))[:3]
        return self._json(request, {
            "total_maps": len(map_stats),
            "strongest": strongest,
            "weakest": weakest,
            "maps": map_stats,
        })

    def handle_progress(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        matches = self.db.get_real_matches(include_rounds=False)
        last_raw = (request.args.get("last") or "all").strip().lower()
        last_n = int(last_raw) if last_raw.isdigit() else None
        series = calculate_progress_series(matches, last_n=last_n)
        comparison = calculate_recent_comparison(matches, 5)
        overview = calculate_overview(matches)
        return self._json(request, {
            "total_matches": len(matches),
            "series": series,
            "comparison": comparison,
            "overview": overview,
        })

    def handle_coach(self, request: Request) -> Response:
        _, err = self._require_read_auth(request)
        if err:
            return err
        matches = self.db.get_real_matches(include_rounds=True)
        overview = calculate_overview(matches)
        map_stats = calculate_map_stats(matches)
        stat_report = build_statistical_coach_report(overview, map_stats, matches)
        weak_spots = calculate_weak_spots(matches, max_items=5)
        coach_data = self._get_coach_computed()

        findings_out = []
        for f in coach_data["findings"]:
            kind = int(f.get("Kind", 0))
            sev = int(f.get("Severity", 0))
            rnum = int(f.get("RoundNumber", 0))
            t = float(f.get("TimeInRound", 0))
            findings_out.append({
                "match_record_id": int(f["MatchRecordId"]),
                "round_number": rnum,
                "time_in_round": round(t, 1),
                "time_display": f"Р{rnum} • {int(t)//60}:{int(t)%60:02d}",
                "code": f.get("Code", ""),
                "kind": kind,
                "kind_label": "GoodPlay" if kind == 1 else "Mistake",
                "severity": sev,
                "severity_label": {0: "Info", 1: "Minor", 2: "Major"}.get(sev, "Info"),
                "side": SIDE_LABELS.get(int(f.get("Side", 0)), "—"),
                "map_key": normalize_map_key(f.get("MapKey")),
                "map_name": format_map_name(f.get("MapKey")),
                "title": f.get("Title", ""),
                "what_happened": f.get("WhatHappened", ""),
                "why_it_matters": f.get("WhyItMatters", ""),
                "better_play": f.get("BetterPlay", ""),
                "alternative": f.get("Alternative", ""),
            })

        grenades = coach_data["grenades"]
        g_summary = {
            "total": len(grenades),
            "effective": sum(1 for g in grenades if g["verdict"] == "Effective"),
            "neutral": sum(1 for g in grenades if g["verdict"] == "Neutral"),
            "ineffective": sum(1 for g in grenades if g["verdict"] == "Ineffective"),
            "harmful": sum(1 for g in grenades if g["verdict"] == "Harmful"),
            "not_evaluated": sum(1 for g in grenades if g["verdict"] == "NotEvaluated"),
        }

        return self._json(request, {
            "statistical_report": stat_report,
            "weak_spots": weak_spots,
            "training_plan": coach_data["training_plan"],
            "analyzed_demo_matches": len(coach_data["analyses"]),
            "findings": findings_out[:120],
            "grenades_summary": g_summary,
            "grenades": grenades[:80],
        })

    def _serve_frontend(self, request: Request) -> Response | None:
        if not self._frontend_dir or not self._frontend_dir.is_dir():
            return None
        rel = request.path.lstrip("/") or "index.html"
        candidate = (self._frontend_dir / rel).resolve()
        if not str(candidate).startswith(str(self._frontend_dir)):
            return None
        if not candidate.is_file():
            candidate = self._frontend_dir / "index.html"
        if not candidate.is_file():
            return None
        mime, _ = mimetypes.guess_type(str(candidate))
        return Response(candidate.read_bytes(), mimetype=mime or "application/octet-stream")

    def wsgi_app(self, environ, start_response):
        request = Request(environ)
        if request.method == "OPTIONS":
            resp = Response("", status=204, headers=self._cors_headers(request))
            return resp(environ, start_response)

        adapter = self.url_map.bind_to_environ(environ)
        try:
            endpoint, values = adapter.match()
            handler = getattr(self, f"handle_{endpoint}")
            resp = handler(request, **values)
        except HTTPException as exc:
            if not request.path.startswith("/api/"):
                static_resp = self._serve_frontend(request)
                if static_resp is not None:
                    return static_resp(environ, start_response)
            resp = self._error(request, exc.description or "Not Found", status=exc.code or 404)
        except ValueError as exc:
            resp = self._error(request, str(exc), status=400, code="bad_request")
        except FileNotFoundError as exc:
            resp = self._error(request, str(exc), status=503, code="db_unavailable")
        except Exception as exc:
            resp = self._error(request, f"Внутренняя ошибка сервера: {exc}", status=500, code="internal_error")
        return resp(environ, start_response)

    def __call__(self, environ, start_response):
        return self.wsgi_app(environ, start_response)


def create_app(settings: Settings | None = None) -> ClutchWebApp:
    return ClutchWebApp(settings)
