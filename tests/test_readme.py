from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from era5_check import metrics, pipeline, readme

ROOT = Path(__file__).resolve().parents[1]


def test_readme_is_the_rendering_of_the_template():
    # every result figure of the README comes from results/; regenerate with `python -m era5_check readme`
    rendered = readme.render(ROOT / "results", ROOT / "README.template.md")
    assert (ROOT / "README.md").read_text(encoding="utf-8") == rendered
    assert "{{" not in rendered


def test_fmt():
    assert readme.fmt(8.46, "sp0") == "+8 %"
    assert readme.fmt(-0.02, "sp1") == "0.0 %"
    assert readme.fmt(-0.4, "sp0") == "0 %"
    assert readme.fmt(3.351, "p1") == "3.4 %"
    assert readme.fmt(1.77, "pp1") == "1.8 pp"
    assert readme.fmt(48435, "int") == "48,435"
    assert readme.fmt(-0.03, "sf1") == "0.0" and readme.fmt(0.64, "sf1") == "+0.6"
    assert readme.fmt(-1.6, "ap1") == "1.6 %"
    assert readme.fmt(0.0004, "pv") == "p < 0.001" and readme.fmt(0.4567, "pv") == "p = 0.46"


def test_bootstrap_ci_brackets_the_statistic():
    rng = np.random.default_rng(1)
    v = rng.normal(5.0, 2.0, 40)
    lo, hi = metrics.bootstrap_ci(v, np.mean)
    assert lo < v.mean() < hi
    assert hi - lo == pytest.approx(2 * 1.96 * 2.0 / np.sqrt(40), rel=0.3)
    assert metrics.bootstrap_ci(v, np.mean) == (lo, hi)                    # fixed seed: reproducible


def test_mcp_paired_station_is_the_unit():
    rows = []
    for code, gain in ((1, 2.0), (2, 1.0), (3, -1.0), (4, 6.0)):
        for year in range(6):
            rows += [{"code": code, "scheme": "leave_one_year_out", "method": "variance", "energy_error_pct": 10.0},
                     {"code": code, "scheme": "leave_one_year_out", "method": "matrix",
                      "energy_error_pct": -(10.0 - gain)}]
    terrain = pd.Series({1: "lowland", 2: "lowland", 3: "upland", 4: "summit"})
    d = pipeline.mcp_paired(pd.DataFrame(rows), terrain, "variance", "matrix")
    assert d["gain_pp"] == pytest.approx(2.0)
    assert d["gain_no_summit_pp"] == pytest.approx(2.0 / 3.0)
    assert d["gain_summits_pp"] == [6.0]
    assert d["b_better"] == 3 and d["b_worse_codes"] == [3]
    assert d["gain_lo_pp"] <= d["gain_pp"] <= d["gain_hi_pp"]
