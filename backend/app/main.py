from __future__ import annotations
import json, os
from datetime import timedelta
from pathlib import Path
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
AUTHORITIES = [
 {"id":"CISO","name":"California ISO","short_name":"CAISO","region":"West"},
 {"id":"ERCO","name":"Electric Reliability Council of Texas","short_name":"ERCOT","region":"South"},
 {"id":"PJM","name":"PJM Interconnection","short_name":"PJM","region":"East"},
 {"id":"NYIS","name":"New York ISO","short_name":"NYISO","region":"East"},
 {"id":"MISO","name":"Midcontinent ISO","short_name":"MISO","region":"Central"},
 {"id":"SWPP","name":"Southwest Power Pool","short_name":"SPP","region":"Central"}]
app = FastAPI(title="GridPulse API", version="0.1.0", description="Prototype API for hourly balancing authority demand and walk-forward forecast evaluation.")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("API_CORS_ORIGINS","http://localhost:3000").split(","), allow_methods=["GET"], allow_headers=["*"])

def snapshot(authority: str) -> pd.DataFrame:
 db=None
 try:
  from .store import engine, query
  db=engine()
  if db:
   rows=query(authority)
   if rows: return pd.DataFrame([dict(r) for r in rows])
 except Exception:
  pass
 finally:
  if db: db.dispose()
 for path in (DATA/"processed"/f"{authority.lower()}.parquet", DATA/"raw"/f"{authority.lower()}.parquet"):
  if path.exists():
   frame=pd.read_parquet(path)
   return frame[frame.authority.eq(authority)].copy()
 return pd.DataFrame()

@app.get("/health")
def health():
 available=any((DATA/"raw").glob("*.parquet")) or any((DATA/"processed").glob("*.parquet"))
 try:
  from .store import engine, query
  db=engine()
  if db:
   try: available=available or bool(query("CISO"))
   finally: db.dispose()
 except Exception: pass
 return {"status":"ok","service":"gridpulse-api","version":app.version,"eia_configured":bool(os.getenv("EIA_API_KEY")),"dataset_available":available}

@app.get("/api/v1/authorities")
def authorities(): return AUTHORITIES

@app.get("/api/v1/history")
def history(authority:str=Query(...,min_length=4,max_length=4),start:str|None=None,end:str|None=None):
 if authority not in {a["id"] for a in AUTHORITIES}: raise HTTPException(404,"Unknown balancing authority. Use /api/v1/authorities.")
 frame=snapshot(authority)
 if frame.empty: return {"authority":authority,"source":"unavailable","points":[],"message":"No EIA-930 snapshot. Configure EIA_API_KEY and run ingestion."}
 frame["timestamp"]=pd.to_datetime(frame.timestamp,utc=True)
 if start: frame=frame[frame.timestamp>=pd.Timestamp(start)]
 if end: frame=frame[frame.timestamp<=pd.Timestamp(end)]
 points=frame.sort_values("timestamp").to_dict(orient="records")
 for item in points: item["timestamp"]=item["timestamp"].isoformat()
 return {"authority":authority,"source":"eia-930-snapshot","points":points}

@app.get("/api/v1/forecast")
def forecast(authority:str=Query(...,min_length=4,max_length=4),horizon:int=Query(24,ge=1,le=24)):
 frame=snapshot(authority)
 if frame.empty: return {"authority":authority,"model_version":"baseline-v0.1","source":"unavailable","forecasts":[],"message":"A forecast requires a local EIA-930 snapshot."}
 try:
  from .model import forecast as generate
  return {"authority":authority,"source":"eia-930-snapshot",**generate(frame,authority,horizon)}
 except ValueError as exc: raise HTTPException(422,str(exc))

@app.get("/api/v1/backtest/metrics")
def backtest_metrics(authority:str|None=None):
 path=DATA/"processed"/"backtest-metrics.json"
 results=None
 try:
  from .store import latest_evaluation
  results=latest_evaluation()
 except Exception: pass
 if results is None and path.exists(): results=json.loads(path.read_text())
 if results is None: return {"source":"unavailable","metrics":[],"message":"No evaluation run. See README.md for the reproducible command."}
 if authority: results["metrics"]=[m for m in results["metrics"] if m.get("authority")==authority]
 return results

@app.get("/api/v1/backtest/slices")
def backtest_slices(by:str=Query("horizon",pattern="^(authority|hour|season|horizon)$")):
 path=DATA/"processed"/"backtest-slices.json"
 payload=None
 try:
  from .store import latest_evaluation
  payload=latest_evaluation()
 except Exception: pass
 if payload is None and path.exists(): payload=json.loads(path.read_text())
 if payload is None: return {"source":"unavailable","group_by":by,"results":[],"message":"Run walk-forward evaluation to generate metric slices."}
 return {"source":payload.get("source","evaluation"),"group_by":by,"results":payload.get("slices",{}).get(by,[])}

@app.get("/api/v1/health/ingestion")
def ingestion_health():
 path=DATA/"processed"/"ingestion.json"
 try:
  from .store import latest_ingestion
  result=latest_ingestion()
  if result:return result
 except Exception: pass
 if not path.exists(): return {"status":"not_configured","last_success":None,"message":"No successful EIA ingestion recorded."}
 return json.loads(path.read_text())
