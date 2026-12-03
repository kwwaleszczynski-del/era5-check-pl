import numpy as np
import pandas as pd
import pytest

from era5_check import kelmarsh

# two turbines 400 m apart on a west-east line: each wakes the other from the side the other stands on
LAYOUT = {1: (52.40, -0.950), 2: (52.40, -0.9441)}


def test_disturbed_sector_iec_annex_a():
    sec = kelmarsh.disturbed_sectors(LAYOUT, rotor_m=92.0)
    (bearing, width), = sec[1]
    dist, _ = kelmarsh.bearing_distance(LAYOUT[1], LAYOUT[2])
    assert bearing == pytest.approx(90.0, abs=0.5)                 # neighbour 2 lies east of turbine 1
    assert width == pytest.approx(1.3 * np.degrees(np.arctan(2.5 * 92.0 / dist + 0.15)) + 10.0)
    assert kelmarsh.is_free([90.0, 270.0, np.nan], sec[1]).tolist() == [False, True, False]
    far = {1: LAYOUT[1], 2: (52.40, -0.92)}                         # > 20 rotor diameters: no disturbance
    assert kelmarsh.disturbed_sectors(far, rotor_m=92.0)[1] == []


def records(n=12, **over) -> pd.DataFrame:
    df = pd.DataFrame({"timestamp": pd.date_range("2018-06-01", periods=n, freq="10min", tz="UTC"),
                       "ws": 8.0, "ws1": 8.0, "ws2": 8.0, "wind_dir": 270.0, "power_kw": 900.0,
                       "rotor_rpm": 13.0, "pitch": 0.5, "gb_lost_downtime_kwh": 0.0})
    for col, (idx, val) in over.items():
        df.loc[idx, col] = val
    return df


def test_normal_operation_flags():
    df = records(rotor_rpm=([1], 0.0), pitch=([2], 25.0), gb_lost_downtime_kwh=([3], 40.0), ws2=([4], 3.0))
    status = pd.DataFrame({"turbine": [1], "start": [df["timestamp"][6] + pd.Timedelta("2min")],
                           "end": [df["timestamp"][7] + pd.Timedelta("1min")], "status": ["Stop"],
                           "message": ["Manual stop"]})
    ok = kelmarsh.normal_operation(df, status)
    assert ok.tolist() == [True, False, False, False, False, True, False, False, True, True, True, True]


def test_free_stream_hourly_keeps_only_undisturbed_turbines():
    parts = []
    for t, ws in ((1, 8.0), (2, 6.0)):                              # turbine 2 sits in 1's wake under westerlies
        d = records(n=12)
        d["turbine"], d["ws"], d["ws1"], d["ws2"] = t, ws, ws, ws
        parts.append(d)
    scada = pd.concat(parts, ignore_index=True)
    out = kelmarsh.free_stream_hourly(scada, None, layout=LAYOUT, turbines=(1, 2), rotor_m=92.0)
    assert (out["n_turbines"] == 1).all()                           # westerly: only turbine 1 is free
    assert out["obs"].tolist() == pytest.approx([8.0] * len(out))
    assert out["direction"].iloc[0] == pytest.approx(270.0)
    scada["wind_dir"] = 0.0                                         # northerly: both are free
    out = kelmarsh.free_stream_hourly(scada, None, layout=LAYOUT, turbines=(1, 2), rotor_m=92.0)
    assert out["obs"].iloc[0] == pytest.approx(7.0) and out["n_turbines"].iloc[0] == 2


def test_era5_at_hub_power_law():
    era5 = pd.DataFrame({"wind_speed_10m": [5.0, 0.2], "wind_speed_100m": [7.0, 0.3]})
    hub = kelmarsh.era5_at_hub(era5, hub_m=78.5)
    alpha = np.log(7.0 / 5.0) / np.log(10.0)
    assert hub.iloc[0] == pytest.approx(7.0 * 0.785 ** alpha)
    assert hub.iloc[1] == pytest.approx(0.3 * 0.785 ** (1 / 7))    # calm: default exponent
