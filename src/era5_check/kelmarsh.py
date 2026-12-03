"""Optional hub-height check: ERA5 wind at 78.5 m against the Kelmarsh wind farm (UK).

Measured, per 10-minute record of the four 78.5 m hub turbines:
    wind speed   nacelle anemometers, mean of the two sensors where both exist (the SCADA "Wind speed" signal
                 changes definition in April 2018, see wind-power-curve-kelmarsh); no nacelle transfer function
                 is available, so the reading is the wind behind the rotor
    power        active power [kW]
A record counts only in normal operation: no stop in the turbine's status log, no downtime in the operator's loss
allocation, no power-reduction event, rotor turning above 4 m/s, blades not pitched out below rated wind, and the
two anemometers agreeing. A turbine counts in an hour when at least ``MIN_RECORDS`` of the six records around the
full hour are normal and the farm-mean wind direction of that hour lies in the turbine's undisturbed sector:
neighbours within 20 rotor diameters disturb a sector of width 1.3 arctan(2.5 D/L + 0.15) + 10 degrees centred on
their bearing (IEC 61400-12-1, Annex A). The hourly value is the mean of the counting turbines, so each hour is
measured by turbines in the free stream of the farm.

Model: ERA5 10 m and 100 m wind interpolated to the hub with the hourly power-law exponent
alpha = ln(v100 / v10) / ln(10), clipped to [0, 0.45].

Energy is checked against the measured power, not only against the nacelle wind: the MM92 curve was itself built
from nacelle wind speeds, so curve(nacelle wind) vs measured power shows how far the curve explains the turbines,
and curve(ERA5) vs measured power is what an analyst would get from the reanalysis.

Data: the Parquet cache of https://github.com/kwwaleszczynski-del/wind-power-curve-kelmarsh
(``processed/scada_YYYY.parquet``, ``processed/status_YYYY.parquet``), pointed to by ``KELMARSH_DATA_DIR``;
source: Plumley C., Takeuchi R., Kelmarsh wind farm data, doi:10.5281/zenodo.16807551, CC BY 4.0.

Usage:
    pair = hub_height_pairs(Path(os.environ["KELMARSH_DATA_DIR"]), era5_frame)  # obs, power_kw, era5 [m/s]
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from era5_check.config import KELMARSH

SHEAR_CLIP = (0.0, 0.45)
FREE_RANGE_D = 20.0          # IEC 61400-12-1 Annex A: neighbours closer than this many rotor diameters disturb
MIN_RECORDS = 5              # normal 10-minute records of a turbine needed for its hourly mean
STOP_RPM, STOP_WS = 1.0, 4.0
PITCHED_DEG, PITCHED_WS = (10.0, (4.0, 11.0))  # pitch above 10 deg between 4 and 11 m/s: feathered or derated
DERATE_PATTERN = r"P red|externally reduced|[Rr]educed power|[Pp]ower reduction|[Pp]ower limit"
STEP = pd.Timedelta("10min")
COLUMNS = ["ws", "ws1", "ws2", "wind_dir", "power_kw", "rotor_rpm", "pitch", "gb_lost_downtime_kwh"]


def bearing_distance(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    """Distance [m] and bearing [deg from north] from point a to point b (lat, lon), local flat projection."""
    dx = (b[1] - a[1]) * np.cos(np.radians(a[0])) * 111_320.0
    dy = (b[0] - a[0]) * 110_540.0
    return float(np.hypot(dx, dy)), float(np.degrees(np.arctan2(dx, dy)) % 360.0)


def disturbed_sectors(layout: dict[int, tuple[float, float]], rotor_m: float) -> dict[int, list[tuple[float, float]]]:
    """Per turbine, the (centre, width) [deg] of each sector disturbed by a neighbour (IEC 61400-12-1 Annex A)."""
    out = {}
    for t, pos in layout.items():
        out[t] = []
        for n, other in layout.items():
            if n == t:
                continue
            dist, bearing = bearing_distance(pos, other)
            if dist < FREE_RANGE_D * rotor_m:
                width = 1.3 * np.degrees(np.arctan(2.5 * rotor_m / dist + 0.15)) + 10.0
                out[t].append((bearing, width))
    return out


def is_free(direction, sectors: list[tuple[float, float]]) -> np.ndarray:
    d = np.asarray(direction, dtype=float)
    free = np.isfinite(d)
    for centre, width in sectors:
        free &= np.abs((d - centre + 180.0) % 360.0 - 180.0) > width / 2.0
    return free


def event_mask(timestamps, starts, ends) -> np.ndarray:
    """True for 10-minute records [t, t + 10 min) overlapping any event [start, end); open events last one record."""
    ts = pd.DatetimeIndex(timestamps).as_unit("ns").asi8
    starts = pd.DatetimeIndex(starts).as_unit("ns")
    ends = pd.DatetimeIndex(ends).as_unit("ns")
    ends = ends.where(~ends.isna(), starts + STEP)
    first = np.searchsorted(ts, (starts - STEP).asi8, side="right")
    last = np.searchsorted(ts, ends.asi8, side="left")
    diff = np.zeros(len(ts) + 1, dtype=np.int64)
    np.add.at(diff, first, 1)
    np.add.at(diff, last, -1)
    return np.cumsum(diff[:-1]) > 0


def normal_operation(df: pd.DataFrame, status: pd.DataFrame | None = None) -> np.ndarray:
    """Records of one turbine (sorted by ``timestamp``) in normal operation; see the module docstring."""
    ws = df["ws"].to_numpy(dtype=float)
    pair = (df["ws1"] - df["ws2"]).abs() > np.maximum(1.0, 0.15 * df[["ws1", "ws2"]].mean(axis=1))
    stopped = (df["rotor_rpm"] < STOP_RPM) & (df["ws"] >= STOP_WS)
    pitched = (df["pitch"] > PITCHED_DEG) & df["ws"].between(*PITCHED_WS)
    ok = (np.isfinite(ws) & df["power_kw"].notna() & ~pair.fillna(False) & ~stopped & ~pitched
          & ~(df["gb_lost_downtime_kwh"].fillna(0.0) > 0.0)).to_numpy(copy=True)
    if status is not None and len(status):
        bad = status["status"].eq("Stop") | status["message"].fillna("").str.contains(DERATE_PATTERN)
        ev = status[bad]
        if len(ev):
            ok &= ~event_mask(df["timestamp"], ev["start"], ev["end"])
    return ok


def _hour(timestamps) -> pd.DatetimeIndex:
    """Full hour whose +-30 min window holds the centre of each 10-minute record (stamped at its start)."""
    mid = pd.DatetimeIndex(timestamps).as_unit("ns") + STEP / 2
    return (mid + pd.Timedelta("30min")).floor("h")


def free_stream_hourly(scada: pd.DataFrame, status: pd.DataFrame | None,
                       layout: dict[int, tuple[float, float]] = KELMARSH["layout"],
                       turbines=KELMARSH["turbines"], rotor_m: float = KELMARSH["rotor_m"]) -> pd.DataFrame:
    """Hourly nacelle wind speed and power of the hub-height turbines that are normal and in their free sector.

    ``scada``: 10-minute records of all turbines (columns turbine, timestamp and ``COLUMNS``); ``status``: the
    status log (turbine, start, end, status, message) or None. Returns obs [m/s], power_kw, direction [deg] and
    n_turbines per hour (index = full hour, UTC).
    """
    scada = scada.sort_values(["turbine", "timestamp"])
    scada = scada.assign(ws=scada[["ws1", "ws2"]].mean(axis=1, skipna=False).fillna(scada["ws"]))
    parts = []
    for t, d in scada.groupby("turbine"):
        st = None if status is None else status[status["turbine"].eq(t)]
        ok = normal_operation(d, st)
        parts.append(pd.DataFrame({"turbine": t, "hour": _hour(d["timestamp"]), "ok": ok,
                                   "ws": d["ws"].to_numpy(), "power": d["power_kw"].to_numpy(),
                                   "sin": np.sin(np.radians(d["wind_dir"].to_numpy())),
                                   "cos": np.cos(np.radians(d["wind_dir"].to_numpy()))}))
    rec = pd.concat(parts, ignore_index=True)
    good = rec[rec["ok"]]
    direction = np.degrees(np.arctan2(good.groupby("hour")["sin"].mean(), good.groupby("hour")["cos"].mean())) % 360.0
    per = good[good["turbine"].isin(turbines)].groupby(["hour", "turbine"]).agg(
        ws=("ws", "mean"), power=("power", "mean"), n=("ws", "size"))
    per = per[per["n"] >= MIN_RECORDS].reset_index()
    per["direction"] = direction.reindex(per["hour"]).to_numpy()
    sectors = disturbed_sectors(layout, rotor_m)
    per["free"] = False
    for t in turbines:
        sel = per["turbine"].eq(t)
        per.loc[sel, "free"] = is_free(per.loc[sel, "direction"], sectors[t])
    per = per[per["free"]]
    out = per.groupby("hour").agg(obs=("ws", "mean"), power_kw=("power", "mean"), n_turbines=("turbine", "size"))
    out["direction"] = direction.reindex(out.index).to_numpy()
    out.index = pd.DatetimeIndex(out.index, name="time").as_unit("ns")
    return out


def load_scada(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    scada, status = [], []
    for year in range(KELMARSH["start"].year, KELMARSH["end"].year + 1):
        path = data_dir / "processed" / f"scada_{year}.parquet"
        if path.exists():
            scada.append(pd.read_parquet(path, columns=COLUMNS).reset_index())
        path = data_dir / "processed" / f"status_{year}.parquet"
        if path.exists():
            status.append(pd.read_parquet(path, columns=["turbine", "start", "end", "status", "message"]))
    if not scada:
        raise FileNotFoundError(f"no Kelmarsh SCADA Parquet files in {data_dir / 'processed'}")
    return pd.concat(scada, ignore_index=True), (pd.concat(status, ignore_index=True) if status else None)


def era5_at_hub(era5: pd.DataFrame, hub_m: float = KELMARSH["hub_m"]) -> pd.Series:
    v10, v100 = era5["wind_speed_10m"].to_numpy(dtype=float), era5["wind_speed_100m"].to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        alpha = np.log(v100 / v10) / np.log(10.0)
    alpha = np.where((v10 > 0.5) & (v100 > 0.5) & np.isfinite(alpha), alpha, 1.0 / 7.0)
    return pd.Series(v100 * (hub_m / 100.0) ** np.clip(alpha, *SHEAR_CLIP), index=era5.index, name="era5")


def hub_height_pairs(data_dir: Path, era5: pd.DataFrame) -> pd.DataFrame:
    scada, status = load_scada(data_dir)
    obs = free_stream_hourly(scada, status)
    model = pd.concat([era5_at_hub(era5), era5["wind_speed_100m"].rename("era5_100m")], axis=1)
    return obs.join(model, how="inner").dropna(subset=["obs", "power_kw", "era5", "era5_100m"])
