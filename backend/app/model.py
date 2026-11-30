"""Training and inference for the small gradient-boosting demand prototype."""
from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor

ZONES={"CISO":"America/Los_Angeles","ERCO":"America/Chicago","PJM":"America/New_York","NYIS":"America/New_York","MISO":"America/Chicago","SWPP":"America/Chicago"}

def _features(y:np.ndarray,t:int,hour:int,dow:int,month:int)->np.ndarray:
    return np.array([y[t-1],y[t-24],y[t-168],y[t-336],hour,dow,month,
        np.sin(2*np.pi*hour/24),np.cos(2*np.pi*hour/24),
        np.sin(2*np.pi*dow/7),np.cos(2*np.pi*dow/7)],dtype=float)

def forecast(frame:pd.DataFrame,authority:str,horizon:int=24)->dict:
    data=frame.sort_values("timestamp").dropna(subset=["demand_mw"]).copy()
    data["timestamp"]=pd.to_datetime(data.timestamp,utc=True)
    series=data.set_index("timestamp").demand_mw.astype(float).sort_index()
    series=series[~series.index.duplicated(keep="last")].asfreq("h")
    y=series.to_numpy(dtype=float); n=len(y); zone=ZONES.get(authority,"UTC")
    if n<24: raise ValueError("At least 24 hourly observations are needed to produce a forecast.")
    # Fit the stronger model only with complete lag rows and enough hourly history.
    if n>=336+500:
        local=series.index.tz_convert(zone); hour=local.hour.to_numpy(); dow=local.dayofweek.to_numpy(); month=local.month.to_numpy()
        train_x=[];train_y=[]
        for t in range(336,n):
            if not np.isfinite(y[t]): continue
            f=_features(y,t,int(hour[t]),int(dow[t]),int(month[t]))
            if np.isfinite(f).all(): train_x.append(f);train_y.append(y[t])
        if len(train_y)>=500:
            model=GradientBoostingRegressor(n_estimators=80,max_depth=2,learning_rate=.04,loss="squared_error",random_state=17)
            q10=GradientBoostingRegressor(n_estimators=60,max_depth=2,learning_rate=.04,loss="quantile",alpha=.1,random_state=17)
            q90=GradientBoostingRegressor(n_estimators=60,max_depth=2,learning_rate=.04,loss="quantile",alpha=.9,random_state=17)
            model.fit(train_x,train_y);q10.fit(train_x,train_y);q90.fit(train_x,train_y)
            history=y.copy();future=[]
            extended_index=pd.date_range(series.index[0],periods=n+horizon,freq="h",tz="UTC")
            local_future=extended_index.tz_convert(zone)
            for step in range(horizon):
                t=n+step
                f=_features(history,t,int(local_future[t].hour),int(local_future[t].dayofweek),int(local_future[t].month))
                if not np.isfinite(f).all(): break
                x=f.reshape(1,-1);value=float(model.predict(x)[0]);low=float(q10.predict(x)[0]);high=float(q90.predict(x)[0])
                history=np.append(history,value)
                future.append((value,min(low,high),max(low,high),extended_index[t]))
            if len(future)==horizon:
                return {"model_version":"gradient-boosting-v0.1","method":"gradient boosting with recursive lag features","interval":"quantile-regression 10th–90th percentiles","forecasts":[{"timestamp":ts.isoformat(),"forecast_mw":value,"lower_mw":max(0,low),"upper_mw":high,"persistence_mw":float(y[n-1]),"seasonal_naive_mw":float(y[n-24])} for value,low,high,ts in future]}
    # Small snapshots remain usable, but are explicitly labeled as a baseline fallback.
    last=float(y[np.flatnonzero(np.isfinite(y))[-1]]);future=[];history=y.copy()
    extended_index=pd.date_range(series.index[0],periods=n+horizon,freq="h",tz="UTC")
    for step in range(horizon):
        t=n+step;lag=t-24;value=float(history[lag]) if lag>=0 and np.isfinite(history[lag]) else (float(history[-1]) if np.isfinite(history[-1]) else last)
        width=abs(value)*.08;future.append({"timestamp":extended_index[t].isoformat(),"forecast_mw":value,"lower_mw":max(0,value-width),"upper_mw":value+width,"persistence_mw":last,"seasonal_naive_mw":value})
        history=np.append(history,value)
    return {"model_version":"seasonal-naive-v0.1-fallback","method":"seasonal naive; insufficient complete history for gradient boosting","interval":"uncalibrated ±8% prototype interval","forecasts":future}
