import numpy as np
import pandas as pd

from fleet_monitoring import cleaning


def _frame(values, states=None):
    n = len(values)
    data = {
        "machine_id": ["M001"] * n,
        "ts": pd.date_range("2026-07-01", periods=n, freq="h"),
        "state": states or ["running"] * n,
    }
    for s in cleaning.SENSORS:
        data[s] = [88.0] * n
    data["engine_temp_c"] = values
    return pd.DataFrame(data)


def test_out_of_range_values_become_missing():
    df = _frame([88.0, -999.0, 9999.0, 89.0])
    out = cleaning.flag_invalid(df)
    assert out["engine_temp_c"].isna().tolist() == [False, True, True, False]


def test_short_gaps_are_filled_linearly():
    df = _frame([80.0, np.nan, 90.0])
    out = cleaning.fill_short_gaps(df)
    assert out["engine_temp_c"].tolist() == [80.0, 85.0, 90.0]


def test_long_gaps_are_left_alone():
    df = _frame([80.0, np.nan, np.nan, np.nan, 90.0])
    out = cleaning.fill_short_gaps(df, limit=2)
    assert out["engine_temp_c"].isna().sum() == 1


def test_downtime_is_never_filled():
    df = _frame([80.0, np.nan, 90.0], states=["running", "down", "running"])
    out = cleaning.fill_short_gaps(df)
    assert np.isnan(out["engine_temp_c"].iloc[1])
