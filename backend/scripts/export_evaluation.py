"""Export auditable public results; run from the repository root."""
import hashlib, json, subprocess, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
import importlib.metadata

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'frontend/public/evaluation'
METHODS={'gradient_boosting':'model','persistence':'persistence','seasonal_naive_24h':'seasonal_naive'}
def metrics(rows):
    result=[]
    for name,col in METHODS.items():
        error=sum(abs(r['actual']-r[col]) for r in rows)
        result.append(dict(model=name,mae_mw=error/len(rows),wape_percent=100*error/sum(abs(r['actual']) for r in rows),n_predictions=len(rows),**({'coverage_percent':100*sum(r['lower']<=r['actual']<=r['upper'] for r in rows)/len(rows)} if col=='model' else {})))
    return result

def export():
    import pandas as pd
    raw=ROOT/'backend/data/raw/ciso.parquet'; source=ROOT/'backend/data/processed'
    rows=json.loads((source/'predictions.json').read_text()); old=json.loads((source/'backtest-metrics.json').read_text())
    frame=pd.read_parquet(raw); ts=pd.to_datetime(frame.timestamp,utc=True)
    bundle={'manifest':{'source':'EIA-930 hourly demand snapshot','authority':'CISO','timezone':'America/Los_Angeles','timestamp_timezone':'UTC','data_start':ts.min().isoformat(),'data_end':ts.max().isoformat(),'observations':len(frame),'dataset_sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),'configuration':old['split'],'code_version':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'evaluator_sha256':hashlib.sha256((ROOT/'backend/app/evaluate.py').read_bytes()).hexdigest(),'dependencies':{p:importlib.metadata.version(p) for p in ['pandas','numpy','scikit-learn']},'exported_at':datetime.now(timezone.utc).isoformat(),'origin_definition':'First target timestamp; latest observed timestamp is one hour earlier.','nominal_coverage_percent':80,'overlapping_windows':False},'summary':metrics(rows),'predictions':rows,'history':[{'timestamp':t.isoformat(),'actual':float(v)} for t,v in zip(ts,frame.demand_mw)],'horizon':[{'horizon':h,'metrics':metrics([r for r in rows if r['horizon']==h])} for h in range(1,25)]}
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'bundle.json').write_text(json.dumps(bundle,indent=2,allow_nan=False)+'\n')
    validate(bundle)
    print(json.dumps(bundle['summary'],indent=2))

def validate(b):
    import math
    def finite(v):
        if isinstance(v,float): assert math.isfinite(v)
        elif isinstance(v,dict):
            for x in v.values(): finite(x)
        elif isinstance(v,list):
            for x in v: finite(x)
    finite(b)
    rows=b['predictions']; assert metrics(rows)==b['summary']
    seen=set()
    history={datetime.fromisoformat(r['timestamp']):r['actual'] for r in b['history']}
    ordered=sorted(history)
    assert len(history)==b['manifest']['observations']
    assert all(y-x==timedelta(hours=1) for x,y in zip(ordered,ordered[1:]))
    for r in rows:
        origin=datetime.fromisoformat(r['origin']); target=datetime.fromisoformat(r['target_time'])
        assert target==origin+timedelta(hours=r['horizon']-1)
        assert datetime.fromisoformat(r['last_observed_time'])==origin-timedelta(hours=1)
        assert r['actual']==history[target]
        assert r['persistence']==history[origin-timedelta(hours=1)]
        assert r['seasonal_naive']==history[target-timedelta(hours=24)]
        for lag in [24,168,336]:
            assert target-timedelta(hours=lag)<origin
            assert target-timedelta(hours=lag) in history
        # Lag 1 is observed at horizon 1 and recursively predicted thereafter.
        key=(r['authority'],r['target_time']); assert key not in seen; seen.add(key)
    for x in b['horizon']: assert metrics([r for r in rows if r['horizon']==x['horizon']])==x['metrics']
    print(f"Validated {len(rows)} aligned targets; all summaries recomputed.")
if __name__=='__main__':
    if '--check' in sys.argv: validate(json.loads((OUT/'bundle.json').read_text(),parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x))))
    else: export()
