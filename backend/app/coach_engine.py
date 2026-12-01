from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.cluster import KMeans

from .db import parse_iso_dt, unpack_track_points
from .maps_meta import format_map_name, is_calibration_supported, normalize_map_key, try_to_radar

ENGINE_VERSION = "1.8.0"
TRADE_WINDOW = 5.0
UNITS_TO_METERS = 0.0254
ISOLATED_METERS = 25.0
GROUP_METERS = 12.0
MOVING_SPEED = 100.0
MIN_ZONE_POINTS = 6
MIN_TRAINING_MATCHES = 3

GRENADE_NAMES = {0: "Smoke", 1: "Flashbang", 2: "HE", 3: "Molotov"}
VERDICT_NAMES = {
    "Effective": "Эффективно",
    "Neutral": "Нейтрально",
    "Ineffective": "Неэффективно",
    "Harmful": "Вредно",
    "NotEvaluated": "Не оценивается",
}
FINDING_KIND_NAMES = {0: "Mistake", 1: "GoodPlay"}
SEVERITY_NAMES = {0: "Info", 1: "Minor", 2: "Major"}
SIDE_NAMES = {0: "Unknown", 1: "CT", 2: "T"}

HEURISTIC_NOTE = " Это оценка по данным демо: она не учитывает договорённости и информацию команды."


def fmt_time(t: float) -> str:
    sec = max(0, int(t))
    return f"{sec // 60}:{sec % 60:02d}"


def _opp(side: int) -> int:
    return 2 if side == 1 else 1


def _dist_m(ax: float, ay: float, az: float, bx: float, by: float, bz: float) -> float:
    return math.sqrt((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2) * UNITS_TO_METERS


def find_zone_centers(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if len(points) < MIN_ZONE_POINTS:
        return []
    k = max(2, min(5, len(points) // 3))
    arr = np.array(points, dtype=np.float64)
    unique_pts = np.unique(arr, axis=0)
    k = min(k, len(unique_pts))
    if k < 1:
        return []
    model = KMeans(n_clusters=k, random_state=7, n_init=10, max_iter=100)
    model.fit(arr)
    return [(float(c[0]), float(c[1])) for c in model.cluster_centers_]


def nearest_center(centers: list[tuple[float, float]], x: float, y: float) -> tuple[int, float]:
    best = -1
    best_dist = float("inf")
    for idx, (cx, cy) in enumerate(centers):
        d = math.hypot(cx - x, cy - y)
        if d < best_dist:
            best_dist = d
            best = idx
    return best, best_dist


def analyze_demo_timeline(
    match_id: int,
    map_key: str,
    tracked_steam_id: int,
    timeline: dict[str, Any],
    names: dict[int, str] | None = None,
) -> dict[str, Any]:
    """Exact port of Clutch.Analytics.Coach.CoachEngine.Analyze()."""
    names = names or {}
    norm_map = normalize_map_key(map_key)
    rounds_list: list[dict[str, Any]] = timeline.get("rounds", [])
    kills_list: list[dict[str, Any]] = timeline.get("kills", [])
    grenades_list: list[dict[str, Any]] = timeline.get("grenades", [])
    tracks_list: list[dict[str, Any]] = timeline.get("tracks", [])

    report: dict[str, Any] = {
        "score": 0.0,
        "findings": [],
        "clutches": [],
        "grenades": [],
        "duels": {
            "kills": 0, "deaths": 0, "headshot_kills": 0,
            "opening_kills": 0, "opening_deaths": 0, "opening_win_rate": 0.0,
            "trade_kills": 0, "traded_deaths": 0,
            "kills_moving": 0, "deaths_moving": 0, "movement_samples": 0,
            "ranges": [
                {"label": "до 8 м", "kills": 0, "deaths": 0, "headshot_kills": 0},
                {"label": "8–20 м", "kills": 0, "deaths": 0, "headshot_kills": 0},
                {"label": "20+ м", "kills": 0, "deaths": 0, "headshot_kills": 0},
            ],
        },
        "zones": [],
        "notes": [],
    }

    if not rounds_list or (not kills_list and not tracks_list):
        report["notes"].append(
            "Для этого матча нет событий демо (раунды, убийства, позиции). Импортируйте .dem заново в ClutchCS2 v1.8+."
        )
        return report

    rounds_by_num: dict[int, dict[str, Any]] = {int(r["RoundNumber"]): r for r in rounds_list}
    kills_by_round: dict[int, list[dict[str, Any]]] = {}
    for k in kills_list:
        kills_by_round.setdefault(int(k["RoundNumber"]), []).append(k)
    for rnum in kills_by_round:
        kills_by_round[rnum].sort(key=lambda x: float(x.get("TimeInRound", 0)))

    tracks_map: dict[tuple[int, int], list[tuple[float, float, float, float]]] = {}
    track_side: dict[tuple[int, int], int] = {}
    side_players: dict[tuple[int, int], set[int]] = {}
    for tr in tracks_list:
        rnum = int(tr["RoundNumber"])
        sid = int(tr["SteamId"])
        side = int(tr.get("Side", 0))
        pts = unpack_track_points(tr.get("Samples"))
        tracks_map[(rnum, sid)] = pts
        track_side[(rnum, sid)] = side
        side_players.setdefault((rnum, side), set()).add(sid)

    death_time: dict[tuple[int, int], float] = {}
    for k in kills_list:
        key = (int(k["RoundNumber"]), int(k["VictimSteamId"]))
        t = float(k.get("TimeInRound", 0))
        if key not in death_time or t < death_time[key]:
            death_time[key] = t

    me = int(tracked_steam_id)

    def name_of(sid: int) -> str:
        n = names.get(sid)
        return n if n and n.strip() else str(sid)

    def my_side(rnum: int) -> int:
        s = track_side.get((rnum, me), 0)
        if s != 0:
            return s
        for k in kills_by_round.get(rnum, []):
            if int(k["KillerSteamId"]) == me and int(k.get("KillerSide", 0)) != 0:
                return int(k["KillerSide"])
            if int(k["VictimSteamId"]) == me and int(k.get("VictimSide", 0)) != 0:
                return int(k["VictimSide"])
        return 0

    def players_on(r: dict[str, Any], side: int) -> int:
        n = int(r.get("CtPlayers", 0)) if side == 1 else int(r.get("TPlayers", 0))
        return n if n > 0 else 5

    def alive(rnum: int, side: int, before_t: float) -> int:
        r = rounds_by_num[rnum]
        dead_cnt = sum(
            1
            for k in kills_by_round.get(rnum, [])
            if int(k.get("VictimSide", 0)) == side and float(k.get("TimeInRound", 0)) < before_t
        )
        return players_on(r, side) - dead_cnt

    def pos_at(rnum: int, sid: int, t: float, max_gap: float = 2.0):
        pts = tracks_map.get((rnum, sid))
        if not pts:
            return None
        best = None
        best_gap = float("inf")
        for p in pts:
            g = abs(p[0] - t)
            if g < best_gap:
                best_gap = g
                best = p
        return best if best_gap <= max_gap else None

    def speed_at(rnum: int, sid: int, t: float) -> float | None:
        pts = tracks_map.get((rnum, sid))
        if not pts or len(pts) < 2:
            return None
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            dt = b[0] - a[0]
            if a[0] <= t <= b[0] and 0.0 < dt <= 1.6:
                return math.hypot(a[1] - b[1], a[2] - b[2]) / dt
        return None

    def dead_before(rnum: int, sid: int, t: float) -> bool:
        dt = death_time.get((rnum, sid))
        return dt is not None and dt < t

    def nearest_mate(rnum: int, side: int, t: float, x: float, y: float, z: float) -> float | None:
        mates = side_players.get((rnum, side))
        if not mates:
            return None
        best: float | None = None
        for sid in mates:
            if sid == me or dead_before(rnum, sid, t):
                continue
            p = pos_at(rnum, sid, t)
            if p is None:
                continue
            d = _dist_m(x, y, z, p[1], p[2], p[3])
            if best is None or d < best:
                best = d
        return best

    def add_finding(
        rnum: int,
        t: float,
        side: int,
        code: str,
        kind: int,
        sev: int,
        title: str,
        what: str,
        why: str,
        better: str,
        alt: str,
        pos: tuple[float, float, float] | None = None,
    ) -> None:
        report["findings"].append({
            "match_record_id": match_id,
            "round_number": rnum,
            "time_in_round": round(float(t), 2),
            "time_display": f"Р{rnum} • {fmt_time(t)}",
            "code": code,
            "kind": kind,
            "kind_label": FINDING_KIND_NAMES.get(kind, "Mistake"),
            "severity": sev,
            "severity_label": SEVERITY_NAMES.get(sev, "Info"),
            "side": side,
            "side_label": SIDE_NAMES.get(side, "Unknown"),
            "map_key": norm_map,
            "map_name": format_map_name(norm_map),
            "title": title,
            "what_happened": what,
            "why_it_matters": why,
            "better_play": better,
            "alternative": alt,
            "has_position": pos is not None,
            "x": float(pos[0]) if pos else 0.0,
            "y": float(pos[1]) if pos else 0.0,
            "z": float(pos[2]) if pos else 0.0,
        })

    # 1. Duels & Decisions
    duels = report["duels"]
    ranges = duels["ranges"]

    def range_bucket(k: dict[str, Any]):
        if not bool(k.get("HasKillerPosition", 0)):
            return None
        d = _dist_m(
            float(k.get("KillerX", 0)), float(k.get("KillerY", 0)), float(k.get("KillerZ", 0)),
            float(k.get("VictimX", 0)), float(k.get("VictimY", 0)), float(k.get("VictimZ", 0)),
        )
        if d < 8:
            return ranges[0]
        if d < 20:
            return ranges[1]
        return ranges[2]

    for rnum in sorted(rounds_by_num.keys()):
        ks = kills_by_round.get(rnum, [])
        side = my_side(rnum)
        if not ks or side == 0:
            continue
        enemy = _opp(side)
        for idx, k in enumerate(ks):
            is_first = idx == 0
            kt = float(k.get("TimeInRound", 0))
            killer_id = int(k["KillerSteamId"])
            victim_id = int(k["VictimSteamId"])
            killer_side = int(k.get("KillerSide", 0))
            victim_side = int(k.get("VictimSide", 0))
            vx, vy, vz = float(k.get("VictimX", 0)), float(k.get("VictimY", 0)), float(k.get("VictimZ", 0))
            weapon = k.get("Weapon", "")
            hs = bool(k.get("Headshot", 0))

            if killer_id == me and killer_side != victim_side:
                duels["kills"] += 1
                if hs:
                    duels["headshot_kills"] += 1
                if is_first:
                    duels["opening_kills"] += 1
                b = range_bucket(k)
                if b is not None:
                    b["kills"] += 1
                    if hs:
                        b["headshot_kills"] += 1
                sp = speed_at(rnum, me, kt)
                if sp is not None:
                    duels["movement_samples"] += 1
                    if sp > MOVING_SPEED:
                        duels["kills_moving"] += 1
                trade = any(
                    int(p["KillerSteamId"]) == victim_id
                    and int(p.get("VictimSide", 0)) == side
                    and int(p["VictimSteamId"]) != me
                    and 0.0 <= (kt - float(p.get("TimeInRound", 0))) <= TRADE_WINDOW
                    for p in ks
                )
                if trade:
                    duels["trade_kills"] += 1
                    add_finding(
                        rnum, kt, side, "GOOD_TRADE", 1, 0,
                        "Удачный размен союзника",
                        f"На {fmt_time(kt)} вы убили {name_of(victim_id)}, который только что убил союзника.",
                        "Быстрый размен убийцы возвращает равенство сил.",
                        "Продолжать держаться рядом с союзниками.",
                        "—",
                        (vx, vy, vz),
                    )
                elif is_first:
                    add_finding(
                        rnum, kt, side, "GOOD_OPENING_KILL", 1, 0,
                        "Выигранная первая дуэль",
                        f"На {fmt_time(kt)} вы выиграли первую дуэль раунда у {name_of(victim_id)} ({weapon}).",
                        "Первое убийство даёт команде преимущество в раунде.",
                        "Закреплять преимущество вместе с командой.",
                        "—",
                        (vx, vy, vz),
                    )
            elif victim_id == me:
                duels["deaths"] += 1
                if is_first:
                    duels["opening_deaths"] += 1
                b = range_bucket(k)
                if b is not None:
                    b["deaths"] += 1
                sp = speed_at(rnum, me, kt)
                if sp is not None and sp > MOVING_SPEED:
                    duels["deaths_moving"] += 1
                traded = any(
                    int(p["VictimSteamId"]) == killer_id
                    and int(p.get("KillerSide", 0)) == side
                    and 0.0 < (float(p.get("TimeInRound", 0)) - kt) <= TRADE_WINDOW
                    for p in ks
                )
                if traded:
                    duels["traded_deaths"] += 1

                mates = alive(rnum, side, kt)
                enemies = alive(rnum, enemy, kt)
                near = nearest_mate(rnum, side, kt, vx, vy, vz)
                near_txt = (
                    "расстояние до союзников по демо определить не удалось"
                    if near is None
                    else f"ближайший союзник был в {near:.0f} м"
                )
                how = (
                    f"Смерть на {fmt_time(kt)} от {name_of(killer_id)} ({weapon}{', в голову' if hs else ''}); "
                    f"{near_txt}; живых {mates} против {enemies}; "
                    f"{'смерть обменяна.' if traded else 'смерть не обменяна.'}"
                )
                if traded:
                    continue
                if mates - enemies >= 2 and enemies >= 1:
                    add_finding(
                        rnum, kt, side, "DEATH_NUMERICAL_ADVANTAGE", 0, 2,
                        "Смерть при численном преимуществе",
                        how,
                        f"На момент смерти в команде было {mates} живых против {enemies}. Необменянная потеря при преимуществе уменьшает его без необходимости.{HEURISTIC_NOTE}",
                        "При преимуществе играть вместе и не брать лишних одиночных дуэлей.",
                        "Сгруппироваться с союзниками и заходить на позицию одновременно, используя гранаты.",
                        (vx, vy, vz),
                    )
                elif near is not None and near > ISOLATED_METERS:
                    add_finding(
                        rnum, kt, side, "ISOLATED_DEATH", 0, 2 if is_first else 1,
                        "Смерть без поддержки рядом",
                        how,
                        f"Ближайший живой союзник был в {near:.0f} м, убийство не было обменяно в течение {TRADE_WINDOW:.0f} с. Без напарника рядом команда теряет игрока без размена.{HEURISTIC_NOTE}",
                        "Играть ближе к напарнику или дожидаться, пока он займёт позицию для обмена.",
                        "Выйти на дуэль вместе с союзником или отыграть вторую позицию, пока он вводит информацию.",
                        (vx, vy, vz),
                    )
                elif is_first:
                    add_finding(
                        rnum, kt, side, "OPENING_DEATH_UNTRADED", 0, 1,
                        "Необменянная смерть в первой дуэли раунда",
                        how,
                        f"Первая смерть в раунде без размена даёт противнику численное преимущество на раннем этапе.{HEURISTIC_NOTE}",
                        "Брать первую дуэль только с поддержкой флеша или союзника рядом для обмена.",
                        "Сыграть позицию, с которой первый контакт происходит с прикрытием, либо отдать инициативу противнику.",
                        (vx, vy, vz),
                    )

        my_kills = [k for k in ks if int(k["KillerSteamId"]) == me and int(k.get("KillerSide", 0)) != int(k.get("VictimSide", 0))]
        if len(my_kills) >= 3:
            third_t = float(my_kills[2].get("TimeInRound", 0))
            add_finding(
                rnum, third_t, side, "GOOD_MULTIKILL", 1, 0,
                "Мультикилл",
                f"В раунде {rnum} вы сделали {len(my_kills)} убийств.",
                "Серия убийств в одном раунде сильно влияет на исход.",
                "Повторять: агрессия сработала.",
                "—",
            )

    tot_op = duels["opening_kills"] + duels["opening_deaths"]
    duels["opening_win_rate"] = round(duels["opening_kills"] * 100.0 / tot_op, 1) if tot_op > 0 else 0.0
    if duels["movement_samples"] == 0:
        report["notes"].append(
            "Движение во время перестрелок не определено: нет соседних выборок позиций (шаг выборки около 1 с, оценка приблизительная)."
        )

    # 2. Clutches 1v1 .. 1v5
    for rnum in sorted(rounds_by_num.keys()):
        r = rounds_by_num[rnum]
        side = my_side(rnum)
        if side == 0 or players_on(r, side) < 2:
            continue
        enemy = _opp(side)
        ks = kills_by_round.get(rnum, [])
        start: float | None = None
        enemies_at_start = 0
        dead = False
        death_t = 0.0

        for k in ks:
            kt = float(k.get("TimeInRound", 0))
            if int(k["VictimSteamId"]) == me:
                dead = True
                death_t = kt
            if start is None and not dead:
                a_me = alive(rnum, side, kt + 0.001)
                a_en = alive(rnum, enemy, kt + 0.001)
                if a_me == 1 and a_en >= 1:
                    start = kt
                    enemies_at_start = a_en
        if start is None:
            continue

        active_start = float(r.get("FreezeEndSeconds", 0)) or float(r.get("StartSeconds", 0))
        end_t = death_t if dead else max(start, float(r.get("EndSeconds", 0)) - active_start)
        won = int(r.get("WinnerSide", 0)) == side
        kills_in_clutch = sum(
            1
            for k in ks
            if int(k["KillerSteamId"]) == me
            and int(k.get("KillerSide", 0)) != int(k.get("VictimSide", 0))
            and float(k.get("TimeInRound", 0)) > start
        )
        grenades_thrown = sum(
            1
            for g in grenades_list
            if int(g["RoundNumber"]) == rnum
            and int(g["ThrowerSteamId"]) == me
            and float(g.get("TimeInRound", 0)) >= start - 1.5
        )
        path_m = 0.0
        pts = tracks_map.get((rnum, me))
        if pts:
            seg = [p for p in pts if start <= p[0] <= end_t]
            for i in range(1, len(seg)):
                path_m += _dist_m(seg[i - 1][1], seg[i - 1][2], seg[i - 1][3], seg[i][1], seg[i][2], seg[i][3])

        duration = max(0.0, end_t - start)
        done_well: list[str] = []
        mistakes: list[str] = []
        improve: list[str] = []

        if won:
            done_well.append(f"Ситуация 1v{enemies_at_start} выиграна.")
            add_finding(
                rnum, start, side, "GOOD_CLUTCH", 1, 0,
                "Выигранный клатч",
                f"Вы выиграли 1v{enemies_at_start} с {fmt_time(start)}, убив противников: {kills_in_clutch}.",
                "Выигранный клатч напрямую решает раунд.",
                "Закрепить подход: что сработало в этом раунде.",
                "—",
            )
        if kills_in_clutch > 0:
            done_well.append(f"Убито противников: {kills_in_clutch} из {enemies_at_start}.")
        if grenades_thrown > 0:
            done_well.append(f"Использованы гранаты: {grenades_thrown}.")

        if not won:
            if dead and kills_in_clutch == 0 and duration <= 6.0 and enemies_at_start >= 2:
                title = "Клатч закончился слишком быстро"
                why = f"В ситуации 1v{enemies_at_start} игрок погиб через {duration:.0f} с без убийств: времени на сбор информации и перемещение почти не было.{HEURISTIC_NOTE}"
                better = "Использовать время: менять позицию и вынуждать противников идти по одному."
                alt = "Отойти от места контакта, использовать гранаты и дожидаться, пока противники растянутся."
                mistakes.append(f"{title}: {why}")
                improve.extend([better, alt])
                add_finding(
                    rnum, death_t, side, "CLUTCH_QUICK_DEATH", 0, 1,
                    title, f"Клатч 1v{enemies_at_start} закончился смертью на {fmt_time(death_t)} без убийств.",
                    why, better, alt,
                )

            my_death_kill = next((k for k in ks if int(k["VictimSteamId"]) == me), None)
            if dead and my_death_kill and bool(my_death_kill.get("HasKillerPosition", 0)):
                near_en = 0
                killer_sid = int(my_death_kill["KillerSteamId"])
                kx, ky, kz = float(my_death_kill.get("KillerX", 0)), float(my_death_kill.get("KillerY", 0)), float(my_death_kill.get("KillerZ", 0))
                for en_sid in side_players.get((rnum, enemy), set()):
                    if en_sid == killer_sid or dead_before(rnum, en_sid, death_t):
                        continue
                    ep = pos_at(rnum, en_sid, death_t)
                    if ep is not None and _dist_m(kx, ky, kz, ep[1], ep[2], ep[3]) <= GROUP_METERS:
                        near_en += 1
                if near_en >= 1:
                    title = "Клатч: дуэль против группы противников"
                    why = f"В момент смерти рядом с убийцей находились ещё противники ({near_en}), то есть игрок вышел в дуэль сразу против нескольких.{HEURISTIC_NOTE}"
                    better = "Изолировать дуэли: отступить, чтобы противники подходили по одному."
                    alt = "Бросить гранату в точку, где противники сгруппировались, и играть с большей дистанции."
                    mistakes.append(f"{title}: {why}")
                    improve.extend([better, alt])
                    add_finding(
                        rnum, death_t, side, "CLUTCH_FACED_GROUP", 0, 1,
                        title, f"На {fmt_time(death_t)} рядом с убийцей были ещё противники: {near_en}.",
                        why, better, alt,
                        (float(my_death_kill.get("VictimX", 0)), float(my_death_kill.get("VictimY", 0)), float(my_death_kill.get("VictimZ", 0))),
                    )

            if grenades_thrown == 0:
                mistakes.append("За время клатча не зафиксировано бросков гранат (демо не показывает, были ли гранаты в инвентаре).")
            if kills_in_clutch == 0 and not mistakes:
                mistakes.append("Убийств в ситуации не было.")
            if not improve:
                improve.append("Разберите раунд в демо с момента начала клатча: где был контакт и мог ли тайминг смены позиции быть другим.")

        report["clutches"].append({
            "match_record_id": match_id,
            "map_key": norm_map,
            "map_name": format_map_name(norm_map),
            "round_number": rnum,
            "side": SIDE_NAMES.get(side, "Unknown"),
            "start_time": round(start, 1),
            "start_time_display": fmt_time(start),
            "enemies_at_start": enemies_at_start,
            "clutch_type": f"1v{min(5, max(1, enemies_at_start))}",
            "won": won,
            "kills_in_clutch": kills_in_clutch,
            "duration_seconds": round(duration, 1),
            "path_meters": round(path_m, 1),
            "grenades_thrown": grenades_thrown,
            "title": f"Р{rnum}: 1v{enemies_at_start} — {'выигран' if won else 'проигран'}",
            "summary": f"с {fmt_time(start)} • убийств: {kills_in_clutch} • {duration:.0f} с • путь {path_m:.0f} м • гранат: {grenades_thrown}",
            "done_well": done_well,
            "mistakes": mistakes,
            "improve": improve,
        })

    # 3. Grenade Review
    my_grenades = sorted(
        [g for g in grenades_list if int(g["ThrowerSteamId"]) == me],
        key=lambda g: (int(g["RoundNumber"]), float(g.get("TimeInRound", 0))),
    )
    bad_flashes = 0
    for g in my_grenades:
        rnum = int(g["RoundNumber"])
        gt = float(g.get("TimeInRound", 0))
        kind = int(g.get("Kind", 0))
        side = int(g.get("ThrowerSide", 0)) or my_side(rnum)
        en_aff = int(g.get("EnemiesAffected", 0))
        tm_aff = int(g.get("TeammatesAffected", 0))
        en_eff = float(g.get("EnemyEffect", 0))
        tm_eff = float(g.get("TeamEffect", 0))
        pos = (float(g.get("X", 0)), float(g.get("Y", 0)), float(g.get("Z", 0)))
        kind_name = GRENADE_NAMES.get(kind, "Molotov")

        if kind == 1:  # Flash
            if tm_aff > en_aff and tm_aff > 0:
                verdict = "Harmful"
                comment = f"Ослеплено союзников ({tm_aff}) не меньше, чем противников ({en_aff})."
                alt = "Бросать флеш так, чтобы союзники не смотрели в его сторону, или предупреждать голосом."
            elif en_aff >= 1 and en_eff >= 1.0:
                verdict = "Effective"
                comment = f"Ослеплено противников: {en_aff}."
                if any(
                    int(k.get("KillerSide", 0)) == side
                    and int(k.get("VictimSide", 0)) != side
                    and 0 < float(k.get("TimeInRound", 0)) - gt <= 5.0
                    for k in kills_by_round.get(rnum, [])
                ):
                    comment += " В течение 5 с после броска ваша команда убила противника."
                alt = "Сохраняйте такие тайминги: бросок хорошо работает как поддержка союзнику."
            else:
                verdict = "Ineffective"
                comment = "Ни один противник не был заметно ослеплён."
                alt = "Бросать флеш ближе к позиции противника или в момент выхода союзника, чтобы ослепление не прошло впустую."
                bad_flashes += 1
            effect = f"противников ослеплено: {en_aff} ({en_eff:.1f} с суммарно), союзников: {tm_aff}"
            if verdict == "Harmful":
                add_finding(
                    rnum, gt, side, "GRENADE_TEAM_HARM", 0, 1,
                    "Флеш ослепил союзников", effect,
                    "Ослепление союзников ослабляет собственную атаку.",
                    "Согласовывать броски и учитывать направление взгляда союзников.", alt, pos,
                )
        elif kind in (2, 3):  # HE / Molotov
            thr = 30.0 if kind == 2 else 25.0
            if tm_eff > en_eff and tm_eff >= 20.0:
                verdict = "Harmful"
            elif en_eff >= thr:
                verdict = "Effective"
            elif en_eff > 0:
                verdict = "Neutral"
            else:
                verdict = "Neutral" if kind == 3 else "Ineffective"
            effect = f"урон противникам: {en_eff:.0f}, урон союзникам: {tm_eff:.0f}"
            comment = (
                "Урона нет: зонирующий эффект (задержка противников) по демо не измеряется."
                if kind == 3 and en_eff <= 0
                else "Оценка по нанесённому урону."
            )
            alt = (
                "Бросать гранату в позиции, где противники стоят или проходят, и не рядом с союзниками."
                if verdict in ("Ineffective", "Harmful")
                else "Эффективное применение — сохраняйте такие тайминги."
            )
            if verdict == "Harmful":
                add_finding(
                    rnum, gt, side, "GRENADE_TEAM_HARM", 0, 1,
                    "Граната нанесла урон союзникам", effect,
                    "Урон по своей команде снижает её шансы в раунде.",
                    "Бросать гранаты вне зоны нахождения союзников.", alt, pos,
                )
        else:  # Smoke
            verdict = "NotEvaluated"
            effect = "эффект дыма по демо достоверно не измеряется"
            comment = "Использование смоков показано для справки."
            alt = "Оценивайте дым вместе с розыгрышем раунда в демо."

        if verdict == "Effective" and kind != 0:
            add_finding(
                rnum, gt, side, "GOOD_GRENADE", 1, 0,
                "Эффективная граната", f"{kind_name}: {effect}.",
                "Гранаты с реальным эффектом открывают пространство и размениваются выгодно.",
                "Повторять такие тайминги.", "—", pos,
            )
        report["grenades"].append({
            "match_record_id": match_id,
            "map_name": format_map_name(norm_map),
            "round_number": rnum,
            "time_in_round": round(gt, 1),
            "kind": kind,
            "kind_name": kind_name,
            "verdict": verdict,
            "verdict_label": VERDICT_NAMES[verdict],
            "title": f"Р{rnum} • {fmt_time(gt)} • {kind_name}",
            "effect": effect,
            "comment": comment,
            "alternative": alt,
            "x": pos[0],
            "y": pos[1],
        })

    if bad_flashes >= 3:
        first_flash = next((g for g in my_grenades if int(g.get("Kind", 0)) == 1), my_grenades[0])
        add_finding(
            int(first_flash["RoundNumber"]), 0.0, 0, "INEFFECTIVE_FLASHES", 0, 1,
            "Много неэффективных флешей",
            f"За матч {bad_flashes} флешей не ослепили противников.",
            "Флеши без ослепления противников расходуют ресурс и не дают преимущества.",
            "Бросать ближе к позиции противника или синхронно с выходом союзника.",
            "Использовать флеш только вместе с занятием позиции.",
        )

    # 4. K-Means Danger Zones
    my_deaths = [
        k for k in kills_list
        if int(k["VictimSteamId"]) == me and (float(k.get("VictimX", 0)) != 0.0 or float(k.get("VictimY", 0)) != 0.0)
    ]
    if len(my_deaths) < MIN_ZONE_POINTS:
        report["notes"].append(
            f"Кластеризация позиций не выполнялась: нужно минимум {MIN_ZONE_POINTS} смертей игрока с координатами, найдено {len(my_deaths)}."
        )
    else:
        centers = find_zone_centers([(float(k["VictimX"]), float(k["VictimY"])) for k in my_deaths])
        if centers:
            zones = [
                {"label": f"Зона {i + 1}", "center_x": cx, "center_y": cy, "deaths": 0, "kills": 0, "rounds": []}
                for i, (cx, cy) in enumerate(centers)
            ]
            first_seen: dict[int, tuple[int, float, int]] = {}
            for k in my_deaths:
                idx, _ = nearest_center(centers, float(k["VictimX"]), float(k["VictimY"]))
                zones[idx]["deaths"] += 1
                rnum = int(k["RoundNumber"])
                zones[idx]["rounds"].append(rnum)
                t = float(k.get("TimeInRound", 0))
                if idx not in first_seen or (rnum, t) < (first_seen[idx][0], first_seen[idx][1]):
                    first_seen[idx] = (rnum, t, int(k.get("VictimSide", 0)))

            for k in kills_list:
                if int(k["KillerSteamId"]) == me and int(k.get("KillerSide", 0)) != int(k.get("VictimSide", 0)) and bool(k.get("HasKillerPosition", 0)):
                    idx, dist = nearest_center(centers, float(k["KillerX"]), float(k["KillerY"]))
                    if dist <= 600.0:
                        zones[idx]["kills"] += 1

            for z in zones:
                z["rounds"] = sorted(set(z["rounds"]))
                z["is_dangerous"] = z["deaths"] >= 3 and z["deaths"] > z["kills"]
                ok, u, v = try_to_radar(norm_map, z["center_x"], z["center_y"])
                z["radar_u"] = round(u, 4) if ok else None
                z["radar_v"] = round(v, 4) if ok else None

            for idx, z in enumerate(zones):
                if z["deaths"] >= 3 and idx in first_seen:
                    rnum, t, side = first_seen[idx]
                    rounds_str = ", ".join(str(x) for x in z["rounds"])
                    add_finding(
                        rnum, t, side, "REPEATED_DEATH_ZONE", 0, 2 if z["deaths"] >= 5 else 1,
                        "Повторные смерти в одной зоне",
                        f"{z['label']}: смертей {z['deaths']}, убийств игрока в этой области {z['kills']}.",
                        f"{z['deaths']} смертей игрока сгруппировались в одной области карты (раунды {rounds_str}). Повтор одного и того же места делает позицию предсказуемой для противника.",
                        "Менять позицию или тайминг выхода в этой зоне, не заходя в неё одинаково.",
                        "Сыграть эту область с флешем или смоком либо отдать её союзнику с поддержкой.",
                        (z["center_x"], z["center_y"], 0.0),
                    )
            report["zones"] = sorted(zones, key=lambda x: -x["deaths"])

    # Score & final notes
    report["findings"].sort(key=lambda f: (f["round_number"], f["time_in_round"]))
    good = sum(1 for f in report["findings"] if f["kind"] == 1)
    minor = sum(1 for f in report["findings"] if f["kind"] == 0 and f["severity"] != 2)
    major = sum(1 for f in report["findings"] if f["kind"] == 0 and f["severity"] == 2)
    raw_score = 70.0 + (good * 3.0 - minor * 2.0 - major * 5.0) * 24.0 / max(1, len(rounds_list))
    report["score"] = round(max(0.0, min(100.0, raw_score)), 1)

    report["notes"].append(
        "Анализ опирается только на события демо: реакция, точность прицеливания, голосовая связь и инвентарь не определяются."
    )
    report["notes"].append(
        "Пути отхода не оцениваются: в демо нет навигационной сетки карты. Упущенные броски гранат тоже не определяются (неизвестен инвентарь)."
    )
    if not tracks_list:
        report["notes"].append("В демо не найдено выборок позиций: проверки расстояния до союзников и маршруты недоступны.")
    if not is_calibration_supported(norm_map):
        report["notes"].append(f"Карта {norm_map} не поддерживается для отрисовки маршрутов.")
    return report


def build_personal_training_plan(
    analyses: list[dict[str, Any]], findings: list[dict[str, Any]]
) -> dict[str, Any]:
    """Exact port of Clutch.Analytics.Coach.PersonalTrainingEngine.Build()."""
    plan: dict[str, Any] = {
        "analyzed_matches": len(analyses),
        "recurring": [],
        "fixed": [],
        "tasks": [],
        "weak_maps": [],
        "side_notes": [],
        "progress": [],
        "notes": [],
    }
    if len(analyses) < MIN_TRAINING_MATCHES:
        plan["notes"].append(
            f"Недостаточно данных: для персональных рекомендаций нужно минимум {MIN_TRAINING_MATCHES} проанализированных матча, сейчас {len(analyses)}."
        )
        return plan

    ordered = sorted(analyses, key=lambda a: parse_iso_dt(a.get("PlayedAtUtc")))
    recent_ids = {int(a["MatchRecordId"]) for a in ordered[-3:]}
    mistakes = [f for f in findings if int(f.get("Kind", 0)) == 0]

    by_code: dict[str, list[dict[str, Any]]] = {}
    for f in mistakes:
        by_code.setdefault(str(f.get("Code", "")), []).append(f)

    for code, items in by_code.items():
        per_match: dict[int, int] = {}
        for f in items:
            mid = int(f["MatchRecordId"])
            per_match[mid] = per_match.get(mid, 0) + 1
        earlier = [a for a in ordered if int(a["MatchRecordId"]) not in recent_ids]
        recent_avg = round(sum(per_match.get(int(a["MatchRecordId"]), 0) for a in ordered[-3:]) / 3.0, 1)
        overall_avg = round(len(items) / len(ordered), 1)
        earlier_cnt = sum(per_match.get(int(a["MatchRecordId"]), 0) for a in earlier)
        title = str(items[0].get("Title", code))
        entry = {
            "code": code,
            "title": title,
            "total_count": len(items),
            "matches_affected": len(per_match),
            "average_per_match": overall_avg,
            "recent_average_per_match": recent_avg,
            "is_fixed": False,
        }
        if earlier_cnt >= 2 and recent_avg == 0.0:
            entry["average_per_match"] = round(earlier_cnt / max(1, len(earlier)), 1)
            entry["is_fixed"] = True
            plan["fixed"].append(entry)
        elif len(per_match) >= 2:
            plan["recurring"].append(entry)

    plan["recurring"].sort(key=lambda r: -r["total_count"])

    for r in plan["recurring"][:3]:
        target_val = max(0, math.floor(r["average_per_match"] * 0.5))
        plan["tasks"].append({
            "title": r["title"],
            "description": f"Эта ошибка встретилась {r['total_count']} раз в {r['matches_affected']} из {len(ordered)} матчей (в среднем {r['average_per_match']:.1f} за матч).",
            "target": f"В следующих 3 матчах — не больше {target_val} за матч (сейчас в среднем {r['average_per_match']:.1f}).",
        })
    if not plan["tasks"]:
        plan["notes"].append("Повторяющихся ошибок в истории не найдено: заданий нет.")

    overall_score = sum(float(a.get("Score", 0)) for a in ordered) / len(ordered)
    by_map: dict[str, list[dict[str, Any]]] = {}
    for a in ordered:
        by_map.setdefault(normalize_map_key(a.get("MapKey")), []).append(a)
    for mk, items in by_map.items():
        if len(items) >= 2:
            avg = sum(float(a.get("Score", 0)) for a in items) / len(items)
            if overall_score - avg >= 5.0:
                plan["weak_maps"].append(
                    f"{format_map_name(mk)}: средняя оценка разбора {avg:.1f} против {overall_score:.1f} в целом ({len(items)} матча)"
                )
    if all(len(v) < 2 for v in by_map.values()):
        plan["notes"].append("Слабые карты не определены: нужно минимум 2 проанализированных матча на одной карте.")

    by_side: dict[int, int] = {}
    for f in mistakes:
        s = int(f.get("Side", 0))
        if s != 0:
            by_side[s] = by_side.get(s, 0) + 1
    for s, cnt in sorted(by_side.items(), key=lambda kv: -kv[1]):
        plan["side_notes"].append(f"{'CT' if s == 1 else 'T'}: найдено ошибок — {cnt}")

    for a in ordered[-10:]:
        dt = parse_iso_dt(a.get("PlayedAtUtc"))
        plan["progress"].append({
            "match_record_id": int(a["MatchRecordId"]),
            "date": dt.strftime("%d.%m"),
            "map_key": normalize_map_key(a.get("MapKey")),
            "map_name": format_map_name(a.get("MapKey")),
            "score": round(float(a.get("Score", 0)), 1),
            "mistakes": int(a.get("Mistakes", 0)),
            "good_plays": int(a.get("GoodPlays", 0)),
        })
    return plan


def build_radar_payload(
    map_key: str,
    tracked_steam_id: int,
    timeline: dict[str, Any] | None,
    zones: list[dict[str, Any]],
) -> dict[str, Any]:
    norm_map = normalize_map_key(map_key)
    supported = is_calibration_supported(norm_map)
    if not timeline or not supported:
        return {
            "supported": supported,
            "map_key": norm_map,
            "map_name": format_map_name(norm_map),
            "rounds": [],
            "tracks": [],
            "kills": [],
            "grenades": [],
            "zones": zones,
        }

    me = int(tracked_steam_id)
    tracks_out = []
    for tr in timeline.get("tracks", []):
        if int(tr["SteamId"]) != me:
            continue
        pts = unpack_track_points(tr.get("Samples"))
        projected = []
        for t, x, y, _ in pts:
            ok, u, v = try_to_radar(norm_map, x, y)
            if ok:
                projected.append([round(t, 1), round(u, 4), round(v, 4)])
        if projected:
            tracks_out.append({
                "round_number": int(tr["RoundNumber"]),
                "side": SIDE_NAMES.get(int(tr.get("Side", 0)), "Unknown"),
                "points": projected,
            })

    kills_out = []
    for k in timeline.get("kills", []):
        kid = int(k["KillerSteamId"])
        vid = int(k["VictimSteamId"])
        if kid != me and vid != me:
            continue
        ok, vu, vv = try_to_radar(norm_map, float(k.get("VictimX", 0)), float(k.get("VictimY", 0)))
        if not ok:
            continue
        entry = {
            "round_number": int(k["RoundNumber"]),
            "time": round(float(k.get("TimeInRound", 0)), 1),
            "type": "kill" if kid == me else "death",
            "weapon": k.get("Weapon", ""),
            "headshot": bool(k.get("Headshot", 0)),
            "u": round(vu, 4),
            "v": round(vv, 4),
        }
        if bool(k.get("HasKillerPosition", 0)):
            ok2, ku, kv = try_to_radar(norm_map, float(k.get("KillerX", 0)), float(k.get("KillerY", 0)))
            if ok2:
                entry["ku"] = round(ku, 4)
                entry["kv"] = round(kv, 4)
        kills_out.append(entry)

    grenades_out = []
    for g in timeline.get("grenades", []):
        if int(g["ThrowerSteamId"]) != me:
            continue
        ok, u, v = try_to_radar(norm_map, float(g.get("X", 0)), float(g.get("Y", 0)))
        if not ok:
            continue
        grenades_out.append({
            "round_number": int(g["RoundNumber"]),
            "time": round(float(g.get("TimeInRound", 0)), 1),
            "kind": GRENADE_NAMES.get(int(g.get("Kind", 0)), "Molotov"),
            "u": round(u, 4),
            "v": round(v, 4),
            "enemies_affected": int(g.get("EnemiesAffected", 0)),
        })

    round_nums = sorted({int(r["RoundNumber"]) for r in timeline.get("rounds", [])})
    return {
        "supported": True,
        "map_key": norm_map,
        "map_name": format_map_name(norm_map),
        "rounds": round_nums,
        "tracks": tracks_out,
        "kills": kills_out,
        "grenades": grenades_out,
        "zones": zones,
    }
