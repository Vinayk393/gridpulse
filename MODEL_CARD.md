# GridPulse model card

**Version:** 0.1 prototype<br>
**Intended use:** educational exploration of hourly demand data and forecasting workflows.<br>
**Out of scope:** grid operations, dispatch, reliability decisions, market bidding, or emergency response.

## Data

The ingestion script requests hourly demand (type D) from the EIA-930 API v2 region data endpoint. It retains authority, EIA UTC period and derived local display time, demand MW, retrieval time, and normalized UTC timestamp. EIA values may arrive late or be revised. Snapshots retain the source request window and merge idempotently by authority and UTC timestamp.

The workspace demo signal is an illustrative fixture. It is not copied from, fitted to, or representative of EIA data. It is excluded from model evaluation.

## Forecast methods

- Persistence repeats the latest observed demand for every forecast step.
- Seasonal naive repeats demand from the same hour on the previous day.
- Gradient boosting uses scikit-learn with lag and local calendar features. The evaluator uses lags at t−1, t−24, t−168, and t−336, plus local hour, weekday, and month encodings.
- Quantile gradient boosting estimates the 10th and 90th percentiles. Coverage is measured against held-out values. Before residual calibration is available, the serving baseline interval is marked uncalibrated.

## Evaluation

The command python -m app.evaluate --input data/raw/authority.parquet performs expanding walk-forward evaluation on a chronological test tail. Forecast origins advance in 24-hour blocks, with a 24-step horizon. Each fold trains only on timestamps before its origin. It reports MAE in MW, WAPE in percent, empirical coverage of the nominal 80% interval, and slices by authority, local hour, season, and horizon.

## Current measured result: UTC-corrected CISO snapshot

Source: [successful ingestion and evaluation](https://github.com/Vinayk393/gridpulse/actions/runs/46844399832), commit `6d31aed`. The snapshot contains 2,169 UTC hours from 2026-09-03 00:00 through 2026-12-02 08:00, with no gaps or duplicates. Evaluation produced 15 daily origins and 360 predictions per method.

| Method | MAE (MW) | WAPE | Observed interval coverage |
| --- | ---: | ---: | ---: |
| Gradient boosting | 1,122.0 | 4.45% | 72.5% (80% nominal) |
| Persistence | 2,667.5 | 10.58% | — |
| Seasonal naive (24h) | 1,194.0 | 4.73% | — |

Gradient boosting performed best on these targets. Coverage remains below nominal. This different historical window supersedes the legacy Jan–Mar 2025 benchmark, which used incorrect UTC/local-time normalization. The old results are not the current reported experiment. No claim of general superiority across authorities or seasons is supported.

## Known limitations

- No weather, outage, generation, interchange, holiday, or operational context.
- Reporting and coverage vary by authority; local timestamps contain daylight-saving gaps and repeats.
- One lag-feature model is not tuned per authority and is vulnerable to structural change.
- Quantile coverage can be poorly calibrated during extremes or regime shifts.
- WAPE is unsuitable for zero or near-zero actual values; the evaluator validates positive demand.
- Free hosting may sleep or exhaust quotas; ingestion and the EIA API can be delayed or unavailable.

**Safety statement:** GridPulse is a forecasting prototype. Never use it to guide grid operations.
