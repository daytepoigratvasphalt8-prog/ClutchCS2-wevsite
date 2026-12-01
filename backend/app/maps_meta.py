from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Cs2MapMetadata:
    key: str
    display_name: str
    accent_hex: str
    is_active_duty: bool


CS2_MAPS: list[Cs2MapMetadata] = [
    Cs2MapMetadata("de_mirage", "Mirage", "#A78BFA", True),
    Cs2MapMetadata("de_inferno", "Inferno", "#F97316", True),
    Cs2MapMetadata("de_ancient", "Ancient", "#10B981", True),
    Cs2MapMetadata("de_anubis", "Anubis", "#EAB308", True),
    Cs2MapMetadata("de_nuke", "Nuke", "#38BDF8", True),
    Cs2MapMetadata("de_dust2", "Dust II", "#F59E0B", True),
    Cs2MapMetadata("de_train", "Train", "#6366F1", True),
    Cs2MapMetadata("de_vertigo", "Vertigo", "#EC4899", False),
    Cs2MapMetadata("de_overpass", "Overpass", "#14B8A6", False),
]

_MAPS_BY_KEY = {m.key: m for m in CS2_MAPS}

MAP_CALIBRATION: dict[str, tuple[float, float, float]] = {
    "de_mirage": (-3230.0, 1713.0, 5.0),
    "de_inferno": (-2087.0, 3870.0, 4.9),
    "de_dust2": (-2476.0, 3239.0, 4.4),
    "de_nuke": (-3453.0, 2887.0, 7.0),
    "de_overpass": (-4831.0, 1781.0, 5.2),
    "de_ancient": (-2953.0, 2164.0, 5.0),
    "de_anubis": (-2796.0, 3328.0, 5.22),
    "de_vertigo": (-3168.0, 1762.0, 4.0),
    "de_train": (-2308.0, 2078.0, 4.082),
}

RADAR_SIZE = 1024.0


def normalize_map_key(raw_map: str | None) -> str:
    if not raw_map or not raw_map.strip():
        return "unknown"
    cleaned = raw_map.strip().lower().replace(" ", "")
    aliases = {
        "dust2": "de_dust2",
        "dustii": "de_dust2",
        "de_dust2": "de_dust2",
        "mirage": "de_mirage",
        "de_mirage": "de_mirage",
        "inferno": "de_inferno",
        "de_inferno": "de_inferno",
        "ancient": "de_ancient",
        "de_ancient": "de_ancient",
        "anubis": "de_anubis",
        "de_anubis": "de_anubis",
        "nuke": "de_nuke",
        "de_nuke": "de_nuke",
        "vertigo": "de_vertigo",
        "de_vertigo": "de_vertigo",
        "overpass": "de_overpass",
        "de_overpass": "de_overpass",
        "train": "de_train",
        "de_train": "de_train",
    }
    if cleaned in aliases:
        return aliases[cleaned]
    return cleaned if cleaned.startswith("de_") else f"de_{cleaned}"


def format_map_name(raw_map: str | None) -> str:
    if not raw_map or not raw_map.strip():
        return "Unknown"
    key = normalize_map_key(raw_map)
    if key in _MAPS_BY_KEY:
        return _MAPS_BY_KEY[key].display_name
    trimmed = raw_map.strip()
    if trimmed.lower().startswith("de_"):
        trimmed = trimmed[3:]
    return trimmed[:1].upper() + trimmed[1:] if trimmed else "Unknown"


def get_map_metadata(raw_map: str | None) -> Cs2MapMetadata:
    key = normalize_map_key(raw_map)
    if key in _MAPS_BY_KEY:
        return _MAPS_BY_KEY[key]
    return Cs2MapMetadata(key, format_map_name(raw_map), "#8B5CF6", False)


def is_calibration_supported(map_key: str | None) -> bool:
    if not map_key:
        return False
    return normalize_map_key(map_key) in MAP_CALIBRATION


def try_to_radar(map_key: str | None, world_x: float, world_y: float) -> tuple[bool, float, float]:
    if not map_key:
        return False, 0.0, 0.0
    key = normalize_map_key(map_key)
    cal = MAP_CALIBRATION.get(key)
    if not cal:
        return False, 0.0, 0.0
    origin_x, origin_y, scale = cal
    u = (world_x - origin_x) / scale / RADAR_SIZE
    v = (origin_y - world_y) / scale / RADAR_SIZE
    return True, u, v
