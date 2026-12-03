"""End-to-end steps: fetch -> validate -> energy -> mcp -> report.

Every step reads the cache written by ``fetch`` (``data/``) and writes tables to ``results/``; ``report`` turns the
tables into PNG charts (``docs/img``) and the interactive dashboard (``docs/index.html``).

Usage:
    fetch(Path("data"))
    tables = validate(Path("data"), Path("results"))
    report(Path("data"), Path("results"), Path("docs"))
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy import stats

from era5_check import (
    dashboard,
    dataset,
    energy,
    imgw,
    kelmarsh,
    metrics,
    openmeteo,
    plots,
)
from era5_check import validate as validate_mod
from era5_check.config import END, KELMARSH, MODELS, START, YEARS
from era5_check.stations import load_stations

log = logging.getLogger(__name__)


def kelmarsh_dir() -> Path:
    """Folder with the Kelmarsh SCADA cache of wind-power-curve-kelmarsh (``processed/scada_YYYY.parquet``)."""
    default = Path(__file__).resolve().parents[3] / "wind-power-curve-kelmarsh" / "data"
    return Path(os.environ.get("KELMARSH_DATA_DIR", default))


def fetch(data_dir: Path, max_weight: float = 2000.0, refresh: bool = False, with_kelmarsh: bool = True) -> None:
    """Download IMGW station data and the reanalysis point series (``config.MODELS``) into ``data_dir``."""
    st = load_stations()
    session = requests.Session()
    session.headers["User-Agent"] = "era5-check-pl (research script)"
    for code, row in st.iterrows():
        for year in YEARS:
            imgw.fetch_synop(int(code), year, data_dir / "imgw", session)
        imgw.fetch_actinometric(row["akt_folder"], int(code), YEARS, data_dir / "imgw", session)
    om = requests.Session()
    for code, row in st.iterrows():
        for model, variables in MODELS.items():
            openmeteo.fetch_point(row["lat"], row["lon"], model, variables, START, END, data_dir / "openmeteo",
                                  key=f"s{code}", refresh=refresh, max_daily_weight=max_weight, session=om)
    if with_kelmarsh:
        k = KELMARSH
        openmeteo.fetch_point(k["lat"], k["lon"], "era5", k["variables"], k["start"], k["end"],
                              data_dir / "openmeteo", key="kelmarsh", refresh=refresh,
                              max_daily_weight=max_weight, session=om)


def timing_check(code: int, row: pd.Series, solar: pd.DataFrame, data_dir: Path,
                 shifts=range(-60, 61, 15)) -> pd.DataFrame:
    """Correlation of measured and reanalysis hourly GHI when the solar-time records are shifted by ``shifts``.

    A wrong hour convention would put the best match at +-60 min; the analysis itself always uses shift 0.
    """
    records = dataset.radiation_records(code, row["lat"], row["lon"], data_dir)
    rows = []
    for s in shifts:
        obs = dataset.load_radiation(code, row["lat"], row["lon"], data_dir, shift_min=s, records=records)
        for model in MODELS:
            ref = solar[model]
            ok = obs.notna() & ref.notna() & ((obs > 0) | (ref > 0))
            rows.append({"code": code, "model": model, "shift_min": s,
                         "r": float(np.corrcoef(obs[ok], ref[ok])[0, 1])})
    return pd.DataFrame(rows)


def validate(data_dir: Path, results_dir: Path) -> dict[str, pd.DataFrame]:
    """All station tables (CSV in ``results_dir``) and the per-station dashboard payload (``data_dir/derived``)."""
    st = load_stations()
    models = list(MODELS)
    tables: dict[str, list[pd.DataFrame]] = {}
    payload = {}
    for code, row in st.iterrows():
        code = int(code)
        wind, solar = dataset.station_frames(code, row, data_dir)
        t = validate_mod.station_tables(code, row, wind, solar, models)
        t["mcp"] = validate_mod.station_mcp(code, wind, reference="era5")
        t["timing"] = timing_check(code, row, solar, data_dir)
        for name, df in t.items():
            tables.setdefault(name, []).append(df)
        payload[code] = dashboard.station_payload(wind, solar, models)
        e = t["energy"].iloc[0]
        log.info("%s: wind bias %+.0f %% -> energy %+.0f %%, GHI %+.1f %% -> PV %+.1f %%", row["name"],
                 e["wind_speed_error_pct"], e["wind_energy_error_pct"], e["ghi_error_pct"], e["pv_error_pct"])
    out = {name: pd.concat(parts, ignore_index=True) for name, parts in tables.items()}
    meta = st.reset_index()[["code", "name", "terrain", "elev_m", "sea_km", "lat", "lon"]]
    out["scores"] = meta.merge(out["scores"], on="code")
    out["energy"] = meta.merge(out["energy"], on="code")
    k = kelmarsh_table(data_dir)
    if k is not None:
        out["kelmarsh"], out["kelmarsh_distribution"], out["kelmarsh_annual"] = k
    results_dir.mkdir(parents=True, exist_ok=True)
    for name, df in out.items():
        df.to_csv(results_dir / f"{name}.csv", index=False, float_format="%.4g")
    derived = data_dir / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    (derived / "dashboard_stations.json").write_text(json.dumps(payload, separators=(",", ":")))
    return out


def kelmarsh_table(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame] | None:
    """Hub-height scores, energy errors, speed distributions and annual bias at Kelmarsh, or None without data."""
    k = KELMARSH
    try:
        era5 = openmeteo.fetch_point(k["lat"], k["lon"], "era5", k["variables"], k["start"], k["end"],
                                     data_dir / "openmeteo", key="kelmarsh")
        pair = kelmarsh.hub_height_pairs(kelmarsh_dir(), era5)
    except (FileNotFoundError, RuntimeError) as exc:
        log.warning("Kelmarsh hub-height check skipped: %s", exc)
        return None
    cf_power = float((pair["power_kw"].clip(lower=0.0) / energy.RATED_KW).mean())
    cf_nacelle = energy.capacity_factor(pair["obs"])
    hours = pd.date_range(pd.Timestamp(k["start"], tz="UTC"), pd.Timestamp(k["end"], tz="UTC"), freq="h").size + 23
    rows = [{"series": "MM92 curve on the nacelle wind", "n": len(pair), "hours_share": len(pair) / hours,
             "cf_power": cf_power, "cf_model": cf_nacelle, "energy_vs_power_pct": 100.0 * (cf_nacelle / cf_power - 1.0),
             "energy_vs_nacelle_pct": 0.0}]
    for col, label in (("era5", "ERA5 interpolated to 78.5 m"), ("era5_100m", "ERA5 100 m as is")):
        cf_mod = energy.capacity_factor(pair[col])
        rows.append({"series": label} | metrics.scores(pair["obs"], pair[col])
                    | {"hours_share": len(pair) / hours, "cf_power": cf_power, "cf_model": cf_mod,
                       "energy_vs_power_pct": 100.0 * (cf_mod / cf_power - 1.0),
                       "energy_vs_nacelle_pct": 100.0 * (cf_mod / cf_nacelle - 1.0)})
    edges = np.arange(0.0, 26.0, 1.0)
    dist = pd.DataFrame({"speed": edges[:-1],
                         "obs": 100.0 * np.histogram(pair["obs"], edges)[0] / len(pair),
                         "era5": 100.0 * np.histogram(pair["era5"], edges)[0] / len(pair)})
    annual = metrics.grouped_scores(pair["obs"], pair["era5"], pair.index.year).rename_axis("year").reset_index()
    annual["n_turbines_mean"] = pair.groupby(pair.index.year)["n_turbines"].mean().to_numpy()
    return pd.DataFrame(rows), dist, annual


TABLES = ("scores", "cycle", "season", "annual", "energy", "wind_dist", "mcp", "timing", "kelmarsh",
          "kelmarsh_distribution", "kelmarsh_annual")
SUMMIT = "summit"
NIGHT_COVERAGE_MIN = 0.5             # stations below this reported wind in daytime only: kept out of wind summaries
ELASTICITY_MIN_ERROR_PCT = 5.0       # station elasticity only where the speed error is large enough to divide by
PV_RATIO_MIN_ERROR_PCT = 2.0
ILLUSTRATION_SPEED_ERROR = 0.10


def mcp_summary(mcp_t: pd.DataFrame) -> pd.DataFrame:
    """Per (scheme, method): mean absolute and mean signed errors over stations and folds."""
    g = mcp_t.assign(abs_energy_error_pct=mcp_t["energy_error_pct"].abs(),
                     abs_speed_error_pct=mcp_t["speed_error_pct"].abs(),
                     within_5pct=mcp_t["energy_error_pct"].abs() <= 5.0)
    return g.groupby(["scheme", "method"]).agg(
        abs_energy_error_pct=("abs_energy_error_pct", "mean"), energy_error_pct=("energy_error_pct", "mean"),
        abs_speed_error_pct=("abs_speed_error_pct", "mean"), wasserstein_ms=("wasserstein_ms", "mean"),
        rmse_ms=("rmse_ms", "mean"), share_within_5pct=("within_5pct", "mean"), folds=("code", "size"))


def mcp_station_errors(mcp_t: pd.DataFrame, scheme: str = "leave_one_year_out") -> pd.DataFrame:
    """Mean absolute energy error per station (rows) and method (columns) over the folds of one scheme."""
    m = mcp_t[mcp_t["scheme"] == scheme]
    return m.assign(a=m["energy_error_pct"].abs()).groupby(["code", "method"])["a"].mean().unstack()


def mcp_paired(mcp_t: pd.DataFrame, terrain: pd.Series, a: str, b: str,
               scheme: str = "leave_one_year_out") -> dict:
    """How much method ``b`` lowers the mean absolute energy error of method ``a`` [percentage points].

    The station is the unit: folds of one station share the station and are not independent, so the interval
    resamples stations (mean over stations of the per-station difference). Summits are reported apart.
    """
    per = mcp_station_errors(mcp_t, scheme)
    d = per[a] - per[b]
    summit = terrain.reindex(d.index).eq(SUMMIT)
    lo, hi = metrics.bootstrap_ci(d, np.mean)
    lo_ns, hi_ns = metrics.bootstrap_ci(d[~summit], np.mean)
    return {"a": a, "b": b, "a_error_pct": float(per[a].mean()), "b_error_pct": float(per[b].mean()),
            "gain_pp": float(d.mean()), "gain_lo_pp": lo, "gain_hi_pp": hi,
            "gain_no_summit_pp": float(d[~summit].mean()), "gain_no_summit_lo_pp": lo_ns,
            "gain_no_summit_hi_pp": hi_ns, "gain_summits_pp": [float(v) for v in d[summit]],
            "b_better": int((d > 0).sum()), "stations": len(d),
            "b_worse_codes": [int(c) for c in d[d < 0].sort_values().index]}


def wind_sample(e: pd.DataFrame) -> pd.DataFrame:
    """Stations for wind summaries: below the summits and with day and night reports."""
    return e[(e["terrain"] != SUMMIT) & (e["wind_night_coverage"] >= NIGHT_COVERAGE_MIN)]


def model_summary(tables: dict[str, pd.DataFrame], model: str) -> dict:
    """Station-level medians (with 95 % station-bootstrap intervals), spreads and ranges of one reanalysis."""
    e = tables["energy"][tables["energy"]["model"] == model]
    sc = tables["scores"][tables["scores"]["model"] == model].set_index(["code", "sample"])
    low = wind_sample(e)
    flat = low[low["terrain"].isin(["coast", "lowland"])]
    summit = e[e["terrain"] == SUMMIT]

    def r2(sample, codes):
        return float(sc.xs(sample, level="sample").loc[codes, "r2"].median())

    bias, ghi = low["wind_speed_error_pct"], e["ghi_error_pct"]
    big = low[low["wind_speed_error_pct"].abs() >= ELASTICITY_MIN_ERROR_PCT]
    ratio = (e["pv_error_pct"] / e["ghi_error_pct"])[e["ghi_error_pct"].abs() > PV_RATIO_MIN_ERROR_PCT]
    day_only = e[(e["wind_night_coverage"] < NIGHT_COVERAGE_MIN) & (e["terrain"] != SUMMIT)]
    out = {
        "wind_stations": len(low), "wind_codes": [int(c) for c in low["code"]],
        "wind_excluded_day_only": [int(c) for c in day_only["code"]],
        "wind_bias_median_pct": float(bias.median()),
        "wind_bias_median_ci_pct": list(metrics.bootstrap_ci(bias)),
        "wind_bias_q25_pct": float(bias.quantile(0.25)), "wind_bias_q75_pct": float(bias.quantile(0.75)),
        "wind_bias_min_pct": float(bias.min()), "wind_bias_max_pct": float(bias.max()),
        "wind_abs_bias_median_pct": float(bias.abs().median()),
        "wind_abs_bias_median_ci_pct": list(metrics.bootstrap_ci(bias.abs())),
        "wind_bias_flat_min_pct": float(flat["wind_speed_error_pct"].min()),
        "wind_bias_flat_max_pct": float(flat["wind_speed_error_pct"].max()),
        "wind_bias_summits_pct": [float(v) for v in summit["wind_speed_error_pct"]],
        "wind_r2_median": r2("wind", low["code"].tolist()),
        "wind_energy_abs_error_median_pct": float(low["wind_energy_error_pct"].abs().median()),
        "elasticity_median": float(big["wind_elasticity"].median()), "elasticity_stations": len(big),
        "ghi_bias_median_pct": float(ghi.median()), "ghi_bias_median_ci_pct": list(metrics.bootstrap_ci(ghi)),
        "ghi_abs_bias_median_pct": float(ghi.abs().median()),
        "ghi_bias_min_pct": float(ghi.min()), "ghi_bias_max_pct": float(ghi.max()),
        "ghi_hourly_r2_median": r2("ghi_hourly", e["code"].tolist()),
        "ghi_daily_r2_median": r2("ghi_daily", e["code"].tolist()),
        "pv_abs_error_median_pct": float(e["pv_error_pct"].abs().median()),
        "pv_ghi_ratio_median": float(ratio.median()), "pv_error_max_pct": float(e["pv_error_pct"].max()),
    }
    for col in ("elev_m", "sea_km"):
        rho, p = stats.spearmanr(low[col], low["wind_speed_error_pct"])
        out[f"spearman_{col}"] = {"rho": float(rho), "p": float(p)}
    if "annual" in tables:
        a = tables["annual"]
        a = a[(a["model"] == model) & (a["sample"] == "wind") & a["code"].isin(low["code"])]
        spread = a.groupby("code")["rel_bias_pct"].agg(["min", "max"])
        out["wind_annual_range_median_pp"] = float((spread["max"] - spread["min"]).median())
        out["wind_annual_range"] = {int(c): [float(r["min"]), float(r["max"])] for c, r in spread.iterrows()}
    return out


def headline(tables: dict[str, pd.DataFrame], mcp_s: pd.DataFrame) -> dict:
    models = [m for m in MODELS if (tables["energy"]["model"] == m).any()]
    per_model = {m: model_summary(tables, m) for m in models}
    e5 = per_model["era5"]
    loyo = mcp_s.loc["leave_one_year_out"].drop(index="raw")
    best = loyo["abs_energy_error_pct"].idxmin()
    label = {"ratio": "Mean scaling", "linear": "Linear regression", "variance": "Variance ratio",
             "matrix": "Matrix method"}
    terrain = tables["energy"].drop_duplicates("code").set_index("code")["terrain"]
    per_station = mcp_station_errors(tables["mcp"])

    def pct(v):
        return f"{v:+.0f} %"

    out = {
        "wind_bias_range": f"{pct(e5['wind_bias_flat_min_pct'])} to {pct(e5['wind_bias_flat_max_pct'])}",
        "summit_bias": " / ".join(pct(v) for v in e5["wind_bias_summits_pct"]),
        "ghi_bias_median": f"{e5['ghi_bias_median_pct']:+.1f} %",
        "ghi_bias_range": f"{e5['ghi_bias_min_pct']:+.1f} to {e5['ghi_bias_max_pct']:+.1f} %",
        "best_mcp": label[best], "best_mcp_error": f"{loyo.loc[best, 'abs_energy_error_pct']:.1f} %",
        "mcp_ratio_error": f"{loyo.loc['ratio', 'abs_energy_error_pct']:.1f} %",
        "mcp_raw_error": f"{mcp_s.loc[('leave_one_year_out', 'raw'), 'abs_energy_error_pct']:.1f} %",
        "default_station": 250, "models": models, "per_model": per_model,
        "illustration_energy_error_pct": 100.0 * float(energy.scaling_energy_error(ILLUSTRATION_SPEED_ERROR)[0]),
        "illustration_speed_error_pct": 100.0 * ILLUSTRATION_SPEED_ERROR,
        "mcp_best_method": best,
        "mcp_matrix_vs_variance": mcp_paired(tables["mcp"], terrain, "variance", "matrix"),
        "mcp_matrix_vs_ratio": mcp_paired(tables["mcp"], terrain, "ratio", "matrix"),
        "mcp_ratio_vs_raw": mcp_paired(tables["mcp"], terrain, "raw", "ratio"),
        "mcp_best_per_station": {m: int(n) for m, n in
                                 per_station.drop(columns="raw").idxmin(axis=1).value_counts().items()},
    }
    if "wind_annual_range" in e5:
        drift = pd.Series({c: hi - lo for c, (lo, hi) in e5["wind_annual_range"].items()})
        rho, p = stats.spearmanr(drift, per_station.loc[drift.index, best])
        out["mcp_error_vs_drift"] = {"rho": float(rho), "p": float(p), "stations": len(drift)}
    if "cerra" in per_model:
        c = per_model["cerra"]
        sc = tables["scores"][tables["scores"]["sample"] == "wind"].pivot(index="code", columns="model", values="r2")
        out["cerra_r2_better"] = int((sc["cerra"] > sc["era5"]).sum())
        out["cerra_r2_stations"] = len(sc)
        out["cerra_tile"] = f"{c['wind_abs_bias_median_pct']:.0f} % / {c['ghi_abs_bias_median_pct']:.1f} %"
        out["cerra_tile_ref"] = f"{e5['wind_abs_bias_median_pct']:.0f} % / {e5['ghi_abs_bias_median_pct']:.1f} %"
    return out


def report(data_dir: Path, results_dir: Path, docs_dir: Path) -> dict:
    """PNG charts, dashboard and ``results/summary.json`` from the validation tables."""
    tables = {n: pd.read_csv(results_dir / f"{n}.csv") for n in TABLES if (results_dir / f"{n}.csv").exists()}
    payloads = json.loads((data_dir / "derived" / "dashboard_stations.json").read_text())
    mcp_s = mcp_summary(tables["mcp"])
    mcp_s.reset_index().to_csv(results_dir / "mcp_summary.csv", index=False, float_format="%.4g")
    summary = headline(tables, mcp_s)
    e = tables["energy"][tables["energy"]["model"] == "era5"]
    img = docs_dir / "img"
    plots.bias_map(e, img / "bias_map.png")
    plots.bias_vs_terrain(e, img / "bias_terrain.png")
    plots.daily_cycle(tables["cycle"], tables["season"], e, img / "daily_cycle.png")
    plots.energy_impact(e, img / "energy_impact.png")
    per_station = mcp_station_errors(tables["mcp"]).join(
        e.set_index("code")[["name", "terrain"]])
    plots.mcp_summary(mcp_s, per_station, summary["mcp_matrix_vs_variance"], img / "mcp.png")
    plots.example_station(payloads["250"], "Toruń", img / "example_torun.png")
    if len(summary["models"]) > 1:
        plots.model_comparison(tables, summary["models"], img / "era5_vs_cerra.png")
    if "kelmarsh" in tables:
        plots.kelmarsh_figure(tables["kelmarsh_distribution"], tables["kelmarsh"], img / "kelmarsh.png")
    dashboard.write_dashboard(tables, payloads, summary, docs_dir / "index.html")
    (results_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary
