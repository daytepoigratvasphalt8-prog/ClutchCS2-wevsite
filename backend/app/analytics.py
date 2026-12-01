from __future__ import annotations

import math
from typing import Any

from .db import parse_iso_dt
from .maps_meta import format_map_name, get_map_metadata, normalize_map_key

OUTCOME_LABELS = {0: "WIN", 1: "LOSS", 2: "TIE"}
SOURCE_LABELS = {0: "Leetify", 1: "Steam", 2: "Local .dem", 3: "Demo"}
SIDE_LABELS = {0: "Unknown", 1: "CT", 2: "T"}
SEVERITY_LABELS = {0: "Positive", 1: "Info", 2: "Warning", 3: "Critical"}


def _r(val: float, digits: int = 1) -> float:
    return round(float(val), digits)


def estimate_clutch_rating(
    kills: int, deaths: int, assists: int, adr: float, kast: float, total_rounds: int
) -> float:
    rounds = max(1, int(total_rounds or 1))
    kpr = kills / rounds
    dpr = deaths / rounds
    apr = assists / rounds
    impact = (2.13 * kpr) + (0.42 * apr) - 0.41
    rating = (
        (0.0073 * kast)
        + (0.3591 * kpr)
        - (0.5329 * dpr)
        + (0.2372 * impact)
        + (0.0032 * adr)
        + 0.1587
    )
    return round(max(0.25, min(2.50, rating)), 2)


def match_kd(match: dict[str, Any]) -> float:
    kills = int(match.get("PlayerKills", 0))
    deaths = int(match.get("PlayerDeaths", 0))
    return float(kills) if deaths == 0 else round(kills / deaths, 2)


def match_rating(match: dict[str, Any]) -> float:
    r = float(match.get("PlayerRating", 0) or 0)
    if r > 0:
        return round(r, 2)
    return estimate_clutch_rating(
        int(match.get("PlayerKills", 0)),
        int(match.get("PlayerDeaths", 0)),
        int(match.get("PlayerAssists", 0)),
        float(match.get("PlayerAdr", 0) or 0),
        float(match.get("PlayerKast", 0) or 0),
        int(match.get("TotalRounds", 0) or 1),
    )


def serialize_match_summary(m: dict[str, Any]) -> dict[str, Any]:
    meta = get_map_metadata(m.get("MapName"))
    outcome = int(m.get("Outcome", 0))
    source = int(m.get("Source", 0))
    kills = int(m.get("PlayerKills", 0))
    deaths = int(m.get("PlayerDeaths", 0))
    assists = int(m.get("PlayerAssists", 0))
    return {
        "id": int(m["Id"]),
        "external_match_id": m.get("ExternalMatchId", ""),
        "played_at_utc": m.get("PlayedAtUtc", ""),
        "map_key": meta.key,
        "map_name": meta.display_name,
        "map_accent": meta.accent_hex,
        "game_mode": m.get("GameMode", "Premier"),
        "outcome": outcome,
        "outcome_label": OUTCOME_LABELS.get(outcome, "TIE"),
        "team_score": int(m.get("TeamScore", 0)),
        "opponent_score": int(m.get("OpponentScore", 0)),
        "score_display": f"{int(m.get('TeamScore', 0))} : {int(m.get('OpponentScore', 0))}",
        "total_rounds": int(m.get("TotalRounds", 0)),
        "duration_seconds": int(m.get("DurationSeconds", 0)),
        "source": source,
        "source_label": SOURCE_LABELS.get(source, "Unknown"),
        "kills": kills,
        "deaths": deaths,
        "assists": assists,
        "kda_display": f"{kills} / {deaths} / {assists}",
        "kd_ratio": match_kd(m),
        "headshots": int(m.get("PlayerHeadshots", 0)),
        "hs_percentage": _r(m.get("PlayerHeadshotPercentage", 0) or 0, 1),
        "damage": int(m.get("PlayerDamage", 0)),
        "adr": _r(m.get("PlayerAdr", 0) or 0, 1),
        "kast": _r(m.get("PlayerKast", 0) or 0, 1),
        "rating": match_rating(m),
        "mvps": int(m.get("PlayerMvps", 0)),
        "opening_kills": int(m.get("PlayerOpeningKills", 0)),
        "opening_deaths": int(m.get("PlayerOpeningDeaths", 0)),
        "multikills_2k": int(m.get("PlayerMultiKills2K", 0)),
        "multikills_3k": int(m.get("PlayerMultiKills3K", 0)),
        "multikills_4k": int(m.get("PlayerMultiKills4K", 0)),
        "multikills_5k": int(m.get("PlayerMultiKills5K", 0)),
        "utility_damage": int(m.get("PlayerUtilityDamage", 0)),
        "enemies_flashed": int(m.get("PlayerEnemiesFlashed", 0)),
        "rounds_count": len(m.get("Rounds", [])),
        "has_coach_data": bool(m.get("HasCoachData", False)),
    }


def calculate_side_split(rounds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def build(label: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        if not items:
            return {
                "side": label,
                "has_data": False,
                "rounds": 0,
                "rounds_won": 0,
                "round_win_rate": 0.0,
                "kills": 0,
                "deaths": 0,
                "kd_ratio": 0.0,
                "adr": 0.0,
                "kast": 0.0,
                "short_display": "нет данных",
            }
        kills = sum(int(r.get("PlayerKillsInRound", 0)) for r in items)
        deaths = sum(1 for r in items if not bool(r.get("PlayerSurvived", 0)))
        won = sum(1 for r in items if bool(r.get("DidTrackedTeamWin", 0)))
        wr = _r(won / len(items) * 100.0, 1)
        kd = float(kills) if deaths == 0 else _r(kills / deaths, 2)
        adr = _r(sum(int(r.get("PlayerDamageInRound", 0)) for r in items) / len(items), 1)
        kast = _r(sum(1 for r in items if bool(r.get("PlayerGotKast", 0))) / len(items) * 100.0, 1)
        return {
            "side": label,
            "has_data": True,
            "rounds": len(items),
            "rounds_won": won,
            "round_win_rate": wr,
            "kills": kills,
            "deaths": deaths,
            "kd_ratio": kd,
            "adr": adr,
            "kast": kast,
            "short_display": f"{wr:.0f}% • K/D {kd:.2f}",
        }

    ct_rounds = [r for r in rounds if int(r.get("PlayerSide", 0)) == 1]
    t_rounds = [r for r in rounds if int(r.get("PlayerSide", 0)) == 2]
    return [build("CT", ct_rounds), build("T", t_rounds)]


def calculate_map_stats(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not matches:
        return []
    total_k = sum(int(m.get("PlayerKills", 0)) for m in matches)
    total_d = sum(int(m.get("PlayerDeaths", 0)) for m in matches)
    overall_kd = float(total_k) if total_d == 0 else total_k / total_d
    overall_wr = sum(1 for m in matches if int(m.get("Outcome", 0)) == 0) / len(matches) * 100.0

    groups: dict[str, list[dict[str, Any]]] = {}
    for m in matches:
        key = normalize_map_key(m.get("MapName"))
        groups.setdefault(key, []).append(m)

    result: list[dict[str, Any]] = []
    for map_key, items in groups.items():
        meta = get_map_metadata(map_key)
        kills = sum(int(m.get("PlayerKills", 0)) for m in items)
        deaths = sum(int(m.get("PlayerDeaths", 0)) for m in items)
        hs = sum(int(m.get("PlayerHeadshots", 0)) for m in items)
        wins = sum(1 for m in items if int(m.get("Outcome", 0)) == 0)
        losses = sum(1 for m in items if int(m.get("Outcome", 0)) == 1)
        ties = sum(1 for m in items if int(m.get("Outcome", 0)) == 2)
        kd = float(kills) if deaths == 0 else _r(kills / deaths, 2)
        wr = _r(wins / len(items) * 100.0, 1)
        all_rounds = [r for m in items for r in m.get("Rounds", [])]
        split = calculate_side_split(all_rounds)
        hs_pct = (
            _r(hs / kills * 100.0, 1)
            if kills > 0
            else _r(sum(float(m.get("PlayerHeadshotPercentage", 0) or 0) for m in items) / len(items), 1)
        )
        kd_delta = _r(kd - overall_kd, 2)
        wr_delta = _r(wr - overall_wr, 1)
        result.append({
            "map_key": meta.key,
            "display_name": meta.display_name,
            "accent_hex": meta.accent_hex,
            "is_active_duty": meta.is_active_duty,
            "matches_played": len(items),
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "record_display": f"{wins}W - {losses}L" + (f" - {ties}T" if ties > 0 else ""),
            "win_rate": wr,
            "kd_ratio": kd,
            "adr": _r(sum(float(m.get("PlayerAdr", 0) or 0) for m in items) / len(items), 1),
            "kast": _r(sum(float(m.get("PlayerKast", 0) or 0) for m in items) / len(items), 1),
            "hs_percentage": hs_pct,
            "average_rating": _r(sum(match_rating(m) for m in items) / len(items), 2),
            "kd_delta_vs_overall": kd_delta,
            "kd_delta_display": f"+{kd_delta:.2f}" if kd_delta >= 0 else f"{kd_delta:.2f}",
            "win_rate_delta_vs_overall": wr_delta,
            "ct": split[0],
            "t": split[1],
            "ct_display": split[0]["short_display"],
            "t_display": split[1]["short_display"],
        })

    result.sort(key=lambda x: (-x["matches_played"], -x["win_rate"]))
    return result


def calculate_overview(matches: list[dict[str, Any]]) -> dict[str, Any]:
    if not matches:
        return {
            "total_matches": 0,
            "wins": 0,
            "losses": 0,
            "ties": 0,
            "win_rate": 0.0,
            "kd_ratio": 0.0,
            "adr": 0.0,
            "kast": 0.0,
            "hs_percentage": 0.0,
            "average_rating": 0.0,
            "average_kills": 0.0,
            "average_deaths": 0.0,
            "average_assists": 0.0,
            "opening_win_rate": 0.0,
            "total_multikills": 0,
            "current_win_streak": 0,
            "best_map": "—",
            "weakest_map": "—",
            "has_adr": False,
            "has_kast": False,
        }

    ordered = sorted(matches, key=lambda m: parse_iso_dt(m.get("PlayedAtUtc")))
    total_k = sum(int(m.get("PlayerKills", 0)) for m in ordered)
    total_d = sum(int(m.get("PlayerDeaths", 0)) for m in ordered)
    total_a = sum(int(m.get("PlayerAssists", 0)) for m in ordered)
    total_hs = sum(int(m.get("PlayerHeadshots", 0)) for m in ordered)
    wins = sum(1 for m in ordered if int(m.get("Outcome", 0)) == 0)
    losses = sum(1 for m in ordered if int(m.get("Outcome", 0)) == 1)
    ties = sum(1 for m in ordered if int(m.get("Outcome", 0)) == 2)

    open_k = sum(int(m.get("PlayerOpeningKills", 0)) for m in ordered)
    open_d = sum(int(m.get("PlayerOpeningDeaths", 0)) for m in ordered)
    total_open = open_k + open_d

    hs_pct = (
        _r(total_hs / total_k * 100.0, 1)
        if total_k > 0
        else _r(sum(float(m.get("PlayerHeadshotPercentage", 0) or 0) for m in ordered) / len(ordered), 1)
    )

    win_streak = 0
    for m in reversed(ordered):
        if int(m.get("Outcome", 0)) == 0:
            win_streak += 1
        else:
            break

    map_stats = calculate_map_stats(ordered)
    qualified = [ms for ms in map_stats if ms["matches_played"] >= 2]
    pool = qualified if qualified else map_stats
    best_map = (
        max(pool, key=lambda x: (x["win_rate"], x["kd_ratio"]))["display_name"]
        if pool
        else "—"
    )
    weakest_map = (
        min(pool, key=lambda x: (x["win_rate"], x["kd_ratio"]))["display_name"]
        if pool
        else "—"
    )

    adr_avg = _r(sum(float(m.get("PlayerAdr", 0) or 0) for m in ordered) / len(ordered), 1)
    kast_avg = _r(sum(float(m.get("PlayerKast", 0) or 0) for m in ordered) / len(ordered), 1)

    return {
        "total_matches": len(ordered),
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "win_rate": _r(wins / len(ordered) * 100.0, 1),
        "kd_ratio": float(total_k) if total_d == 0 else _r(total_k / total_d, 2),
        "adr": adr_avg,
        "kast": kast_avg,
        "hs_percentage": hs_pct,
        "average_rating": _r(sum(match_rating(m) for m in ordered) / len(ordered), 2),
        "average_kills": _r(total_k / len(ordered), 1),
        "average_deaths": _r(total_d / len(ordered), 1),
        "average_assists": _r(total_a / len(ordered), 1),
        "opening_win_rate": _r(open_k / total_open * 100.0, 1) if total_open > 0 else 0.0,
        "total_multikills": sum(
            int(m.get("PlayerMultiKills2K", 0))
            + int(m.get("PlayerMultiKills3K", 0))
            + int(m.get("PlayerMultiKills4K", 0))
            + int(m.get("PlayerMultiKills5K", 0))
            for m in ordered
        ),
        "current_win_streak": win_streak,
        "best_map": best_map,
        "weakest_map": weakest_map,
        "has_adr": any(float(m.get("PlayerAdr", 0) or 0) > 0 for m in ordered),
        "has_kast": any(float(m.get("PlayerKast", 0) or 0) > 0 for m in ordered),
    }


def calculate_progress_series(
    matches: list[dict[str, Any]], last_n: int | None = None
) -> list[dict[str, Any]]:
    if not matches:
        return []
    ordered = sorted(matches, key=lambda m: parse_iso_dt(m.get("PlayedAtUtc")))
    if last_n is not None and last_n > 0 and len(ordered) > last_n:
        ordered = ordered[-last_n:]

    points: list[dict[str, Any]] = []
    cum_wins = 0
    for i, m in enumerate(ordered):
        if int(m.get("Outcome", 0)) == 0:
            cum_wins += 1
        w_start = max(0, i - 4)
        window = ordered[w_start : i + 1]
        wk = sum(int(x.get("PlayerKills", 0)) for x in window)
        wd = sum(int(x.get("PlayerDeaths", 0)) for x in window)
        dt = parse_iso_dt(m.get("PlayedAtUtc"))
        outcome = int(m.get("Outcome", 0))
        points.append({
            "match_id": int(m["Id"]),
            "match_index": i + 1,
            "played_at_utc": m.get("PlayedAtUtc", ""),
            "label": dt.strftime("%d.%m"),
            "map_name": format_map_name(m.get("MapName")),
            "outcome": outcome,
            "outcome_label": OUTCOME_LABELS.get(outcome, "TIE"),
            "score_display": f"{int(m.get('TeamScore', 0))}:{int(m.get('OpponentScore', 0))}",
            "kd_ratio": match_kd(m),
            "rolling_kd": float(wk) if wd == 0 else _r(wk / wd, 2),
            "adr": _r(m.get("PlayerAdr", 0) or 0, 1),
            "rolling_adr": _r(sum(float(x.get("PlayerAdr", 0) or 0) for x in window) / len(window), 1),
            "cumulative_win_rate": _r(cum_wins / (i + 1) * 100.0, 1),
            "kast": _r(m.get("PlayerKast", 0) or 0, 1),
            "hs_percentage": _r(m.get("PlayerHeadshotPercentage", 0) or 0, 1),
            "rating": match_rating(m),
        })
    return points


def calculate_recent_comparison(matches: list[dict[str, Any]], window_size: int = 5) -> dict[str, Any]:
    if not matches:
        return {
            "sample_size": 0,
            "recent_kd": 0.0, "previous_kd": 0.0, "kd_delta": 0.0,
            "recent_adr": 0.0, "previous_adr": 0.0, "adr_delta": 0.0,
            "recent_win_rate": 0.0, "previous_win_rate": 0.0, "win_rate_delta": 0.0,
            "recent_kast": 0.0, "previous_kast": 0.0, "kast_delta": 0.0,
            "recent_hs": 0.0, "previous_hs": 0.0, "hs_delta": 0.0,
        }
    ordered_desc = sorted(matches, key=lambda m: parse_iso_dt(m.get("PlayedAtUtc")), reverse=True)
    recent = ordered_desc[:window_size]
    previous = ordered_desc[window_size : window_size * 2] or recent

    def agg(items: list[dict[str, Any]]) -> tuple[float, float, float, float, float]:
        k = sum(int(m.get("PlayerKills", 0)) for m in items)
        d = sum(int(m.get("PlayerDeaths", 0)) for m in items)
        kd = float(k) if d == 0 else _r(k / d, 2)
        adr = _r(sum(float(m.get("PlayerAdr", 0) or 0) for m in items) / len(items), 1)
        wr = _r(sum(1 for m in items if int(m.get("Outcome", 0)) == 0) / len(items) * 100.0, 1)
        kast = _r(sum(float(m.get("PlayerKast", 0) or 0) for m in items) / len(items), 1)
        hs = _r(sum(float(m.get("PlayerHeadshotPercentage", 0) or 0) for m in items) / len(items), 1)
        return kd, adr, wr, kast, hs

    rkd, radr, rwr, rkast, rhs = agg(recent)
    pkd, padr, pwr, pkast, phs = agg(previous)
    return {
        "sample_size": len(recent),
        "recent_kd": rkd, "previous_kd": pkd, "kd_delta": _r(rkd - pkd, 2),
        "recent_adr": radr, "previous_adr": padr, "adr_delta": _r(radr - padr, 1),
        "recent_win_rate": rwr, "previous_win_rate": pwr, "win_rate_delta": _r(rwr - pwr, 1),
        "recent_kast": rkast, "previous_kast": pkast, "kast_delta": _r(rkast - pkast, 1),
        "recent_hs": rhs, "previous_hs": phs, "hs_delta": _r(rhs - phs, 1),
    }


def calculate_weak_spots(matches: list[dict[str, Any]], max_items: int = 3) -> list[dict[str, Any]]:
    if len(matches) < 6:
        return []

    def opening_wr(items: list[dict[str, Any]]) -> float:
        k = sum(int(m.get("PlayerOpeningKills", 0)) for m in items)
        d = sum(int(m.get("PlayerOpeningDeaths", 0)) for m in items)
        return math.nan if (k + d == 0) else (k / (k + d) * 100.0)

    def kd_val(items: list[dict[str, Any]]) -> float:
        k = sum(int(m.get("PlayerKills", 0)) for m in items)
        d = sum(int(m.get("PlayerDeaths", 0)) for m in items)
        return float(k) if d == 0 else k / d

    def make(category: str, title: str, evidence: str, critical: bool) -> dict[str, Any]:
        sev = 3 if critical else 2
        return {
            "category": category,
            "title": title,
            "evidence": evidence,
            "recommendation": "",
            "severity": sev,
            "severity_label": SEVERITY_LABELS[sev],
            "is_rule_based": True,
        }

    overall_op = opening_wr(matches)
    overall_kd = kd_val(matches)
    overall_adr = sum(float(m.get("PlayerAdr", 0) or 0) for m in matches) / len(matches)

    groups: dict[str, list[dict[str, Any]]] = {}
    for m in matches:
        groups.setdefault(normalize_map_key(m.get("MapName")), []).append(m)

    scored: list[tuple[dict[str, Any], float]] = []
    for map_key, items in groups.items():
        if len(items) < 3:
            continue
        map_name = format_map_name(map_key)
        n = len(items)
        op = opening_wr(items)
        if not math.isnan(op) and not math.isnan(overall_op) and overall_op - op >= 8:
            scored.append((
                make(
                    "Opening Duels",
                    f"Opening Duels WR на {map_name} ниже твоего среднего",
                    f"{op:.1f}% против {overall_op:.1f}% в целом ({n} матчей)",
                    overall_op - op >= 15,
                ),
                overall_op - op,
            ))
        mkd = kd_val(items)
        if overall_kd - mkd >= 0.15:
            scored.append((
                make(
                    "K/D",
                    f"K/D на {map_name} просел",
                    f"{mkd:.2f} против {overall_kd:.2f} в целом ({n} матчей)",
                    overall_kd - mkd >= 0.3,
                ),
                (overall_kd - mkd) * 40,
            ))
        madr = sum(float(m.get("PlayerAdr", 0) or 0) for m in items) / n
        if overall_adr - madr >= 8:
            scored.append((
                make(
                    "ADR",
                    f"ADR на {map_name} ниже среднего",
                    f"{madr:.1f} против {overall_adr:.1f} в целом ({n} матчей)",
                    overall_adr - madr >= 15,
                ),
                overall_adr - madr,
            ))

    if len(matches) >= 10:
        c = calculate_recent_comparison(matches, 5)
        if c["kd_delta"] <= -0.15:
            scored.append((
                make(
                    "Форма",
                    "K/D падает в последних матчах",
                    f"{c['recent_kd']:.2f} за последние 5 против {c['previous_kd']:.2f} за предыдущие 5",
                    c["kd_delta"] <= -0.3,
                ),
                -c["kd_delta"] * 40,
            ))
        if c["adr_delta"] <= -5:
            scored.append((
                make(
                    "Форма",
                    "ADR падает в последних матчах",
                    f"{c['recent_adr']:.1f} за последние 5 против {c['previous_adr']:.1f} за предыдущие 5",
                    c["adr_delta"] <= -10,
                ),
                -c["adr_delta"],
            ))
        if c["kast_delta"] <= -3:
            scored.append((
                make(
                    "Форма",
                    "KAST падает в последних матчах",
                    f"{c['recent_kast']:.1f}% за последние 5 против {c['previous_kast']:.1f}% за предыдущие 5",
                    c["kast_delta"] <= -6,
                ),
                -c["kast_delta"] * 2,
            ))

    scored.sort(key=lambda pair: (-pair[0]["severity"], -pair[1]))
    return [item for item, _ in scored[:max_items]]


def build_statistical_coach_report(
    overview: dict[str, Any],
    map_stats: list[dict[str, Any]],
    matches: list[dict[str, Any]],
) -> dict[str, Any]:
    """Exact port of AiCoachOrchestrator.BuildDiagnosticReportAsync."""
    report: dict[str, Any] = {
        "model_status": "NotConnected",
        "provider_name": "Локальная математическая диагностика",
        "status_message": "Показана честная детерминированная диагностика по вашим реальным матчам без имитации LLM.",
        "weaknesses": [],
        "recurring_issues": [],
        "trends": [],
        "recommendations": [],
    }
    if not matches:
        return report

    def insight(cat: str, title: str, evidence: str, rec: str, sev: int) -> dict[str, Any]:
        return {
            "category": cat,
            "title": title,
            "evidence": evidence,
            "recommendation": rec,
            "severity": sev,
            "severity_label": SEVERITY_LABELS[sev],
            "is_rule_based": True,
        }

    if overview["has_kast"] and overview["kast"] < 68.0:
        report["weaknesses"].append(insight(
            "Выживаемость и размен",
            f"Низкий KAST ({overview['kast']:.1f}%)",
            f"В {100.0 - overview['kast']:.1f}% раундов вы не делаете фраг, ассист, не выживаете и вас не разменивают.",
            "Держитесь в дистанции размена от тиммейтов при заходе на плент и избегайте сухих соло-пиков без флешки.",
            3,
        ))
    if overview["has_adr"] and overview["adr"] < 75.0:
        report["weaknesses"].append(insight(
            "Огневое давление",
            f"Урон за раунд ниже целевого ({overview['adr']:.1f} ADR)",
            f"Средний ADR составляет {overview['adr']:.1f} при ориентире 80+ для стабильного влияния на раунд.",
            "Увеличьте урон гранатами (HE/Molotov по дефолтным позициям) и активнее участвуйте в перестрелках за контроль центра карты.",
            2,
        ))
    if overview["hs_percentage"] > 0 and overview["hs_percentage"] < 38.0:
        report["weaknesses"].append(insight(
            "Механика стрельбы",
            f"Низкий процент попаданий в голову ({overview['hs_percentage']:.1f}%)",
            f"Текущий HS% = {overview['hs_percentage']:.1f}%. Возможен заниженный crosshair placement.",
            "Отработайте префайр-карты и держите прицел на уровне головы при каждом выходе из-за угла.",
            2,
        ))
    if overview["opening_win_rate"] > 0 and overview["opening_win_rate"] < 46.0:
        report["weaknesses"].append(insight(
            "Первые дуэли",
            f"Просадка по Opening Duels ({overview['opening_win_rate']:.1f}%)",
            "Вы проигрываете более половины первых дуэлей в раундах.",
            "Меняйте тайминги выходов или играйте вторым номером на размен вместо предсказуемых ранних пиков.",
            2,
        ))
    if not report["weaknesses"]:
        report["weaknesses"].append(insight(
            "Базовый профиль",
            "Критичных провалов по базовым метрикам не обнаружено",
            f"K/D {overview['kd_ratio']:.2f}, ADR {overview['adr']:.1f}, KAST {overview['kast']:.1f}%.",
            "Сфокусируйтесь на микро-решениях в клатчах и расширении пула карт.",
            0,
        ))

    weak_maps = [m for m in map_stats if m["matches_played"] >= 2 and (m["win_rate"] < 45.0 or m["kd_ratio"] < 0.90)]
    for wm in weak_maps[:3]:
        report["recurring_issues"].append(insight(
            "Пул карт",
            f"Проблемная карта: {wm['display_name']}",
            f"{wm['matches_played']} матчей, Win Rate {wm['win_rate']:.1f}%, K/D {wm['kd_ratio']:.2f} ({wm['kd_delta_display']} к вашему среднему).",
            f"Разберите 2–3 последних демозаписи на {wm['display_name']}: проверьте, на какой стороне (CT/T) теряется преимущество.",
            3,
        ))

    high_death_matches = sum(
        1 for m in matches if int(m.get("TotalRounds", 0)) > 0 and int(m.get("PlayerDeaths", 0)) / int(m["TotalRounds"]) > 0.80
    )
    if high_death_matches >= 3:
        report["recurring_issues"].append(insight(
            "Повторяющаяся проблема",
            f"Частые смерти в {high_death_matches} из {len(matches)} матчей",
            "Более 0.80 смертей на раунд свидетельствует о чрезмерно агрессивных репиках в невыгодных ситуациях.",
            "После первого фрага за CT откатывайтесь на запасную позицию вместо повторного пика.",
            2,
        ))

    all_rounds = [r for m in matches for r in m.get("Rounds", [])]
    if len(all_rounds) >= 20:
        ct_rounds = [r for r in all_rounds if int(r.get("PlayerSide", 0)) == 1]
        t_rounds = [r for r in all_rounds if int(r.get("PlayerSide", 0)) == 2]
        if len(ct_rounds) >= 10 and len(t_rounds) >= 10:
            ct_wr = sum(1 for r in ct_rounds if bool(r.get("DidTrackedTeamWin", 0))) / len(ct_rounds) * 100.0
            t_wr = sum(1 for r in t_rounds if bool(r.get("DidTrackedTeamWin", 0))) / len(t_rounds) * 100.0
            if abs(ct_wr - t_wr) >= 12.0:
                weaker = "CT (Защита)" if ct_wr < t_wr else "T (Атака)"
                report["recurring_issues"].append(insight(
                    "Баланс сторон",
                    f"Дисбаланс сторон: слабее за {weaker}",
                    f"Win Rate по раундам — CT: {ct_wr:.1f}% vs T: {t_wr:.1f}% (выборка: {len(all_rounds)} раундов).",
                    (
                        "Укрепите дефолтные сетапы на опорных точках и экономьте гранаты до последних 40 секунд раунда."
                        if ct_wr < t_wr
                        else "Отработайте базовые раскидки и синхронный выход с тиммейтами на размен."
                    ),
                    1,
                ))

    comp = calculate_recent_comparison(matches, 5)
    report["trends"].append(insight(
        "Динамика K/D",
        (
            f"Рост K/D за последние {comp['sample_size']} матчей (+{comp['kd_delta']:.2f})"
            if comp["kd_delta"] >= 0
            else f"Снижение K/D за последние {comp['sample_size']} матчей ({comp['kd_delta']:.2f})"
        ),
        f"Последние {comp['sample_size']}: {comp['recent_kd']:.2f} vs предыдущие: {comp['previous_kd']:.2f}.",
        (
            "Сохраняйте текущий режим разминки и пул карт."
            if comp["kd_delta"] >= 0
            else "Сделайте акцент на 15-минутной DM-разминке перед матчами и снизьте риск в первых дуэлях."
        ),
        0 if comp["kd_delta"] >= 0 else 2,
    ))
    report["trends"].append(insight(
        "Динамика ADR",
        (
            f"Рост среднего урона (+{comp['adr_delta']:.1f} ADR)"
            if comp["adr_delta"] >= 0
            else f"Просадка по урону ({comp['adr_delta']:.1f} ADR)"
        ),
        f"Последние {comp['sample_size']}: {comp['recent_adr']:.1f} ADR vs предыдущие: {comp['previous_adr']:.1f} ADR.",
        (
            "Хороший темп агрессии и импакта по карте."
            if comp["adr_delta"] >= 0
            else "Проверьте экономику и тайминги гранат — падение ADR часто связано с пассивной игрой на ротациях."
        ),
        0 if comp["adr_delta"] >= 0 else 2,
    ))

    if map_stats:
        best = max(map_stats, key=lambda m: (m["win_rate"], m["kd_ratio"]))
        report["recommendations"].append(insight(
            "Мап-вето",
            f"Используйте {best['display_name']} как сигнатурную карту",
            f"Ваш Win Rate на {best['display_name']}: {best['win_rate']:.1f}% при K/D {best['kd_ratio']:.2f}.",
            "Приоритетно оставляйте эту карту в Premier-вето для стабильного набора рейтинга.",
            0,
        ))

    return report
