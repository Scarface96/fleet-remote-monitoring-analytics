import pandas as pd

from fleet_monitoring import db


def _tables():
    machines = pd.DataFrame(
        {"machine_id": ["M001"], "site": ["North Pit"], "machine_type": ["Haul truck"],
         "model": ["T-50"], "commission_year": [2020], "engine_hours_at_start": [20000]}
    )
    states = ["running"] * 6 + ["idle"] * 2 + ["down"] * 1 + ["planned_service"] * 1
    tele = pd.DataFrame(
        {"machine_id": "M001", "ts": pd.date_range("2026-07-01", periods=10, freq="h"),
         "state": states}
    )
    fails = pd.DataFrame(
        {"failure_id": ["F1"], "machine_id": ["M001"],
         "failed_at": [pd.Timestamp("2026-07-01 08:00")],
         "restored_at": [pd.Timestamp("2026-07-01 09:00")],
         "component": ["Hydraulics"], "repair_cost_zar": [1000.0]}
    )
    return {"machines": machines, "telemetry": tele, "failures": fails}


def test_machine_kpis_match_hand_calculation():
    con = db.connect(_tables())
    kpi = db.run_sql(con, "01_machine_kpis.sql").iloc[0]
    # 10 hours, 1 planned service, 1 down: availability = 1 - 1/9
    assert kpi["availability"] == round(1 - 1 / 9, 4)
    # utilisation = running / (10 - 1 service - 1 down) = 6/8
    assert kpi["utilisation"] == 0.75
    assert kpi["mtbf_hours"] == 6.0
    assert kpi["mttr_hours"] == 1.0


def test_pareto_shares_add_up():
    con = db.connect(_tables())
    pareto = db.run_sql(con, "03_failure_pareto.sql")
    assert pareto["cumulative_share"].iloc[-1] == 1.0
