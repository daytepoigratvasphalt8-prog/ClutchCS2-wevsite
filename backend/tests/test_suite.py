from __future__ import annotations

import gzip
import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.test import Client

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.analytics import (
    calculate_overview,
    calculate_recent_comparison,
    calculate_side_split,
    calculate_weak_spots,
)
from app.coach_engine import analyze_demo_timeline, build_personal_training_plan
from app.config import Settings
from app.db import MAIN_SCHEMA_SQL, pack_track_points, unpack_track_points
from app.maps_meta import try_to_radar
from app.server import create_app


def _load_sync_agent():
    spec = importlib.util.spec_from_file_location("clutch_sync", REPO_DIR / "sync-agent" / "clutch_sync.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


START = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def make_match(
    idx: int,
    kills: int = 15,
    deaths: int = 15,
    outcome: int = 0,
    adr: float = 80.0,
    kast: float = 70.0,
    headshots: int = 0,
    open_k: int = 0,
    open_d: int = 0,
    map_name: str = "de_mirage",
):
    return {
        "Id": idx + 1,
        "PlayedAtUtc": (START + timedelta(days=idx)).isoformat(),
        "MapName": map_name,
        "Outcome": outcome,
        "TeamScore": 13 if outcome == 0 else 8,
        "OpponentScore": 8 if outcome == 0 else 13,
        "TotalRounds": 24,
        "PlayerKills": kills,
        "PlayerDeaths": deaths,
        "PlayerAssists": 4,
        "PlayerHeadshots": headshots,
        "PlayerHeadshotPercentage": (headshots / kills * 100.0) if kills else 0.0,
        "PlayerAdr": adr,
        "PlayerKast": kast,
        "PlayerRating": 1.0,
        "PlayerOpeningKills": open_k,
        "PlayerOpeningDeaths": open_d,
        "Rounds": [],
    }


class AnalyticsParityTests(unittest.TestCase):
    def test_overview_empty(self):
        o = calculate_overview([])
        self.assertEqual(o["total_matches"], 0)
        self.assertEqual(o["win_rate"], 0.0)

    def test_overview_single_and_zero_deaths(self):
        o = calculate_overview([make_match(0, kills=20, deaths=10)])
        self.assertEqual(o["kd_ratio"], 2.0)
        self.assertEqual(o["win_rate"], 100.0)

        o0 = calculate_overview([make_match(0, kills=10, deaths=0)])
        self.assertEqual(o0["kd_ratio"], 10.0)

    def test_overview_winrate_streak_hs_opening(self):
        ms = [make_match(0), make_match(1, outcome=1), make_match(2), make_match(3)]
        o = calculate_overview(ms)
        self.assertEqual(o["wins"], 3)
        self.assertEqual(o["losses"], 1)
        self.assertEqual(o["win_rate"], 75.0)
        self.assertEqual(o["current_win_streak"], 2)

        o_hs = calculate_overview([make_match(0, kills=20, headshots=10, open_k=3, open_d=1)])
        self.assertEqual(o_hs["hs_percentage"], 50.0)
        self.assertEqual(o_hs["opening_win_rate"], 75.0)

    def test_recent_comparison_5_vs_5(self):
        ms = [make_match(i, kills=10, deaths=10) for i in range(5)] + [
            make_match(i + 5, kills=20, deaths=10) for i in range(5)
        ]
        c = calculate_recent_comparison(ms, 5)
        self.assertEqual(c["recent_kd"], 2.0)
        self.assertEqual(c["previous_kd"], 1.0)
        self.assertEqual(c["kd_delta"], 1.0)

    def test_weak_spots_and_side_split(self):
        self.assertEqual(calculate_weak_spots([make_match(i) for i in range(5)]), [])
        ms = [make_match(i, kills=10, deaths=10, map_name="de_mirage") for i in range(3)] + [
            make_match(i + 3, kills=20, deaths=10, map_name="de_inferno") for i in range(3)
        ]
        ws = calculate_weak_spots(ms)
        self.assertTrue(any(w["category"] == "K/D" and w["severity"] == 3 for w in ws))

        split = calculate_side_split([
            {"PlayerSide": 1, "DidTrackedTeamWin": 1, "PlayerKillsInRound": 2, "PlayerDamageInRound": 150, "PlayerSurvived": 1, "PlayerGotKast": 1},
            {"PlayerSide": 1, "DidTrackedTeamWin": 0, "PlayerKillsInRound": 0, "PlayerDamageInRound": 50, "PlayerSurvived": 0, "PlayerGotKast": 0},
            {"PlayerSide": 2, "DidTrackedTeamWin": 1, "PlayerKillsInRound": 1, "PlayerDamageInRound": 100, "PlayerSurvived": 0, "PlayerGotKast": 1},
        ])
        self.assertEqual(split[0]["rounds"], 2)
        self.assertEqual(split[0]["round_win_rate"], 50.0)
        self.assertEqual(split[0]["kd_ratio"], 2.0)
        self.assertEqual(split[0]["adr"], 100.0)
        self.assertEqual(split[1]["rounds"], 1)


class CoachEngineParityTests(unittest.TestCase):
    ME = 76561198000000111

    @staticmethod
    def _round(n: int, winner: int = 1):
        return {"RoundNumber": n, "StartSeconds": 0.0, "FreezeEndSeconds": 15.0, "EndSeconds": 75.0, "CtPlayers": 5, "TPlayers": 5, "WinnerSide": winner}

    @staticmethod
    def _kill(r: int, t: float, k: int, v: int, ks: int, vs: int, vx: float = 0.0, vy: float = 0.0):
        return {
            "RoundNumber": r, "TimeInRound": t, "KillerSteamId": k, "VictimSteamId": v,
            "KillerSide": ks, "VictimSide": vs, "Weapon": "ak47", "Headshot": 1,
            "HasKillerPosition": 0, "KillerX": 0.0, "KillerY": 0.0, "KillerZ": 0.0,
            "VictimX": vx, "VictimY": vy, "VictimZ": 0.0,
        }

    def test_clutch_1v3_reconstructed_and_won(self):
        me = self.ME
        tl = {
            "rounds": [self._round(1, 1)],
            "kills": [
                self._kill(1, 10, 6, 2, 2, 1), self._kill(1, 11, 3, 6, 1, 2),
                self._kill(1, 12, 7, 3, 2, 1), self._kill(1, 13, 4, 7, 1, 2),
                self._kill(1, 14, 8, 4, 2, 1), self._kill(1, 15, 9, 5, 2, 1),
                self._kill(1, 20, me, 8, 1, 2), self._kill(1, 25, me, 9, 1, 2), self._kill(1, 30, me, 10, 1, 2),
            ],
            "grenades": [],
            "tracks": [],
        }
        rep = analyze_demo_timeline(1, "de_mirage", me, tl)
        self.assertEqual(len(rep["clutches"]), 1)
        c = rep["clutches"][0]
        self.assertEqual(c["enemies_at_start"], 3)
        self.assertTrue(c["won"])
        self.assertEqual(c["kills_in_clutch"], 3)
        self.assertTrue(any(f["code"] == "GOOD_CLUTCH" for f in rep["findings"]))

    def test_isolated_death_grenades_zones_and_tracks(self):
        pts = [(1.5, 10.0, 20.0, 30.0), (2.5, -5.0, 6.0, 7.0)]
        unpacked = unpack_track_points(pack_track_points(pts))
        self.assertEqual(len(unpacked), 2)
        self.assertAlmostEqual(unpacked[0][1], 10.0, places=4)

        ok0, u0, v0 = try_to_radar("de_mirage", -3230.0, 1713.0)
        self.assertTrue(ok0)
        self.assertAlmostEqual(u0, 0.0, places=5)
        self.assertAlmostEqual(v0, 0.0, places=5)

        me = self.ME
        my_tr = {"RoundNumber": 1, "SteamId": me, "Side": 1, "Samples": pack_track_points([(10.0, 0.0, 0.0, 0.0)])}
        mate_tr = {"RoundNumber": 1, "SteamId": 2, "Side": 1, "Samples": pack_track_points([(10.0, 3000.0, 0.0, 0.0)])}
        tl = {
            "rounds": [self._round(1, 2)],
            "kills": [self._kill(1, 10, 6, me, 2, 1, 0.0, 0.0)],
            "grenades": [
                {"RoundNumber": 1, "TimeInRound": 20, "ThrowerSteamId": me, "ThrowerSide": 1, "Kind": 1, "EnemiesAffected": 2, "TeammatesAffected": 0, "EnemyEffect": 3.0, "TeamEffect": 0.0, "X": 0, "Y": 0, "Z": 0},
                {"RoundNumber": 1, "TimeInRound": 22, "ThrowerSteamId": me, "ThrowerSide": 1, "Kind": 1, "EnemiesAffected": 0, "TeammatesAffected": 0, "EnemyEffect": 0.0, "TeamEffect": 0.0, "X": 0, "Y": 0, "Z": 0},
                {"RoundNumber": 1, "TimeInRound": 24, "ThrowerSteamId": me, "ThrowerSide": 1, "Kind": 0, "EnemiesAffected": 0, "TeammatesAffected": 0, "EnemyEffect": 0.0, "TeamEffect": 0.0, "X": 0, "Y": 0, "Z": 0},
                {"RoundNumber": 1, "TimeInRound": 26, "ThrowerSteamId": me, "ThrowerSide": 1, "Kind": 2, "EnemiesAffected": 1, "TeammatesAffected": 1, "EnemyEffect": 10.0, "TeamEffect": 40.0, "X": 0, "Y": 0, "Z": 0},
            ],
            "tracks": [my_tr, mate_tr],
        }
        rep = analyze_demo_timeline(1, "de_mirage", me, tl)
        self.assertTrue(any(f["code"] == "ISOLATED_DEATH" and f["severity"] == 2 for f in rep["findings"]))
        self.assertEqual([g["verdict"] for g in rep["grenades"]], ["Effective", "Ineffective", "NotEvaluated", "Harmful"])

        # K-Means zone test
        rounds_12 = [self._round(i, 2) for i in range(1, 13)]
        kills_12 = [
            self._kill(i, 20, 6, me, 2, 1, 100.0 + i * 5 if i <= 6 else 6000.0 + i * 5, 100.0 if i <= 6 else 6000.0)
            for i in range(1, 13)
        ]
        rep_z = analyze_demo_timeline(2, "de_mirage", me, {"rounds": rounds_12, "kills": kills_12, "grenades": [], "tracks": []})
        self.assertEqual(sum(z["deaths"] for z in rep_z["zones"]), 12)
        self.assertTrue(any(f["code"] == "REPEATED_DEATH_ZONE" for f in rep_z["findings"]))

    def test_personal_training_recurring_and_fixed(self):
        analyses = [
            {"MatchRecordId": i, "PlayedAtUtc": f"2026-01-0{i}T12:00:00+00:00", "MapKey": "de_mirage", "Score": 70.0, "Mistakes": 1, "GoodPlays": 1}
            for i in range(1, 5)
        ]
        findings = [
            {"MatchRecordId": 1, "Code": "ISOLATED_DEATH", "Title": "Изоляция", "Kind": 0, "Side": 1},
            {"MatchRecordId": 1, "Code": "ISOLATED_DEATH", "Title": "Изоляция", "Kind": 0, "Side": 1},
            {"MatchRecordId": 2, "Code": "OPENING_DEATH_UNTRADED", "Title": "Первая смерть", "Kind": 0, "Side": 1},
            {"MatchRecordId": 3, "Code": "OPENING_DEATH_UNTRADED", "Title": "Первая смерть", "Kind": 0, "Side": 1},
            {"MatchRecordId": 4, "Code": "OPENING_DEATH_UNTRADED", "Title": "Первая смерть", "Kind": 0, "Side": 1},
        ]
        plan = build_personal_training_plan(analyses, findings)
        self.assertTrue(any(r["code"] == "ISOLATED_DEATH" for r in plan["fixed"]))
        self.assertTrue(any(r["code"] == "OPENING_DEATH_UNTRADED" for r in plan["recurring"]))
        self.assertTrue(len(plan["tasks"]) >= 1)


class EndToEndSyncAndApiTests(unittest.TestCase):
    def _create_desktop_clutch_db(self, path: Path):
        conn = sqlite3.connect(path)
        conn.executescript(MAIN_SCHEMA_SQL)
        # 1 real profile + 1 demo profile
        conn.execute(
            """INSERT INTO PlayerProfiles (SteamId64, PersonaName, PremierRating, LeetifyAimRating, LeetifyClutchRating, IsDemoData, LastSyncedUtc)
               VALUES ('76561198000000777', 'RealPlayer', 18450, 74.2, 6.4, 0, '2026-11-30T10:00:00Z')"""
        )
        conn.execute(
            """INSERT INTO PlayerProfiles (SteamId64, PersonaName, PremierRating, IsDemoData, LastSyncedUtc)
               VALUES ('76561198000000001', 'ClutchDemo_Pro [TEST]', 99999, 1, '2026-11-30T11:00:00Z')"""
        )
        # 2 real matches + 1 demo match (which MUST be excluded everywhere)
        conn.execute(
            """INSERT INTO Matches (ExternalMatchId, TrackedSteamId64, PlayedAtUtc, MapName, GameMode, Outcome,
                 TeamScore, OpponentScore, TotalRounds, DurationSeconds, Source, IsDemoData,
                 PlayerKills, PlayerDeaths, PlayerAssists, PlayerHeadshots, PlayerHeadshotPercentage,
                 PlayerDamage, PlayerAdr, PlayerKast, PlayerRating, PlayerMvps, PlayerOpeningKills, PlayerOpeningDeaths, ImportedAtUtc)
               VALUES ('real_m1', '76561198000000777', '2026-11-28T18:00:00Z', 'de_mirage', 'Premier', 0,
                 13, 9, 22, 2100, 2, 0, 24, 14, 5, 12, 50.0, 2200, 100.0, 77.3, 1.38, 4, 4, 2, '2026-11-28T19:00:00Z')"""
        )
        m1_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO Matches (ExternalMatchId, TrackedSteamId64, PlayedAtUtc, MapName, GameMode, Outcome,
                 TeamScore, OpponentScore, TotalRounds, DurationSeconds, Source, IsDemoData,
                 PlayerKills, PlayerDeaths, PlayerAssists, PlayerHeadshots, PlayerHeadshotPercentage,
                 PlayerDamage, PlayerAdr, PlayerKast, PlayerRating, PlayerMvps, PlayerOpeningKills, PlayerOpeningDeaths, ImportedAtUtc)
               VALUES ('real_m2', '76561198000000777', '2026-11-29T18:00:00Z', 'de_inferno', 'Premier', 1,
                 9, 13, 22, 2000, 0, 0, 14, 18, 3, 6, 42.9, 1496, 68.0, 63.6, 0.89, 1, 1, 3, '2026-11-29T19:00:00Z')"""
        )
        conn.execute(
            """INSERT INTO Matches (ExternalMatchId, TrackedSteamId64, PlayedAtUtc, MapName, GameMode, Outcome,
                 TeamScore, OpponentScore, TotalRounds, DurationSeconds, Source, IsDemoData,
                 PlayerKills, PlayerDeaths, PlayerAssists, PlayerHeadshots, PlayerHeadshotPercentage,
                 PlayerDamage, PlayerAdr, PlayerKast, PlayerRating, PlayerMvps, PlayerOpeningKills, PlayerOpeningDeaths, ImportedAtUtc)
               VALUES ('demo_m99', '76561198000000001', '2026-11-30T18:00:00Z', 'de_dust2', 'Premier', 0,
                 13, 0, 13, 1000, 3, 1, 50, 1, 0, 50, 100.0, 5000, 384.0, 100.0, 2.50, 13, 13, 0, '2026-11-30T19:00:00Z')"""
        )
        # Rounds & PlayerStats for real_m1
        conn.execute(
            """INSERT INTO MatchPlayerStats (MatchRecordId, SteamId64, PlayerName, StartingSide, IsTrackedPlayerTeam, IsTrackedPlayer,
                 Kills, Deaths, Assists, Headshots, HeadshotPercentage, TotalDamage, Adr, Kast, Rating, Mvps, OpeningKills, OpeningDeaths)
               VALUES (?, '76561198000000777', 'RealPlayer', 1, 1, 1, 24, 14, 5, 12, 50.0, 2200, 100.0, 77.3, 1.38, 4, 4, 2)""",
            (m1_id,),
        )
        conn.execute(
            """INSERT INTO Rounds (MatchRecordId, RoundNumber, PlayerSide, WinnerSide, DidTrackedTeamWin, EndReason,
                 PlayerKillsInRound, PlayerDamageInRound, PlayerSurvived, PlayerGotKast)
               VALUES (?, 1, 1, 1, 1, 'Elimination', 2, 180, 1, 1),
                      (?, 2, 2, 1, 0, 'BombDefused', 0, 40, 0, 0)""",
            (m1_id, m1_id),
        )
        # Coach timeline for real_m1 with a real 1v2 clutch won + track points
        conn.execute(
            """INSERT INTO CoachRounds (MatchRecordId, RoundNumber, StartSeconds, FreezeEndSeconds, EndSeconds, CtPlayers, TPlayers, WinnerSide, BombPlantedAt)
               VALUES (?, 1, 0, 15, 75, 5, 5, 1, -1)""",
            (m1_id,),
        )
        me_int = 76561198000000777
        kills_rows = [
            (m1_id, 1, 10.0, 6, 2, 0, 2, 1, "ak47", 0, 0, 0, 0, 0, -2000, 500, 0),
            (m1_id, 1, 11.0, 3, 6, 0, 1, 2, "m4a1", 0, 0, 0, 0, 0, -1900, 450, 0),
            (m1_id, 1, 12.0, 7, 3, 0, 2, 1, "ak47", 0, 0, 0, 0, 0, -1800, 400, 0),
            (m1_id, 1, 13.0, 4, 7, 0, 1, 2, "m4a1", 0, 0, 0, 0, 0, -1700, 350, 0),
            (m1_id, 1, 14.0, 8, 4, 0, 2, 1, "ak47", 0, 0, 0, 0, 0, -1600, 300, 0),
            (m1_id, 1, 15.0, 5, 8, 0, 1, 2, "m4a1", 0, 0, 0, 0, 0, -1500, 250, 0),
            (m1_id, 1, 16.0, 9, 5, 0, 2, 1, "ak47", 0, 0, 0, 0, 0, -1400, 200, 0),
            # now 1v2 for me_int (enemies 9 and 10)
            (m1_id, 1, 22.0, me_int, 9, 0, 1, 2, "m4a1", 1, 1, -1200, 100, 0, -1100, 150, 0),
            (m1_id, 1, 28.0, me_int, 10, 0, 1, 2, "m4a1", 1, 1, -1150, 120, 0, -1000, 200, 0),
        ]
        conn.executemany(
            """INSERT INTO CoachKills (MatchRecordId, RoundNumber, TimeInRound, KillerSteamId, VictimSteamId, AssisterSteamId,
                 KillerSide, VictimSide, Weapon, Headshot, HasKillerPosition, KillerX, KillerY, KillerZ, VictimX, VictimY, VictimZ)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            kills_rows,
        )
        tr_blob = pack_track_points([(16.0, -1300.0, 80.0, 0.0), (22.0, -1200.0, 100.0, 0.0), (28.0, -1150.0, 120.0, 0.0)])
        conn.execute(
            "INSERT INTO CoachTracks (MatchRecordId, RoundNumber, SteamId, Side, Samples) VALUES (?, 1, ?, 1, ?)",
            (m1_id, me_int, tr_blob),
        )
        conn.commit()
        conn.close()

    def test_cloud_sync_auth_and_all_endpoints(self):
        sync_mod = _load_sync_agent()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            desktop_db = tmp_p / "desktop_clutch.db"
            web_db = tmp_p / "web.db"
            self._create_desktop_clutch_db(desktop_db)

            settings = Settings(
                db_path=str(web_db),
                jwt_secret="test_jwt_secret_1234567890",
                admin_username="owner",
                admin_password="StrongPassword!123",
                sync_key="super_secret_sync_key_xyz",
                cors_origins=["https://daytepoigratvasphalt8-prog.github.io"],
                serve_frontend_dir=str(REPO_DIR / "frontend"),
            )
            app = create_app(settings)
            client = Client(app)

            # 1. Health & unauthorized check
            r_health = client.get("/api/health")
            self.assertEqual(r_health.status_code, 200)
            self.assertEqual(r_health.get_json()["total_matches"], 0)
            self.assertEqual(client.get("/api/dashboard").status_code, 401)

            # 2. Bad login vs good login
            self.assertEqual(
                client.post("/api/auth/login", json={"username": "owner", "password": "wrong"}).status_code, 401
            )
            r_login = client.post("/api/auth/login", json={"username": "owner", "password": "StrongPassword!123"})
            self.assertEqual(r_login.status_code, 200)
            token = r_login.get_json()["access_token"]
            auth_h = {"Authorization": f"Bearer {token}", "Origin": "https://daytepoigratvasphalt8-prog.github.io"}

            # 3. Empty dashboard before sync has ZERO fake matches
            r_empty = client.get("/api/dashboard", headers=auth_h)
            self.assertEqual(r_empty.status_code, 200)
            self.assertEqual(r_empty.get_json()["overview"]["total_matches"], 0)
            self.assertEqual(r_empty.headers.get("Access-Control-Allow-Origin"), "https://daytepoigratvasphalt8-prog.github.io")

            # 4. Extract snapshot using real sync-agent & verify demo data excluded
            snapshot = sync_mod.extract_snapshot(desktop_db)
            self.assertEqual(len(snapshot["profiles"]), 1)
            self.assertEqual(snapshot["profiles"][0]["PersonaName"], "RealPlayer")
            self.assertEqual(len(snapshot["matches"]), 2)

            # 5. Reject bad sync key, then upload gzipped snapshot with valid key
            gz_body = gzip.compress(json.dumps(snapshot).encode("utf-8"))
            self.assertEqual(
                client.post("/api/sync/upload", data=gz_body, headers={"X-Sync-Key": "bad", "Content-Encoding": "gzip"}).status_code,
                401,
            )
            r_up = client.post(
                "/api/sync/upload",
                data=gz_body,
                headers={"X-Sync-Key": "super_secret_sync_key_xyz", "Content-Encoding": "gzip", "Content-Type": "application/json"},
            )
            self.assertEqual(r_up.status_code, 200)
            up_j = r_up.get_json()
            self.assertEqual(up_j["matches_imported"], 2)
            self.assertEqual(up_j["coach_matches_synced"], 1)

            # Idempotent re-upload should update, not duplicate
            r_up2 = client.post(
                "/api/sync/upload",
                data=gz_body,
                headers={"X-Sync-Key": "super_secret_sync_key_xyz", "Content-Encoding": "gzip", "Content-Type": "application/json"},
            )
            self.assertEqual(r_up2.get_json()["matches_imported"], 0)
            self.assertEqual(r_up2.get_json()["matches_updated"], 2)

            # 6. Verify all analytics endpoints on real synced data
            dash = client.get("/api/dashboard", headers=auth_h).get_json()
            self.assertEqual(dash["overview"]["total_matches"], 2)
            self.assertEqual(dash["overview"]["wins"], 1)
            self.assertEqual(dash["overview"]["losses"], 1)
            self.assertEqual(dash["profile"]["persona_name"], "RealPlayer")
            self.assertEqual(dash["clutch_summary"]["total"], 1)
            self.assertEqual(dash["clutch_summary"]["wins"], 1)

            matches_resp = client.get("/api/matches?sort=kd&order=desc", headers=auth_h).get_json()
            self.assertEqual(matches_resp["total"], 2)
            m1_web_id = matches_resp["matches"][0]["id"]

            detail = client.get(f"/api/matches/{m1_web_id}", headers=auth_h).get_json()
            self.assertEqual(detail["match"]["map_key"], "de_mirage")
            self.assertEqual(len(detail["rounds"]), 2)
            self.assertEqual(len(detail["scoreboard"]), 1)
            self.assertIsNotNone(detail["coach_report"])
            self.assertEqual(len(detail["coach_report"]["clutches"]), 1)
            self.assertTrue(detail["radar"]["supported"])
            self.assertEqual(len(detail["radar"]["tracks"]), 1)

            clutches = client.get("/api/clutches", headers=auth_h).get_json()
            self.assertTrue(clutches["has_demo_data"])
            self.assertEqual(clutches["summary"]["attempts"], 1)
            self.assertEqual(clutches["summary"]["win_rate"], 100.0)
            b_1v2 = next(b for b in clutches["breakdown"] if b["type"] == "1v2")
            self.assertEqual(b_1v2["wins"], 1)

            maps_resp = client.get("/api/maps", headers=auth_h).get_json()
            self.assertEqual(maps_resp["total_maps"], 2)

            prog_resp = client.get("/api/progress?last=10", headers=auth_h).get_json()
            self.assertEqual(len(prog_resp["series"]), 2)

            coach_resp = client.get("/api/coach", headers=auth_h).get_json()
            self.assertEqual(coach_resp["analyzed_demo_matches"], 1)
            self.assertTrue(len(coach_resp["statistical_report"]["weaknesses"]) >= 1)

            # 7. Static frontend index served when configured
            r_idx = client.get("/")
            self.assertEqual(r_idx.status_code, 200)
            self.assertIn(b"CLUTCH CS2", r_idx.data)

    def test_direct_readonly_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            desktop_db = tmp_p / "clutch.db"
            web_db = tmp_p / "auth_only.db"
            self._create_desktop_clutch_db(desktop_db)

            settings = Settings(
                db_path=str(web_db),
                direct_db_path=str(desktop_db),
                jwt_secret="direct_secret",
                public_read=True,
            )
            client = Client(create_app(settings))
            dash = client.get("/api/dashboard").get_json()
            self.assertEqual(dash["sync_status"]["mode"], "direct")
            self.assertEqual(dash["overview"]["total_matches"], 2)
            self.assertEqual(dash["profile"]["persona_name"], "RealPlayer")


if __name__ == "__main__":
    unittest.main(verbosity=2)
