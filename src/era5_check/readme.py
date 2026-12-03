"""README.md from README.template.md and the tables in results/: every result figure of the README is written by code.

Placeholders in the template:

    {{name|kind}}   a value of ``figures(results_dir)``; kind: f0-f2 (decimals), sf1 (signed), int (thousands
                    separated), p0, p1 (" %"), ap1 (absolute, " %"), sp0, sp1 (signed " %"), pp1 (" pp"),
                    pv (p-value), text
    {{table:name}}  a Markdown table built by one of the ``table_*`` functions

Values in results/ are already in percent where the column says ``_pct``. The test suite checks that README.md is
the rendering of the template with the committed results/.

Usage:
    python -m era5_check readme            # write README.md
    python -m era5_check readme --check    # exit 1 if README.md is not what the template renders to
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from era5_check import energy
from era5_check.pipeline import (
    ELASTICITY_MIN_ERROR_PCT,
    NIGHT_COVERAGE_MIN,
    PV_RATIO_MIN_ERROR_PCT,
    SUMMIT,
    TABLES,
    mcp_station_errors,
    wind_sample,
)

PLACEHOLDER = re.compile(r"\{\{\s*([\w:]+)\s*(?:\|\s*(\w+)\s*)?\}\}")
NIGHT_UTC, MIDDAY_UTC = (19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5), (10, 11, 12, 13, 14)
SHAPE_EXCESS_PP = 5.0     # station energy error this far above the pure-scaling curve: a shape error
SMALL_SPEED_BIAS_PCT = 5.0
METHOD_LABEL = {"raw": "raw ERA5", "ratio": "mean scaling", "linear": "linear regression",
                "variance": "variance ratio", "matrix": "matrix method"}


def _signed(text: str) -> str:
    """'+0 %' / '-0.0 %' -> '0 %' / '0.0 %': a rounded zero has no sign."""
    digits = re.sub(r"[^0-9]", "", text)
    return text[1:] if text[0] in "+-" and not digits.strip("0") else text


def fmt(v, kind: str | None) -> str:
    if kind in (None, "text"):
        return str(v)
    if kind in ("f0", "f1", "f2"):
        return f"{v:.{kind[1]}f}"
    if kind == "sf1":
        return _signed(f"{v:+.1f}")
    if kind == "ap1":
        return f"{abs(v):.1f} %"
    if kind == "pv":
        return "p < 0.001" if v < 0.001 else f"p = {v:.3f}" if v < 0.01 else f"p = {v:.2f}"
    if kind == "int":
        return f"{v:,.0f}"
    if kind in ("p0", "p1"):
        return f"{v:.{kind[1]}f} %"
    if kind in ("sp0", "sp1"):
        return _signed(f"{v:+.{kind[2]}f} %")
    if kind == "pp1":
        return f"{v:.1f} pp"
    raise ValueError(f"unknown format {kind!r}")


def _names(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def load(results_dir: Path) -> tuple[dict[str, pd.DataFrame], dict]:
    tables = {n: pd.read_csv(results_dir / f"{n}.csv") for n in TABLES if (results_dir / f"{n}.csv").exists()}
    tables["mcp_summary"] = pd.read_csv(results_dir / "mcp_summary.csv")
    summary = json.loads((results_dir / "summary.json").read_text(encoding="utf-8"))
    return tables, summary


def figures(results_dir: Path) -> dict:
    t, s = load(results_dir)
    e_all = t["energy"]
    e = e_all[e_all["model"] == "era5"].set_index("code")
    name = e["name"]
    m5 = s["per_model"]["era5"]
    f: dict = {}
    # wind sample and spread
    low = wind_sample(e.reset_index()).set_index("code")
    f["wind_stations"] = m5["wind_stations"]
    f["day_only"] = _names(name[c] for c in m5["wind_excluded_day_only"])
    f["night_coverage_min"] = f"{100 * NIGHT_COVERAGE_MIN:.0f} %"
    for key in ("wind_bias_median_pct", "wind_bias_q25_pct", "wind_bias_q75_pct", "wind_bias_min_pct",
                "wind_bias_max_pct", "wind_abs_bias_median_pct", "wind_bias_flat_min_pct", "wind_bias_flat_max_pct",
                "wind_r2_median", "wind_energy_abs_error_median_pct", "ghi_bias_median_pct", "ghi_abs_bias_median_pct",
                "ghi_bias_min_pct", "ghi_bias_max_pct", "ghi_hourly_r2_median", "ghi_daily_r2_median",
                "pv_abs_error_median_pct", "pv_ghi_ratio_median", "pv_error_max_pct", "elasticity_median",
                "elasticity_stations", "wind_annual_range_median_pp"):
        f[key] = m5[key]
    f["wind_bias_ci_lo"], f["wind_bias_ci_hi"] = m5["wind_bias_median_ci_pct"]
    f["ghi_bias_ci_lo"], f["ghi_bias_ci_hi"] = m5["ghi_bias_median_ci_pct"]
    f["summit_1"], f["summit_2"] = m5["wind_bias_summits_pct"]
    summits = e[e["terrain"] == SUMMIT]
    f["summit_names"] = _names(summits["name"])
    f["wind_min_name"] = name[low["wind_speed_error_pct"].idxmin()]
    f["wind_max_name"] = name[low["wind_speed_error_pct"].idxmax()]
    f["rho_elev"], f["p_elev"] = m5["spearman_elev_m"]["rho"], m5["spearman_elev_m"]["p"]
    f["rho_sea"], f["p_sea"] = m5["spearman_sea_km"]["rho"], m5["spearman_sea_km"]["p"]
    rng = pd.DataFrame(m5["wind_annual_range"], index=["lo", "hi"]).T
    rng.index = rng.index.astype(int)
    rng["width"] = rng["hi"] - rng["lo"]
    top = rng.sort_values("width", ascending=False).head(3)
    f["annual_examples"] = ", ".join(f"{name[c]} {fmt(r['lo'], 'sp0')} to {fmt(r['hi'], 'sp0')}"
                                     for c, r in top.iterrows())
    f["elasticity_min_error"] = f"{ELASTICITY_MIN_ERROR_PCT:.0f} %"
    f["pv_ratio_min_error"] = f"{PV_RATIO_MIN_ERROR_PCT:.0f} %"
    f["illustration_speed"] = s["illustration_speed_error_pct"]
    f["illustration_energy"] = s["illustration_energy_error_pct"]
    # daily and seasonal cycle
    cyc = t["cycle"][t["cycle"]["model"] == "era5"]
    w = cyc[(cyc["sample"] == "wind") & cyc["code"].isin(low.index[low["terrain"] == "lowland"])]
    f["lowland_night_bias"] = w[w["hour_utc"].isin(NIGHT_UTC)].groupby("code")["bias"].mean().mean()
    f["lowland_midday_bias"] = w[w["hour_utc"].isin(MIDDAY_UTC)].groupby("code")["bias"].mean().mean()
    g = cyc[cyc["sample"] == "ghi_hourly"].pivot(index="hour_utc", columns="code", values="bias")
    med = g[g.notna().sum(axis=1) >= 10].median(axis=1)
    f["ghi_hour_max"], f["ghi_hour_min"] = med.max(), med.min()
    sea = t["season"][(t["season"]["model"] == "era5") & (t["season"]["sample"] == "ghi_daily")]
    month = sea.groupby("month")["rel_bias_pct"].median()
    f["ghi_jan"], f["ghi_feb"], f["ghi_dec"] = month[1], month[2], month[12]
    f["ghi_summer"] = sea[sea["month"].isin([6, 7, 8])].groupby("code")["rel_bias_pct"].mean().median()
    top_ghi = e.sort_values("ghi_error_pct", ascending=False).head(3)
    f["ghi_top"] = _names(f"{r['name']} ({fmt(r['ghi_error_pct'], 'sp1')})" for _, r in top_ghi.iterrows())
    pv_max = e.loc[e["pv_error_pct"].idxmax()]
    f["pv_max_name"], f["pv_max_ghi"] = pv_max["name"], pv_max["ghi_error_pct"]
    # timing
    tm = t["timing"][t["timing"]["model"] == "era5"]
    best = tm.loc[tm.groupby("code")["r"].idxmax(), "shift_min"]
    f["timing_mode"] = int(best.mode().iloc[0])
    f["timing_mode_n"] = int((best == best.mode().iloc[0]).sum())
    f["timing_stations"] = int(best.size)
    # shape errors: energy error far above what the same speed error does on a Weibull k = 2 site
    curve = 100 * energy.scaling_energy_error(low["wind_speed_error_pct"].to_numpy() / 100)
    excess = low["wind_energy_error_pct"] - curve
    shape = low[excess > SHAPE_EXCESS_PP]
    f["shape_names"] = _names(shape["name"])
    f["shape_k_model"] = f"{shape['weibull_k_model'].min():.1f}-{shape['weibull_k_model'].max():.1f}"
    f["shape_k_obs"] = f"{shape['weibull_k_obs'].min():.1f}-{shape['weibull_k_obs'].max():.1f}"
    f["shape_excess_pp"] = f"{SHAPE_EXCESS_PP:.0f} pp"
    small = low[low["wind_speed_error_pct"].abs() < SMALL_SPEED_BIAS_PCT]
    ex = small.loc[small["wind_energy_error_pct"].abs().idxmax()]
    f["shape_example"], f["shape_example_speed"], f["shape_example_energy"] = (
        ex["name"], ex["wind_speed_error_pct"], ex["wind_energy_error_pct"])
    # MCP
    ms = t["mcp_summary"].set_index(["scheme", "method"])
    for scheme, tag in (("leave_one_year_out", "loyo"), ("one_year_campaign", "camp")):
        for method in METHOD_LABEL:
            f[f"{tag}_{method}"] = ms.loc[(scheme, method), "abs_energy_error_pct"]
    vr, rt, rr = s["mcp_matrix_vs_variance"], s["mcp_matrix_vs_ratio"], s["mcp_ratio_vs_raw"]
    for tag, d in (("vr", vr), ("rt", rt), ("rr", rr)):
        for k in ("gain_pp", "gain_lo_pp", "gain_hi_pp", "gain_no_summit_pp", "gain_no_summit_lo_pp",
                  "gain_no_summit_hi_pp", "b_better", "stations"):
            f[f"{tag}_{k}"] = d[k]
        f[f"{tag}_summits"] = " and ".join(fmt(v, "pp1") for v in d["gain_summits_pp"])
    f["vr_worse_names"] = _names(name[c] for c in vr["b_worse_codes"])
    f["vr_worse_n"] = len(vr["b_worse_codes"])
    per = mcp_station_errors(t["mcp"])
    gain = (per["variance"] - per["matrix"]).sort_values(ascending=False)
    f["vr_top"] = _names(f"{name[c]} ({fmt(v, 'pp1')})" for c, v in gain.head(3).items())
    f["mcp_stations"] = int(per.shape[0])
    f["mcp_folds"] = int(ms.loc[("leave_one_year_out", "matrix"), "folds"])
    f["matrix_best_n"] = s["mcp_best_per_station"].get("matrix", 0)
    drift = s["mcp_error_vs_drift"]
    f["drift_rho"], f["drift_p"], f["drift_n"] = drift["rho"], drift["p"], drift["stations"]
    f["drift_verdict"] = ("tracks how much the station's raw bias changes from year to year" if drift["p"] < 0.05
                          else "not clearly linked to how much the station's raw bias changes from year to year")
    # CERRA
    if "cerra" in s["per_model"]:
        c = s["per_model"]["cerra"]
        for key in ("wind_bias_median_pct", "wind_abs_bias_median_pct", "wind_bias_flat_min_pct",
                    "wind_bias_flat_max_pct", "wind_r2_median", "wind_energy_abs_error_median_pct",
                    "ghi_bias_median_pct", "ghi_abs_bias_median_pct", "ghi_bias_min_pct", "ghi_bias_max_pct",
                    "ghi_hourly_r2_median", "ghi_daily_r2_median", "pv_abs_error_median_pct"):
            f[f"c_{key}"] = c[key]
        f["c_wind_ci_lo"], f["c_wind_ci_hi"] = c["wind_abs_bias_median_ci_pct"]
        f["e_wind_abs_ci_lo"], f["e_wind_abs_ci_hi"] = m5["wind_abs_bias_median_ci_pct"]
        f["c_summit_1"], f["c_summit_2"] = c["wind_bias_summits_pct"]
        f["cerra_r2_better"], f["cerra_r2_stations"] = s["cerra_r2_better"], s["cerra_r2_stations"]
        sea_c = t["season"][(t["season"]["model"] == "cerra") & (t["season"]["sample"] == "ghi_daily")]
        mc = sea_c.groupby("month")["rel_bias_pct"].median()
        f["c_ghi_jan"], f["c_ghi_dec"] = mc[1], mc[12]
        sc = t["scores"][t["scores"]["sample"] == "wind"].pivot(index="code", columns="model", values="r2")
        kw = e.index[e["name"].eq("Kasprowy Wierch")][0]
        f["kw_r2_era5"], f["kw_r2_cerra"] = sc.loc[kw, "era5"], sc.loc[kw, "cerra"]
        ec = e_all[e_all["model"] == "cerra"].set_index("code")
        f["kw_bias_era5"], f["kw_bias_cerra"] = e.loc[kw, "wind_speed_error_pct"], ec.loc[kw, "wind_speed_error_pct"]
    # Kelmarsh
    if "kelmarsh" in t:
        k = t["kelmarsh"].set_index("series")
        hub, raw100, curve_row = (k.loc["ERA5 interpolated to 78.5 m"], k.loc["ERA5 100 m as is"],
                                  k.loc["MM92 curve on the nacelle wind"])
        f["kel_hours"], f["kel_share"] = int(curve_row["n"]), 100 * curve_row["hours_share"]
        f["kel_bias"], f["kel_r2"] = hub["rel_bias_pct"], hub["r2"]
        f["kel_energy_power"], f["kel_energy_nacelle"] = hub["energy_vs_power_pct"], hub["energy_vs_nacelle_pct"]
        f["kel100_bias"], f["kel100_energy_power"] = raw100["rel_bias_pct"], raw100["energy_vs_power_pct"]
        f["kel_curve_check"] = curve_row["energy_vs_power_pct"]
        ka = t["kelmarsh_annual"]
        f["kel_annual_lo"], f["kel_annual_hi"] = ka["rel_bias_pct"].min(), ka["rel_bias_pct"].max()
        f["kel_years"] = f"{int(ka['year'].min())}-{int(ka['year'].max())}"
    return f


def table_stations(results_dir: Path) -> str:
    t, _ = load(results_dir)
    e = t["energy"][t["energy"]["model"] == "era5"].set_index("code")
    sc = t["scores"][t["scores"]["model"] == "era5"]
    w = sc[sc["sample"] == "wind"].set_index("code")
    gd = sc[sc["sample"] == "ghi_daily"].set_index("code")
    lines = [("| Station | Terrain | Elevation | To the sea | Wind: station / ERA5 mean | Wind bias | Wind R² | "
              "Wind energy error | GHI bias (annual) | GHI R² (daily) | PV yield error |"),
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in e.sort_values("sea_km").index:
        r, x = w.loc[c], e.loc[c]
        star = " *" if x["wind_night_coverage"] < NIGHT_COVERAGE_MIN else ""
        lines.append(f"| {x['name']}{star} | {x['terrain']} | {x['elev_m']:.0f} m | {x['sea_km']:.0f} km | "
                     f"{r['obs_mean']:.1f} / {r['model_mean']:.1f} m/s | {fmt(x['wind_speed_error_pct'], 'sp0')} | "
                     f"{r['r2']:.2f} | {fmt(x['wind_energy_error_pct'], 'sp0')} | {fmt(x['ghi_error_pct'], 'sp1')} | "
                     f"{gd.loc[c, 'r2']:.2f} | {fmt(x['pv_error_pct'], 'sp1')} |")
    return "\n".join(lines)


def table_mcp(results_dir: Path) -> str:
    t, _ = load(results_dir)
    ms = t["mcp_summary"].set_index(["scheme", "method"]).loc["leave_one_year_out"]
    m = t["mcp"][t["mcp"]["scheme"] == "leave_one_year_out"]
    median = m.assign(a=m["energy_error_pct"].abs()).groupby("method")["a"].median()
    best = ms["abs_energy_error_pct"].idxmin()
    lines = [("| Method (leave-one-year-out) | Mean absolute energy error | Median | Station-years within ±5 % | "
              "Mean absolute speed error | Distance to measured distribution |"), "|---|---|---|---|---|---|"]
    for method, label in METHOD_LABEL.items():
        r = ms.loc[method]
        b = "**" if method == best else ""
        lines.append(f"| {label} | {b}{fmt(r['abs_energy_error_pct'], 'p1')}{b} | {fmt(median[method], 'p1')} | "
                     f"{fmt(100 * r['share_within_5pct'], 'p0')} | {fmt(r['abs_speed_error_pct'], 'p1')} | "
                     f"{r['wasserstein_ms']:.2f} m/s |")
    return "\n".join(lines)


def table_cerra(results_dir: Path) -> str:
    t, s = load(results_dir)
    e5, c = s["per_model"]["era5"], s["per_model"]["cerra"]
    sea = t["season"][t["season"]["sample"] == "ghi_daily"].groupby(["model", "month"])["rel_bias_pct"].median()

    def both(fn):
        return f"| {fn(e5, 'era5')} | {fn(c, 'cerra')} |"

    rows = [
        ("Wind speed bias / absolute bias", lambda d, m: f"{fmt(d['wind_bias_median_pct'], 'sp1')} / "
                                                          f"{fmt(d['wind_abs_bias_median_pct'], 'p1')}"),
        ("Wind speed bias range, coast and lowland", lambda d, m: f"{fmt(d['wind_bias_flat_min_pct'], 'sp0')} to "
                                                                    f"{fmt(d['wind_bias_flat_max_pct'], 'sp0')}"),
        ("Wind speed bias, summits", lambda d, m: " / ".join(fmt(v, "sp0") for v in d["wind_bias_summits_pct"])),
        ("Hourly wind R²", lambda d, m: f"{d['wind_r2_median']:.2f}"),
        ("Absolute wind energy error", lambda d, m: fmt(d["wind_energy_abs_error_median_pct"], "p0")),
        ("GHI annual bias / absolute bias", lambda d, m: f"{fmt(d['ghi_bias_median_pct'], 'sp1')} / "
                                                         f"{fmt(d['ghi_abs_bias_median_pct'], 'p1')}"),
        ("GHI annual bias range", lambda d, m: f"{fmt(d['ghi_bias_min_pct'], 'sp1')} to "
                                               f"{fmt(d['ghi_bias_max_pct'], 'sp1')}"),
        ("Daily GHI bias, January / December", lambda d, m: f"{fmt(sea[(m, 1)], 'sp1')} / {fmt(sea[(m, 12)], 'sp1')}"),
        ("GHI R², hourly / daily", lambda d, m: f"{d['ghi_hourly_r2_median']:.2f} / {d['ghi_daily_r2_median']:.2f}"),
        ("Absolute PV yield error", lambda d, m: fmt(d["pv_abs_error_median_pct"], "p1")),
    ]
    head = (f"| Station median ({e5['wind_stations']} below 1,000 m with night reports for wind, "
            f"{t['energy']['code'].nunique()} for GHI) | ERA5 (0.25°) | CERRA (5.5 km) |")
    return "\n".join([head, "|---|---|---|"] + [f"| {label} " + both(fn) for label, fn in rows])


def table_kelmarsh(results_dir: Path) -> str:
    t, _ = load(results_dir)
    lines = ["| Series | Speed bias vs nacelle | Hourly R² | Energy vs measured power |", "|---|---|---|---|"]
    for _, r in t["kelmarsh"].iterrows():
        bias = "-" if not np.isfinite(r.get("rel_bias_pct", np.nan)) else fmt(r["rel_bias_pct"], "sp1")
        r2 = "-" if not np.isfinite(r.get("r2", np.nan)) else f"{r['r2']:.2f}"
        lines.append(f"| {r['series']} | {bias} | {r2} | {fmt(r['energy_vs_power_pct'], 'sp1')} |")
    return "\n".join(lines)


TABLE_BUILDERS = {"stations": table_stations, "mcp": table_mcp, "cerra": table_cerra, "kelmarsh": table_kelmarsh}


def render(results_dir: Path, template: Path) -> str:
    values = figures(results_dir)
    text = template.read_text(encoding="utf-8")

    def sub(m: re.Match) -> str:
        key, kind = m.group(1), m.group(2)
        if key.startswith("table:"):
            return TABLE_BUILDERS[key.split(":", 1)[1]](results_dir)
        if key not in values:
            raise KeyError(f"README placeholder {key!r} has no value")
        return fmt(values[key], kind)

    return PLACEHOLDER.sub(sub, text)

