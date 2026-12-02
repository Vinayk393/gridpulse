"""Expanding walk-forward evaluation: python -m app.evaluate --input data/raw/ciso.parquet."""
from __future__ import annotations
import argparse, json
from datetime import UTC, datetime
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error

ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/"data"/"processed"

def season(month:int)->str:
    return {12:"winter",1:"winter",2:"winter",3:"spring",4:"spring",5:"spring",6:"summer",7:"summer",8:"summer",9:"fall",10:"fall",11:"fall"}[month]

def evaluate(input_path:Path, min_train_days:int=60, test_fraction:float=.25, step_hours:int=24, output_dir:Path|None=None)->dict:
    output_dir = output_dir or OUT
    frame=pd.read_parquet(input_path)
    required={"timestamp","demand_mw","authority"}
    if not required.issubset(frame.columns): raise ValueError(f"Input must contain {sorted(required)}")
    frame=frame.dropna(subset=["timestamp","demand_mw"]).copy()
    frame["timestamp"]=pd.to_datetime(frame.timestamp,utc=True)
    frame=frame.sort_values("timestamp").drop_duplicates(["authority","timestamp"]).reset_index(drop=True)
    frame=frame[frame.demand_mw>0]
    if frame.empty: raise ValueError("No positive demand observations remain after validation.")
    records=[]
    for authority, group in frame.groupby("authority"):
        g=group.sort_values("timestamp").reset_index(drop=True)
        if len(g)<min_train_days*24+48: raise ValueError(f"{authority} needs at least {min_train_days*24+48} hourly rows; found {len(g)}.")
        y=g.demand_mw.astype(float).to_numpy(); ts=g.timestamp
        if not (ts.diff().dropna()==pd.Timedelta(hours=1)).all():
            raise ValueError("Evaluation requires a contiguous hourly UTC series; resolve missing hours explicitly.")
        local=ts.dt.tz_convert({"CISO":"America/Los_Angeles","ERCO":"America/Chicago","PJM":"America/New_York","NYIS":"America/New_York","MISO":"America/Chicago","SWPP":"America/Chicago"}.get(authority,"UTC"))
        # A target row can only use lag observations at or before its forecast origin.
        hour=local.dt.hour.to_numpy(); dow=local.dt.dayofweek.to_numpy(); month=local.dt.month.to_numpy()
        # X[t] describes target t and lags t-1, t-24, t-168, t-336.
        X=np.column_stack([np.roll(y,1),np.roll(y,24),np.roll(y,168),np.roll(y,336),hour,dow,month,
                           np.sin(2*np.pi*hour/24),np.cos(2*np.pi*hour/24),np.sin(2*np.pi*dow/7),np.cos(2*np.pi*dow/7)])
        X[:336]=np.nan
        test_start=max(int(len(g)*(1-test_fraction)),min_train_days*24)
        # Origins are spaced by a day; every compared model gets identical target rows.
        for origin in range(test_start,len(g)-24+1,step_hours):
            train_ix=np.arange(336,origin)
            valid_train=train_ix[np.isfinite(X[train_ix]).all(axis=1)]
            if len(valid_train)<min_train_days*24: continue
            model=GradientBoostingRegressor(n_estimators=80,max_depth=2,learning_rate=.04,loss="squared_error",random_state=17)
            q10=GradientBoostingRegressor(n_estimators=60,max_depth=2,learning_rate=.04,loss="quantile",alpha=.1,random_state=17)
            q90=GradientBoostingRegressor(n_estimators=60,max_depth=2,learning_rate=.04,loss="quantile",alpha=.9,random_state=17)
            model.fit(X[valid_train],y[valid_train]);q10.fit(X[valid_train],y[valid_train]);q90.fit(X[valid_train],y[valid_train])
            # Forecast recursively: the t−1 lag for steps 2–24 is a prior
            # prediction, never the held-out actual value.
            forecast_history=y.copy();forecast_history[origin:]=np.nan;preds=[];lo=[];hi=[]
            for h in range(1,25):
                t=origin+h-1
                features=np.array([[forecast_history[t-1],y[t-24],y[t-168],y[t-336],
                    hour[t],dow[t],month[t],np.sin(2*np.pi*hour[t]/24),np.cos(2*np.pi*hour[t]/24),
                    np.sin(2*np.pi*dow[t]/7),np.cos(2*np.pi*dow[t]/7)]],dtype=float)
                prediction=float(model.predict(features)[0])
                preds.append(prediction);lo.append(float(q10.predict(features)[0]));hi.append(float(q90.predict(features)[0]))
                forecast_history[t]=prediction
            actual=y[origin:origin+24]
            persist=np.repeat(y[origin-1],24)
            seasonal=y[origin-24:origin].copy()
            for h in range(24):
                records.append({"authority":authority,"origin":ts.iloc[origin].isoformat(),"target_time":ts.iloc[origin+h].isoformat(),"last_observed_time":ts.iloc[origin-1].isoformat(),"horizon":h+1,"hour_local":int(hour[origin+h]),"season":season(int(month[origin+h])),"actual":float(actual[h]),"model":float(preds[h]),"lower":float(lo[h]),"upper":float(hi[h]),"persistence":float(persist[h]),"seasonal_naive":float(seasonal[h])})
    if not records: raise ValueError("No walk-forward folds were produced. Increase snapshot length or adjust --min-train-days.")
    result=pd.DataFrame(records)
    output_dir.mkdir(parents=True,exist_ok=True)
    result.to_json(output_dir/"predictions.json",orient="records",indent=2)
    metrics=[]
    for name,col in [("gradient_boosting","model"),("persistence","persistence"),("seasonal_naive_24h","seasonal_naive")]:
        for authority,subset in result.groupby("authority"):
            err=np.abs(subset.actual-subset[col]);wape=float(err.sum()/subset.actual.abs().sum()*100)
            row={"authority":str(authority),"model":name,"mae_mw":float(mean_absolute_error(subset.actual,subset[col])),"wape_percent":wape,"n_predictions":int(len(subset))}
            if name=="gradient_boosting": row["nominal_interval_coverage_percent"]=float(((subset.actual>=subset.lower)&(subset.actual<=subset.upper)).mean()*100)
            metrics.append(row)
    slices={}
    for key,group_cols in {"authority":["authority"],"hour":["hour_local"],"season":["season"],"horizon":["horizon"]}.items():
        slices[key]=[]
        for labels,subset in result.groupby(group_cols):
            if not isinstance(labels,tuple):labels=(labels,)
            e=np.abs(subset.actual-subset.model)
            slices[key].append({**dict(zip(group_cols,[x.item() if hasattr(x,"item") else x for x in labels])),"mae_mw":float(e.mean()),"wape_percent":float(e.sum()/subset.actual.abs().sum()*100),"coverage_percent":float(((subset.actual>=subset.lower)&(subset.actual<=subset.upper)).mean()*100),"n_predictions":int(len(subset))})
    payload={"source":"eia-930-snapshot","generated_at":datetime.now(UTC).isoformat(),"input":str(input_path),"split":{"strategy":"expanding walk-forward","test_fraction":test_fraction,"minimum_train_days":min_train_days,"fold_step_hours":step_hours,"horizon_hours":24},"metrics":metrics,"slices":slices}
    output_dir.mkdir(parents=True,exist_ok=True)
    (output_dir/"backtest-metrics.json").write_text(json.dumps(payload,indent=2));(output_dir/"backtest-slices.json").write_text(json.dumps({"source":"eia-930-snapshot","slices":slices},indent=2))
    for authority, subset in result.groupby("authority"):
        residuals=pd.DataFrame({"absolute_error_mw":np.abs(subset.actual-subset.model)})
        residual_path=output_dir/f"{str(authority).lower()}-residuals.parquet"
        tmp=residual_path.with_suffix(".parquet.tmp");residuals.to_parquet(tmp,index=False);tmp.replace(residual_path)
    try:
        from .store import engine, save_evaluation
        db=engine()
        if db:
            try: save_evaluation(db,payload)
            finally: db.dispose()
    except Exception as exc: print(f"PostgreSQL result storage skipped: {exc}")
    try:
        import mlflow
        mlflow.set_tracking_uri(__import__("os").getenv("MLFLOW_TRACKING_URI","file:../mlruns"))
        mlflow.set_experiment("gridpulse-walk-forward")
        with mlflow.start_run():
            mlflow.log_params({"model":"gradient_boosting","horizon_hours":24,"min_train_days":min_train_days,"fold_step_hours":step_hours})
            for item in metrics:
                for metric_name,value in item.items():
                    if isinstance(value,(float,int)):mlflow.log_metric(f"{item['model']}.{metric_name}",value)
    except Exception as exc: print(f"MLflow tracking skipped: {exc}")
    return payload

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--input",type=Path,required=True);parser.add_argument("--min-train-days",type=int,default=60);parser.add_argument("--test-fraction",type=float,default=.25);parser.add_argument("--step-hours",type=int,default=24);parser.add_argument("--output-dir",type=Path)
    args=parser.parse_args();payload=evaluate(args.input,args.min_train_days,args.test_fraction,args.step_hours,args.output_dir)
    print(json.dumps(payload["metrics"],indent=2))
if __name__=="__main__":main()
