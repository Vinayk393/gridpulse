"""Fetch and idempotently merge hourly EIA-930 demand into a Parquet snapshot."""
from __future__ import annotations
import argparse, json, logging, os, sys, time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import httpx
import pandas as pd
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

# Keep direct `python scripts/ingest_eia.py` invocations able to import the
# application package from the repository/container root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LOG = logging.getLogger("gridpulse.ingest")
API = os.getenv("EIA_API_BASE_URL", "https://api.eia.gov/v2").rstrip("/")
ZONES = {"CISO":"America/Los_Angeles","ERCO":"America/Chicago","PJM":"America/New_York","NYIS":"America/New_York","MISO":"America/Chicago","SWPP":"America/Chicago"}
OUT = Path(__file__).resolve().parents[1] / "data"

@retry(retry=retry_if_exception_type((httpx.HTTPError, ValueError)), wait=wait_exponential(multiplier=1, min=1, max=12), stop=stop_after_attempt(5), reraise=True)
def fetch_page(client: httpx.Client, params: dict) -> dict:
    response = client.get(f"{API}/electricity/rto/region-data/data/", params=params)
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"): raise ValueError(f"EIA API error: {payload['error']}")
    if not isinstance(payload.get("response", {}).get("data"), list): raise ValueError("EIA response did not contain a data list")
    return payload

def local_period_to_utc(periods: list[str], zone: str) -> list[pd.Timestamp | pd.NaT]:
    local = pd.to_datetime(periods, format="mixed", errors="coerce")
    ambiguous = [False] * len(local)
    groups: dict[pd.Timestamp, list[int]] = {}
    for i, value in enumerate(local):
        if not pd.isna(value): groups.setdefault(value, []).append(i)
    for indexes in groups.values():
        if len(indexes) > 1:
            # The first repeated wall-clock hour is daylight time; the next is standard time.
            for rank, idx in enumerate(indexes): ambiguous[idx] = rank == 0
    localized = local.tz_localize(ZoneInfo(zone), ambiguous=ambiguous, nonexistent="NaT")
    return list(localized.tz_convert("UTC"))

def ingest(authority: str, start: str, end: str, key: str) -> Path:
    if authority not in ZONES: raise ValueError(f"Unsupported authority {authority}; supported: {', '.join(ZONES)}")
    params = {"api_key":key,"frequency":"hourly","data[0]":"value","facets[respondent][]":authority,"facets[type][]":"D","start":start,"end":end,"sort[0][column]":"period","sort[0][direction]":"asc","offset":0,"length":5000}
    rows=[]; offset=0
    with httpx.Client(timeout=35) as client:
        while True:
            params["offset"] = offset
            payload=fetch_page(client,params); page=payload["response"]["data"]
            for item in page:
                try: value=float(item["value"])
                except (TypeError,ValueError): continue
                if value < 0: raise ValueError(f"Negative demand value in EIA response: {item}")
                rows.append({"authority":authority,"period_local":item["period"],"demand_mw":value,"source":"EIA-930","retrieved_at":datetime.now(UTC).isoformat()})
            if len(page)<5000: break
            offset+=len(page)
    if not rows: raise ValueError("EIA returned no demand observations for this authority and range.")
    frame=pd.DataFrame(rows)
    # EIA metadata: frequency=hourly is UTC; local-hourly is a separate API mode.
    frame["timestamp"] = pd.to_datetime(frame["period_local"], utc=True, errors="raise")
    frame["period_local"] = frame.timestamp.dt.tz_convert(ZONES[authority]).dt.strftime("%Y-%m-%dT%H:%M:%S%z")
    frame["timestamp_basis"] = "EIA-hourly-UTC-v2"
    if frame.timestamp.duplicated().any(): raise ValueError("Duplicate UTC timestamps after daylight-saving normalization.")
    if frame.demand_mw.isna().any() or not frame.demand_mw.map(lambda n: pd.notna(n) and n < 1_000_000).all(): raise ValueError("Demand schema validation failed.")
    OUT.mkdir(parents=True,exist_ok=True); raw=OUT/"raw"; raw.mkdir(parents=True,exist_ok=True)
    path=raw/f"{authority.lower()}.parquet"
    if path.exists():
        old=pd.read_parquet(path)
        if "timestamp_basis" not in old.columns:
            raise ValueError("Legacy snapshot uses ambiguous timestamps. Archive the snapshot and reingest before merging UTC-v2 data.")
        combined=pd.concat([old,frame],ignore_index=True)
    else: combined=frame
    combined["timestamp"]=pd.to_datetime(combined.timestamp,utc=True)
    combined=combined.drop_duplicates(["authority","timestamp"],keep="last").sort_values("timestamp").reset_index(drop=True)
    tmp=path.with_suffix(".parquet.tmp")
    combined.to_parquet(tmp,index=False); tmp.replace(path)
    processed=OUT/"processed"; processed.mkdir(parents=True,exist_ok=True)
    metadata={"status":"success","last_success":datetime.now(UTC).isoformat(),"authority":authority,"rows_received":len(frame),"snapshot_rows":len(combined),"start_utc":combined.timestamp.min().isoformat(),"end_utc":combined.timestamp.max().isoformat(),"timestamp_basis":"EIA-hourly-UTC-v2","requested_start":start,"requested_end":end,"source":"EIA-930 API v2","snapshot":str(path.relative_to(OUT))}
    if os.getenv("DATABASE_URL"):
        from app.store import engine, upsert, save_ingestion
        db=engine()
        try:
            upsert(db,frame)
            save_ingestion(db,metadata)
        finally: db.dispose()
    meta_tmp=processed/"ingestion.json.tmp"; meta_tmp.write_text(json.dumps(metadata,indent=2)); meta_tmp.replace(processed/"ingestion.json")
    LOG.info("Ingested %d rows for %s; snapshot now has %d unique UTC hours at %s",len(frame),authority,len(combined),path)
    return path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authority",default="CISO",choices=ZONES)
    parser.add_argument("--start",default=(datetime.now(UTC)-timedelta(days=90)).strftime("%Y-%m-%dT00"))
    parser.add_argument("--end",default=datetime.now(UTC).strftime("%Y-%m-%dT%H"))
    args=parser.parse_args(); logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # EIA requires the key in a query parameter; suppress HTTPX's INFO request
    # URL logs so that parameter is never written to ingestion logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    key=os.getenv("EIA_API_KEY")
    if not key:
        LOG.error("EIA_API_KEY is not set. Copy .env.example to .env and add a key from https://www.eia.gov/opendata/register.php")
        sys.exit(2)
    try: ingest(args.authority,args.start,args.end,key)
    except httpx.HTTPError as exc:
        # HTTP exception strings can contain the EIA key in the request URL.
        LOG.error("EIA ingestion failed after retries (HTTP error: %s)",type(exc).__name__); sys.exit(1)
    except Exception as exc:
        LOG.error("EIA ingestion failed after retries (%s)",type(exc).__name__); sys.exit(1)
if __name__=="__main__": main()
