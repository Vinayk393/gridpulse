"""Small PostgreSQL store for serving durable EIA-930 observations."""
import os
import json
from sqlalchemy import create_engine, text

def engine():
    url=os.getenv("DATABASE_URL")
    if url and url.startswith("postgresql://"): url="postgresql+psycopg://"+url[len("postgresql://"):]
    return create_engine(url,pool_pre_ping=True) if url else None

def ensure_schema(db):
    with db.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS demand_hourly (
            authority CHAR(4) NOT NULL, timestamp TIMESTAMPTZ NOT NULL,
            period_local TEXT NOT NULL, demand_mw DOUBLE PRECISION NOT NULL,
            source TEXT NOT NULL DEFAULT 'EIA-930', retrieved_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (authority,timestamp))"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS ingestion_runs (
            authority CHAR(4) PRIMARY KEY, payload JSONB NOT NULL)"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS evaluation_reports (
            report_key TEXT PRIMARY KEY, payload JSONB NOT NULL)"""))

def upsert(db, frame):
    ensure_schema(db)
    stmt=text("""INSERT INTO demand_hourly(authority,timestamp,period_local,demand_mw,source,retrieved_at)
      VALUES(:authority,:timestamp,:period_local,:demand_mw,:source,:retrieved_at)
      ON CONFLICT(authority,timestamp) DO UPDATE SET period_local=EXCLUDED.period_local,
      demand_mw=EXCLUDED.demand_mw,source=EXCLUDED.source,retrieved_at=EXCLUDED.retrieved_at""")
    records=frame.to_dict(orient="records")
    with db.begin() as conn:
        for i in range(0,len(records),1000): conn.execute(stmt,records[i:i+1000])

def query(authority,start=None,end=None):
    db=engine()
    if not db:return None
    ensure_schema(db)
    sql="SELECT authority,timestamp,period_local,demand_mw,source,retrieved_at FROM demand_hourly WHERE authority=:authority"
    params={"authority":authority}
    if start: sql+=" AND timestamp>=:start";params["start"]=start
    if end: sql+=" AND timestamp<=:end";params["end"]=end
    with db.connect() as conn: return conn.execute(text(sql+" ORDER BY timestamp"),params).mappings().all()

def save_ingestion(db,payload):
    ensure_schema(db)
    with db.begin() as conn:
        conn.execute(text("""INSERT INTO ingestion_runs(authority,payload) VALUES(:authority,CAST(:payload AS JSONB))
          ON CONFLICT(authority) DO UPDATE SET payload=EXCLUDED.payload"""),
          {"authority":payload["authority"],"payload":json.dumps(payload)})

def latest_ingestion():
    db=engine()
    if not db:return None
    try:
        ensure_schema(db)
        with db.connect() as conn:
            row=conn.execute(text("SELECT payload FROM ingestion_runs ORDER BY payload->>'last_success' DESC LIMIT 1")).first()
            return row[0] if row else None
    finally: db.dispose()

def save_evaluation(db,payload):
    ensure_schema(db)
    report_key=",".join(sorted({m.get("authority","all") for m in payload.get("metrics",[])}))
    with db.begin() as conn:
        conn.execute(text("""INSERT INTO evaluation_reports(report_key,payload) VALUES(:key,CAST(:payload AS JSONB))
          ON CONFLICT(report_key) DO UPDATE SET payload=EXCLUDED.payload"""),
          {"key":report_key or "all","payload":json.dumps(payload)})

def latest_evaluation():
    db=engine()
    if not db:return None
    try:
        ensure_schema(db)
        with db.connect() as conn:
            row=conn.execute(text("SELECT payload FROM evaluation_reports ORDER BY payload->>'generated_at' DESC LIMIT 1")).first()
            return row[0] if row else None
    finally: db.dispose()
