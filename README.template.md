# How good is ERA5 in Poland? Reanalysis wind and sunshine checked against IMGW-PIB stations

![tests](https://github.com/kwwaleszczynski-del/era5-check-pl/actions/workflows/ci.yml/badge.svg)

Energy yield assessments for wind and PV projects lean on reanalysis data: ERA5 fills the years before a met
mast was put up, provides the long-term reference for measure-correlate-predict (MCP), and is often the only
irradiance series for a PV site. Whether that is safe depends on how well ERA5 reproduces the local weather.
This repository checks it on public measurements:

- **19 IMGW-PIB stations** that report both hourly synoptic observations (10 m wind, temperature) and hourly
  **global radiation** (the actinometric network), 2010-2015, from the coast to the Tatra summits,
- **hourly ERA5** at each station point (Open-Meteo archive API), and for comparison **CERRA**, the 5.5 km
  Copernicus regional reanalysis for Europe,
- **error scores** per station, by hour of day, by month and by year, against terrain and distance to the sea,
- the **energy impact**: wind speed error through a Senvion MM92 power curve, irradiance error through a pvlib
  PV model,
- **long-term correction (MCP)**: mean scaling, linear regression, variance ratio and the matrix method,
  validated by leaving one year out, and
- an optional **hub-height check**: ERA5 at 78.5 m against the free-stream turbines of the open Kelmarsh wind farm
  data set.

Interactive dashboard (station map, charts per station): **https://kwwaleszczynski-del.github.io/era5-check-pl/**

The project extends a thread from the author's master's thesis, the validation of Copernicus reanalysis against
measurements, and redoes it here on public data only.

## Key results

All figures below are generated from `results/` (`python -m era5_check readme`). Wind summaries use the
{{wind_stations}} stations below 1,000 m that report day and night; {{day_only}} reported wind in daytime only and is
listed but kept out of them. Intervals are 95 % percentile intervals from resampling stations.

| | Wind speed at 10 m | Global horizontal irradiance |
|---|---|---|
| Bias, station median | {{wind_bias_median_pct|sp0}} (interval {{wind_bias_ci_lo|sp0}} to {{wind_bias_ci_hi|sp0}}) | {{ghi_bias_median_pct|sp1}} of the annual sum (interval {{ghi_bias_ci_lo|sp1}} to {{ghi_bias_ci_hi|sp1}}) |
| Spread over stations | {{wind_bias_min_pct|sp0}} to {{wind_bias_max_pct|sp0}}, interquartile {{wind_bias_q25_pct|sp0}} to {{wind_bias_q75_pct|sp0}}; summits {{summit_1|sp0}} / {{summit_2|sp0}} | {{ghi_bias_min_pct|sp1}} to {{ghi_bias_max_pct|sp1}} |
| Same station, year to year | annual bias moves by a median {{wind_annual_range_median_pp|pp1}} between 2010 and 2015 | - |
| Hourly R² (median) | {{wind_r2_median|f2}} | {{ghi_hourly_r2_median|f2}} (sun above 5°); daily sums {{ghi_daily_r2_median|f2}} |
| Energy impact | illustration: {{illustration_speed|sp0}} speed is {{illustration_energy|sp0}} energy on a Weibull k = 2, 7 m/s site | PV yield error {{pv_ghi_ratio_median|f1}} times the GHI error (median); up to {{pv_error_max_pct|sp1}} |
| Long-term correction (MCP) | mean scaling alone: {{loyo_raw|p1}} -> {{loyo_ratio|p1}} mean absolute energy error; matrix method {{loyo_matrix|p1}}, {{vr_gain_pp|pp1}} (interval {{vr_gain_lo_pp|pp1}} to {{vr_gain_hi_pp|pp1}}) below the variance ratio | - |
| CERRA instead of ERA5 | median absolute bias {{c_wind_abs_bias_median_pct|p1}} instead of {{wind_abs_bias_median_pct|p1}}, higher R² at {{cerra_r2_better}} of {{cerra_r2_stations}} stations | median absolute bias {{c_ghi_abs_bias_median_pct|p1}} instead of {{ghi_abs_bias_median_pct|p1}}, January / December {{c_ghi_jan|sp0}} / {{c_ghi_dec|sp0}} |

- **The median bias describes this set of stations, not ERA5.** The 10 m wind bias of one station says more about
  the anemometer's surroundings than about the reanalysis: stations range from {{wind_bias_min_pct|sp0}}
  ({{wind_min_name}}) to {{wind_bias_max_pct|sp0}} ({{wind_max_name}}), and the interval of the median is wide.
  Neither elevation (Spearman $`\rho`$ = {{rho_elev|f2}}, {{p_elev|pv}}) nor distance to the sea
  ($`\rho`$ = {{rho_sea|f2}}, {{p_sea|pv}}) explains the spread. Even at one station the annual bias moves:
  {{annual_examples}}. A single site's ERA5 bias therefore has to be measured, not looked up. On the summits of
  {{summit_names}} ERA5 sees a smoothed mountain and misses most of the wind.
- **ERA5 is too windy at night.** At lowland stations the bias is {{lowland_night_bias|sf1}} m/s between 19 and 05
  UTC and {{lowland_midday_bias|sf1}} m/s at midday: the reanalysis mixes the stable night-time boundary layer too
  much. ERA5 distributions are also narrower, so a near-correct mean speed can still give a wrong energy:
  {{shape_example}} has {{shape_example_speed|sp0}} speed bias but {{shape_example_energy|sp0}} energy error.
- **ERA5 irradiance is close on average but too bright in winter and in polluted or mountain valleys.** The
  median daily GHI bias is {{ghi_jan|sp1}} in January, {{ghi_feb|sp1}} in February and {{ghi_summer|sp1}} in
  summer. The largest annual errors are {{ghi_top}}, places with winter smog, fog or valley cloud that ERA5's
  aerosol climatology does not see. Because winter irradiance gains most from a tilted plane, the PV yield error
  is larger than the GHI error there ({{pv_max_name}}: GHI {{pv_max_ghi|sp1}}, PV {{pv_error_max_pct|sp1}}).
- **In MCP the bias correction does the work; the method adds a little, mostly in the mountains.** Scaling ERA5
  to the training years' measured mean already cuts the mean absolute energy error of a held-out year from
  {{loyo_raw|p1}} to {{loyo_ratio|p1}}. Linear regression ({{loyo_linear|p1}}) and the variance ratio
  ({{loyo_variance|p1}}) add almost nothing to that. The matrix method ({{loyo_matrix|p1}}) is better than the
  variance ratio by {{vr_gain_pp|pp1}} on average (interval {{vr_gain_lo_pp|pp1}} to {{vr_gain_hi_pp|pp1}}),
  {{vr_gain_no_summit_pp|pp1}} without the summits (interval {{vr_gain_no_summit_lo_pp|pp1}} to
  {{vr_gain_no_summit_hi_pp|pp1}}) and {{vr_summits}} on the two summits. The gain comes mostly from {{vr_top}};
  the matrix method is worse than the variance ratio at {{vr_worse_n}} stations ({{vr_worse_names}}).
- **A finer regional reanalysis follows the wind better, but does not remove the bias, and is worse for the
  sun.** CERRA (5.5 km) correlates better with the station wind at {{cerra_r2_better}} of {{cerra_r2_stations}}
  stations and follows Kasprowy Wierch far better (R² {{kw_r2_cerra|f2}} instead of {{kw_r2_era5|f2}}, bias
  {{kw_bias_cerra|sp0}} instead of {{kw_bias_era5|sp0}}). Its median absolute wind bias,
  {{c_wind_abs_bias_median_pct|p1}} (interval {{c_wind_ci_lo|p1}} to {{c_wind_ci_hi|p1}}), is not clearly lower than
  ERA5's {{wind_abs_bias_median_pct|p1}} (interval {{e_wind_abs_ci_lo|p1}} to {{e_wind_abs_ci_hi|p1}}): a 5.5 km
  grid does not see an anemometer's shelter either. For irradiance CERRA is worse than ERA5, mostly because it is
  far too dark in winter (median {{c_ghi_jan|sp1}} in January, {{c_ghi_dec|sp1}} in December).
- **At hub height ERA5 overestimates too, with caveats.** At Kelmarsh (flat English Midlands), on the turbines that
  face undisturbed flow and in normal operation, ERA5 interpolated to 78.5 m is {{kel_bias|ap1}} faster than the
  nacelle anemometers (R² {{kel_r2|f2}}) and the MM92 curve on it gives {{kel_energy_power|ap1}} more energy than
  the turbines produced. The nacelle anemometer reads the wind behind the rotor and has no transfer function here,
  so the speed figure is indicative; the energy figure is measured against power and holds without it.

{{table:stations}}

\* Reported wind in daytime only until 2015: listed, but not in the wind summaries.
Wind energy error: MM92 power curve, both series scaled so that the measured mean is 7 m/s (see
[Method](#method)). All numbers are in `results/*.csv`.

### Where ERA5 is too high and too low

![bias map](docs/img/bias_map.png)

![bias against terrain](docs/img/bias_terrain.png)

### Daily and seasonal cycle

![daily cycle and seasons](docs/img/daily_cycle.png)

The median hourly GHI bias swings from about {{ghi_hour_max|f0}} W/m² to {{ghi_hour_min|f0}} W/m² over the day.
This is the signature of a timing difference between the two series: shifting the station records against ERA5
gives the best correlation at {{timing_mode}} minutes for {{timing_mode_n}} of the {{timing_stations}} stations
(`results/timing.csv`). It cancels in daily sums; the analysis keeps the documented IMGW time convention and does
not tune it.

### What the errors do to energy

![energy impact](docs/img/energy_impact.png)

The dashed curve is the energy error that a pure scaling of the wind speed causes on a Weibull k = 2 site with a
7 m/s mean; it is an illustration, not a property of the stations. The station median of energy error over speed
error is {{elasticity_median|f1}} ({{elasticity_stations}} stations with a speed error of at least
{{elasticity_min_error}}). Stations more than {{shape_excess_pp}} above the curve ({{shape_names}}) add a shape
error: their ERA5 distribution is narrower than the measured one (Weibull k {{shape_k_model}} against
{{shape_k_obs}}).

### Long-term correction (MCP)

![MCP comparison](docs/img/mcp.png)

{{table:mcp}}

{{mcp_folds}} folds: {{mcp_stations}} stations by 6 held-out years. The hub scaling of the energy error uses the
training years only. A one-year campaign (train on one year, predict the other five) ranks the methods the same
way: mean scaling {{camp_ratio|p1}}, linear {{camp_linear|p1}}, variance ratio {{camp_variance|p1}}, matrix
{{camp_matrix|p1}} (`results/mcp_summary.csv`). The matrix method has the lowest error at {{matrix_best_n}} of
{{mcp_stations}} stations. Its remaining error {{drift_verdict}} (Spearman $`\rho`$ = {{drift_rho|f2}},
{{drift_p|pv}}, {{drift_n}} stations with day and night reports below the summits): a transfer function fitted on
other years cannot know such a change, whether the weather or the station (instrument, exposure) caused it.

### ERA5 against CERRA

![ERA5 against CERRA](docs/img/era5_vs_cerra.png)

{{table:cerra}}

CERRA's radiation is too low in the morning and the late afternoon and slightly high around noon, so it loses
most in winter, when the whole day is low sun. Both reanalyses use the same pairing, sample and energy models.

### Hub height: Kelmarsh

![Kelmarsh](docs/img/kelmarsh.png)

{{table:kelmarsh}}

{{kel_hours|int}} hours ({{kel_share|p0}} of {{kel_years}}) in which at least one of the four 78.5 m turbines
was in normal operation and in its undisturbed sector. The MM92 curve applied to the nacelle wind reproduces the
measured energy within {{kel_curve_check|ap1}}, so the curve itself explains the turbines' output on these hours;
the ERA5 energy errors are therefore mostly the reanalysis. The annual speed bias of ERA5 at the hub ranges from
{{kel_annual_lo|sp1}} to {{kel_annual_hi|sp1}}.

### One station up close

![Toruń](docs/img/example_torun.png)

## Data

| Source | What | Period | Licence |
|---|---|---|---|
| [IMGW-PIB public data](https://danepubliczne.imgw.pl), `dane_meteorologiczne/terminowe/synop` | hourly synoptic reports: 10 m wind speed (10-minute mean, whole m/s), direction, air temperature | 2010-2015 | public data, attribution required |
| IMGW-PIB public data, `dane_aktynometryczne` (verified records) | hourly global radiation [J/cm²], true solar time | 2010-2015 | public data, attribution required |
| [ERA5 via Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) | hourly 10 m wind speed and direction, shortwave radiation (mean of the preceding hour) at the station point (nearest 0.25° cell) | 2010-2015 | CC BY 4.0 |
| CERRA via Open-Meteo | hourly 10 m wind speed and shortwave radiation, same conventions, nearest 5.5 km cell; available on Open-Meteo until 30 June 2021 | 2010-2015 | CC BY 4.0 |
| [Kelmarsh wind farm data](https://doi.org/10.5281/zenodo.16807551), optional | 10-minute SCADA and status logs of six Senvion MM92 turbines; also the source of the power curve | 2016-2021 | CC BY 4.0 |
| [Natural Earth](https://www.naturalearthdata.com) | Poland outline for the map | - | public domain |

The 19 stations are all the IMGW sites with both a synoptic station and a verified hourly radiation record in
the period. Coordinates and elevations come from IMGW's radiation inventory; the synoptic site is the same within
1 km (Kołobrzeg's synoptic station moved 13 km west only in 2018). Download sizes: 37.5 MB of synoptic files and
11.2 MB of radiation files; the reanalysis requests weigh about 2,100 Open-Meteo calls in total (ERA5 1,500,
CERRA 600). Everything is cached in `data/`, which is not part of the repository.

## Method

**Pairing and time.** Synoptic wind is a 10-minute mean ending at the full UTC hour; reanalysis wind is
instantaneous at the hour, so both are compared at the same stamp, and reanalysis radiation (mean of the preceding
hour) is moved to the start of its hour. Radiation records are hourly sums in true solar time, stamped at
the end of the hour; each solar hour is moved to UTC with the station longitude $`\lambda`$ and the equation of
time $`E`$ (Spencer, 1971) and its energy is split over the two UTC hours it overlaps:

```math
t_\mathrm{UTC} = t_\mathrm{TST} - \frac{\lambda}{15^\circ}\,\mathrm{h} - \frac{E(d)}{60\,\mathrm{min}}\,\mathrm{h}
```

Radiation values above the BSRN "physically possible" limit $`1.5\,S_0 \cos^{1.2} z + 100\ \mathrm{W/m^2}`$, or
zero with the sun more than 10° up (recorder outages), are dropped.

**Scores**, as in the validation chapter of the thesis, with $`m`$ the reanalysis and $`o`$ the measurement:

```math
\mathrm{bias} = \frac{1}{n}\sum_{i=1}^{n}(m_i - o_i), \qquad
\mathrm{RMSE} = \sqrt{\frac{1}{n}\sum_{i=1}^{n}(m_i - o_i)^2}, \qquad
R^2 = \mathrm{corr}(o, m)^2
```

Relative bias is the bias divided by the measured mean. Hourly GHI uses hours with the sun above 5°; daily GHI
uses complete UTC days. Station medians come with a 95 % interval from resampling the stations (10,000 draws);
the stations are the sample, so a median over them describes this network, not every site in Poland.

**Wind energy.** A 10 m station is not a hub, so both series are multiplied by the same factor
$`k = 7\ \mathrm{m/s} / \bar{o}`$, which puts the measured resource at a typical Polish hub-height mean and keeps
the relative speed error and the shapes of both distributions. The capacity factor follows from the empirical
Senvion MM92 curve (mean of the six Kelmarsh turbines in 2017, IEC method of bins, built in
[wind-power-curve-kelmarsh](https://github.com/kwwaleszczynski-del/wind-power-curve-kelmarsh)); ERA5 is rounded to
whole m/s first, like the synoptic report, so both sides carry the same quantisation:

```math
\Delta E = \frac{\overline{P(k\,\mathrm{round}(m))}}{\overline{P(k\,o)}} - 1
```

**PV energy.** Hourly GHI, Erbs decomposition, Perez transposition to a 30° south plane, physical incidence angle
modifier, SAPM cell temperature, PVWatts DC (-0.35 %/K, 8 % DC losses) and inverter (DC/AC 1.2). The measured
and the ERA5 GHI run through the same chain with the same measured temperature and wind, so the yield difference
is due to irradiance alone. Annual sums use complete days only.

**MCP.** Reference $`x`$: ERA5 wind speed at the station; target $`y`$: measured speed.

- mean scaling: $`\hat{y} = x\,\bar{y}/\bar{x}`$, the simplest bias correction;
- linear regression: $`\hat{y} = a + b\,x`$ by least squares;
- variance ratio:

```math
\hat{y} = \bar{y} + \frac{\sigma_y}{\sigma_x}\,(x - \bar{x})
```

- matrix method: the empirical distribution $`F_c`$ of the measured speed in each cell $`c`$ of reference speed
  (1 m/s bins) and ERA5 direction (12 sectors), at least 10 samples per cell, otherwise the speed bin over all
  sectors, then the variance ratio. The predicted distribution mixes the cells by how often the test-period
  reference visits them ($`N_c`$ of $`N`$ hours):

```math
\hat{F}(v) = \frac{1}{N}\sum_{c} N_c\,F_c(v)
```

Each method is fitted on the training years and judged on the held-out year by the energy error (as above, with
$`k`$ from the training years and predictions rounded to whole m/s) and by the Wasserstein distance between the
predicted and the measured speed distributions, $`W_1 = \int |\hat{F}(v) - F(v)|\,\mathrm{d}v`$. Methods are
compared station by station: the folds of one station share its anemometer and are not independent, so intervals
resample stations.

**Hub height (Kelmarsh).** A 10-minute record counts in normal operation: no stop or power-reduction event in the
turbine's status log, no downtime in the operator's loss allocation, rotor turning above 4 m/s, blades not pitched
out below rated wind, and both nacelle anemometers agreeing. A 78.5 m hub turbine counts in an hour with at least
five normal records when the farm-mean wind direction lies outside the sectors disturbed by its neighbours
(IEC 61400-12-1, Annex A: neighbours within 20 rotor diameters, sector width
$`1.3\arctan(2.5\,D/L + 0.15) + 10^\circ`$). ERA5 is interpolated from 10 and 100 m with the hourly shear exponent
$`\alpha = \ln(v_{100}/v_{10}) / \ln 10`$.

## Limitations

- **A small, specific sample of stations.** Nineteen stations, chosen because they also measure radiation, are not
  a random sample of Polish sites; the medians and intervals describe them. The wind bias is dominated by each
  station's exposure, which the analysis does not model.
- **10 m is not hub height.** The station comparison measures how ERA5 represents the wind where IMGW measures it,
  including the anemometer's surroundings. The hub-height scaling turns that into an energy error for
  illustration; it does not model shear.
- **Kelmarsh is one flat site in England.** Its nacelle anemometers sit behind the rotor and no nacelle transfer
  function is applied, so the speed bias there is indicative; the energy comparison against measured power does
  not depend on it, but uses a power curve built from the same anemometers.
- **Whole m/s.** Synoptic wind speed is reported in whole m/s; RMSE includes about 0.3 m/s of rounding noise, and
  energy comparisons round ERA5 in the same way.
- **2010-2015.** The verified hourly radiation archive ends in 2015 (2014 for Łódź, mid-2015 for Bielsko-Biała,
  2012-2014 only for Śnieżka); later radiation is minute data in another format. The synoptic period was matched to
  it, so the wind results describe the same years.
- **Station changes.** The year-to-year drift of the ERA5/station ratio at some stations points to changes in
  exposure or instruments. They are part of the MCP error here, as they would be for a real mast.
- **Timing.** The radiation records and ERA5 agree best with an offset of a quarter of an hour (see above); hourly
  GHI scores carry that, daily and annual sums do not.
- **ERA5-Land is not in the comparison.** For wind and radiation ERA5-Land carries the ERA5 atmospheric forcing
  interpolated to 0.1° (Muñoz-Sabater et al., 2021), so comparing it would add little; the Open-Meteo archive
  serves ERA5-Land only for temperature, humidity, snow and soil variables anyway. CERRA, a reanalysis with its own
  5.5 km model and data assimilation, is the higher-resolution comparison instead.
- **CERRA as delivered.** The CERRA series come from Open-Meteo's hourly archive; how much of the low-sun
  radiation deficit is CERRA itself and how much the conversion of its forecast fields to hourly values was not
  separated here. Daily sums are the safer comparison.
- **Not fully independent.** Both reanalyses assimilate synoptic reports (CERRA more of them than ERA5), so the
  station data are not a perfectly independent check.
- **Nearest cell.** ERA5 is taken at the nearest 0.25° grid cell, without interpolation or elevation correction.
- **Not a yield assessment.** The PV and wind models are deliberately simple and identical on both sides; they
  show how a weather error propagates, not what a real plant would produce.

## Reproduce

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # Linux/macOS: .venv/bin/python
python -m era5_check fetch        # IMGW files (49 MB), ERA5 and CERRA point series (about 2,100 Open-Meteo calls)
python -m era5_check validate     # results/*.csv
python -m era5_check report       # docs/img/*.png, docs/index.html, results/summary.json
python -m era5_check readme       # README.md from README.template.md and results/
pytest -q                         # offline tests on synthetic data, and README == rendering
```

The hub-height check needs the Kelmarsh Parquet cache built by
[wind-power-curve-kelmarsh](https://github.com/kwwaleszczynski-del/wind-power-curve-kelmarsh); point
`KELMARSH_DATA_DIR` at its `data` folder (default: `../wind-power-curve-kelmarsh/data`). Without it the step is
skipped. Open-Meteo requests are logged in `data/openmeteo/openmeteo_ledger.json` and refused above
`--max-weight` calls per 24 hours (default 2,000; the first full download needs `--max-weight 2200`), because
the free tier limit is shared per IP address.

```
src/era5_check/
  imgw.py        IMGW download (cached) and parsers: synoptic CSV, radiation DAN files, solar time to UTC
  openmeteo.py   ERA5 / CERRA point series with cache, request ledger, pacing, wait-for-reset on HTTP 429
  stations.py    station table, distance to the Baltic coast
  dataset.py     paired hourly frames per station, radiation quality control
  metrics.py     bias, RMSE, MAE, R², Weibull fit, station bootstrap
  energy.py      MM92 power curve, hub scaling, Weibull illustration, pvlib PV chain
  mcp.py         mean scaling, linear regression, variance ratio, matrix method, folds and evaluation
  validate.py    per-station tables
  kelmarsh.py    hub-height check: free sectors, normal operation
  readme.py      README.md from README.template.md and results/
  plots.py, dashboard.py, pipeline.py, cli.py
```

## Sources and attribution

- **IMGW-PIB.** Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut
  Badawczy. The data were processed: quality control, conversion from true solar time to UTC, pairing with ERA5
  and aggregation. Data from https://danepubliczne.imgw.pl, downloaded 21 October 2026.
- **ERA5.** Hersbach, H. et al. (2023): ERA5 hourly data on single levels from 1940 to present. Copernicus Climate
  Change Service (C3S) Climate Data Store, doi:10.24381/cds.adbb2d47. Accessed through the Open-Meteo Historical
  Weather API (Zippenfenig, P., Open-Meteo.com, doi:10.5281/zenodo.7970649), CC BY 4.0. Generated using Copernicus
  Climate Change Service information 2026; contains modified Copernicus Climate Change Service information.
  Neither the European Commission nor ECMWF is responsible for any use that may be made of the Copernicus
  information or data it contains.
- **CERRA.** Schimanke, S. et al. (2021): CERRA sub-daily regional reanalysis data for Europe on single levels from
  1984 to present. Copernicus Climate Change Service (C3S) Climate Data Store, doi:10.24381/cds.622a565a. Accessed
  through the Open-Meteo Historical Weather API, CC BY 4.0. Contains modified Copernicus Climate Change Service
  information; neither the European Commission nor ECMWF is responsible for any use that may be made of the
  Copernicus information or data it contains.
- **Kelmarsh.** Plumley, C., Takeuchi, R.: Kelmarsh wind farm data, Cubico Sustainable Investments,
  doi:10.5281/zenodo.16807551, CC BY 4.0.
- IEC 61400-12-1:2017, Wind energy generation systems - Power performance measurements of electricity producing
  wind turbines, Annex A (assessment of obstacles at the test site).
- Muñoz-Sabater, J. et al. (2021): ERA5-Land: a state-of-the-art global reanalysis dataset for land applications.
  Earth System Science Data 13, 4349-4383.
- Long, C. N., Shi, Y. (2008): An automated quality assessment and control algorithm for surface radiation
  measurements. The Open Atmospheric Science Journal 2, 23-37 (BSRN limits).
- Spencer, J. W. (1971): Fourier series representation of the position of the sun. Search 2(5), 172.
- Holmgren, W. F., Hansen, C. W., Mikofski, M. A. (2018): pvlib python. Journal of Open Source Software 3(29), 884.
- Map outline: Natural Earth.

## License

MIT for the code (see [LICENSE](LICENSE)). The data keep their own terms listed above.
