# GridPulse model card

**Version:** 0.1 prototype<br>
**Intended use:** educational exploration of hourly demand data and forecasting workflows.<br>
**Out of scope:** grid operations, dispatch, reliability decisions, market bidding, or emergency response.

## Data

The ingestion script requests hourly demand (type D) from the EIA-930 API v2 region data endpoint. It retains authority, EIA local period, demand MW, retrieval time, and normalized UTC timestamp. EIA values may arrive late or be revised. Snapshots retain the source request window and merge idempotently by authority and UTC timestamp.

The workspace demo signal is an illustrative fixture. It is not copied from, fitted to, or representative of EIA data. It is excluded from model evaluation.

## Forecast methods

- Persistence repeats the latest observed demand for every forecast step.
- Seasonal naive repeats demand from the same hour on the previous day.
- Gradient boosting uses scikit-learn with lag and local calendar features. The evaluator uses lags at t−1, t−24, t−168, and t−336, plus local hour, weekday, and month encodings.
- Quantile gradient boosting estimates the 10th and 90th percentiles. Coverage is measured against held-out values. Before residual calibration is available, the serving baseline interval is marked uncalibrated.

## Evaluation

The command python -m app.evaluate --input data/raw/authority.parquet performs expanding walk-forward evaluation on a chronological test tail. Forecast origins advance in 24-hour blocks, with a 24-step horizon. Each fold trains only on timestamps before its origin. It reports MAE in MW, WAPE in percent, empirical coverage of the nominal 80% interval, and slices by authority, local hour, season, and horizon.

## Measured result: CISO, 2025-01-01–2025-03-31

The EIA-930 snapshot contains 2,159 UTC-hour observations (one nonexistent spring-forward local hour was dropped). The documented evaluator produced 15 daily 24-hour forecast origins, or 360 held-out predictions for each method, with a 60-day minimum training window.

| Method | MAE | WAPE | Nominal 80% interval coverage |
| --- | ---: | ---: | ---: |
| Gradient boosting | 1,315.6 MW | 6.00% | 48.3% |
| Persistence | 2,159.2 MW | 9.85% | — |
| Seasonal naive (24h) | 1,312.1 MW | 5.99% | — |

Gradient boosting beat persistence but was marginally worse than seasonal naive by 3.5 MW MAE. Its nominal 80% interval covered 48.3% of held-out observations, which indicates substantial undercoverage. Treat these as a single historical-window result; they do not establish generalization to other periods or authorities.

## Known limitations

- No weather, outage, generation, interchange, holiday, or operational context.
- Reporting and coverage vary by authority; local timestamps contain daylight-saving gaps and repeats.
- One lag-feature model is not tuned per authority and is vulnerable to structural change.
- Quantile coverage can be poorly calibrated during extremes or regime shifts.
- WAPE is unsuitable for zero or near-zero actual values; the evaluator validates positive demand.
- Free hosting may sleep or exhaust quotas; ingestion and the EIA API can be delayed or unavailable.

**Safety statement:** GridPulse is a forecasting prototype. Never use it to guide grid operations.
