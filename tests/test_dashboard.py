import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from fleet_monitoring import dashboard, svgkit

REPORTS = Path(__file__).resolve().parents[1] / "reports"


def test_dashboard_builds_valid_svg_and_html(tmp_path):
    dashboard.build(REPORTS, tmp_path)
    svg = (tmp_path / "dashboard.svg").read_text(encoding="utf-8")
    root = ET.fromstring(svg)  # raises if the SVG is not well-formed XML
    assert root.tag.endswith("svg")
    assert not re.search(r"\bnan\b", svg, re.IGNORECASE)  # no missing values printed
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "<svg" in page and "<table>" in page


def test_dashboard_headline_matches_findings(tmp_path):
    findings = json.loads((REPORTS / "findings.json").read_text())
    dash = dashboard.build_dashboard(REPORTS)
    assert dash.hero_value == f"{round(findings['early_warning']['catch_rate'] * 100):.0f}%"
    assert dash.kpis[0][1] == "93.9%"


def test_nice_ticks_cover_the_range():
    ticks = svgkit.nice_ticks(0, 17, 4)
    assert ticks[0] == 0 and ticks[-1] >= 15
    assert all(b > a for a, b in zip(ticks, ticks[1:]))
