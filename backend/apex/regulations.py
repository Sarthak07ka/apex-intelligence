from __future__ import annotations

"""
Season-aware Formula 1 technical, sporting, and Power Unit component regulations (2022-2027+).
Grounded in FIA Sporting Regulations (2026 Article B8.2.2 + B8.2.3 transitional +1 allowance;
2027+ Article B8.2.2 standard pool; >15-place back-of-grid cumulative cap; Art. B7.2 Active Aero & Overtake Mode).
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict


class OvertakingAidSystem(str, Enum):
    DRS_FIXED_ZONES = "DRS_FIXED_ZONES"
    ACTIVE_AERO_AND_OVERTAKE_MODE = "ACTIVE_AERO_AND_OVERTAKE_MODE"
    CUSTOM_REGULATION = "CUSTOM_REGULATION"


class DataProvenance(str, Enum):
    OBSERVED = "OBSERVED"
    DERIVED = "DERIVED"
    INTERPOLATED = "INTERPOLATED"
    STATISTICAL_ESTIMATE = "STATISTICAL_ESTIMATE"
    PREDICTION = "PREDICTION"
    SIMULATION = "SIMULATION"
    HYPOTHETICAL_SCENARIO_INPUT = "HYPOTHETICAL_SCENARIO_INPUT"
    HISTORICAL_EMULATION = "HISTORICAL_EMULATION"
    REPRESENTATIVE_PROVIDER_FIXTURE = "REPRESENTATIVE_PROVIDER_FIXTURE"
    SYNTHETIC_TEST_FIXTURE = "SYNTHETIC_TEST_FIXTURE"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class ComponentPoolLimits:
    ice: int
    tc: int
    mgu_h: int | None
    mgu_k: int
    es: int
    ce: int
    exhaust: int
    pu_ancillaries: int | None
    gearbox_rnc: int | None
    first_excess_penalty_places: int = 10
    subsequent_excess_penalty_places: int = 5
    back_of_grid_threshold_places: int = 15


@dataclass(frozen=True)
class SeasonRegulationProfile:
    season: int
    era_label: str
    overtaking_aid: OvertakingAidSystem
    active_aero_all_cars: bool
    aid_activation_gap_s: float | None
    sprint_format_version: str
    mandatory_dry_compounds: int
    tyre_compounds_available: tuple[str, ...]
    points_scale: tuple[int, ...]
    fastest_lap_point_active: bool
    fuel_limit_kg: float | None
    component_limits: ComponentPoolLimits
    notes: str


_POOL_2022_2023 = ComponentPoolLimits(ice=3, tc=3, mgu_h=3, mgu_k=3, es=2, ce=2, exhaust=8, pu_ancillaries=None, gearbox_rnc=4)
_POOL_2024_2025 = ComponentPoolLimits(ice=4, tc=4, mgu_h=4, mgu_k=4, es=2, ce=2, exhaust=8, pu_ancillaries=None, gearbox_rnc=5)
_POOL_2026 = ComponentPoolLimits(ice=4, tc=4, mgu_h=None, mgu_k=3, es=3, ce=3, exhaust=4, pu_ancillaries=6, gearbox_rnc=None)
_POOL_2027_PLUS = ComponentPoolLimits(ice=3, tc=3, mgu_h=None, mgu_k=2, es=2, ce=2, exhaust=3, pu_ancillaries=5, gearbox_rnc=None)

SEASON_REGULATIONS: Dict[int, SeasonRegulationProfile] = {
    2022: SeasonRegulationProfile(
        2022, "Ground-Effect Era (2022-2025)", OvertakingAidSystem.DRS_FIXED_ZONES, False, 1.0,
        "2022_grid_setting", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
        (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), True, 110.0, _POOL_2022_2023,
        "Ground-effect aero; DRS active after 2 racing laps.",
    ),
    2023: SeasonRegulationProfile(
        2023, "Ground-Effect Era (2022-2025)", OvertakingAidSystem.DRS_FIXED_ZONES, False, 1.0,
        "2023_standalone_shootout", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
        (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), True, 110.0, _POOL_2022_2023,
        "Standalone Sprint Shootout introduced.",
    ),
    2024: SeasonRegulationProfile(
        2024, "Ground-Effect Era (2022-2025)", OvertakingAidSystem.DRS_FIXED_ZONES, False, 1.0,
        "2024_reordered_parc_ferme", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
        (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), True, 110.0, _POOL_2024_2025,
        "PU allocation raised to 4 ICE/TC/MGU-H/MGU-K; DRS enabled 1 lap post-start/restart.",
    ),
    2025: SeasonRegulationProfile(
        2025, "Ground-Effect Era (2022-2025)", OvertakingAidSystem.DRS_FIXED_ZONES, False, 1.0,
        "2024_reordered_parc_ferme", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
        (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), False, 110.0, _POOL_2024_2025,
        "Fastest-lap bonus point removed.",
    ),
    2026: SeasonRegulationProfile(
        2026, "Active-Aero & 50/50 Electric PU Era (2026)", OvertakingAidSystem.ACTIVE_AERO_AND_OVERTAKE_MODE, True, 1.0,
        "2026_active_regulations", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
        (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), False, None, _POOL_2026,
        "FIA 2026 Art. B8.2.2+B8.2.3 transitional PU pool (ICE=4,TC=4,MGU-K=3,ES=3,CE=3,EX=4,ANC=6); "
        "Art. B7.2 Overtake Mode + all-car Active Aero.",
    ),
}


def get_season_regulations(season: int) -> SeasonRegulationProfile:
    if season in SEASON_REGULATIONS:
        return SEASON_REGULATIONS[season]
    if season >= 2027:
        return SeasonRegulationProfile(
            season, f"Post-2026 Standard Allocation Era ({season})",
            OvertakingAidSystem.ACTIVE_AERO_AND_OVERTAKE_MODE, True, 1.0,
            "2027_verify_fia", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
            (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), False, None, _POOL_2027_PLUS,
            "FIA Art. B8.2.2 standard post-transition PU pool (ICE=3,TC=3,MGU-K=2,ES=2,CE=2,EX=3,ANC=5).",
        )
    return SeasonRegulationProfile(
        season, f"Historical Pre-2022 ({season})",
        OvertakingAidSystem.CUSTOM_REGULATION, False, None,
        "legacy", 2, ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"),
        (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), False, None, _POOL_2022_2023,
        "Pre-2022 season; verify historical regulations.",
    )
