# GridPulse

A reproducible electricity-demand forecasting portfolio project using EIA-930 hourly observations, a Next.js dashboard, and a FastAPI/PostgreSQL ingestion backend.

[Public demo](https://gridpulse-psi-three.vercel.app/) · [Source](https://github.com/Vinayk393/gridpulse)

The upgraded saved-evaluation interface is awaiting preview review; the existing production deployment may still show illustrative fixtures. The new interface loads the committed public bundle without any API or credentials.

![Saved evaluation dashboard](outputs/gridpulse-1440.jpg)

## Measured results

CISO, January–March 2025: 2,159 observations; 15 expanding walk-forward origins; 360 predictions per method. Targets are non-overlapping 24-hour blocks in March. “Origin” means the first target hour; the last available observation is one hour earlier.

| Method | MAE (MW) | WAPE | Observed coverage |
| --- | ---: | ---: | ---: |
| Gradient boosting | 1,315.6 | 6.00% | 48.3% (80% nominal) |
| Persistence | 2,159.2 | 9.85% | — |
| Seasonal naive (24h) | 1,312.1 | 5.99% | — |

Seasonal naive wins this experiment. Gradient boosting improves MAE about 39% over persistence, but narrowly trails seasonal naive and substantially undercovers observations. One authority and one window do not establish general performance. Weather, outages and interchange are omitted. This is an educational prototype, unsuitable for grid operations.

## Reproduce the public bundle

Starting with the local snapshot, from the repository root:

```sh
python3 -m pip install -r backend/requirements.txt
(cd backend && python3 -m app.evaluate --input data/raw/ciso.parquet --min-train-days 60 --test-fraction 0.25 --step-hours 24)
python3 backend/scripts/export_evaluation.py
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
docker compose exec api python scripts/ingest_eia.py --authority CISO --start 2025-01-01 --end 2025-03-31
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

The production site is unchanged pending review. Start a local production preview with `pnpm --dir frontend exec next start -p 3010`. Deploy `frontend/` to a Vercel preview environment; no API URL or secret is required for saved results. Do not promote until the preview and checks have been reviewed.

For live backend deployment, `render.yaml` retains the separate API service. Hosted ingestion still requires database configuration and a provider account. The public saved evaluation does not depend on these services.

## Optional scheduled ingestion

The public dashboard uses the committed saved evaluation; it does not require scheduled ingestion. Local `.env` is never uploaded to GitHub. To enable hosted ingestion, add `EIA_API_KEY` as a repository Actions secret. `DATABASE_URL` is optional; without it ingestion saves Parquet artifacts only. Until the key is configured, scheduled runs report the missing configuration and skip ingestion; manual runs fail with setup instructions. Configured ingestion and evaluation failures remain failures. Scheduled results do not automatically replace the reviewed public bundle.

Scheduled snapshots include row counts, UTC date bounds and missing/duplicate-hour counts. Evaluation is explicitly skipped for incomplete hourly coverage or insufficient history; it is never silently interpolated. Snapshot artifacts are retained even if a subsequent step fails.
