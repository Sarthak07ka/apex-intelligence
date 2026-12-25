from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional

# Canonical race classification buckets
CLASSIFIED = "CLASSIFIED"
MECHANICAL = "MECHANICAL"
COLLISION = "COLLISION"
DSQ = "DSQ"
DNS = "DNS"
NC = "NC"
WITHDRAWN = "WITHDRAWN"
RETIRED_UNKNOWN = "RETIRED_UNKNOWN"

# Source precedence: higher value wins when deciding whether to overwrite existing bundles
SOURCE_PRECEDENCE: Dict[str, int] = {
    "fastf1": 3,
    "openf1": 2,
    "jolpica": 1,
    "f1db": 1,
    "unknown": 0,
}

_CONSTRUCTOR_ALIASES: Dict[str, str] = {
    # Red Bull
    "red_bull": "red_bull",
    "redbull": "red_bull",
    "red_bull_racing": "red_bull",
    "oracle_red_bull_racing": "red_bull",
    "red_bull_racing_honda_rbpt": "red_bull",
    "red_bull_racing_rbpt": "red_bull",
    # Mercedes
    "mercedes": "mercedes",
    "mercedes_amg": "mercedes",
    "mercedes_amg_petronas": "mercedes",
    "mercedes_amg_petronas_f1_team": "mercedes",
    "mercedes_amg_petronas_formula_one_team": "mercedes",
    # Ferrari
    "ferrari": "ferrari",
    "scuderia_ferrari": "ferrari",
    "scuderia_ferrari_hp": "ferrari",
    # McLaren
    "mclaren": "mclaren",
    "mclaren_f1_team": "mclaren",
    "mclaren_mercedes": "mclaren",
    # Aston Martin
    "aston_martin": "aston_martin",
    "aston_martin_aramco": "aston_martin",
    "aston_martin_aramco_f1_team": "aston_martin",
    "aston_martin_aramco_cognizant": "aston_martin",
    "aston_martin_f1_team": "aston_martin",
    # Alpine
    "alpine": "alpine",
    "alpine_f1_team": "alpine",
    "bwt_alpine_f1_team": "alpine",
    "bwt_alpine_formula_one_team": "alpine",
    # Williams
    "williams": "williams",
    "williams_racing": "williams",
    "atlassian_williams_racing": "williams",
    # Haas
    "haas": "haas",
    "haas_f1_team": "haas",
    "moneygram_haas_f1_team": "haas",
    # Racing Bulls / RB (2024+)
    "rb": "rb",
    "vcarb": "rb",
    "racing_bulls": "rb",
    "racing_bulls_honda_rbpt": "rb",
    "visa_cash_app_rb": "rb",
    "visa_cash_app_rb_f1_team": "rb",
    "visa_cash_app_racing_bulls": "rb",
    "visa_cash_app_racing_bulls_f1_team": "rb",
    # AlphaTauri (2020-2023)
    "alphatauri": "alphatauri",
    "alpha_tauri": "alphatauri",
    "scuderia_alphatauri": "alphatauri",
    "scuderia_alphatauri_honda_rbpt": "alphatauri",
    # Sauber / Kick Sauber (2024-2025) & Alfa Romeo (2019-2023)
    "sauber": "sauber",
    "kick_sauber": "sauber",
    "stake_f1_team_kick_sauber": "sauber",
    "stake_f1_team": "sauber",
    "sauber_f1_team": "sauber",
    "alfa": "alfa",
    "alfa_romeo": "alfa",
    "alfa_romeo_racing": "alfa",
    "alfa_romeo_f1_team_stake": "alfa",
    "alfa_romeo_f1_team_orlen": "alfa",
    "alfa_romeo_sauber": "alfa",
    # 2026+ entrants
    "audi": "audi",
    "audi_f1_team": "audi",
    "audi_revolut_f1_team": "audi",
    "cadillac": "cadillac",
    "cadillac_f1_team": "cadillac",
    "cadillac_formula_1_team": "cadillac",
}

_CIRCUIT_ALIASES: Dict[str, str] = {
    "bahrain": "bahrain",
    "bahrain_international_circuit": "bahrain",
    "sakhir": "bahrain",
    "jeddah": "jeddah",
    "jeddah_corniche_circuit": "jeddah",
    "albert_park": "albert_park",
    "albert_park_circuit": "albert_park",
    "melbourne": "albert_park",
    "suzuka": "suzuka",
    "suzuka_circuit": "suzuka",
    "suzuka_international_racing_course": "suzuka",
    "shanghai": "shanghai",
    "shanghai_international_circuit": "shanghai",
    "miami": "miami",
    "miami_international_autodrome": "miami",
    "imola": "imola",
    "autodromo_enzo_e_dino_ferrari": "imola",
    "monaco": "monaco",
    "circuit_de_monaco": "monaco",
    "monte_carlo": "monaco",
    "villeneuve": "villeneuve",
    "circuit_gilles_villeneuve": "villeneuve",
    "montreal": "villeneuve",
    "catalunya": "catalunya",
    "circuit_de_barcelona_catalunya": "catalunya",
    "barcelona": "catalunya",
    "red_bull_ring": "red_bull_ring",
    "spielberg": "red_bull_ring",
    "silverstone": "silverstone",
    "silverstone_circuit": "silverstone",
    "hungaroring": "hungaroring",
    "budapest": "hungaroring",
    "spa": "spa",
    "spa_francorchamps": "spa",
    "circuit_de_spa_francorchamps": "spa",
    "zandvoort": "zandvoort",
    "circuit_zandvoort": "zandvoort",
    "monza": "monza",
    "autodromo_nazionale_monza": "monza",
    "baku": "baku",
    "baku_city_circuit": "baku",
    "marina_bay": "marina_bay",
    "marina_bay_street_circuit": "marina_bay",
    "singapore": "marina_bay",
    "americas": "americas",
    "circuit_of_the_americas": "americas",
    "cota": "americas",
    "austin": "americas",
    "rodriguez": "rodriguez",
    "autodromo_hermanos_rodriguez": "rodriguez",
    "mexico_city": "rodriguez",
    "interlagos": "interlagos",
    "autodromo_jose_carlos_pace": "interlagos",
    "sao_paulo": "interlagos",
    "vegas": "vegas",
    "las_vegas": "vegas",
    "las_vegas_strip": "vegas",
    "las_vegas_strip_circuit": "vegas",
    "losail": "losail",
    "lusail": "losail",
    "lusail_international_circuit": "losail",
    "losail_international_circuit": "losail",
    "qatar": "losail",
    "yas_marina": "yas_marina",
    "yas_marina_circuit": "yas_marina",
    "abu_dhabi": "yas_marina",
    "ricard": "ricard",
    "paul_ricard": "ricard",
    "circuit_paul_ricard": "ricard",
    "madrid": "madrid",
    "madring": "madrid",
    "ifema_madrid": "madrid",
}

# Canonical Jolpica / Ergast driverId -> 3-letter FIA abbreviation
JOLPICA_DRIVER_CODES: Dict[str, str] = {
    "max_verstappen": "VER",
    "verstappen": "VER",
    "sergio_perez": "PER",
    "perez": "PER",
    "leclerc": "LEC",
    "charles_leclerc": "LEC",
    "sainz": "SAI",
    "carlos_sainz": "SAI",
    "hamilton": "HAM",
    "lewis_hamilton": "HAM",
    "russell": "RUS",
    "george_russell": "RUS",
    "norris": "NOR",
    "lando_norris": "NOR",
    "piastri": "PIA",
    "oscar_piastri": "PIA",
    "alonso": "ALO",
    "fernando_alonso": "ALO",
    "stroll": "STR",
    "lance_stroll": "STR",
    "gasly": "GAS",
    "pierre_gasly": "GAS",
    "ocon": "OCO",
    "esteban_ocon": "OCO",
    "albon": "ALB",
    "alexander_albon": "ALB",
    "sargeant": "SAR",
    "logan_sargeant": "SAR",
    "colapinto": "COL",
    "franco_colapinto": "COL",
    "tsunoda": "TSU",
    "yuki_tsunoda": "TSU",
    "ricciardo": "RIC",
    "daniel_ricciardo": "RIC",
    "lawson": "LAW",
    "liam_lawson": "LAW",
    "de_vries": "DEV",
    "nyck_de_vries": "DEV",
    "bottas": "BOT",
    "valtteri_bottas": "BOT",
    "zhou": "ZHO",
    "guanyu_zhou": "ZHO",
    "kevin_magnussen": "MAG",
    "magnussen": "MAG",
    "hulkenberg": "HUL",
    "nico_hulkenberg": "HUL",
    "mick_schumacher": "MSC",
    "schumacher": "MSC",
    "vettel": "VET",
    "sebastian_vettel": "VET",
    "latifi": "LAT",
    "nicholas_latifi": "LAT",
    "bearman": "BEA",
    "oliver_bearman": "BEA",
    "antonelli": "ANT",
    "kimi_antonelli": "ANT",
    "andrea_kimi_antonelli": "ANT",
    "doohan": "DOO",
    "jack_doohan": "DOO",
    "hadjar": "HAD",
    "isack_hadjar": "HAD",
    "bortoleto": "BOR",
    "gabriel_bortoleto": "BOR",
    "lindblad": "LIN",
    "arvid_lindblad": "LIN",
}

_NON_CLASSIFIED_POSITION_TEXTS = frozenset(
    {"D", "DSQ", "DQ", "E", "EX", "W", "WD", "DNS", "DNQ", "DNPQ", "F"}
)

_MECHANICAL_KEYWORDS = (
    "engine",
    "gearbox",
    "power unit",
    "hydraulic",
    "brake",
    "suspension",
    "overheat",
    "turbo",
    "ers",
    "mgu",
    "electrical",
    "electronics",
    "fuel",
    "mechanical",
    "water pressure",
    "water leak",
    "oil",
    "exhaust",
    "differential",
    "driveshaft",
    "drive shaft",
    "clutch",
    "radiator",
    "cooling",
    "throttle",
    "steering",
    "wheel",
    "transmission",
    "vibration",
    "battery",
    "spark plug",
    "ignition",
    "sensor",
    "pneumatic",
    "alternator",
    "fire",
    "leak",
    "loss of power",
    "technical",
    "reliability",
    "seat",
    "drs",
    "pit stop",
)

_COLLISION_KEYWORDS = (
    "collision",
    "accident",
    "crash",
    "spun off",
    "spun",
    "spin",
    "contact",
    "beached",
    "gravel",
    "barrier",
    "wall",
    "debris",
    "puncture",
    "damage",
    "front wing",
    "rear wing",
    "floor",
)

_LAPPED_RE = re.compile(r"\blaps?\b|\blapped\b")


def slugify_id(raw: Optional[str]) -> str:
    """Normalize free-form name/ID into lowercase underscore slug."""
    if not raw:
        return ""
    s = (
        str(raw)
        .lower()
        .strip()
        .replace("ü", "u")
        .replace("ö", "o")
        .replace("ä", "a")
        .replace("é", "e")
        .replace("á", "a")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ã", "a")
        .replace("ç", "c")
        .replace("'", "")
        .replace(".", "")
    )
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def normalize_constructor_id(raw: Optional[str], season: Optional[int] = None) -> str:
    """Map provider-specific constructor names/IDs onto canonical APEX constructor IDs."""
    slug = slugify_id(raw)
    if not slug:
        return "unknown"
    if slug in _CONSTRUCTOR_ALIASES:
        return _CONSTRUCTOR_ALIASES[slug]
    # Try stripping generic team suffixes
    for suffix in ("_formula_one_team", "_formula_1_team", "_f1_team", "_racing_team"):
        if slug.endswith(suffix):
            trimmed = slug[: -len(suffix)].strip("_")
            if trimmed in _CONSTRUCTOR_ALIASES:
                return _CONSTRUCTOR_ALIASES[trimmed]
    # Season-aware fallback for generic sauber/alfa if needed
    if season is not None and season <= 2023 and slug == "alfa_romeo_racing":
        return "alfa"
    return slug


def normalize_circuit_id(raw: Optional[str]) -> str:
    """Map provider-specific circuit names/IDs onto canonical APEX circuit IDs."""
    slug = slugify_id(raw)
    if not slug:
        return "unknown"
    return _CIRCUIT_ALIASES.get(slug, slug)


def resolve_jolpica_driver_code(
    driver_id: str,
    result_map: Optional[Mapping[str, str]] = None,
) -> str:
    """Resolve a Jolpica/Ergast driverId to a 3-letter FIA driver code."""
    key = slugify_id(driver_id)
    if not key:
        return "UNK"
    if result_map:
        for cand in (driver_id.lower().strip(), key):
            if cand in result_map:
                return str(result_map[cand]).upper()
    if key in JOLPICA_DRIVER_CODES:
        return JOLPICA_DRIVER_CODES[key]
    if result_map:
        for tok in sorted(key.split("_"), key=len, reverse=True):
            if len(tok) >= 3 and tok in result_map:
                return str(result_map[tok]).upper()
    for tok in sorted(key.split("_"), key=len, reverse=True):
        if tok in JOLPICA_DRIVER_CODES:
            return JOLPICA_DRIVER_CODES[tok]
    return key[:3].upper()


def normalize_classification(status: Optional[str]) -> str:
    """Classify a raw race result status string into a canonical outcome bucket."""
    s = str(status or "").strip().lower()
    if not s:
        return RETIRED_UNKNOWN
    if s in ("dsq", "dq", "d", "disqualified", "excluded", "ex") or "disqualif" in s or "exclud" in s:
        return DSQ
    if (
        s in ("dns", "dnq", "dnpq", "did not start", "did not qualify", "did not prequalify")
        or "did not start" in s
        or "did not qualify" in s
    ):
        return DNS
    if s in ("w", "wd", "withdrew", "withdrawn") or "withdr" in s:
        return WITHDRAWN
    if s in ("nc", "not classified") or "not classified" in s:
        return NC
    if s == "finished" or s.startswith("+") or bool(_LAPPED_RE.search(s)):
        return CLASSIFIED
    if any(k in s for k in _COLLISION_KEYWORDS):
        return COLLISION
    if any(k in s for k in _MECHANICAL_KEYWORDS):
        return MECHANICAL
    # Generic "Retired", "DNF", "Illness", etc. MUST NOT inflate mechanical DNFs
    return RETIRED_UNKNOWN


def normalize_grid_position(raw: Any) -> Optional[int]:
    """Normalize grid position, converting pit-lane start indicator (0) to None."""
    if raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return None if val <= 0 else val


def normalize_result_position(
    raw_position: Any,
    status: Optional[str] = None,
    position_text: Optional[str] = None,
) -> Optional[int]:
    """Return numeric position for classified/standard results, None for DSQ/DNS/WITHDRAWN."""
    if position_text is not None and str(position_text).strip().upper() in _NON_CLASSIFIED_POSITION_TEXTS:
        return None
    if status is not None and normalize_classification(status) in (DSQ, DNS, WITHDRAWN):
        return None
    if raw_position is None:
        return None
    try:
        val = int(raw_position)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def source_rank(source: Optional[str]) -> int:
    """Return source precedence rank (fastf1 > openf1 > jolpica/f1db > unknown)."""
    s = str(source or "").lower()
    if "fastf1" in s:
        return SOURCE_PRECEDENCE["fastf1"]
    if "openf1" in s:
        return SOURCE_PRECEDENCE["openf1"]
    if "jolpica" in s:
        return SOURCE_PRECEDENCE["jolpica"]
    if "f1db" in s:
        return SOURCE_PRECEDENCE["f1db"]
    return SOURCE_PRECEDENCE["unknown"]


def telemetry_readiness_tier(covered_drivers: int, expected_drivers: int) -> str:
    """Require sufficient driver coverage before marking telemetry FULLY_SUPPORTED."""
    if covered_drivers <= 0:
        return "UNAVAILABLE"
    expected = max(0, int(expected_drivers))
    if expected <= 1:
        return "FULLY_SUPPORTED"
    if covered_drivers == 1:
        return "PARTIAL"
    min_required = min(expected, max(1, math.ceil(expected * 0.5)))
    if expected >= 10:
        min_required = max(min_required, 10)
    return "FULLY_SUPPORTED" if covered_drivers >= min_required else "PARTIAL"


def should_replace_bundle(
    existing_source: Optional[str],
    existing_rows: int,
    existing_drivers: int,
    new_source: Optional[str],
    new_rows: int,
    new_drivers: int,
    force: bool = False,
) -> bool:
    """Guard against lower-precedence or partial fetches overwriting richer existing bundles."""
    if force:
        return new_rows > 0
    if new_rows <= 0:
        return False
    if existing_rows <= 0:
        return True
    old_rank = source_rank(existing_source)
    new_rank = source_rank(new_source)
    if new_rank < old_rank:
        return False
    if new_rank == old_rank:
        if new_drivers < existing_drivers:
            return False
        if new_drivers == existing_drivers and new_rows < existing_rows:
            return False
        return True
    # Higher-precedence source: still refuse if it is drastically sparser (e.g. 1-driver partial)
    if existing_drivers >= 5 and new_drivers < max(2, math.ceil(existing_drivers * 0.5)):
        return False
    return True


def format_session_datetime_utc(date_str: Optional[str], time_str: Optional[str] = None) -> Optional[str]:
    """Safely format a session UTC ISO-8601 timestamp without double seconds/suffix bugs."""
    d_raw = str(date_str or "").strip()
    if not d_raw:
        return None
    if "T" in d_raw:
        candidate = d_raw
    else:
        t_raw = str(time_str or "").strip()
        if not t_raw:
            return d_raw
        # Strip trailing Z or timezone offset before normalizing HH:MM / HH:MM:SS
        tz_suffix = "Z"
        if t_raw.endswith("Z"):
            t_core = t_raw[:-1]
        elif "+" in t_raw:
            t_core, offset = t_raw.split("+", 1)
            tz_suffix = f"+{offset}"
        else:
            t_core = t_raw
        parts = t_core.split(":")
        if len(parts) == 2:
            t_core = f"{parts[0].zfill(2)}:{parts[1].zfill(2)}:00"
        elif len(parts) == 3:
            t_core = f"{parts[0].zfill(2)}:{parts[1].zfill(2)}:{parts[2]}"
        else:
            return d_raw
        candidate = f"{d_raw}T{t_core}{tz_suffix}"
    try:
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return d_raw
