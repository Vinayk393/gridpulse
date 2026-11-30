# GridPulse

GridPulse is an electricity-demand forecasting prototype for learning and portfolio demonstration. It combines EIA-930 hourly demand ingestion, a FastAPI service, a Next.js dashboard, reproducible walk-forward evaluation, and local experiment tracking.

> **Prototype only:** A fresh checkout starts with illustrative demo fixtures until EIA data is ingested. This workspace has a CISO EIA-930 snapshot and measured walk-forward results documented below. Do not use forecasts to guide grid operations.

## Workspace and architecture

The workspace started empty. The monorepo is organized as follows:

| Path | Responsibility |
| --- | --- |
| frontend/ | Next.js, TypeScript, Tailwind CSS, Apache ECharts dashboard and model card |
| backend/app/ | FastAPI endpoints, PostgreSQL store, baseline forecast service, walk-forward evaluator |
| backend/scripts/ingest_eia.py | Retriable, idempotent EIA-930 ingestion and Parquet snapshot creation |
| backend/data/ | Local raw Parquet snapshots and processed evaluation outputs (ignored by Git) |
| docker-compose.yml | Next.js, FastAPI, PostgreSQL, and local MLflow |
| .github/workflows/ | CI and scheduled EIA-930 ingestion workflow |
| render.yaml | Free web-service API deployment blueprint |
| frontend/vercel.json | Vercel Next.js build configuration |

The API stores observations in Postgres when DATABASE_URL is set and writes local Parquet snapshots for reproducibility. The dashboard requests data from the API; when no snapshot is available or the API is sleeping, it uses explicitly labeled illustrative fixtures. Time-window controls select the most recent 24, 72, or 168 observations in the stored snapshot, so historical snapshots remain explorable even when their latest observation is stale.

## Run locally

Prerequisite: Docker Desktop with its engine running. Node.js and pnpm are needed only when running the frontend outside Docker.

1. Create the environment file only if it does not already exist, so a configured EIA key is preserved:

       test -f .env || cp .env.example .env

2. Start the stack:

       docker compose up --build

3. Open the dashboard at http://localhost:3000, API docs at http://localhost:8001/docs, API health at http://localhost:8001/health, or MLflow at http://localhost:5001.

The dashboard works without credentials in demo mode. Compose starts Postgres and MLflow, but does not populate EIA data automatically. The API is mapped to host port 8001 and MLflow to 5001 because host ports 8000 and 5000 are already occupied in this workspace.

### Ingest EIA-930 demand

Create an EIA Open Data API key at https://www.eia.gov/opendata/register.php and put it in .env as EIA_API_KEY. Then run:

       docker compose exec api python scripts/ingest_eia.py --authority CISO --start 2025-01-01T00 --end 2025-03-31T23

Supported authority IDs are CISO, ERCO, PJM, NYIS, MISO, and SWPP. The default window is the most recent 90 days. Rerunning a range merges by authority and UTC timestamp. Local period values are retained alongside normalized UTC timestamps. Repeated daylight-saving hours are assigned in order; nonexistent spring-forward wall-clock hours are excluded and logged. Missing observations remain missing rather than being interpolated.

### Reproduce walk-forward evaluation

With a sufficiently long snapshot (60 days by default):

       docker compose exec api python -m app.evaluate --input data/raw/ciso.parquet --min-train-days 60 --test-fraction 0.25 --step-hours 24

The command uses a chronological held-out tail with expanding training windows and 24-hour forecast origins. It reports MAE, WAPE, and nominal 80% interval coverage for gradient boosting, persistence, and 24-hour seasonal naive on identical origins. Error slices are written by authority, local hour, season, and horizon to backend/data/processed/. There is no random split. Lag features only use observations available at the forecast origin. MLflow records parameters and metrics when available.

### Measured CISO snapshot

The README ingestion window (2025-01-01 through 2025-03-31 local CISO time) returned 2,159 hourly rows. The missing spring-forward wall-clock hour was skipped; observations are stored in Postgres and `backend/data/raw/ciso.parquet`. Evaluation used 15 non-overlapping 24-hour forecast origins (360 predictions per method), after a minimum 60-day training history.

| Method | MAE | WAPE | 80% interval coverage |
| --- | ---: | ---: | ---: |
| Gradient boosting | 1,315.6 MW | 6.00% | 48.3% |
| Persistence | 2,159.2 MW | 9.85% | — |
| Seasonal naive (24h) | 1,312.1 MW | 5.99% | — |

Gradient boosting beat persistence in this evaluation, while seasonal naive was slightly better (3.5 MW lower MAE). The gradient-boosting interval covered only 48.3% of held-out observations against its 80% nominal target and is not well calibrated. These are one-window prototype results, not evidence of operational suitability or broad performance across authorities and seasons. Generated metrics and slices are stored locally in `backend/data/processed/` and in Postgres; the raw snapshot and result artifacts are ignored by Git.

## API endpoints

OpenAPI documentation is available at /docs.

| Endpoint | Purpose |
| --- | --- |
| GET /health | Service, key configuration, and dataset status |
| GET /api/v1/authorities | Supported balancing authority IDs |
| GET /api/v1/history?authority=CISO&start=...&end=... | Hourly observed demand |
| GET /api/v1/forecast?authority=CISO&horizon=24 | Gradient-boosting forecast when sufficient history is available; seasonal-naive fallback otherwise, with prototype intervals |
| GET /api/v1/backtest/metrics?authority=CISO | Baseline and model aggregate metrics |
| GET /api/v1/backtest/slices?by=hour | Slices by authority, hour, season, or horizon |
| GET /api/v1/health/ingestion | Last successful ingestion metadata |

Empty endpoints return actionable messages. The UI falls back to illustrative fixtures when API data cannot be reached; fixtures are excluded from evaluation results.

## CI and scheduled ingestion

CI runs TypeScript compilation, a Next.js production build, and Python syntax compilation. GitHub Actions runs daily ingestion at 10:23 UTC and supports manual runs. Add repository secrets:

- EIA_API_KEY: EIA Open Data key.
- DATABASE_URL: PostgreSQL connection string, preferably using the SQLAlchemy psycopg URL form.

Scheduled snapshots and reports are uploaded as a 30-day workflow artifact; database upserts serve the dashboard. A scheduled evaluation skips creating a report when its input window is too short. Ingestion never prints the API key.

## Deployment readiness

The frontend is configured for Vercel. Deploy frontend/ as the project root and set:

- NEXT_PUBLIC_API_URL: public FastAPI base URL, for example https://gridpulse-api.onrender.com.

The API blueprint targets a Render free web service and uses a Neon Postgres connection. Configure:

- DATABASE_URL: Neon PostgreSQL URL in SQLAlchemy form.
- EIA_API_KEY: EIA key for ingestion; also configure the GitHub secret above.
- API_CORS_ORIGINS: exact Vercel origin, such as https://your-gridpulse.vercel.app.

Vercel Hobby is free for personal projects, subject to usage caps. Render's free web service sleeps after 15 minutes without traffic and may take about a minute to wake. Neon Free currently includes 100 CU-hours per project per month, 1 GB of database storage per project, and 5 GB of public network transfer; its compute scales to zero. These limits suit a small showcase, not a guaranteed-uptime service. The page can show demo fixtures during an API cold start. Verify provider terms before deployment because limits can change.

No deployment has been created and no production resources have been changed. The local EIA key is stored only in the ignored `.env` file; it is not included in this repository. A hosted live API requires a Render account, Neon database URL, and deployed API URL. Vercel requires an account/project and the API URL environment variable.

## Further reading

- [Model card and limitations](MODEL_CARD.md)
- [EIA Open Data API](https://www.eia.gov/opendata/)
- [Vercel Hobby plan](https://vercel.com/docs/plans/hobby)
- [Render free web services](https://render.com/docs/free)
- [Neon Free plan limits](https://neon.com/docs/introduction/plans)
