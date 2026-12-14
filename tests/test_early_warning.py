import numpy as np
import pandas as pd

from fleet_monitoring import early_warning as ew


def _running(n=400, drift_from=None, sensor="vibration_mm_s", size=3.0, seed=0):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(
        {
            "machine_id": "M001",
            "ts": pd.date_range("2026-07-01", periods=n, freq="h"),
            "state": "running",
            "engine_temp_c": rng.normal(88, 1.6, n),
            "oil_temp_c": rng.normal(76, 1.4, n),
            "vibration_mm_s": rng.normal(4.0, 0.35, n),
            "hydraulic_pressure_bar": rng.normal(210, 4, n),
            "fuel_rate_lph": rng.normal(38, 4, n),
        }
    )
    if drift_from is not None:
        ramp = np.linspace(0, size, n - drift_from)
        df.loc[drift_from:, sensor] += ramp
    return df


def test_steady_machine_raises_no_alerts():
    scored = ew.score_fleet(_running())
    assert ew.alert_episodes(scored).empty


def test_drift_raises_an_alert_on_the_right_sensor():
    scored = ew.score_fleet(_running(drift_from=330))
    alerts = ew.alert_episodes(scored)
    assert len(alerts) >= 1
    assert alerts.iloc[0]["sensor"] == "vibration_mm_s"


def test_falling_pressure_counts_as_trouble():
    df = _running(drift_from=330, sensor="hydraulic_pressure_bar", size=-40)
    alerts = ew.alert_episodes(ew.score_fleet(df))
    assert (alerts["sensor"] == "hydraulic_pressure_bar").any()


def test_evaluate_matches_alerts_to_failures():
    alerts = pd.DataFrame(
        {
            "alert_id": ["A1", "A2"],
            "machine_id": ["M001", "M001"],
            "started_at": pd.to_datetime(["2026-07-10 00:00", "2026-08-01 00:00"]),
            "ended_at": pd.to_datetime(["2026-07-10 05:00", "2026-08-01 02:00"]),
            "sensor": ["vibration_mm_s", "engine_temp_c"],
            "peak_z": [4.0, 3.5],
        }
    )
    failures = pd.DataFrame(
        {
            "failure_id": ["F1", "F2"],
            "machine_id": ["M001", "M001"],
            "failed_at": pd.to_datetime(["2026-07-11 12:00", "2026-07-20 00:00"]),
            "restored_at": pd.to_datetime(["2026-07-12 12:00", "2026-07-20 06:00"]),
            "component": ["Drivetrain", "Electrical"],
        }
    )
    f, a = ew.evaluate(alerts, failures)
    assert f["caught"].tolist() == [True, False]
    assert f.loc[0, "lead_hours"] == 36
    assert a["true_alert"].tolist() == [True, False]
    summary = ew.summarise(f, a)
    assert summary["catch_rate"] == 0.5
    assert summary["precision"] == 0.5
