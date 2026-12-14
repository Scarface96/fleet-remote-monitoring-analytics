"""Rule-based early warning: flag a sensor that drifts away from its own normal.

Each machine is compared with its own recent history, not with the fleet,
because machines of the same model still run a little hotter or cooler than
each other. The rule is deliberately simple so a monitoring team can explain
every alert it raises.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Sensor and the direction that signals trouble (+1 rising, -1 falling)
WATCHED = {
    "engine_temp_c": +1,
    "oil_temp_c": +1,
    "vibration_mm_s": +1,
    "hydraulic_pressure_bar": -1,
}


@dataclass(frozen=True)
class RuleConfig:
    baseline_window: int = 168   # running hours used to learn "normal" (about 2 weeks)
    baseline_lag: int = 24       # skip the latest day so a slow drift doesn't hide itself
    min_history: int = 48        # no alerts until a machine has this much history
    smoothing: int = 6           # average the score over the last 6 running hours
    threshold: float = 3.0       # how many standard deviations counts as abnormal
    episode_gap_hours: int = 12  # flags closer together than this are one alert
    horizon_hours: int = 120     # an alert counts if a failure follows within 5 days
    min_lead_hours: int = 2      # an alert in the last 2 hours before failure is too late


def score_machine(running: pd.DataFrame, cfg: RuleConfig) -> pd.DataFrame:
    """Add a drift score per watched sensor to one machine's running hours."""
    out = running.sort_values("ts").copy()
    for sensor, direction in WATCHED.items():
        hist = out[sensor].shift(cfg.baseline_lag)
        mean = hist.rolling(cfg.baseline_window, min_periods=cfg.min_history).mean()
        std = hist.rolling(cfg.baseline_window, min_periods=cfg.min_history).std()
        z = direction * (out[sensor] - mean) / std
        out[f"z_{sensor}"] = z.rolling(cfg.smoothing, min_periods=3).mean()
    zcols = [f"z_{s}" for s in WATCHED]
    out["max_z"] = out[zcols].max(axis=1)
    out["alert_sensor"] = out[zcols].fillna(-np.inf).idxmax(axis=1).str.removeprefix("z_")
    out["flag"] = out["max_z"] > cfg.threshold
    return out


def score_fleet(clean_tele: pd.DataFrame, cfg: RuleConfig = RuleConfig()) -> pd.DataFrame:
    running = clean_tele[clean_tele["state"] == "running"]
    parts = [score_machine(g, cfg) for _, g in running.groupby("machine_id")]
    return pd.concat(parts, ignore_index=True)


def alert_episodes(scored: pd.DataFrame, cfg: RuleConfig = RuleConfig()) -> pd.DataFrame:
    """Group flagged hours into alerts. One alert = one call to the site."""
    flagged = scored[scored["flag"]].sort_values(["machine_id", "ts"])
    if flagged.empty:
        return pd.DataFrame(
            columns=["alert_id", "machine_id", "started_at", "ended_at", "sensor", "peak_z"]
        )
    gap = flagged.groupby("machine_id")["ts"].diff() > pd.Timedelta(hours=cfg.episode_gap_hours)
    new_episode = gap | flagged["machine_id"].ne(flagged["machine_id"].shift())
    flagged = flagged.assign(episode=new_episode.cumsum())
    eps = (
        flagged.groupby("episode")
        .agg(
            machine_id=("machine_id", "first"),
            started_at=("ts", "min"),
            ended_at=("ts", "max"),
            sensor=("alert_sensor", lambda s: s.mode().iat[0]),
            peak_z=("max_z", "max"),
        )
        .reset_index(drop=True)
    )
    eps.insert(0, "alert_id", [f"A{i:04d}" for i in range(1, len(eps) + 1)])
    return eps


def evaluate(alerts: pd.DataFrame, failures: pd.DataFrame, cfg: RuleConfig = RuleConfig()):
    """Match alerts to failures.

    Returns the failures with a `caught` flag and lead time, and the alerts with
    a `true_alert` flag (a failure followed on that machine within the horizon).
    """
    horizon = pd.Timedelta(hours=cfg.horizon_hours)
    min_lead = pd.Timedelta(hours=cfg.min_lead_hours)

    f = failures.copy()
    f["caught"] = False
    f["lead_hours"] = np.nan
    f["alert_sensor"] = None
    for idx, row in f.iterrows():
        a = alerts[
            (alerts["machine_id"] == row["machine_id"])
            & (alerts["started_at"] >= row["failed_at"] - horizon)
            & (alerts["started_at"] <= row["failed_at"] - min_lead)
        ]
        if not a.empty:
            first = a.sort_values("started_at").iloc[0]
            f.at[idx, "caught"] = True
            f.at[idx, "lead_hours"] = (row["failed_at"] - first["started_at"]) / pd.Timedelta(hours=1)
            f.at[idx, "alert_sensor"] = first["sensor"]

    al = alerts.copy()
    al["true_alert"] = False
    for idx, row in al.iterrows():
        nxt = failures[
            (failures["machine_id"] == row["machine_id"])
            & (failures["failed_at"] >= row["started_at"] + min_lead)
            & (failures["failed_at"] <= row["started_at"] + horizon)
        ]
        al.at[idx, "true_alert"] = not nxt.empty
    return f, al


def summarise(fail_eval: pd.DataFrame, alert_eval: pd.DataFrame) -> dict:
    caught = fail_eval[fail_eval["caught"]]
    return {
        "failures": int(len(fail_eval)),
        "failures_caught": int(len(caught)),
        "catch_rate": round(float(fail_eval["caught"].mean()), 4) if len(fail_eval) else 0.0,
        "alerts": int(len(alert_eval)),
        "true_alerts": int(alert_eval["true_alert"].sum()),
        "precision": round(float(alert_eval["true_alert"].mean()), 4) if len(alert_eval) else 0.0,
        "median_lead_hours": round(float(caught["lead_hours"].median()), 1) if len(caught) else None,
    }
