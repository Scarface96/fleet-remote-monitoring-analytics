"""Build the one-page project dashboard from the files in reports/.

Writes docs/dashboard.svg (shown in the README) and docs/index.html (the same
dashboard with hover tooltips and the data behind every chart).

Usage:
    python -m fleet_monitoring.dashboard            # reads reports/, writes docs/
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

from . import svgkit as k

ROOT = Path(__file__).resolve().parents[2]
REPO_URL = "https://github.com/Scarface96/fleet-remote-monitoring-analytics"


def _rows(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def pct(v, d=1):
    # round half up, so 0.9385 reads 93.9% as in the README
    return f"{round(v * 100 + 1e-9, d):.{d}f}%"


def build_dashboard(reports: Path) -> k.Dashboard:
    f = json.loads((reports / "findings.json").read_text())
    ew = f["early_warning"]
    site_type = _rows(reports / "kpis_by_site_and_machine_type.csv")
    pareto = _rows(reports / "downtime_by_component.csv")
    catch = _rows(reports / "early_warning_by_component.csv")
    worst = _rows(reports / "ten_machines_with_the_lowest_availability.csv")
    example = _rows(reports / "example_alert.csv")

    total_breakdowns = ew["failures"]
    total_hours = sum(float(r["downtime_hours"]) for r in pareto)
    total_cost = sum(float(r["repair_cost_zar"]) for r in pareto)
    top2 = float(pareto[1]["cumulative_share"])

    # 1. example alert: drift score over the 10 days before one breakdown
    ex = example[0]
    times = [datetime.strptime(r["ts"], "%Y-%m-%d %H:%M") for r in example]
    scores = [float(r["drift_score"]) if r["drift_score"] else None for r in example]
    alert_at = datetime.strptime(ex["alert_at"], "%Y-%m-%d %H:%M")
    failed_at = datetime.strptime(ex["failed_at"], "%Y-%m-%d %H:%M")
    i_alert = min(range(len(times)), key=lambda i: abs((times[i] - alert_at).total_seconds()))
    xl, seen = [], set()
    for t in times:
        day = t.date()
        xl.append(t.strftime("%d %b") if day not in seen and t.hour < 12 and day.toordinal() % 2 == 0 else "")
        seen.add(day)
    sensor_name = ex["sensor"].replace("_", " ").replace(" c", " (°C)").replace(" mm s", " (mm/s)").replace(" bar", " (bar)")
    vals = [s for s in scores if s is not None]
    lead = float(ex["lead_hours"])

    def draw_example(x, y, w, h):
        return k.lines(
            x, y, w, h, xl,
            [k.Series("Drift score", scores, "s1", area=False)],
            ymin=min(-2, min(vals) - 0.5), ymax=max(vals) + 1,
            yfmt=lambda v: f"{v:g}σ", tip_fmt=lambda v: f"{v:.1f}σ",
            refs=[(3, "Alert threshold 3σ")],
            vmarks=[(i_alert, f"Alert raised {lead:.0f} h before", "left", 12),
                    (len(times) - 1, f"{ex['component']} breakdown", "right", 12)],
            bands=[(i_alert, len(times) - 1, "")],
            xtick_every=1, right=140,
        )

    # 2. share of hours lost by site
    site_av = sorted(f["site_availability"].items(), key=lambda kv: kv[1])
    lowest_site = site_av[0][0]
    fleet_lost = 1 - f["fleet_availability"]

    def draw_sites(x, y, w, h):
        rows = [{"label": s, "value": (1 - v) * 100, "cls": "s2" if s == lowest_site else "s1",
                 "note": f"availability {pct(v)}"} for s, v in site_av]
        return k.hbars(x, y + 14, w, h - 14, rows, xmax=max(r["value"] for r in rows) * 1.2,
                       fmt=lambda v: f"{v:.1f}%", label_w=150, ref=(fleet_lost * 100, f"Fleet {pct(fleet_lost)}"))

    # 3. breakdowns per 1,000 running hours
    fr = sorted(f["failures_per_1000h_by_site"].items(), key=lambda kv: -kv[1])
    fleet_rate = f["failures_per_1000h_fleet"]

    def draw_rate(x, y, w, h):
        rows = [{"label": s, "value": v, "cls": "s2" if s == lowest_site else "s1"} for s, v in fr]
        return k.hbars(x, y + 14, w, h - 14, rows, xmax=max(v for _, v in fr) * 1.15,
                       fmt=lambda v: f"{v:.1f}", label_w=150, ref=(fleet_rate, f"Fleet {fleet_rate:.1f}"))

    # 4. heatmap: availability by site and machine type, coloured by hours lost
    sites = [s for s, _ in sorted(f["site_availability"].items(), key=lambda kv: -kv[1])]
    types = ["Underground loader", "Haul truck", "Face drill rig"]
    lookup = {(r["site"], r["machine_type"]): float(r["availability"]) for r in site_type}
    matrix = [[1 - lookup[(s, t)] for t in types] for s in sites]
    lost = [v for row in matrix for v in row]

    def draw_heat(x, y, w, h):
        return k.heatmap(x, y, w, h - 26, sites, ["Loader", "Haul truck", "Drill rig"], matrix,
                         fmt=lambda v: pct(1 - v), vmin=min(lost), vmax=max(lost), row_w=150,
                         tip_fmt=lambda v: f"availability {pct(1 - v)}, {pct(v)} of hours lost") + \
            k.ramp_key(x + w - 170, y + h - 14, "Less time lost", "More")

    # 5. downtime pareto
    def draw_pareto(x, y, w, h):
        rows = [{"label": r["component"], "value": float(r["downtime_hours"]),
                 "cls": "s1" if i < 2 else "mu",
                 "note": f"{pct(float(r['downtime_share']), 0)} of breakdown hours, {r['failures']} breakdowns"}
                for i, r in enumerate(pareto)]
        return k.hbars(x, y, w, h, rows, fmt=lambda v: f"{v:,.0f} h", label_w=130)

    # 6. caught vs missed by component
    catch_sorted = sorted(catch, key=lambda r: -int(r["caught"]) / int(r["breakdowns"]))

    def draw_catch(x, y, w, h):
        rows = []
        for r in catch_sorted:
            c, n = int(r["caught"]), int(r["breakdowns"])
            # the two fault types that give no sensor signal show their misses in orange
            silent = r["component"] in ("Electrical", "Tyres")
            rows.append({"label": r["component"], "rate": c / n,
                         "parts": [(c, "s1", "flagged early"),
                                   (n - c, "s2" if silent else "mu", "missed")]})
        return k.stacked_hbars(x, y, w, h, rows, label_w=130,
                               end_fmt=lambda r: f"{r['rate'] * 100:.0f}% flagged")

    # 7. lowest availability machines
    def draw_table(x, y, w, h):
        short = {"Underground loader": "Loader", "Face drill rig": "Drill rig"}
        rows = [[r["machine_id"], r["site"], short.get(r["machine_type"], r["machine_type"]), r["failures"],
                 f"{float(r['mttr_hours']):.0f} h", pct(float(r["availability"]))] for r in worst[:6]]
        return k.table(x, y, w, h, ["Machine", "Site", "Type", "Breakdowns", "Avg repair", "Availability"],
                       rows, ["start", "start", "start", "end", "end", "end"],
                       [70, 150, 96, 80, 72, 74])

    cards = [
        k.Card(f"How one alert looked: machine {ex['machine_id']}, {sensor_name}",
               "Drift score: how far the sensor sits from its own normal, in standard deviations. "
               "The shaded span is the warning window.",
               draw_example, height=250, span=2,
               legend=[("Drift score", "s1", "line"), ("Threshold and events", "", "dash")],
               data=(["Time", "Sensor value", "Drift score"],
                     [[r["ts"], r["value"], r["drift_score"]] for r in example])),
        k.Card("Share of hours lost to breakdowns, by site",
               f"{lowest_site} loses {(1 - site_av[0][1]) / (1 - site_av[-1][1]):.1f}x as many hours as {site_av[-1][0]}",
               draw_sites, height=190,
               data=(["Site", "Availability"], [[s, pct(v)] for s, v in site_av])),
        k.Card("Breakdowns per 1,000 running hours", f"{lowest_site} breaks down about "
               f"{fr[0][1] / fleet_rate:.1f}x as often as the fleet average",
               draw_rate, height=190,
               data=(["Site", "Breakdowns per 1,000 h"], [[s, v] for s, v in fr])),
        k.Card("Availability by site and machine type", "Underground loaders are the weak spot",
               draw_heat, height=230,
               data=(["Site", "Machine type", "Availability"],
                     [[r["site"], r["machine_type"], pct(float(r["availability"]))] for r in site_type])),
        k.Card("Breakdown hours by component", f"Drivetrain and hydraulics cause {top2:.0%} of the hours lost",
               draw_pareto, height=230,
               data=(["Component", "Breakdowns", "Breakdown hours", "Share"],
                     [[r["component"], r["failures"], r["downtime_hours"], pct(float(r["downtime_share"]))]
                      for r in pareto])),
        k.Card("Breakdowns flagged in advance, by component", "Electrical and tyre faults give no sensor warning",
               draw_catch, height=230,
               legend=[("Flagged early", "s1", "rect"), ("Missed", "mu", "rect"),
                       ("Missed, no sensor signal", "s2", "rect")],
               data=(["Component", "Breakdowns", "Flagged early", "Median warning (h)"],
                     [[r["component"], r["breakdowns"], r["caught"], r["median_lead_hours"]] for r in catch])),
        k.Card("Machines with the lowest availability", "Where a maintenance review would start",
               draw_table, height=230,
               data=(["Machine", "Site", "Type", "Breakdowns", "Avg repair (h)", "Availability"],
                     [[r["machine_id"], r["site"], r["machine_type"], r["failures"], r["mttr_hours"],
                       pct(float(r["availability"]))] for r in worst])),
    ]

    return k.Dashboard(
        title="Fleet Remote Monitoring",
        subtitle="40 underground mining machines across 4 sites · hourly sensor data, 1 July to 30 September 2026",
        chips=["SQL", "Python", "Early warning rule", "pytest + CI", "Synthetic data"],
        kpis=[
            ("Fleet availability", pct(f["fleet_availability"]), f"{lowest_site} lowest at {pct(site_av[0][1])}"),
            ("Breakdowns", f"{total_breakdowns}", f"{total_hours:,.0f} hours lost"),
            ("Repair cost", f"R{total_cost / 1e6:.1f}M", "parts and labour, 3 months"),
            ("Alerts that were right", pct(ew["precision"], 0), f"{ew['true_alerts']} of {ew['alerts']} alerts"),
        ],
        hero_value=pct(ew["catch_rate"], 0),
        hero_text=(f"of breakdowns were flagged in advance by a simple sensor drift rule "
                   f"({ew['failures_caught']} of {ew['failures']}), with a median warning of "
                   f"{ew['median_lead_hours']:.0f} hours: enough time to plan the repair."),
        cards=cards,
        actions=[
            "Put the early warning rule live for drivetrain and hydraulic signals first, since they carry most breakdown hours.",
            f"Review loader maintenance at {lowest_site}, starting with the machines in the table above.",
            "Hold spare drivetrain parts closer to the underground sites to cut repair time.",
            "Add pre-shift electrical and tyre checks, because telemetry cannot see those faults coming.",
        ],
        footer=("Synthetic data generated with a fixed seed; no real company, site or machine is described. "
                "Built from reports/ by src/fleet_monitoring/dashboard.py."),
    )


def build(reports: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dash = build_dashboard(reports)
    (out_dir / "dashboard.svg").write_text(dash.svg(), encoding="utf-8")
    (out_dir / "index.html").write_text(dash.html(REPO_URL), encoding="utf-8")
    return out_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", default=ROOT / "reports", type=Path)
    parser.add_argument("--out", default=ROOT / "docs", type=Path)
    args = parser.parse_args(argv)
    print("Wrote", build(args.reports, args.out))


if __name__ == "__main__":
    main()
