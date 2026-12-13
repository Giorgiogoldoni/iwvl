#!/usr/bin/env python3
"""Backtest PAC IWVL: finestre 12/24/36/60/120 mesi, senza look-ahead."""
import json, math
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).parent
SRC=ROOT/"data"/"charts"/"IWVL_MI.json"
OUT=ROOT/"pac_iwvl.json"
MONTHLY=300.0
TRADING_DAYS=252
HORIZONS=[12,24,36,60,120]

def xirr(flows):
    if len(flows)<2: return None
    t0=flows[0][0]
    def npv(rate):
        return sum(v/((1+rate)**((d-t0).days/365.25)) for d,v in flows)
    lo,hi=-0.999,10.0
    if npv(lo)*npv(hi)>0: return None
    for _ in range(160):
        mid=(lo+hi)/2
        if npv(mid)>0: lo=mid
        else: hi=mid
    return (lo+hi)/2

def max_drawdown(values):
    a=np.asarray(values,dtype=float)
    if not len(a): return None
    peaks=np.maximum.accumulate(a)
    dd=np.divide(a,peaks,out=np.ones_like(a),where=peaks!=0)-1
    return float(np.min(dd))

def pack(obj):
    return {k:(round(v,5) if isinstance(v,float) and math.isfinite(v) else None)
            for k,v in obj.items() if k!="shares"}

def run_period(all_df,months):
    end=all_df.date.iloc[-1]
    start=end-pd.DateOffset(months=months)
    df=all_df[all_df.date>=start].copy().reset_index(drop=True)
    if len(df)<20: raise ValueError(f"Storico insufficiente per {months} mesi")
    periods=pd.period_range(df.date.iloc[0].to_period("M"),df.date.iloc[-1].to_period("M"),freq="M")
    schedule=[]
    for m in periods:
        target=pd.Timestamp(year=m.year,month=m.month,day=15)
        ix=df.index[df.date>=target]
        if len(ix): schedule.append(int(ix[0]))
    if len(schedule)<max(6,months-1): raise ValueError(f"Rate insufficienti per {months} mesi: {len(schedule)}")
    total=MONTHLY*len(schedule)
    dates=df.date.tolist(); prices=df.close.to_numpy(float)
    raw_weights=[]
    for ix in schedule:
        dd=float(df.drawdown.iloc[ix-1]) if ix>0 and pd.notna(df.drawdown.iloc[ix-1]) else 0.0
        raw_weights.append(2.0 if dd<=-.20 else 1.75 if dd<=-.15 else 1.50 if dd<=-.10 else 1.25 if dd<=-.05 else 1.0)
    weights=[w*len(raw_weights)/sum(raw_weights) for w in raw_weights]
    schedule_map={ix:j for j,ix in enumerate(schedule)}

    def simulate(mode):
        shares=0.0; cash=0.0; flows=[]; values=[]; nav_curve=[]; invested_market=0.0; unit_nav=1.0
        for i in range(len(df)):
            contribution=0.0
            if i in schedule_map:
                j=schedule_map[i]; contribution=MONTHLY; cash+=contribution
                flows.append((dates[i],-contribution))
                if mode=="fixed": buy=cash
                elif mode=="dynamic": buy=min(cash,MONTHLY*weights[j])
                else: buy=0.0
                shares+=buy/prices[i]; cash-=buy; invested_market+=buy
            # PAC tecnico: investe anche tra due rate, al primo close con condizione vera.
            if mode=="conditional" and cash>0 and bool(df.eligible.iloc[i]):
                buy=cash; shares+=buy/prices[i]; cash=0.0; invested_market+=buy
            value=shares*prices[i]+cash
            if values:
                prev=values[-1]
                daily_return=(value-contribution-prev)/prev if prev>0 else 0.0
                unit_nav*=1+daily_return
            values.append(value); nav_curve.append(unit_nav)
        # Il PAC dinamico investe l'eventuale residuo nell'ultima seduta per utilizzare il budget.
        if mode=="dynamic" and cash>0:
            shares+=cash/prices[-1]; invested_market+=cash; cash=0.0
            values[-1]=shares*prices[-1]
        final=float(values[-1]); flows.append((dates[-1],final))
        return {"final":final,"invested":total,"cash":float(cash),"shares":float(shares),
                "irr":xirr(flows),"mdd":max_drawdown(nav_curve),"invested_to_market":float(invested_market)}

    fixed=simulate("fixed"); dynamic=simulate("dynamic"); technical=simulate("conditional")
    first=schedule[0]; lump_shares=total/prices[first]
    lump_values=lump_shares*prices[first:]
    lump_flows=[(dates[first],-total),(dates[-1],float(lump_values[-1]))]
    lump={"final":float(lump_values[-1]),"invested":total,"cash":0.0,"shares":float(lump_shares),
          "irr":xirr(lump_flows),"mdd":max_drawdown(lump_values/lump_values[0]),"invested_to_market":total}
    return {
      "start":dates[0].strftime("%Y-%m-%d"),"end":dates[-1].strftime("%Y-%m-%d"),
      "observations":len(df),"installments":len(schedule),"total_contributed_eur":round(total,2),
      "strategies":{"buy_hold_lump_sum":pack(lump),"pac_fixed":pack(fixed),
                    "pac_dynamic_drawdown":pack(dynamic),"pac_kama5_cloud":pack(technical)}
    }

def main():
    raw=json.loads(SRC.read_text(encoding="utf-8"))
    df=pd.DataFrame({"date":pd.to_datetime(raw["date"]),"close":raw["close"],
                     "kama5":raw.get("kama5"),"cloud_bull":raw.get("kama_cloud_bullish")})
    df=df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    if len(df)<260: raise ValueError(f"Storico insufficiente: {len(df)} sedute")
    # Drawdown rolling calcolato prima di ritagliare le finestre, così usa lo storico precedente.
    df["rolling_high"]=df.close.rolling(TRADING_DAYS,min_periods=20).max()
    df["drawdown"]=df.close/df.rolling_high-1
    df["eligible"]=df.cloud_bull.fillna(False).astype(bool) & (df.close>df.kama5)
    periods={f"{h}m":run_period(df,h) for h in HORIZONS}
    full=periods["120m"]
    result={
      "generated_at":pd.Timestamp.now(tz="UTC").isoformat(),"ticker":"IWVL.MI","currency":"EUR",
      "monthly_contribution_eur":MONTHLY,"execution_rule":"Prima chiusura disponibile dal giorno 15 del mese; acquisto al close.",
      "dynamic_rule":"Moltiplicatore 1,00x; 1,25x da drawdown -5%; 1,50x da -10%; 1,75x da -15%; 2,00x da -20%. Pesi normalizzati a media 1; liquidità residua riportata ai mesi successivi e investita nell'ultima seduta.",
      "technical_rule":"Le rate si accumulano in liquidità e vengono investite al primo close in cui Cloud è bullish e close > KAMA5, anche tra due date di versamento.",
      "periods":periods,"start":full["start"],"end":full["end"],"observations":len(df),
      "installments":full["installments"],"total_contributed_eur":full["total_contributed_eur"],
      "strategies":full["strategies"],
      "limitations":["Risultati teorici, senza commissioni, spread, fiscalità o interessi sulla liquidità.",
        "Buy & Hold investe l'intero capitale alla prima data, quindi ha esposizione anticipata rispetto al PAC.",
        "Il PAC KAMA5 + Cloud può terminare con liquidità non investita; tale liquidità è inclusa nel valore finale.",
        "Drawdown PAC calcolato su una curva NAV che neutralizza i versamenti; risultati dipendono dallo storico Yahoo Finance."]
    }
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__": main()
