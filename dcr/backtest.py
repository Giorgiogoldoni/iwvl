from __future__ import annotations
import json
from pathlib import Path
import warnings
import numpy as np
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "universe.json").read_text())
COST = CFG["transaction_cost_bps"] / 10000
N = CFG["max_positions"]

def download(tickers):
    frames = {}
    for ticker in tickers:
        try:
            s = yf.download(ticker, period=CFG["period"], auto_adjust=True,
                            progress=False, threads=False)["Close"]
            if isinstance(s, pd.DataFrame):
                s = s.iloc[:, 0]
            s = s.dropna()
            if len(s) >= 260:
                frames[ticker] = s.rename(ticker)
        except Exception as exc:
            warnings.warn(f"{ticker}: {exc}")
    if not frames:
        raise RuntimeError("Nessuna serie storica valida: controllo dati fallito.")
    return pd.concat(frames.values(), axis=1).sort_index().ffill(limit=3)

def monthly_prices(daily):
    return daily.resample("ME").last().dropna(how="all")

def pick(scores, eligible, n=N):
    ranked = scores.where(eligible).dropna().sort_values(ascending=False)
    names = ranked.head(n).index.tolist()
    return pd.Series(1/len(names), index=names) if names else pd.Series(dtype=float)

def build_weights(prices, benchmark, defensive):
    monthly = monthly_prices(prices)
    ret = monthly.pct_change()
    roc3 = monthly / monthly.shift(3) - 1
    roc12 = monthly / monthly.shift(12) - 1
    mom_score = monthly / monthly.shift(1) / (monthly.shift(12) / monthly.shift(13)) - 1
    contra_ok = (roc12 < 0) & (roc3 > 0)
    mom_ok = roc12.notna() & (roc12 > 0)

    b = monthly[benchmark] if benchmark in monthly else None
    if b is None:
        raise RuntimeError(f"Benchmark {benchmark} assente: backtest interrotto.")
    b_ma = b.rolling(10, min_periods=10).mean()
    active_regime = (b > b_ma) & (b.pct_change(3) > 0)

    columns = [c for c in monthly.columns if c not in {benchmark, defensive}]
    weights = {k: pd.DataFrame(0.0, index=monthly.index, columns=monthly.columns)
               for k in ["momentum", "contrarian", "dcr"]}
    prev = {k: pd.Series(0.0, index=monthly.columns) for k in weights}

    for dt in monthly.index:
        m = pick(mom_score.loc[dt, columns], mom_ok.loc[dt, columns])
        c = pick(roc3.loc[dt, columns], contra_ok.loc[dt, columns])
        if len(m):
            weights["momentum"].loc[dt, m.index] = m.values
        if len(c):
            weights["contrarian"].loc[dt, c.index] = c.values
        if not bool(active_regime.loc[dt]):
            if defensive in monthly.columns:
                weights["dcr"].loc[dt, defensive] = 1.0
        else:
            if len(m):
                weights["dcr"].loc[dt, m.index] += 0.75 * m
            if len(c):
                weights["dcr"].loc[dt, c.index] += 0.25 * c
            total = weights["dcr"].loc[dt].sum()
            if total > 0:
                weights["dcr"].loc[dt] /= total
        # I segnali a fine mese sono applicati al mese successivo.
    return monthly, ret, {k: v.shift(1).fillna(0) for k, v in weights.items()}, active_regime

def metrics(r):
    r = r.dropna()
    if len(r) < 2:
        return {}
    wealth = (1+r).cumprod()
    years = len(r)/12
    dd = wealth/wealth.cummax()-1
    vol = r.std(ddof=1)*np.sqrt(12)
    sharpe = (r.mean()*12)/(vol if vol else np.nan)
    return {
        "mesi": int(len(r)), "rendimento_totale_pct": round((wealth.iloc[-1]-1)*100,2),
        "cagr_pct": round((wealth.iloc[-1]**(1/years)-1)*100,2) if years>0 else None,
        "max_drawdown_pct": round(dd.min()*100,2),
        "volatilita_annua_pct": round(vol*100,2),
        "sharpe_rf0": round(sharpe,2) if np.isfinite(sharpe) else None,
        "mesi_positivi_pct": round((r>0).mean()*100,1)
    }

def main():
    tickers = list(dict.fromkeys(CFG["tickers"] + [CFG["benchmark"], CFG["defensive"]]))
    daily = download(tickers)
    monthly, rets, weights, regime = build_weights(daily, CFG["benchmark"], CFG["defensive"])
    out = {"generated_utc": pd.Timestamp.utcnow().isoformat(),
           "status": "pilot_results_not_yet_validated",
           "universe_status": CFG["status"], "cost_bps_per_turnover": CFG["transaction_cost_bps"],
           "available_tickers": list(daily.columns), "missing_tickers": [t for t in tickers if t not in daily],
           "strategies": {}, "notes": [
             "Paniere pilota non esaustivo: non equivale a tutti gli ETF UCITS.",
             "Backtest preliminare soggetto a survivorship, disponibilita dati e bias di selezione.",
             "Segnale calcolato a fine mese e applicato dal mese successivo."
           ]}
    for name, w in weights.items():
        turnover = w.diff().abs().sum(axis=1).fillna(w.abs().sum(axis=1))
        gross = (w * rets).sum(axis=1).fillna(0)
        net = gross - turnover * COST
        out["strategies"][name] = {"metrics": metrics(net), "metrics_last_5y": metrics(net.tail(60)), "monthly_returns": [
            {"date": d.strftime("%Y-%m-%d"), "return_pct": round(float(v)*100,5)}
            for d,v in net.dropna().items()]}
    benchmark_ret = rets[CFG["benchmark"]].fillna(0)
    out["strategies"]["ACWI_buy_hold"] = {"metrics": metrics(benchmark_ret), "metrics_last_5y": metrics(benchmark_ret.tail(60)), "monthly_returns": [
        {"date": d.strftime("%Y-%m-%d"), "return_pct": round(float(v)*100,5)}
        for d,v in benchmark_ret.dropna().items()]}
    out["regime_active_months_pct"] = round(float(regime.mean()*100),1)
    out["data_start"] = str(monthly.dropna(how="all").index.min().date())
    out["data_end"] = str(monthly.dropna(how="all").index.max().date())
    (ROOT / "results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k:v.get("metrics",{}) for k,v in out["strategies"].items()}, indent=2))
if __name__ == "__main__":
    main()
