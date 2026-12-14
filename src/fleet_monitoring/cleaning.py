"""Clean raw telemetry before looking for warning signs."""
from __future__ import annotations

import numpy as np
import pandas as pd

SENSORS = [
    "engine_temp_c",
    "hydraulic_pressure_bar",
    "vibration_mm_s",
    "oil_temp_c",
    "fuel_rate_lph",
]

# Physically possible range for each sensor. Anything outside is a sensor fault.
VALID_RANGE = {
    "engine_temp_c": (-20, 130),
    "hydraulic_pressure_bar": (50, 350),
    "vibration_mm_s": (0.05, 40),
    "oil_temp_c": (-20, 140),
    "fuel_rate_lph": (0, 150),
}


def flag_invalid(tele: pd.DataFrame) -> pd.DataFrame:
    """Replace out-of-range readings with NaN and count how many were removed."""
    out = tele.copy()
    for s, (lo, hi) in VALID_RANGE.items():
        bad = out[s].notna() & ((out[s] < lo) | (out[s] > hi))
        out.loc[bad, s] = np.nan
    return out


def fill_short_gaps(tele: pd.DataFrame, limit: int = 2) -> pd.DataFrame:
    """Interpolate gaps of up to `limit` hours inside a running stretch.

    Gaps during downtime and planned service stay empty: there is no reading
    because the machine was off, and filling them would invent data.
    """
    out = tele.sort_values(["machine_id", "ts"]).copy()
    for s in SENSORS:
        filled = out.groupby("machine_id")[s].transform(
            lambda x: x.interpolate(limit=limit, limit_area="inside")
        )
        keep_empty = out["state"].isin(["down", "planned_service"])
        out[s] = np.where(keep_empty, np.nan, filled)
    return out


def quality_report(raw: pd.DataFrame, clean: pd.DataFrame) -> pd.DataFrame:
    """Count bad and missing readings per sensor, before and after cleaning.

    Only hours when the machine was on (running or idle) are counted, because
    an empty reading during a breakdown or service is expected.
    """
    on = ~raw["state"].isin(["down", "planned_service"])
    flagged = flag_invalid(raw)
    rows = []
    for s in SENSORS:
        lo, hi = VALID_RANGE[s]
        invalid = raw.loc[on, s].notna() & ((raw.loc[on, s] < lo) | (raw.loc[on, s] > hi))
        rows.append(
            {
                "sensor": s,
                "invalid_readings_removed": int(invalid.sum()),
                "missing_before_fill": int(flagged.loc[on, s].isna().sum()),
                "missing_after_fill": int(clean.loc[on, s].isna().sum()),
            }
        )
    return pd.DataFrame(rows)


def clean(tele: pd.DataFrame) -> pd.DataFrame:
    return fill_short_gaps(flag_invalid(tele))
