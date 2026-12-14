"""Generate a synthetic, reproducible telemetry dataset for a mining fleet.

The data is fictional. It imitates what a remote monitoring centre receives:
hourly sensor readings per machine, plus a maintenance log of breakdowns.
Some breakdowns are preceded by a slow drift in one sensor (the signal a
monitoring analyst looks for); others, like electrical faults and tyre
damage, give no warning at all.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

START = pd.Timestamp("2026-07-01 00:00")
DAYS = 92  # 1 July to 30 September 2026

SITES = {
    # site: (multiplier on failure rate, multiplier on repair time)
    # Underground repairs take longer: parts and crews have to travel further.
    "North Pit": (0.8, 1.0),
    "East Pit": (1.0, 1.0),
    "Underground West": (1.1, 1.3),
    "Underground South": (1.7, 1.35),
}

MACHINE_TYPES = {
    # type: (model, count, failures per 1,000 running hours)
    "Underground loader": ("L-14", 16, 4.4),
    "Haul truck": ("T-50", 14, 3.6),
    "Face drill rig": ("D-2B", 10, 2.9),
}

# component: (share of failures, sensor that drifts before it or None,
#             direction of drift, median repair hours, median cost ZAR)
COMPONENTS = {
    "Hydraulics": (0.30, "hydraulic_pressure_bar", -1, 14, 48_000),
    "Engine cooling": (0.20, "engine_temp_c", +1, 11, 36_000),
    "Drivetrain": (0.20, "vibration_mm_s", +1, 34, 155_000),
    "Lubrication": (0.10, "oil_temp_c", +1, 9, 22_000),
    "Electrical": (0.12, None, 0, 8, 18_000),
    "Tyres": (0.08, None, 0, 6, 31_000),
}

BASELINE = {
    # sensor: (running mean, running sd, idle mean, idle sd)
    "engine_temp_c": (88.0, 1.6, 62.0, 3.0),
    "hydraulic_pressure_bar": (210.0, 4.0, 150.0, 6.0),
    "vibration_mm_s": (4.0, 0.35, 1.2, 0.2),
    "oil_temp_c": (76.0, 1.4, 55.0, 2.5),
    "fuel_rate_lph": (38.0, 4.0, 6.0, 1.0),
}

# How far a sensor drifts (in running standard deviations) by the time of failure
DRIFT_SIZE = {
    "engine_temp_c": 6.0,
    "hydraulic_pressure_bar": 6.5,
    "vibration_mm_s": 7.0,
    "oil_temp_c": 5.5,
}


def build_machines(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    n = 0
    site_names = list(SITES)
    for mtype, (model, count, _) in MACHINE_TYPES.items():
        for i in range(count):
            n += 1
            rows.append(
                {
                    "machine_id": f"M{n:03d}",
                    "site": site_names[i % len(site_names)],
                    "machine_type": mtype,
                    "model": model,
                    "commission_year": int(rng.integers(2015, 2025)),
                }
            )
    df = pd.DataFrame(rows)
    df["engine_hours_at_start"] = (
        (2026 - df["commission_year"]) * rng.integers(3_800, 4_600, len(df))
    ).astype(int)
    return df


def operating_schedule(rng: np.random.Generator, hours: pd.DatetimeIndex) -> np.ndarray:
    """Return True where the machine is scheduled to run (two day shifts)."""
    hod = hours.hour
    on_shift = (hod >= 6) & (hod < 22)
    # Machines run most of the shift, with breaks and waiting time
    run = on_shift & (rng.random(len(hours)) < 0.82)
    # Some night-shift work
    run |= (~on_shift) & (rng.random(len(hours)) < 0.12)
    # Planned service: 8 hours every 14 days, staggered by machine
    offset = int(rng.integers(0, 14))
    day = (hours - START).days
    service = ((day + offset) % 14 == 0) & (hod >= 6) & (hod < 14)
    return np.where(service, False, run), service


def simulate_machine(rng, machine: pd.Series, hours: pd.DatetimeIndex):
    n = len(hours)
    run, service = operating_schedule(rng, hours)
    state = np.where(run, "running", "idle").astype(object)
    state[service] = "planned_service"

    base_rate = MACHINE_TYPES[machine.machine_type][2] / 1000.0
    age_factor = 1.0 + 0.04 * (2026 - machine.commission_year)
    rate = base_rate * SITES[machine.site][0] * age_factor

    comp_names = list(COMPONENTS)
    comp_p = np.array([COMPONENTS[c][0] for c in comp_names])
    comp_p = comp_p / comp_p.sum()

    drift = {s: np.zeros(n) for s in DRIFT_SIZE}
    failures = []
    i = 0
    while i < n:
        if state[i] == "running" and rng.random() < rate:
            comp = rng.choice(comp_names, p=comp_p)
            _, sensor, direction, med_hours, med_cost = COMPONENTS[comp]
            if sensor is not None:
                lead = int(rng.integers(36, 120))
                start = max(0, i - lead)
                ramp = np.linspace(0, 1, i - start) ** 1.6
                drift[sensor][start:i] += direction * DRIFT_SIZE[sensor] * ramp
            repair_median = med_hours * SITES[machine.site][1]
            repair = max(1, int(round(rng.lognormal(np.log(repair_median), 0.5))))
            end = min(n, i + repair)
            state[i:end] = "down"
            cost = float(round(rng.lognormal(np.log(med_cost), 0.35), -2))
            failures.append(
                {
                    "machine_id": machine.machine_id,
                    "failed_at": hours[i],
                    "restored_at": hours[end - 1] + pd.Timedelta(hours=1),
                    "component": comp,
                    "repair_cost_zar": cost,
                }
            )
            i = end
            continue
        i += 1

    data = {"machine_id": machine.machine_id, "ts": hours, "state": state}
    running = state == "running"
    for sensor, (rm, rs, im, isd) in BASELINE.items():
        # Each machine sits slightly off the fleet average
        bias = rng.normal(0, rs * 0.6)
        vals = np.where(
            running, rng.normal(rm + bias, rs, n), rng.normal(im + bias * 0.5, isd, n)
        )
        if sensor in drift:
            sd = rs
            vals = vals + np.where(running, drift[sensor] * sd, drift[sensor] * sd * 0.4)
        vals = vals.astype(float)
        vals[state == "down"] = np.nan
        vals[state == "planned_service"] = np.nan
        data[sensor] = vals
    tele = pd.DataFrame(data)
    return tele, failures


def add_sensor_faults(rng, tele: pd.DataFrame) -> pd.DataFrame:
    """Real telemetry is messy: dropped packets and occasional garbage values."""
    sensors = list(BASELINE)
    n = len(tele)
    for s in sensors:
        drop = rng.random(n) < 0.004
        tele.loc[drop, s] = np.nan
    glitch_rows = rng.choice(n, size=int(n * 0.0008), replace=False)
    glitch_cols = rng.choice(sensors, size=len(glitch_rows))
    for r, c in zip(glitch_rows, glitch_cols):
        tele.iat[r, tele.columns.get_loc(c)] = rng.choice([-999.0, 0.0, 9999.0])
    return tele


def generate(seed: int = 42):
    rng = np.random.default_rng(seed)
    hours = pd.date_range(START, periods=DAYS * 24, freq="h")
    machines = build_machines(rng)
    tele_parts, failures = [], []
    for _, m in machines.iterrows():
        t, f = simulate_machine(rng, m, hours)
        tele_parts.append(t)
        failures.extend(f)
    tele = pd.concat(tele_parts, ignore_index=True)
    tele = add_sensor_faults(rng, tele)
    for s in BASELINE:
        tele[s] = tele[s].round(2)
    fails = pd.DataFrame(failures).sort_values("failed_at").reset_index(drop=True)
    fails.insert(0, "failure_id", [f"F{i:04d}" for i in range(1, len(fails) + 1)])
    return machines, tele, fails


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data", type=Path)
    parser.add_argument("--seed", default=42, type=int)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    machines, tele, fails = generate(args.seed)
    machines.to_csv(args.out / "machines.csv", index=False)
    tele.to_csv(args.out / "telemetry.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    fails.to_csv(args.out / "failures.csv", index=False)
    print(
        f"machines: {len(machines)}, telemetry rows: {len(tele):,}, failures: {len(fails)}"
    )


if __name__ == "__main__":
    main()
