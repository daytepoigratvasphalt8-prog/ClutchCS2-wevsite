from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .db import Database, decode_samples_field
from .maps_meta import normalize_map_key


def _b(val: Any) -> int:
    return 1 if bool(val) else 0


def ingest_snapshot(db: Database, payload: dict[str, Any]) -> dict[str, Any]:
    """
    Safely upserts real (non-demo) data exported from desktop ClutchCS2 SQLite DB.
    Strictly rejects/ignores IsDemoData=1 and Source=3 (DemoMode).
    """
    if db.settings.is_direct_mode:
        raise ValueError("Сервер запущен в direct read-only режиме и читает локальный clutch.db напрямую.")

    if not isinstance(payload, dict):
        raise ValueError("Ожидается JSON-объект снапшота.")

    profiles = payload.get("profiles") or []
    matches = payload.get("matches") or []
    source_host = str(payload.get("source_host", ""))[:128]
    desktop_version = str(payload.get("desktop_version", ""))[:32]

    imported_matches = 0
    updated_matches = 0
    skipped_demo = 0
    upserted_profiles = 0
    coach_synced = 0

    now_iso = datetime.now(timezone.utc).isoformat()

    with db.web_conn() as conn:
        # 1. Upsert real player profiles (strictly IsDemoData == 0)
        for prof in profiles:
            if not isinstance(prof, dict) or bool(prof.get("IsDemoData", 0)):
                skipped_demo += 1
                continue
            sid = str(prof.get("SteamId64", "")).strip()
            if not sid:
                continue
            existing = conn.execute(
                "SELECT Id FROM PlayerProfiles WHERE SteamId64 = ? AND IsDemoData = 0",
                (sid,),
            ).fetchone()
            vals = (
                sid,
                str(prof.get("PersonaName") or sid)[:128],
                prof.get("AvatarUrl"),
                prof.get("ProfileUrl"),
                prof.get("CountryCode"),
                int(prof.get("PersonaState") or 0),
                prof.get("AccountCreatedUtc"),
                prof.get("Cs2PlaytimeHours"),
                prof.get("Cs2RecentTwoWeeksHours"),
                prof.get("PremierRating"),
                prof.get("CompetitiveRankLabel"),
                prof.get("FaceitLevelLabel"),
                prof.get("LeetifyAimRating"),
                prof.get("LeetifyPositioningRating"),
                prof.get("LeetifyUtilityRating"),
                prof.get("LeetifyClutchRating"),
                prof.get("LeetifyOpeningRating"),
                prof.get("LeetifyOverallRating"),
                prof.get("SteamTotalKills"),
                prof.get("SteamTotalDeaths"),
                prof.get("SteamTotalWins"),
                prof.get("SteamTotalMvps"),
                prof.get("SteamTotalHeadshots"),
                0,
                str(prof.get("LastSyncedUtc") or now_iso),
            )
            if existing:
                conn.execute(
                    """
                    UPDATE PlayerProfiles SET
                        PersonaName=?, AvatarUrl=?, ProfileUrl=?, CountryCode=?, PersonaState=?,
                        AccountCreatedUtc=?, Cs2PlaytimeHours=?, Cs2RecentTwoWeeksHours=?,
                        PremierRating=?, CompetitiveRankLabel=?, FaceitLevelLabel=?,
                        LeetifyAimRating=?, LeetifyPositioningRating=?, LeetifyUtilityRating=?,
                        LeetifyClutchRating=?, LeetifyOpeningRating=?, LeetifyOverallRating=?,
                        SteamTotalKills=?, SteamTotalDeaths=?, SteamTotalWins=?,
                        SteamTotalMvps=?, SteamTotalHeadshots=?, IsDemoData=?, LastSyncedUtc=?
                    WHERE Id=?
                    """,
                    vals[1:] + (existing["Id"],),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO PlayerProfiles (
                        SteamId64, PersonaName, AvatarUrl, ProfileUrl, CountryCode, PersonaState,
                        AccountCreatedUtc, Cs2PlaytimeHours, Cs2RecentTwoWeeksHours,
                        PremierRating, CompetitiveRankLabel, FaceitLevelLabel,
                        LeetifyAimRating, LeetifyPositioningRating, LeetifyUtilityRating,
                        LeetifyClutchRating, LeetifyOpeningRating, LeetifyOverallRating,
                        SteamTotalKills, SteamTotalDeaths, SteamTotalWins,
                        SteamTotalMvps, SteamTotalHeadshots, IsDemoData, LastSyncedUtc
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    vals,
                )
            upserted_profiles += 1

        # 2. Upsert real matches + nested child rows + Coach data
        for item in matches:
            if not isinstance(item, dict):
                continue
            if bool(item.get("IsDemoData", 0)) or int(item.get("Source", 0)) == 3:
                skipped_demo += 1
                continue
            ext_id = str(item.get("ExternalMatchId", "")).strip()
            tracked_sid = str(item.get("TrackedSteamId64", "")).strip()
            if not ext_id or not tracked_sid:
                continue

            map_key = normalize_map_key(item.get("MapName"))
            existing = conn.execute(
                "SELECT Id FROM Matches WHERE ExternalMatchId = ? AND TrackedSteamId64 = ?",
                (ext_id, tracked_sid),
            ).fetchone()

            match_cols = (
                ext_id,
                tracked_sid,
                str(item.get("PlayedAtUtc") or now_iso),
                map_key,
                str(item.get("GameMode") or "Premier")[:64],
                int(item.get("Outcome") or 0),
                int(item.get("TeamScore") or 0),
                int(item.get("OpponentScore") or 0),
                int(item.get("TotalRounds") or 0),
                int(item.get("DurationSeconds") or 0),
                int(item.get("Source") or 0),
                item.get("DemoFilePath"),
                0,
                int(item.get("PlayerKills") or 0),
                int(item.get("PlayerDeaths") or 0),
                int(item.get("PlayerAssists") or 0),
                int(item.get("PlayerHeadshots") or 0),
                float(item.get("PlayerHeadshotPercentage") or 0.0),
                int(item.get("PlayerDamage") or 0),
                float(item.get("PlayerAdr") or 0.0),
                float(item.get("PlayerKast") or 0.0),
                float(item.get("PlayerRating") or 0.0),
                int(item.get("PlayerMvps") or 0),
                int(item.get("PlayerOpeningKills") or 0),
                int(item.get("PlayerOpeningDeaths") or 0),
                int(item.get("PlayerMultiKills2K") or 0),
                int(item.get("PlayerMultiKills3K") or 0),
                int(item.get("PlayerMultiKills4K") or 0),
                int(item.get("PlayerMultiKills5K") or 0),
                int(item.get("PlayerUtilityDamage") or 0),
                int(item.get("PlayerEnemiesFlashed") or 0),
                str(item.get("ImportedAtUtc") or now_iso),
            )

            if existing:
                match_id = int(existing["Id"])
                conn.execute(
                    """
                    UPDATE Matches SET
                        PlayedAtUtc=?, MapName=?, GameMode=?, Outcome=?, TeamScore=?, OpponentScore=?,
                        TotalRounds=?, DurationSeconds=?, Source=?, DemoFilePath=?, IsDemoData=?,
                        PlayerKills=?, PlayerDeaths=?, PlayerAssists=?, PlayerHeadshots=?,
                        PlayerHeadshotPercentage=?, PlayerDamage=?, PlayerAdr=?, PlayerKast=?,
                        PlayerRating=?, PlayerMvps=?, PlayerOpeningKills=?, PlayerOpeningDeaths=?,
                        PlayerMultiKills2K=?, PlayerMultiKills3K=?, PlayerMultiKills4K=?, PlayerMultiKills5K=?,
                        PlayerUtilityDamage=?, PlayerEnemiesFlashed=?, ImportedAtUtc=?
                    WHERE Id=?
                    """,
                    match_cols[2:] + (match_id,),
                )
                updated_matches += 1
            else:
                cur = conn.execute(
                    """
                    INSERT INTO Matches (
                        ExternalMatchId, TrackedSteamId64, PlayedAtUtc, MapName, GameMode, Outcome,
                        TeamScore, OpponentScore, TotalRounds, DurationSeconds, Source, DemoFilePath,
                        IsDemoData, PlayerKills, PlayerDeaths, PlayerAssists, PlayerHeadshots,
                        PlayerHeadshotPercentage, PlayerDamage, PlayerAdr, PlayerKast, PlayerRating,
                        PlayerMvps, PlayerOpeningKills, PlayerOpeningDeaths, PlayerMultiKills2K,
                        PlayerMultiKills3K, PlayerMultiKills4K, PlayerMultiKills5K, PlayerUtilityDamage,
                        PlayerEnemiesFlashed, ImportedAtUtc
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    match_cols,
                )
                match_id = int(cur.lastrowid)
                imported_matches += 1

            pstats = item.get("PlayerStats")
            if isinstance(pstats, list) and pstats:
                conn.execute("DELETE FROM MatchPlayerStats WHERE MatchRecordId = ?", (match_id,))
                conn.executemany(
                    """
                    INSERT INTO MatchPlayerStats (
                        MatchRecordId, SteamId64, PlayerName, StartingSide, IsTrackedPlayerTeam,
                        IsTrackedPlayer, Kills, Deaths, Assists, Headshots, HeadshotPercentage,
                        TotalDamage, Adr, Kast, Rating, Mvps, OpeningKills, OpeningDeaths
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    [
                        (
                            match_id,
                            str(p.get("SteamId64", "")),
                            str(p.get("PlayerName", ""))[:128],
                            int(p.get("StartingSide") or 0),
                            _b(p.get("IsTrackedPlayerTeam")),
                            _b(p.get("IsTrackedPlayer")),
                            int(p.get("Kills") or 0),
                            int(p.get("Deaths") or 0),
                            int(p.get("Assists") or 0),
                            int(p.get("Headshots") or 0),
                            float(p.get("HeadshotPercentage") or 0.0),
                            int(p.get("TotalDamage") or 0),
                            float(p.get("Adr") or 0.0),
                            float(p.get("Kast") or 0.0),
                            float(p.get("Rating") or 0.0),
                            int(p.get("Mvps") or 0),
                            int(p.get("OpeningKills") or 0),
                            int(p.get("OpeningDeaths") or 0),
                        )
                        for p in pstats
                    ],
                )

            rounds = item.get("Rounds")
            if isinstance(rounds, list) and rounds:
                conn.execute("DELETE FROM Rounds WHERE MatchRecordId = ?", (match_id,))
                conn.executemany(
                    """
                    INSERT INTO Rounds (
                        MatchRecordId, RoundNumber, PlayerSide, WinnerSide, DidTrackedTeamWin,
                        EndReason, PlayerKillsInRound, PlayerDamageInRound, PlayerSurvived, PlayerGotKast
                    ) VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    [
                        (
                            match_id,
                            int(r.get("RoundNumber") or 0),
                            int(r.get("PlayerSide") or 0),
                            int(r.get("WinnerSide") or 0),
                            _b(r.get("DidTrackedTeamWin")),
                            str(r.get("EndReason") or "")[:128],
                            int(r.get("PlayerKillsInRound") or 0),
                            int(r.get("PlayerDamageInRound") or 0),
                            _b(r.get("PlayerSurvived")),
                            _b(r.get("PlayerGotKast")),
                        )
                        for r in rounds
                    ],
                )

            coach = item.get("Coach")
            if isinstance(coach, dict) and any(
                coach.get(k) for k in ("Rounds", "Kills", "Grenades", "Tracks", "Findings", "Analysis")
            ):
                coach_synced += 1
                if coach.get("Rounds") is not None:
                    conn.execute("DELETE FROM CoachRounds WHERE MatchRecordId = ?", (match_id,))
                    conn.executemany(
                        """
                        INSERT INTO CoachRounds (
                            MatchRecordId, RoundNumber, StartSeconds, FreezeEndSeconds, EndSeconds,
                            CtPlayers, TPlayers, WinnerSide, BombPlantedAt, TrackedSpent, CtSpent, TSpent
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        [
                            (
                                match_id,
                                int(r.get("RoundNumber") or 0),
                                float(r.get("StartSeconds") or 0.0),
                                float(r.get("FreezeEndSeconds") or 0.0),
                                float(r.get("EndSeconds") or 0.0),
                                int(r.get("CtPlayers") or 5),
                                int(r.get("TPlayers") or 5),
                                int(r.get("WinnerSide") or 0),
                                float(r.get("BombPlantedAt", -1.0)),
                                int(r.get("TrackedSpent", -1)),
                                int(r.get("CtSpent", -1)),
                                int(r.get("TSpent", -1)),
                            )
                            for r in coach.get("Rounds") or []
                        ],
                    )
                if coach.get("Kills") is not None:
                    conn.execute("DELETE FROM CoachKills WHERE MatchRecordId = ?", (match_id,))
                    conn.executemany(
                        """
                        INSERT INTO CoachKills (
                            MatchRecordId, RoundNumber, TimeInRound, KillerSteamId, VictimSteamId,
                            AssisterSteamId, KillerSide, VictimSide, Weapon, Headshot, HasKillerPosition,
                            KillerX, KillerY, KillerZ, VictimX, VictimY, VictimZ
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        [
                            (
                                match_id,
                                int(k.get("RoundNumber") or 0),
                                float(k.get("TimeInRound") or 0.0),
                                int(k.get("KillerSteamId") or 0),
                                int(k.get("VictimSteamId") or 0),
                                int(k.get("AssisterSteamId") or 0),
                                int(k.get("KillerSide") or 0),
                                int(k.get("VictimSide") or 0),
                                str(k.get("Weapon") or ""),
                                _b(k.get("Headshot")),
                                _b(k.get("HasKillerPosition")),
                                float(k.get("KillerX") or 0.0),
                                float(k.get("KillerY") or 0.0),
                                float(k.get("KillerZ") or 0.0),
                                float(k.get("VictimX") or 0.0),
                                float(k.get("VictimY") or 0.0),
                                float(k.get("VictimZ") or 0.0),
                            )
                            for k in coach.get("Kills") or []
                        ],
                    )
                if coach.get("Grenades") is not None:
                    conn.execute("DELETE FROM CoachGrenades WHERE MatchRecordId = ?", (match_id,))
                    conn.executemany(
                        """
                        INSERT INTO CoachGrenades (
                            MatchRecordId, RoundNumber, TimeInRound, ThrowerSteamId, ThrowerSide,
                            Kind, X, Y, Z, EnemiesAffected, TeammatesAffected, EnemyEffect, TeamEffect
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        [
                            (
                                match_id,
                                int(g.get("RoundNumber") or 0),
                                float(g.get("TimeInRound") or 0.0),
                                int(g.get("ThrowerSteamId") or 0),
                                int(g.get("ThrowerSide") or 0),
                                int(g.get("Kind") or 0),
                                float(g.get("X") or 0.0),
                                float(g.get("Y") or 0.0),
                                float(g.get("Z") or 0.0),
                                int(g.get("EnemiesAffected") or 0),
                                int(g.get("TeammatesAffected") or 0),
                                float(g.get("EnemyEffect") or 0.0),
                                float(g.get("TeamEffect") or 0.0),
                            )
                            for g in coach.get("Grenades") or []
                        ],
                    )
                if coach.get("Tracks") is not None:
                    conn.execute("DELETE FROM CoachTracks WHERE MatchRecordId = ?", (match_id,))
                    conn.executemany(
                        """
                        INSERT INTO CoachTracks (MatchRecordId, RoundNumber, SteamId, Side, Samples)
                        VALUES (?,?,?,?,?)
                        """,
                        [
                            (
                                match_id,
                                int(t.get("RoundNumber") or 0),
                                int(t.get("SteamId") or 0),
                                int(t.get("Side") or 0),
                                decode_samples_field(t.get("Samples") or t.get("SamplesBase64")),
                            )
                            for t in coach.get("Tracks") or []
                        ],
                    )
                if coach.get("Findings") is not None:
                    conn.execute("DELETE FROM CoachFindings WHERE MatchRecordId = ?", (match_id,))
                    conn.executemany(
                        """
                        INSERT INTO CoachFindings (
                            MatchRecordId, RoundNumber, TimeInRound, Code, Kind, Severity, Side, MapKey,
                            Title, WhatHappened, WhyItMatters, BetterPlay, Alternative, HasPosition, X, Y, Z
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        [
                            (
                                match_id,
                                int(f.get("RoundNumber") or 0),
                                float(f.get("TimeInRound") or 0.0),
                                str(f.get("Code") or ""),
                                int(f.get("Kind") or 0),
                                int(f.get("Severity") or 0),
                                int(f.get("Side") or 0),
                                normalize_map_key(f.get("MapKey") or map_key),
                                str(f.get("Title") or ""),
                                str(f.get("WhatHappened") or ""),
                                str(f.get("WhyItMatters") or ""),
                                str(f.get("BetterPlay") or ""),
                                str(f.get("Alternative") or ""),
                                _b(f.get("HasPosition")),
                                float(f.get("X") or 0.0),
                                float(f.get("Y") or 0.0),
                                float(f.get("Z") or 0.0),
                            )
                            for f in coach.get("Findings") or []
                        ],
                    )
                analysis = coach.get("Analysis")
                if isinstance(analysis, dict):
                    conn.execute("DELETE FROM CoachAnalyses WHERE MatchRecordId = ?", (match_id,))
                    conn.execute(
                        """
                        INSERT INTO CoachAnalyses (
                            MatchRecordId, TrackedSteamId, MapKey, PlayedAtUtc, AnalyzedAtUtc,
                            EngineVersion, Score, Mistakes, GoodPlays, Rounds, Notes
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            match_id,
                            int(analysis.get("TrackedSteamId") or 0),
                            normalize_map_key(analysis.get("MapKey") or map_key),
                            str(analysis.get("PlayedAtUtc") or item.get("PlayedAtUtc") or now_iso),
                            str(analysis.get("AnalyzedAtUtc") or now_iso),
                            str(analysis.get("EngineVersion") or "1.8.0"),
                            float(analysis.get("Score") or 0.0),
                            int(analysis.get("Mistakes") or 0),
                            int(analysis.get("GoodPlays") or 0),
                            int(analysis.get("Rounds") or 0),
                            str(analysis.get("Notes") or ""),
                        ),
                    )

        synced_at = db.bump_revision(conn, source_host=source_host, desktop_version=desktop_version)
        conn.commit()

    return {
        "ok": True,
        "synced_at_utc": synced_at,
        "profiles_upserted": upserted_profiles,
        "matches_imported": imported_matches,
        "matches_updated": updated_matches,
        "coach_matches_synced": coach_synced,
        "demo_records_skipped": skipped_demo,
    }
