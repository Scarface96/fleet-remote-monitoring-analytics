"""Run the whole analysis: SQL KPIs, cleaning, early warning, charts and report.

Usage:
    python -m fleet_monitoring.pipeline            # uses data/ and writes reports/
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import cleaning, dashboard, db, early_warning  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
COLOURS = ["#2a6f97", "#e07a5f", "#81b29a", "#f2cc8f", "#6d597a", "#a5a58d"]


def _save(fig, path: Path):
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def chart_availability(site_type: pd.DataFrame, path: Path):
    pivot = site_type.pivot(index="site", columns="machine_type", values="availability") * 100
    pivot = pivot.loc[pivot.mean(axis=1).sort_values().index]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    pivot.plot.barh(ax=ax, color=COLOURS[:3], width=0.75)
    ax.set_xlabel("Availability (%)")
    ax.set_ylabel("")
    ax.set_xlim(max(0, pivot.min().min() - 5), 100)
    ax.set_title("Availability by site and machine type, Jul to Sep 2026")
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3)
    ax.spines[["top", "right"]].set_visible(False)
    _save(fig, path)


def chart_pareto(pareto: pd.DataFrame, path: Path):
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.bar(pareto["component"], pareto["downtime_hours"], color=COLOURS[0])
    ax.set_ylabel("Breakdown hours")
    ax2 = ax.twinx()
    ax2.plot(pareto["component"], pareto["cumulative_share"] * 100, color=COLOURS[1], marker="o")
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Cumulative share of breakdown hours (%)")
    ax.set_title("Which components cause the most downtime")
    ax.spines[["top"]].set_visible(False)
    ax2.spines[["top"]].set_visible(False)
    plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    _save(fig, path)


def chart_catch_rate(fail_eval: pd.DataFrame, path: Path):
    by = (
        fail_eval.groupby("component")["caught"].agg(["mean", "size"]).sort_values("mean")
    )
    fig, ax = plt.subplots(figsize=(8, 4))
    bars = ax.barh(by.index, by["mean"] * 100, color=COLOURS[2])
    for bar, n in zip(bars, by["size"]):
        ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height() / 2, f"n={n}",
                va="center", fontsize=8)
    ax.set_xlim(0, 110)
    ax.set_xlabel("Breakdowns flagged in advance (%)")
    ax.set_title("Early warning catch rate by component")
    ax.spines[["top", "right"]].set_visible(False)
    _save(fig, path)


def chart_example(scored: pd.DataFrame, fail_eval: pd.DataFrame, path: Path):
    """Show one caught failure: the sensor drifting and the alert firing."""
    caught = fail_eval[fail_eval["caught"]].sort_values("lead_hours", ascending=False)
    row = caught.iloc[len(caught) // 3]
    sensor = row["alert_sensor"]
    win = scored[
        (scored["machine_id"] == row["machine_id"])
        & (scored["ts"] >= row["failed_at"] - pd.Timedelta(days=10))
        & (scored["ts"] <= row["failed_at"])
    ]
    alert_at = row["failed_at"] - pd.Timedelta(hours=row["lead_hours"])
    fig, ax = plt.subplots(figsize=(8, 3.8))
    ax.plot(win["ts"], win[sensor], color=COLOURS[0], lw=0.9)
    ax.axvline(alert_at, color=COLOURS[1], ls="--", label=f"Alert ({row['lead_hours']:.0f} h before)")
    ax.axvline(row["failed_at"], color="black", lw=1.5, label=f"Breakdown: {row['component']}")
    ax.set_title(f"Machine {row['machine_id']}: {sensor} in the 10 days before a breakdown")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    _save(fig, path)
    return pd.DataFrame({
        "ts": win["ts"].dt.strftime("%Y-%m-%d %H:%M"),
        "machine_id": row["machine_id"],
        "sensor": sensor,
        "value": win[sensor].round(2),
        "drift_score": win[f"z_{sensor}"].round(2),
        "alert_at": alert_at.strftime("%Y-%m-%d %H:%M"),
        "failed_at": row["failed_at"].strftime("%Y-%m-%d %H:%M"),
        "component": row["component"],
        "lead_hours": row["lead_hours"],
    })


def _img(path: Path) -> str:
    data = base64.b64encode(path.read_bytes()).decode()
    return f'<img src="data:image/png;base64,{data}" style="max-width:100%">'


def write_html(path: Path, findings: dict, tables: dict[str, pd.DataFrame], figures: list[Path]):
    style = (
        "body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;"
        "color:#222}table{border-collapse:collapse;font-size:13px;margin:1rem 0}"
        "td,th{border:1px solid #ddd;padding:4px 8px;text-align:right}th{background:#f4f4f4}"
        "td:first-child,th:first-child{text-align:left}"
    )
    parts = [f"<html><head><meta charset='utf-8'><title>Fleet remote monitoring report</title>"
             f"<style>{style}</style></head><body>",
             "<h1>Fleet remote monitoring report</h1>",
             "<p>40 machines across 4 sites, 1 July to 30 September 2026. Synthetic data.</p>",
             "<h2>Key findings</h2><ul>"]
    parts += [f"<li>{line}</li>" for line in findings["headlines"]]
    parts.append("</ul>")
    for fig in figures:
        parts.append(_img(fig))
    for title, df in tables.items():
        parts.append(f"<h2>{title}</h2>")
        parts.append(df.to_html(index=False, float_format=lambda x: f"{x:,.3f}"))
    parts.append("</body></html>")
    path.write_text("\n".join(parts))


def run(data_dir: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(exist_ok=True)

    tables = db.load_tables(data_dir)
    con = db.connect(tables)
    machine_kpis = db.run_sql(con, "01_machine_kpis.sql")
    site_type = db.run_sql(con, "02_site_type_kpis.sql")
    pareto = db.run_sql(con, "03_failure_pareto.sql")
    monthly = db.run_sql(con, "04_monthly_trend.sql")

    raw = tables["telemetry"]
    clean = cleaning.clean(raw)
    quality = cleaning.quality_report(raw, clean)

    cfg = early_warning.RuleConfig()
    scored = early_warning.score_fleet(clean, cfg)
    alerts = early_warning.alert_episodes(scored, cfg)
    fail_eval, alert_eval = early_warning.evaluate(alerts, tables["failures"], cfg)
    ew = early_warning.summarise(fail_eval, alert_eval)

    fail_eval["downtime_hours"] = (
        fail_eval["restored_at"] - fail_eval["failed_at"]
    ) / pd.Timedelta(hours=1)
    warned_12h = fail_eval["lead_hours"] >= 12
    share_hours_warned = fail_eval.loc[warned_12h, "downtime_hours"].sum() / fail_eval["downtime_hours"].sum()
    silent = fail_eval[fail_eval["component"].isin(["Electrical", "Tyres"])]

    site_avail = (
        site_type.assign(down=lambda d: 1 - d["availability"])
        .groupby("site")
        .apply(lambda g: 1 - (g["down"] * g["machines"]).sum() / g["machines"].sum(),
               include_groups=False)
        .sort_values()
    )
    fleet_avail = 1 - machine_kpis["down_hours"].sum() / (
        len(raw) - (raw["state"] == "planned_service").sum()
    )
    worst = machine_kpis.iloc[0]
    by_site = machine_kpis.groupby("site").agg(
        failures=("failures", "sum"), running=("running_hours", "sum"),
        cost=("repair_cost_zar", "sum"))
    by_site["fail_per_1000h"] = by_site["failures"] / by_site["running"] * 1000
    top2_share = float(pareto["cumulative_share"].iloc[1])
    is_ug = machine_kpis["site"].str.startswith("Underground")
    mttr_underground = machine_kpis.loc[is_ug, "down_hours"].sum() / machine_kpis.loc[is_ug, "failures"].sum()
    mttr_pit = machine_kpis.loc[~is_ug, "down_hours"].sum() / machine_kpis.loc[~is_ug, "failures"].sum()

    headlines = [
        f"Fleet availability was {fleet_avail:.1%}. {site_avail.index[0]} was lowest at "
        f"{site_avail.iloc[0]:.1%}, against {site_avail.iloc[-1]:.1%} at {site_avail.index[-1]}.",
        f"{by_site['fail_per_1000h'].idxmax()} broke down {by_site['fail_per_1000h'].max():.1f} times per "
        f"1,000 running hours, against a fleet average of "
        f"{by_site['failures'].sum() / by_site['running'].sum() * 1000:.1f}, and underground repairs "
        f"took {mttr_underground:.0f} hours on average against {mttr_pit:.0f} hours in the open pits.",
        f"{pareto['component'].iloc[0]} and {pareto['component'].iloc[1]} caused {top2_share:.0%} of all "
        f"breakdown hours. Drivetrain failures are fewer but take the longest to fix.",
        f"The early warning rule flagged {ew['failures_caught']} of {ew['failures']} breakdowns "
        f"({ew['catch_rate']:.0%}) in advance, with a median warning of {ew['median_lead_hours']:.0f} hours.",
        f"{ew['true_alerts']} of {ew['alerts']} alerts ({ew['precision']:.0%}) were followed by a breakdown "
        f"within 5 days, so most calls to site would be worth making.",
        f"Breakdowns with at least 12 hours of warning account for {share_hours_warned:.0%} of breakdown hours: "
        f"the downtime a planned repair could shorten.",
        f"Electrical and tyre failures give no sensor warning: only {int(silent['caught'].sum())} of "
        f"{len(silent)} were flagged, and those by chance. They need inspections, not telemetry rules.",
        f"Machine {worst['machine_id']} ({worst['machine_type']}, {worst['site']}) had the lowest "
        f"availability at {worst['availability']:.1%}.",
    ]

    findings = {
        "fleet_availability": round(float(fleet_avail), 4),
        "site_availability": {k: round(float(v), 4) for k, v in site_avail.items()},
        "failures_per_1000h_by_site": {k: round(float(v), 2) for k, v in by_site["fail_per_1000h"].items()},
        "failures_per_1000h_fleet": round(float(by_site["failures"].sum() / by_site["running"].sum() * 1000), 2),
        "early_warning": ew,
        "share_of_breakdown_hours_with_12h_warning": round(float(share_hours_warned), 4),
        "headlines": headlines,
    }

    figures = [fig_dir / n for n in
               ["availability_by_site.png", "downtime_pareto.png", "catch_rate.png", "example_alert.png"]]
    chart_availability(site_type, figures[0])
    chart_pareto(pareto, figures[1])
    chart_catch_rate(fail_eval, figures[2])
    example = chart_example(scored, fail_eval, figures[3])

    catch_by_component = (
        fail_eval.groupby("component")
        .agg(breakdowns=("caught", "size"), caught=("caught", "sum"),
             median_lead_hours=("lead_hours", "median"))
        .reset_index()
    )
    out_tables = {
        "KPIs by site and machine type": site_type,
        "Downtime by component": pareto,
        "Early warning by component": catch_by_component,
        "Monthly trend": monthly,
        "Data quality": quality,
        "Ten machines with the lowest availability": machine_kpis.head(10),
    }
    write_html(out_dir / "report.html", findings, out_tables, figures)
    for name, df in out_tables.items():
        df.to_csv(out_dir / (name.lower().replace(" ", "_") + ".csv"), index=False)
    alerts.to_csv(out_dir / "alerts.csv", index=False)
    example.to_csv(out_dir / "example_alert.csv", index=False)
    (out_dir / "findings.json").write_text(json.dumps(findings, indent=2))
    dashboard.build(out_dir, out_dir.parent / "docs")
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=ROOT / "data", type=Path)
    parser.add_argument("--out", default=ROOT / "reports", type=Path)
    args = parser.parse_args(argv)
    findings = run(args.data, args.out)
    for line in findings["headlines"]:
        print("-", line)


if __name__ == "__main__":
    main()
