# GridPulse

A reproducible electricity-demand forecasting portfolio project using EIA-930 hourly observations, a Next.js dashboard, and a FastAPI/PostgreSQL ingestion backend.

[Public demo](https://gridpulse-psi-three.vercel.app/) · [Source](https://github.com/Vinayk393/gridpulse)

The production interface serves a saved evaluation exported from the successful UTC-corrected [ingestion run](https://github.com/Vinayk393/gridpulse/actions/runs/46844399832). It loads without any API or credentials.

![Saved evaluation dashboard](outputs/gridpulse-1440.png)

## Measured results

CISO: **2,169 hourly observations**, September 3, 2026 00:00 UTC through December 2, 2026 08:00 UTC. Zero missing or duplicate UTC hours. The expanding walk-forward backtest uses **15 origins and 360 predictions per method**, with non-overlapping 24-hour target windows from 2026-11-16T18:00:00+00:00 through 2026-12-01T17:00:00+00:00.

| Method | MAE (MW) | WAPE | Observed coverage |
| --- | ---: | ---: | ---: |
| Gradient boosting | 1,122.0 | 4.45% | 72.5% (80% nominal) |
| Persistence | 2,667.5 | 10.58% | — |
| Seasonal naive (24h) | 1,194.0 | 4.73% | — |

Gradient boosting improves MAE **57.9% over persistence** and **6.0% over seasonal naive** in this experiment. Interval coverage remains 7.5 percentage points below its 80% nominal target. Results from one authority and one window do not establish general performance. Weather, outages and interchange are omitted. This is an educational prototype, unsuitable for grid operations.

This UTC-corrected bundle supersedes the legacy Jan–Mar 2025 export. The legacy ingestion incorrectly localized UTC API periods; its results should not be used as the current benchmark or compared directly with this different window.

## Reproduce the public bundle

Download `gridpulse-eia-snapshot` from the linked workflow and extract it under `work/latest-eia/`. To export the existing measured predictions, without retraining:

```sh
python3 backend/scripts/export_evaluation.py --data-dir work/latest-eia --evaluation-commit 6d31aed8867a5d7fadfd4c6475062f76a7742695 --workflow-run https://github.com/Vinayk393/gridpulse/actions/runs/46844399832
```

To independently rerun evaluation on that snapshot (use the pinned backend requirements to reproduce training):

```sh
python3 -m pip install -r backend/requirements.txt
(cd backend && python3 -m app.evaluate --input ../work/latest-eia/raw/ciso.parquet --min-train-days 60 --test-fraction 0.25 --step-hours 24 --output-dir ../work/latest-eia/processed)
python3 backend/scripts/export_evaluation.py --data-dir work/latest-eia
python3 backend/scripts/export_evaluation.py --check
pnpm install --frozen-lockfile
pnpm --dir frontend build
```

The exporter reads actual retained predictions and recomputes every summary. `frontend/public/evaluation/bundle.json` contains the snapshot checksum, date range, timezone, configuration, Git revision, evaluator hash, dependency versions, export time, history, predictions and metrics. No key is needed to view or validate this bundle. Raw Parquet and private configuration remain ignored; obtaining a fresh source snapshot requires an EIA key. Reproduction on another dependency version may differ; the manifest records the versions used.

The evaluator rejects gaps in UTC timestamps before applying row lags. Training ends before each origin; recursive predictions supply the previous-hour lag after horizon one. All other demand lags are at least 24 hours old, so they remain available over the 24-hour horizon. Calendar features are known in advance. CI checks exported metric consistency, unique/aligned target timestamps, origin boundaries, finite JSON numbers and frontend production build.

## Architecture and setup

The public Next.js/TypeScript/ECharts interface fetches `/evaluation/bundle.json`. It has no API dependency. The separate FastAPI service retains live ingestion, forecasting and PostgreSQL storage. Local MLflow supports experiment tracking. Docker Compose runs the development services.


```sh
test -f .env || cp .env.example .env
# Set EIA_API_KEY locally; never commit .env.
docker compose up --build
# Ingest the source window when reproducing from scratch:
docker compose exec api python scripts/ingest_eia.py --authority CISO --start 2026-09-03T00 --end 2026-12-02T08
```

Frontend: port 3000; FastAPI: port 8001 (`/docs`); local MLflow: port 5001. See `.env.example` for the database and API configuration. EIA credentials are needed only for ingestion. FastAPI endpoints expose authorities, history, forecasts, backtest metrics/slices and ingestion health.

## Verification and preview

```sh
python3 backend/scripts/export_evaluation.py --check
pnpm --dir frontend lint
pnpm --dir frontend exec tsc --noEmit
pnpm --dir frontend build
pnpm --dir frontend exec playwright install chromium
pnpm --dir frontend exec playwright test
```

Browser checks cover 390, 768 and 1440px, origin selection, accessible tabular forecasts, no page overflow and saved evaluation rendering with external requests blocked. CI runs those checks with the API absent. The JSON validator recomputes metrics, checks observed/baseline values against saved history and checks timestamp/lag availability.

The production site serves the reviewed saved bundle. Start a local production preview with `pnpm --dir frontend exec next start -p 3010`. Deploy `frontend/` to a Vercel preview environment; no API URL or secret is required for saved results. Do not promote until the preview and checks have been reviewed.

For live backend deployment, `render.yaml` retains the separate API service. Hosted ingestion still requires database configuration and a provider account. The public saved evaluation does not depend on these services.

## Optional scheduled ingestion

The public dashboard uses the committed saved evaluation; it does not require scheduled ingestion. Local `.env` is never uploaded to GitHub. To enable hosted ingestion, add `EIA_API_KEY` as a repository Actions secret. `DATABASE_URL` is optional; without it ingestion saves Parquet artifacts only. Until the key is configured, scheduled runs report the missing configuration and skip ingestion; manual runs fail with setup instructions. Configured ingestion and evaluation failures remain failures. Scheduled results do not automatically replace the reviewed public bundle.

Scheduled snapshots include row counts, UTC date bounds and missing/duplicate-hour counts. Evaluation is explicitly skipped for incomplete hourly coverage or insufficient history; it is never silently interpolated. Snapshot artifacts are retained even if a subsequent step fails.
