#!/usr/bin/env python3
"""Audit KAMAL5 originale BIGCHATGPT vs varianti KAMA Cloud su IWVL.
Segnali alla chiusura, esecuzione all'open della seduta successiva: niente look-ahead.
Il lato short di KAMAL5 aggiorna lo stato del sistema ma non produce P&L short.
"""
import json, math
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/charts/IWVL_MI.json"
OUT = ROOT / "data/kamal5_cloud_audit.json"

def metrics(name, dates, opens, closes, highs, lows, cloud, mode):
    n = len(closes)
    pos = 0  # 0 flat, 1 long, -1 short-state (BIGCHATGPT parity)
    entry = None
    trades = []
    equity = [1.0] * n
    value = 1.0
    pending = None
    daily = [0.0] * n
    entries = exits = 0

    for i in range(n):
        # Esecuzione degli ordini generati alla chiusura precedente.
        if pending and i > 0:
            action = pending
            if action == "BUY" and entry is None:
                entry = float(opens[i]); entries += 1
            elif action == "SELL" and entry is not None:
                px = float(opens[i])
                ret = px / entry - 1.0
                trades.append({"entry_date": dates[entry_i], "exit_date": dates[i],
                               "entry": round(entry, 4), "exit": round(px, 4),
                               "return_pct": round(ret * 100, 3), "status": "closed"})
                value *= (1.0 + ret); entry = None; exits += 1
        pending = None

        # Mark-to-market giornaliero: rendimento close-to-close quando investito.
        if i > 0 and entry is not None:
            daily[i] = closes[i] / closes[i-1] - 1.0
        equity[i] = value * (closes[i] / entry if entry is not None else 1.0)

        if i < 5:
            continue
        hh = max(highs[i-5:i]); ll = min(lows[i-5:i])
        buy = closes[i] > hh and pos != 1
        sell = closes[i] < ll and pos != -1
        cloud_bull = bool(cloud[i])

        if mode in ("entry_filter", "entry_filter_cloud_exit"):
            buy = buy and cloud_bull
        if mode == "entry_filter_cloud_exit" and entry is not None and not cloud_bull:
            pending = "SELL"
            pos = -1  # cloud exit: resetta lo stato per consentire il prossimo breakout BUY.
        elif sell:
            pos = -1
            if entry is not None:
                pending = "SELL"
        elif buy:
            pos = 1
            if entry is None:
                pending = "BUY"
                entry_i = i + 1

    # Valorizza l'eventuale posizione aperta all'ultima chiusura.
    if entry is not None:
        ret = closes[-1] / entry - 1.0
        trades.append({"entry_date": dates[entry_i], "exit_date": dates[-1],
                       "entry": round(entry, 4), "exit": round(float(closes[-1]), 4),
                       "return_pct": round(ret * 100, 3), "status": "open"})
        equity[-1] = value * (1.0 + ret)

    closed = [t for t in trades if t["status"] == "closed"]
    rets = [t["return_pct"] for t in trades]
    peak = 1.0; maxdd = 0.0
    for e in equity:
        peak = max(peak, e)
        if peak > 0: maxdd = min(maxdd, e / peak - 1.0)
    years = max((n - 1) / 252.0, 1/252)
    total = equity[-1] - 1.0
    cagr = (equity[-1] ** (1 / years) - 1) if equity[-1] > 0 else -1
    return {
        "name": name, "trades": len(trades), "closed_trades": len(closed),
        "open_trade": any(t["status"] == "open" for t in trades),
        "win_rate_pct": round(100 * sum(x > 0 for x in [t["return_pct"] for t in closed]) / len(closed), 2) if closed else None,
        "avg_trade_pct": round(statistics.mean([t["return_pct"] for t in closed]), 3) if closed else None,
        "median_trade_pct": round(statistics.median([t["return_pct"] for t in closed]), 3) if closed else None,
        "total_return_pct": round(total * 100, 2), "cagr_pct": round(cagr * 100, 2),
        "max_drawdown_pct": round(maxdd * 100, 2),
        "exposure_pct": round(100 * sum(1 for x in equity if x != 1.0) / n, 2),
        "last_equity": round(equity[-1], 5), "trade_log": trades[-30:]
    }

def main():
    d = json.loads(DATA.read_text())
    dates = d["date"]; opens = list(map(float, d["open"])); highs = list(map(float, d["high"]))
    lows = list(map(float, d["low"])); closes = list(map(float, d["close"]))
    cloud = [bool(x) for x in d["kama_cloud_bullish"]]
    if not (len(dates) == len(opens) == len(highs) == len(lows) == len(closes) == len(cloud)):
        raise ValueError("Serie OHLC/Cloud con lunghezze diverse")
    if len(dates) < 120: raise ValueError("Storico insufficiente per l'audit")
    # KAMAL5: breakout a close; esecuzione all'open seguente.
    results = [
        metrics("KAMAL5 originale (BIGCHATGPT)", dates, opens, closes, highs, lows, cloud, "baseline"),
        metrics("KAMAL5 + filtro KAMA Cloud (uscita KAMAL5)", dates, opens, closes, highs, lows, cloud, "entry_filter"),
        metrics("KAMAL5 + filtro ingresso e uscita su Cloud bearish", dates, opens, closes, highs, lows, cloud, "entry_filter_cloud_exit"),
    ]
    bh = closes[-1] / closes[0] - 1
    out = {
        "updated": dates[-1], "ticker": "IWVL.MI", "bars": len(dates),
        "methodology": {
            "signal": "Chiusura sopra massimo o sotto minimo delle 5 barre precedenti; barra corrente esclusa.",
            "execution": "Open della seduta successiva al segnale; nessun uso del prezzo futuro.",
            "cloud": "Filtro rialzista = kama_cloud_bullish; variante 3 esce anche al primo close con Cloud bearish.",
            "short": "Lo stato short di KAMAL5 è replicato per la parità dei segnali, ma non si attribuiscono rendimenti short.",
            "costs": "Rendimenti lordi, senza commissioni, spread e slippage.",
            "limits": "Un solo ETF e circa due anni di dati: audit esplorativo, non prova di robustezza."
        },
        "buy_hold_return_pct": round(bh * 100, 2),
        "strategies": results
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({k:v for k,v in out.items() if k != "strategies"}, ensure_ascii=False))
    for x in results:
        print(x["name"], "trades=", x["trades"], "return=", x["total_return_pct"],
              "CAGR=", x["cagr_pct"], "MDD=", x["max_drawdown_pct"], "win=", x["win_rate_pct"])

if __name__ == "__main__":
    main()
