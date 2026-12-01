from __future__ import annotations

import base64
import sqlite3
import struct
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .auth import hash_password, hash_sync_key
from .config import Settings


MAIN_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS PlayerProfiles (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    SteamId64 TEXT NOT NULL,
    PersonaName TEXT NOT NULL,
    AvatarUrl TEXT,
    ProfileUrl TEXT,
    CountryCode TEXT,
    PersonaState INTEGER NOT NULL DEFAULT 0,
    AccountCreatedUtc TEXT,
    Cs2PlaytimeHours REAL,
    Cs2RecentTwoWeeksHours REAL,
    PremierRating INTEGER,
    CompetitiveRankLabel TEXT,
    FaceitLevelLabel TEXT,
    LeetifyAimRating REAL,
    LeetifyPositioningRating REAL,
    LeetifyUtilityRating REAL,
    LeetifyClutchRating REAL,
    LeetifyOpeningRating REAL,
    LeetifyOverallRating REAL,
    SteamTotalKills INTEGER,
    SteamTotalDeaths INTEGER,
    SteamTotalWins INTEGER,
    SteamTotalMvps INTEGER,
    SteamTotalHeadshots INTEGER,
    IsDemoData INTEGER NOT NULL DEFAULT 0,
    LastSyncedUtc TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS IX_PlayerProfiles_SteamId64_IsDemoData
    ON PlayerProfiles (SteamId64, IsDemoData);

CREATE TABLE IF NOT EXISTS Matches (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    ExternalMatchId TEXT NOT NULL,
    TrackedSteamId64 TEXT NOT NULL,
    PlayedAtUtc TEXT NOT NULL,
    MapName TEXT NOT NULL,
    GameMode TEXT NOT NULL DEFAULT 'Premier',
    Outcome INTEGER NOT NULL DEFAULT 0,
    TeamScore INTEGER NOT NULL DEFAULT 0,
    OpponentScore INTEGER NOT NULL DEFAULT 0,
    TotalRounds INTEGER NOT NULL DEFAULT 0,
    DurationSeconds INTEGER NOT NULL DEFAULT 0,
    Source INTEGER NOT NULL DEFAULT 0,
    DemoFilePath TEXT,
    IsDemoData INTEGER NOT NULL DEFAULT 0,
    PlayerKills INTEGER NOT NULL DEFAULT 0,
    PlayerDeaths INTEGER NOT NULL DEFAULT 0,
    PlayerAssists INTEGER NOT NULL DEFAULT 0,
    PlayerHeadshots INTEGER NOT NULL DEFAULT 0,
    PlayerHeadshotPercentage REAL NOT NULL DEFAULT 0,
    PlayerDamage INTEGER NOT NULL DEFAULT 0,
    PlayerAdr REAL NOT NULL DEFAULT 0,
    PlayerKast REAL NOT NULL DEFAULT 0,
    PlayerRating REAL NOT NULL DEFAULT 0,
    PlayerMvps INTEGER NOT NULL DEFAULT 0,
    PlayerOpeningKills INTEGER NOT NULL DEFAULT 0,
    PlayerOpeningDeaths INTEGER NOT NULL DEFAULT 0,
    PlayerMultiKills2K INTEGER NOT NULL DEFAULT 0,
    PlayerMultiKills3K INTEGER NOT NULL DEFAULT 0,
    PlayerMultiKills4K INTEGER NOT NULL DEFAULT 0,
    PlayerMultiKills5K INTEGER NOT NULL DEFAULT 0,
    PlayerUtilityDamage INTEGER NOT NULL DEFAULT 0,
    PlayerEnemiesFlashed INTEGER NOT NULL DEFAULT 0,
    ImportedAtUtc TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS IX_Matches_ExternalMatchId_TrackedSteamId64
    ON Matches (ExternalMatchId, TrackedSteamId64);
CREATE INDEX IF NOT EXISTS IX_Matches_IsDemoData ON Matches (IsDemoData);
CREATE INDEX IF NOT EXISTS IX_Matches_MapName ON Matches (MapName);
CREATE INDEX IF NOT EXISTS IX_Matches_PlayedAtUtc ON Matches (PlayedAtUtc);

CREATE TABLE IF NOT EXISTS MatchPlayerStats (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    SteamId64 TEXT NOT NULL,
    PlayerName TEXT NOT NULL,
    StartingSide INTEGER NOT NULL DEFAULT 0,
    IsTrackedPlayerTeam INTEGER NOT NULL DEFAULT 0,
    IsTrackedPlayer INTEGER NOT NULL DEFAULT 0,
    Kills INTEGER NOT NULL DEFAULT 0,
    Deaths INTEGER NOT NULL DEFAULT 0,
    Assists INTEGER NOT NULL DEFAULT 0,
    Headshots INTEGER NOT NULL DEFAULT 0,
    HeadshotPercentage REAL NOT NULL DEFAULT 0,
    TotalDamage INTEGER NOT NULL DEFAULT 0,
    Adr REAL NOT NULL DEFAULT 0,
    Kast REAL NOT NULL DEFAULT 0,
    Rating REAL NOT NULL DEFAULT 0,
    Mvps INTEGER NOT NULL DEFAULT 0,
    OpeningKills INTEGER NOT NULL DEFAULT 0,
    OpeningDeaths INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (MatchRecordId) REFERENCES Matches (Id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS IX_MatchPlayerStats_MatchRecordId ON MatchPlayerStats (MatchRecordId);

CREATE TABLE IF NOT EXISTS Rounds (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    RoundNumber INTEGER NOT NULL,
    PlayerSide INTEGER NOT NULL DEFAULT 0,
    WinnerSide INTEGER NOT NULL DEFAULT 0,
    DidTrackedTeamWin INTEGER NOT NULL DEFAULT 0,
    EndReason TEXT NOT NULL DEFAULT '',
    PlayerKillsInRound INTEGER NOT NULL DEFAULT 0,
    PlayerDamageInRound INTEGER NOT NULL DEFAULT 0,
    PlayerSurvived INTEGER NOT NULL DEFAULT 0,
    PlayerGotKast INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (MatchRecordId) REFERENCES Matches (Id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS IX_Rounds_MatchRecordId_RoundNumber ON Rounds (MatchRecordId, RoundNumber);

CREATE TABLE IF NOT EXISTS CoachRounds (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    RoundNumber INTEGER NOT NULL,
    StartSeconds REAL NOT NULL DEFAULT 0,
    FreezeEndSeconds REAL NOT NULL DEFAULT 0,
    EndSeconds REAL NOT NULL DEFAULT 0,
    CtPlayers INTEGER NOT NULL DEFAULT 5,
    TPlayers INTEGER NOT NULL DEFAULT 5,
    WinnerSide INTEGER NOT NULL DEFAULT 0,
    BombPlantedAt REAL NOT NULL DEFAULT -1,
    TrackedSpent INTEGER NOT NULL DEFAULT -1,
    CtSpent INTEGER NOT NULL DEFAULT -1,
    TSpent INTEGER NOT NULL DEFAULT -1
);
CREATE INDEX IF NOT EXISTS IX_CoachRounds_MatchRecordId ON CoachRounds (MatchRecordId);

CREATE TABLE IF NOT EXISTS CoachKills (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    RoundNumber INTEGER NOT NULL,
    TimeInRound REAL NOT NULL DEFAULT 0,
    KillerSteamId INTEGER NOT NULL DEFAULT 0,
    VictimSteamId INTEGER NOT NULL DEFAULT 0,
    AssisterSteamId INTEGER NOT NULL DEFAULT 0,
    KillerSide INTEGER NOT NULL DEFAULT 0,
    VictimSide INTEGER NOT NULL DEFAULT 0,
    Weapon TEXT NOT NULL DEFAULT '',
    Headshot INTEGER NOT NULL DEFAULT 0,
    HasKillerPosition INTEGER NOT NULL DEFAULT 0,
    KillerX REAL NOT NULL DEFAULT 0,
    KillerY REAL NOT NULL DEFAULT 0,
    KillerZ REAL NOT NULL DEFAULT 0,
    VictimX REAL NOT NULL DEFAULT 0,
    VictimY REAL NOT NULL DEFAULT 0,
    VictimZ REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS IX_CoachKills_MatchRecordId ON CoachKills (MatchRecordId);

CREATE TABLE IF NOT EXISTS CoachGrenades (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    RoundNumber INTEGER NOT NULL,
    TimeInRound REAL NOT NULL DEFAULT 0,
    ThrowerSteamId INTEGER NOT NULL DEFAULT 0,
    ThrowerSide INTEGER NOT NULL DEFAULT 0,
    Kind INTEGER NOT NULL DEFAULT 0,
    X REAL NOT NULL DEFAULT 0,
    Y REAL NOT NULL DEFAULT 0,
    Z REAL NOT NULL DEFAULT 0,
    EnemiesAffected INTEGER NOT NULL DEFAULT 0,
    TeammatesAffected INTEGER NOT NULL DEFAULT 0,
    EnemyEffect REAL NOT NULL DEFAULT 0,
    TeamEffect REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS IX_CoachGrenades_MatchRecordId ON CoachGrenades (MatchRecordId);

CREATE TABLE IF NOT EXISTS CoachTracks (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    RoundNumber INTEGER NOT NULL,
    SteamId INTEGER NOT NULL DEFAULT 0,
    Side INTEGER NOT NULL DEFAULT 0,
    Samples BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS IX_CoachTracks_MatchRecordId ON CoachTracks (MatchRecordId);

CREATE TABLE IF NOT EXISTS CoachFindings (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    RoundNumber INTEGER NOT NULL,
    TimeInRound REAL NOT NULL DEFAULT 0,
    Code TEXT NOT NULL DEFAULT '',
    Kind INTEGER NOT NULL DEFAULT 0,
    Severity INTEGER NOT NULL DEFAULT 0,
    Side INTEGER NOT NULL DEFAULT 0,
    MapKey TEXT NOT NULL DEFAULT '',
    Title TEXT NOT NULL DEFAULT '',
    WhatHappened TEXT NOT NULL DEFAULT '',
    WhyItMatters TEXT NOT NULL DEFAULT '',
    BetterPlay TEXT NOT NULL DEFAULT '',
    Alternative TEXT NOT NULL DEFAULT '',
    HasPosition INTEGER NOT NULL DEFAULT 0,
    X REAL NOT NULL DEFAULT 0,
    Y REAL NOT NULL DEFAULT 0,
    Z REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS IX_CoachFindings_MatchRecordId ON CoachFindings (MatchRecordId);

CREATE TABLE IF NOT EXISTS CoachAnalyses (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    MatchRecordId INTEGER NOT NULL,
    TrackedSteamId INTEGER NOT NULL DEFAULT 0,
    MapKey TEXT NOT NULL DEFAULT '',
    PlayedAtUtc TEXT NOT NULL,
    AnalyzedAtUtc TEXT NOT NULL,
    EngineVersion TEXT NOT NULL DEFAULT '',
    Score REAL NOT NULL DEFAULT 0,
    Mistakes INTEGER NOT NULL DEFAULT 0,
    GoodPlays INTEGER NOT NULL DEFAULT 0,
    Rounds INTEGER NOT NULL DEFAULT 0,
    Notes TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS IX_CoachAnalyses_MatchRecordId ON CoachAnalyses (MatchRecordId);
"""

AUTH_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS WebUsers (
    Id INTEGER PRIMARY KEY AUTOINCREMENT,
    Username TEXT NOT NULL UNIQUE,
    PasswordHash TEXT NOT NULL,
    CreatedAtUtc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS WebSyncState (
    Id INTEGER PRIMARY KEY CHECK (Id = 1),
    SyncKeyHash TEXT,
    LastSyncedUtc TEXT,
    LastSourceHost TEXT,
    LastDesktopVersion TEXT,
    Revision INTEGER NOT NULL DEFAULT 1
);
"""


def parse_iso_dt(value: str | None) -> datetime:
    if not value:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        if "." in s:
            head, tail = s.split(".", 1)
            tz_part = ""
            for sep in ("+", "-"):
                if sep in tail:
                    idx = tail.index(sep)
                    tz_part = tail[idx:]
                    tail = tail[:idx]
                    break
            tail = (tail[:6]).ljust(6, "0")
            try:
                dt = datetime.fromisoformat(f"{head}.{tail}{tz_part}")
            except ValueError:
                return datetime(1970, 1, 1, tzinfo=timezone.utc)
        else:
            return datetime(1970, 1, 1, tzinfo=timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def unpack_track_points(blob: bytes | None) -> list[tuple[float, float, float, float]]:
    if not blob or len(blob) < 4:
        return []
    (count,) = struct.unpack_from("<i", blob, 0)
    if count <= 0:
        return []
    max_possible = (len(blob) - 4) // 16
    n = min(count, max_possible)
    points: list[tuple[float, float, float, float]] = []
    offset = 4
    for _ in range(n):
        t, x, y, z = struct.unpack_from("<4f", blob, offset)
        points.append((t, x, y, z))
        offset += 16
    return points


def pack_track_points(points: list[tuple[float, float, float, float]]) -> bytes:
    buf = bytearray(struct.pack("<i", len(points)))
    for t, x, y, z in points:
        buf.extend(struct.pack("<4f", float(t), float(x), float(y), float(z)))
    return bytes(buf)


def decode_samples_field(raw: Any) -> bytes:
    if raw is None:
        return b""
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw)
    if isinstance(raw, str) and raw:
        return base64.b64decode(raw)
    return b""


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._web_db_path = Path(settings.db_path).resolve()
        self._direct_db_path = Path(settings.direct_db_path).resolve() if settings.is_direct_mode else None
        self._init_web_db()

    def _init_web_db(self) -> None:
        self._web_db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._web_db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.executescript(AUTH_SCHEMA_SQL)
            if not self.settings.is_direct_mode:
                conn.executescript(MAIN_SCHEMA_SQL)
            conn.execute("INSERT OR IGNORE INTO WebSyncState (Id, Revision) VALUES (1, 1)")
            if self.settings.admin_username and self.settings.admin_password:
                existing = conn.execute(
                    "SELECT Id FROM WebUsers WHERE Username = ?",
                    (self.settings.admin_username,),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT INTO WebUsers (Username, PasswordHash, CreatedAtUtc) VALUES (?, ?, ?)",
                        (
                            self.settings.admin_username,
                            hash_password(self.settings.admin_password),
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
            if self.settings.sync_key:
                conn.execute(
                    "UPDATE WebSyncState SET SyncKeyHash = ? WHERE Id = 1",
                    (hash_sync_key(self.settings.sync_key),),
                )
            conn.commit()

    @contextmanager
    def web_conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._web_db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def stats_conn(self) -> Iterator[sqlite3.Connection]:
        if self._direct_db_path is not None:
            if not self._direct_db_path.exists():
                raise FileNotFoundError(f"ClutchCS2 SQLite database not found: {self._direct_db_path}")
            uri = f"file:{self._direct_db_path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=10.0)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
            finally:
                conn.close()
        else:
            with self.web_conn() as conn:
                yield conn

    def existing_tables(self, conn: sqlite3.Connection) -> set[str]:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        return {r["name"] for r in rows}

    def get_revision(self) -> int:
        if self._direct_db_path is not None and self._direct_db_path.exists():
            return int(self._direct_db_path.stat().st_mtime_ns)
        with self.web_conn() as conn:
            row = conn.execute("SELECT Revision FROM WebSyncState WHERE Id = 1").fetchone()
            return int(row["Revision"]) if row else 1

    def bump_revision(self, conn: sqlite3.Connection, source_host: str = "", desktop_version: str = "") -> str:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE WebSyncState
               SET LastSyncedUtc = ?,
                   LastSourceHost = ?,
                   LastDesktopVersion = ?,
                   Revision = Revision + 1
             WHERE Id = 1
            """,
            (now, source_host, desktop_version),
        )
        return now

    def get_user(self, username: str) -> dict[str, Any] | None:
        with self.web_conn() as conn:
            row = conn.execute(
                "SELECT Id, Username, PasswordHash, CreatedAtUtc FROM WebUsers WHERE Username = ?",
                (username,),
            ).fetchone()
            return dict(row) if row else None

    def has_any_user(self) -> bool:
        with self.web_conn() as conn:
            row = conn.execute("SELECT COUNT(1) AS cnt FROM WebUsers").fetchone()
            return int(row["cnt"]) > 0

    def upsert_user(self, username: str, password: str) -> None:
        pw_hash = hash_password(password)
        now = datetime.now(timezone.utc).isoformat()
        with self.web_conn() as conn:
            existing = conn.execute("SELECT Id FROM WebUsers WHERE Username = ?", (username,)).fetchone()
            if existing:
                conn.execute("UPDATE WebUsers SET PasswordHash = ? WHERE Username = ?", (pw_hash, username))
            else:
                conn.execute(
                    "INSERT INTO WebUsers (Username, PasswordHash, CreatedAtUtc) VALUES (?, ?, ?)",
                    (username, pw_hash, now),
                )
            conn.commit()

    def get_sync_key_hash(self) -> str | None:
        with self.web_conn() as conn:
            row = conn.execute("SELECT SyncKeyHash FROM WebSyncState WHERE Id = 1").fetchone()
            return row["SyncKeyHash"] if row and row["SyncKeyHash"] else None

    def set_sync_key(self, raw_key: str) -> None:
        with self.web_conn() as conn:
            conn.execute("UPDATE WebSyncState SET SyncKeyHash = ? WHERE Id = 1", (hash_sync_key(raw_key),))
            conn.commit()

    def get_latest_profile(self) -> dict[str, Any] | None:
        with self.stats_conn() as conn:
            if "PlayerProfiles" not in self.existing_tables(conn):
                return None
            row = conn.execute(
                """
                SELECT * FROM PlayerProfiles
                 WHERE IsDemoData = 0
                 ORDER BY LastSyncedUtc DESC
                 LIMIT 1
                """
            ).fetchone()
            return dict(row) if row else None

    def get_real_matches(self, include_rounds: bool = True) -> list[dict[str, Any]]:
        with self.stats_conn() as conn:
            tables = self.existing_tables(conn)
            if "Matches" not in tables:
                return []
            rows = conn.execute(
                """
                SELECT * FROM Matches
                 WHERE IsDemoData = 0 AND Source != 3
                 ORDER BY PlayedAtUtc ASC
                """
            ).fetchall()
            matches = [dict(r) for r in rows]
            if not matches:
                return []

            analyzed_ids: set[int] = set()
            if "CoachAnalyses" in tables:
                analyzed_ids = {
                    int(r["MatchRecordId"])
                    for r in conn.execute("SELECT MatchRecordId FROM CoachAnalyses").fetchall()
                }
            if "CoachRounds" in tables:
                analyzed_ids |= {
                    int(r["MatchRecordId"])
                    for r in conn.execute("SELECT DISTINCT MatchRecordId FROM CoachRounds").fetchall()
                }

            rounds_by_match: dict[int, list[dict[str, Any]]] = {}
            if include_rounds and "Rounds" in tables:
                r_rows = conn.execute(
                    """
                    SELECT r.* FROM Rounds r
                    INNER JOIN Matches m ON m.Id = r.MatchRecordId
                    WHERE m.IsDemoData = 0 AND m.Source != 3
                    ORDER BY r.MatchRecordId ASC, r.RoundNumber ASC
                    """
                ).fetchall()
                for r in r_rows:
                    rounds_by_match.setdefault(int(r["MatchRecordId"]), []).append(dict(r))

            for m in matches:
                mid = int(m["Id"])
                m["Rounds"] = rounds_by_match.get(mid, [])
                m["HasCoachData"] = mid in analyzed_ids
            return matches

    def get_match_details(self, match_id: int) -> dict[str, Any] | None:
        with self.stats_conn() as conn:
            tables = self.existing_tables(conn)
            if "Matches" not in tables:
                return None
            row = conn.execute(
                "SELECT * FROM Matches WHERE Id = ? AND IsDemoData = 0 AND Source != 3",
                (match_id,),
            ).fetchone()
            if not row:
                return None
            match = dict(row)

            player_stats: list[dict[str, Any]] = []
            if "MatchPlayerStats" in tables:
                ps_rows = conn.execute(
                    """
                    SELECT * FROM MatchPlayerStats
                     WHERE MatchRecordId = ?
                     ORDER BY IsTrackedPlayerTeam DESC, Rating DESC, Kills DESC
                    """,
                    (match_id,),
                ).fetchall()
                player_stats = [dict(r) for r in ps_rows]

            rounds: list[dict[str, Any]] = []
            if "Rounds" in tables:
                r_rows = conn.execute(
                    "SELECT * FROM Rounds WHERE MatchRecordId = ? ORDER BY RoundNumber ASC",
                    (match_id,),
                ).fetchall()
                rounds = [dict(r) for r in r_rows]

            coach_analysis = None
            if "CoachAnalyses" in tables:
                ca = conn.execute(
                    "SELECT * FROM CoachAnalyses WHERE MatchRecordId = ?",
                    (match_id,),
                ).fetchone()
                coach_analysis = dict(ca) if ca else None

            coach_findings: list[dict[str, Any]] = []
            if "CoachFindings" in tables:
                cf_rows = conn.execute(
                    """
                    SELECT * FROM CoachFindings
                     WHERE MatchRecordId = ?
                     ORDER BY RoundNumber ASC, TimeInRound ASC
                    """,
                    (match_id,),
                ).fetchall()
                coach_findings = [dict(r) for r in cf_rows]

            timeline = self._load_timeline_conn(conn, tables, match_id, match.get("TrackedSteamId64"))

            return {
                "match": match,
                "player_stats": player_stats,
                "rounds": rounds,
                "coach_analysis": coach_analysis,
                "coach_findings": coach_findings,
                "timeline": timeline,
            }

    def _load_timeline_conn(
        self,
        conn: sqlite3.Connection,
        tables: set[str],
        match_id: int,
        tracked_steam_id_raw: Any,
    ) -> dict[str, Any] | None:
        if "CoachRounds" not in tables:
            return None
        c_rounds = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM CoachRounds WHERE MatchRecordId = ? ORDER BY RoundNumber ASC",
                (match_id,),
            ).fetchall()
        ]
        if not c_rounds:
            return None
        c_kills = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM CoachKills WHERE MatchRecordId = ? ORDER BY RoundNumber ASC, TimeInRound ASC",
                    (match_id,),
                ).fetchall()
            ]
            if "CoachKills" in tables
            else []
        )
        c_grenades = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM CoachGrenades WHERE MatchRecordId = ? ORDER BY RoundNumber ASC, TimeInRound ASC",
                    (match_id,),
                ).fetchall()
            ]
            if "CoachGrenades" in tables
            else []
        )
        c_tracks = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM CoachTracks WHERE MatchRecordId = ? ORDER BY RoundNumber ASC",
                    (match_id,),
                ).fetchall()
            ]
            if "CoachTracks" in tables
            else []
        )
        try:
            tracked_id = int(tracked_steam_id_raw or 0)
        except (ValueError, TypeError):
            tracked_id = 0
        return {
            "tracked_steam_id": tracked_id,
            "rounds": c_rounds,
            "kills": c_kills,
            "grenades": c_grenades,
            "tracks": c_tracks,
        }

    def get_all_coach_data(self) -> dict[str, Any]:
        with self.stats_conn() as conn:
            tables = self.existing_tables(conn)
            if "Matches" not in tables:
                return {"analyses": [], "findings": [], "timelines": []}

            real_matches = {
                int(r["Id"]): dict(r)
                for r in conn.execute("SELECT * FROM Matches WHERE IsDemoData = 0 AND Source != 3").fetchall()
            }
            if not real_matches:
                return {"analyses": [], "findings": [], "timelines": []}

            analyses: list[dict[str, Any]] = []
            if "CoachAnalyses" in tables:
                for r in conn.execute("SELECT * FROM CoachAnalyses ORDER BY PlayedAtUtc DESC").fetchall():
                    if int(r["MatchRecordId"]) in real_matches:
                        analyses.append(dict(r))

            findings: list[dict[str, Any]] = []
            if "CoachFindings" in tables:
                for r in conn.execute(
                    "SELECT * FROM CoachFindings ORDER BY MatchRecordId DESC, RoundNumber ASC, TimeInRound ASC"
                ).fetchall():
                    if int(r["MatchRecordId"]) in real_matches:
                        findings.append(dict(r))

            names_by_match: dict[int, dict[int, str]] = {}
            if "MatchPlayerStats" in tables:
                for r in conn.execute("SELECT MatchRecordId, SteamId64, PlayerName FROM MatchPlayerStats").fetchall():
                    mid = int(r["MatchRecordId"])
                    if mid in real_matches:
                        try:
                            sid = int(r["SteamId64"])
                            names_by_match.setdefault(mid, {})[sid] = r["PlayerName"]
                        except (ValueError, TypeError):
                            pass

            timelines: list[dict[str, Any]] = []
            if "CoachRounds" in tables:
                match_ids_with_rounds = [
                    int(r["MatchRecordId"])
                    for r in conn.execute("SELECT DISTINCT MatchRecordId FROM CoachRounds").fetchall()
                    if int(r["MatchRecordId"]) in real_matches
                ]
                for mid in match_ids_with_rounds:
                    m = real_matches[mid]
                    tl = self._load_timeline_conn(conn, tables, mid, m.get("TrackedSteamId64"))
                    if tl:
                        timelines.append({
                            "match": m,
                            "timeline": tl,
                            "names": names_by_match.get(mid, {}),
                        })

            return {
                "analyses": analyses,
                "findings": findings,
                "timelines": timelines,
            }

    def get_sync_status(self) -> dict[str, Any]:
        web_meta = {"last_synced_utc": None, "last_source_host": None, "last_desktop_version": None, "revision": 1}
        with self.web_conn() as conn:
            row = conn.execute("SELECT * FROM WebSyncState WHERE Id = 1").fetchone()
            if row:
                web_meta = {
                    "last_synced_utc": row["LastSyncedUtc"],
                    "last_source_host": row["LastSourceHost"],
                    "last_desktop_version": row["LastDesktopVersion"],
                    "revision": int(row["Revision"]),
                }

        total_matches = 0
        rounds_count = 0
        analyzed_matches = 0
        has_profile = False
        tracked_steam_id = None
        last_profile_sync = None

        try:
            with self.stats_conn() as conn:
                tables = self.existing_tables(conn)
                if "Matches" in tables:
                    total_matches = int(
                        conn.execute("SELECT COUNT(1) AS c FROM Matches WHERE IsDemoData = 0 AND Source != 3").fetchone()["c"]
                    )
                    row_sid = conn.execute(
                        "SELECT TrackedSteamId64 FROM Matches WHERE IsDemoData = 0 AND Source != 3 ORDER BY PlayedAtUtc DESC LIMIT 1"
                    ).fetchone()
                    if row_sid:
                        tracked_steam_id = row_sid["TrackedSteamId64"]
                if "Rounds" in tables and "Matches" in tables:
                    rounds_count = int(
                        conn.execute(
                            "SELECT COUNT(1) AS c FROM Rounds r INNER JOIN Matches m ON m.Id = r.MatchRecordId WHERE m.IsDemoData = 0 AND m.Source != 3"
                        ).fetchone()["c"]
                    )
                if "CoachRounds" in tables and "Matches" in tables:
                    analyzed_matches = int(
                        conn.execute(
                            "SELECT COUNT(DISTINCT cr.MatchRecordId) AS c FROM CoachRounds cr INNER JOIN Matches m ON m.Id = cr.MatchRecordId WHERE m.IsDemoData = 0 AND m.Source != 3"
                        ).fetchone()["c"]
                    )
                if "PlayerProfiles" in tables:
                    prof = conn.execute(
                        "SELECT SteamId64, LastSyncedUtc FROM PlayerProfiles WHERE IsDemoData = 0 ORDER BY LastSyncedUtc DESC LIMIT 1"
                    ).fetchone()
                    if prof:
                        has_profile = True
                        tracked_steam_id = prof["SteamId64"] or tracked_steam_id
                        last_profile_sync = prof["LastSyncedUtc"]
        except FileNotFoundError:
            pass

        return {
            "mode": "direct" if self.settings.is_direct_mode else "cloud",
            "last_synced_utc": web_meta["last_synced_utc"] or last_profile_sync,
            "last_source_host": web_meta["last_source_host"],
            "last_desktop_version": web_meta["last_desktop_version"],
            "revision": self.get_revision(),
            "total_matches": total_matches,
            "analyzed_demo_matches": analyzed_matches,
            "rounds_count": rounds_count,
            "has_player_profile": has_profile,
            "tracked_steam_id64": tracked_steam_id,
        }
