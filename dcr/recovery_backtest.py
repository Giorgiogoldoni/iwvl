from __future__ import annotations
import csv, json, re, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent
CORE_URL = "https://raw.githubusercontent.com/Giorgiogoldoni/core/main/data/tickers_universe.json"
SNIPER_URL = "https://raw.githubusercontent.com/Giorgiogoldoni/sniperchatgpt/main/data/instrument_universe.json"
ISHARES = re.compile(r"ISHARES|^ISH|^IS[. ]", re.I)
MIN_DRAWDOWN = 0.05
BATCH_SIZE = 40

def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DCR-recovery-research/1.0"})
    with urllib.request.urlopen(req, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))

def load_universe():
    core = get_json(CORE_URL)["instruments"]
    sniper_doc = get_json(SNIPER_URL)
    sniper = sniper_doc["instruments"]
    mi_isins = {x.get("isin") for x in core if x.get("ticker_yf", "").endswith(".MI")}
    big_rows = [x for x in core if x.get("ticker_yf", "").endswith(".MI") or
                (x.get("ticker_yf", "").endswith(".DE") and ISHARES.search(x.get("name", "")) and x.get("isin") not in mi_isins)]
    merged = {}
    for x in big_rows:
        t = x["ticker_yf"]
        merged[t] = {"ticker": t, "name": x.get("name", ""), "sources": ["BIGCHATGPT"],
                     "groups": [x.get("asset_class") or "non_classificato"],
                     "asset_class": x.get("asset_class") or "non_classificato",
                     "leveraged": bool(x.get("is_leveraged")), "commodity": False, "short": False, "isin": x.get("isin")}
    for x in sniper:
        t = x.get("yahoo")
        if not t: continue
        row = merged.setdefault(t, {"ticker": t, "name": x.get("name", ""), "sources": [],
                                     "groups": [], "asset_class": "non_classificato", "leveraged": False, "commodity": False, "short": False, "isin": None})
        if "SNIPERCHATGPT" not in row["sources"]: row["sources"].append("SNIPERCHATGPT")
        group = x.get("classification") or "SNIPER"
        if group not in row["groups"]: row["groups"].append(group)
        row["leveraged"] = row["leveraged"] or bool(x.get("leveraged"))
        row["commodity"] = row["commodity"] or bool(x.get("commodity"))
        row["short"] = row["short"] or bool(x.get("short"))
        if not row["name"]: row["name"] = x.get("name", "")
    return sorted(merged.values(), key=lambda x: x["ticker"]), {
        "core_instruments": len(core), "big_selected": len(big_rows),
        "sniper_instruments": len(sniper), "combined_unique": len(merged),
        "big_sniper_overlap": len(big_rows) + len(sniper) - len(merged),
        "sniper_as_of": sniper_doc.get("as_of")}

def download_prices(tickers):
    frames = {}
    for start in range(0, len(tickers), BATCH_SIZE):
        batch = tickers[start:start+BATCH_SIZE]
        try:
            raw = yf.download(batch, period="max", interval="1d", auto_adjust=True,
                              group_by="ticker", threads=True, progress=False, timeout=45)
            for ticker in batch:
                try:
                    if raw is None or raw.empty: continue
                    data = raw[ticker] if isinstance(raw.columns, pd.MultiIndex) else raw
                    if isinstance(data, pd.DataFrame) and "Close" in data:
                        close = data["Close"].dropna()
                        close = close[~close.index.duplicated(keep="last")].sort_index()
                        if len(close) >= 60: frames[ticker] = close.rename(ticker)
                except Exception: pass
        except Exception as exc:
            print(f"Batch {start}-{start+len(batch)}: {exc}", flush=True)
        print(f"Download {min(start+len(batch),len(tickers))}/{len(tickers)}; validi {len(frames)}", flush=True)
        time.sleep(1)
    return frames

def classify_category(meta):
    name = (meta.get("name", "") + " " + " ".join(meta.get("groups", []))).upper()
    if meta.get("commodity") or any(k in name for k in ["GOLD", "SILVER", "COPPER", "OIL", "BRENT", "WTI", "NATURAL GAS", "WHEAT", "CORN", "COFFEE", "PALLADIUM", "PLATINUM", "COMMODIT"]):
        return "materie_prime"
    if meta.get("leveraged") or meta.get("short") or any(k in name for k in ["LEVA_LONG", "LEVA_SHORT", "3X", "2X", "5X", "DAILY SHORT", "DAILY LEV"]):
        return "leva_e_short"
    if meta.get("asset_class") == "bond" or any(k in name for k in ["BOND", "TREASURY", "GOVERNMENT", "CORPORATE", "GILT", "BTP"]):
        return "obbligazionari"
    geo = ["USA", "UNITED STATES", "EUROPE", "EURO STOXX", "GERMANY", "FRANCE", "ITALY", "JAPAN", "CHINA", "INDIA", "BRAZIL", "MEXICO", "KOREA", "TAIWAN", "AUSTRALIA", "CANADA", "UK ", "UNITED KINGDOM", "EMERGING", "FRONTIER", "ASIA", "PACIFIC", "WORLD", "GLOBAL", "COUNTRY", "FTSE MIB", "DAX", "NIKKEI", "NASDAQ", "S&P 500", "MSCI ACWI"]
    if any(k in name for k in geo):
        return "geografici_globali"
    thematic = ["TECH", "TECHNOLOGY", "AI", "ARTIFICIAL INTELLIGENCE", "SEMICONDUCT", "ROBOT", "CYBER", "CLOUD", "CLEAN ENERGY", "ENERGY TRANSITION", "BATTERY", "ELECTRIC VEHICLE", "EV ", "DEFENCE", "DEFENSE", "AEROSPACE", "BIOTECH", "HEALTH", "PHARMA", "FINTECH", "BANK", "FINANCIAL", "WATER", "INFRASTRUCTURE", "REAL ESTATE", "PROPERTY", "CONSUMER", "LUXURY", "ESG", "SRI", "CLIMATE", "GAMING", "VIDEO GAME", "RARE EARTH", "URANIUM", "NUCLEAR"]
    if any(k in name for k in thematic):
        return "tematici_settoriali"
    if meta.get("asset_class") == "equity":
        return "azionari_altri"
    return "altri"

def make_event(ticker, meta, close, peak, peak_date, trough, trough_date, recovery_date):
    depth = (peak-trough)/peak if peak > 0 else 0
    if depth <= 0: return None
    target = trough + (peak-trough)*0.5
    after = close.loc[trough_date:]
    reached = after[after >= target]
    half_date = reached.index[0] if len(reached) else None
    decay_days = max(0, (trough_date-peak_date).days)
    recovery_days = max(0, (half_date-trough_date).days) if half_date is not None else None
    return {
        "ticker": ticker, "name": meta.get("name",""), "sources": meta.get("sources",[]),
        "groups": meta.get("groups",[]), "category": classify_category(meta), "leveraged": meta.get("leveraged",False),
        "peak_date": peak_date.strftime("%Y-%m-%d"), "trough_date": trough_date.strftime("%Y-%m-%d"),
        "recovery_ath_date": recovery_date.strftime("%Y-%m-%d") if recovery_date is not None else None,
        "peak_price": round(peak,6), "trough_price": round(trough,6),
        "half_recovery_target": round(target,6), "drawdown_pct": round(depth*100,2),
        "decay_days": decay_days, "decay_months": round(decay_days/30.4375,2),
        "half_recovery_date": half_date.strftime("%Y-%m-%d") if half_date is not None else None,
        "half_recovery_days": recovery_days,
        "half_recovery_months": round(recovery_days/30.4375,2) if recovery_days is not None else None,
        "status": "recupero_50_completato" if half_date is not None else "recupero_50_non_completato"}

def analyze_series(ticker, meta, close):
    s = close.dropna()
    if len(s) < 60: return []
    peak, peak_date = float(s.iloc[0]), s.index[0]
    trough, trough_date, in_episode = peak, peak_date, False
    events = []
    for date, value in s.iloc[1:].items():
        value = float(value)
        if value >= peak:
            if in_episode:
                event = make_event(ticker, meta, s, peak, peak_date, trough, trough_date, date)
                if event and event["drawdown_pct"] >= MIN_DRAWDOWN*100: events.append(event)
            peak, peak_date, trough, trough_date, in_episode = value, date, value, date, False
        else:
            in_episode = True
            if value < trough: trough, trough_date = value, date
    if in_episode:
        event = make_event(ticker, meta, s, peak, peak_date, trough, trough_date, None)
        if event and event["drawdown_pct"] >= MIN_DRAWDOWN*100: events.append(event)
    return events

def stats(values):
    clean = [float(x) for x in values if x is not None]
    if not clean: return {"n":0,"min":None,"media":None,"mediana":None,"max":None}
    s = pd.Series(clean)
    return {"n":int(len(s)),"min":round(float(s.min()),2),"media":round(float(s.mean()),2),
            "mediana":round(float(s.median()),2),"max":round(float(s.max()),2)}

def main():
    universe, universe_meta = load_universe()
    print(f"Universo unificato: {len(universe)}", flush=True)
    prices = download_prices([x["ticker"] for x in universe])
    meta = {x["ticker"]:x for x in universe}
    events = []
    for ticker, close in prices.items(): events.extend(analyze_series(ticker, meta[ticker], close))
    events.sort(key=lambda x:(x["drawdown_pct"],x["peak_date"]), reverse=True)
    def summarize(selected):
        dec = [e["decay_months"] for e in selected]
        rec = [e["half_recovery_months"] for e in selected if e["half_recovery_months"] is not None]
        depths = [e["drawdown_pct"] for e in selected]
        return {
            "events": len(selected), "recovered_50": len(rec),
            "not_recovered_50": len(selected)-len(rec),
            "avg_drawdown_pct": round(sum(depths)/len(depths),2) if depths else None,
            "decay_months": stats(dec), "half_recovery_months": stats(rec)
        }

    sensitivity = {}
    for threshold in [5, 10, 15]:
        selected = [e for e in events if e["drawdown_pct"] >= threshold]
        sensitivity[str(threshold)] = summarize(selected)

    categories = {}
    for category in sorted({e["category"] for e in events}):
        cat_events = [e for e in events if e["category"] == category]
        categories[category] = {
            "all_5pct": summarize(cat_events),
            "thresholds": {str(t): summarize([e for e in cat_events if e["drawdown_pct"] >= t])
                           for t in [5,10,15]}
        }

    decay_bands = []
    lower = 0
    for upper in [1,2,3,6,12,18,24,36]:
        subset = [e for e in events if lower < e["decay_months"] <= upper]
        completed = [e["half_recovery_months"] for e in subset if e["half_recovery_months"] is not None]
        decay_bands.append({
            "from_month_exclusive": lower, "to_month_inclusive": upper,
            "events": len(subset), "drawdown_pct": stats([e["drawdown_pct"] for e in subset]),
            "decay_months": stats([e["decay_months"] for e in subset]),
            "half_recovery_months": stats(completed)
        })
        lower = upper

    by_source = {}
    for source in ["BIGCHATGPT","SNIPERCHATGPT"]:
        selected = [e for e in events if source in e["sources"]]
        by_source[source] = summarize(selected)

    # Retrocompatibilità dashboard: dettaglio mensile 1-36.
    buckets = []
    for month in range(1,37):
        subset = [e for e in events if month-1 < e["decay_months"] <= month]
        completed = [e["half_recovery_months"] for e in subset if e["half_recovery_months"] is not None]
        buckets.append({"months":month,"events":len(subset),
            "avg_drawdown_pct":round(sum(e["drawdown_pct"] for e in subset)/len(subset),2) if subset else None,
            "avg_half_recovery_months":round(sum(completed)/len(completed),2) if completed else None})
    out = {
      "generated_utc":datetime.now(timezone.utc).isoformat(),"status":"research_preliminary",
      "method":{"definition":"Episodio dal massimo storico al successivo recupero del massimo; minimo identificato ex-post.",
        "half_recovery":"Minimo + 50% della perdita assoluta rispetto al massimo. Esempio 100 -> 40: soglia 70.",
        "min_drawdown_pct":MIN_DRAWDOWN*100, "sensitivity_thresholds_pct":[5,10,15],
        "decay_duration":"Giorni tra data del massimo e data del minimo.",
        "recovery_duration":"Giorni tra minimo e primo close pari o superiore alla soglia del recupero 50%.",
        "open_episode":"Gli episodi ancora aperti sono inclusi; recupero non completato se la soglia non è stata raggiunta.",
        "window":"max","price_basis":"Yahoo Finance auto_adjust=True; prezzi rettificati per split e distribuzioni.",
        "limitations":["L'universo BIG replica la selezione del builder: listing .MI e iShares .DE non duplicati su .MI.",
          "SNIPER include leva, short e materie prime; risultati separati per fonte.",
          "Sono calcolate sensibilità parallele con soglie minime 5%, 10% e 15%.",
          "La categoria è assegnata con euristiche su asset class, classificazione e nome; va verificata sui casi ambigui.",
          "Yahoo può non fornire tutta la storia o ticker cessati: possibile survivorship bias.",
          "Le date del minimo sono ex-post, non segnali disponibili in tempo reale."]},
      "universe":{**universe_meta,"combined_tickers":len(universe),"downloaded_tickers":len(prices),
        "missing_tickers":len(universe)-len(prices),
        "missing_sample":[x["ticker"] for x in universe if x["ticker"] not in prices][:250]},
      "coverage_pct":round(100*len(prices)/max(1,len(universe)),2),
      "events_total":len(events),"events_recovered_50":sensitivity["5"]["recovered_50"],
      "events_open_or_not_recovered":sensitivity["5"]["not_recovered_50"],
      "decay_months":stats([e["decay_months"] for e in events]),"half_recovery_months":stats([e["half_recovery_months"] for e in events if e["half_recovery_months"] is not None]),
      "sensitivity":sensitivity,"categories":categories,"decay_bands":decay_bands,
      "by_source":by_source,"duration_buckets_1_to_36_months":buckets,
      "largest_drawdowns":events[:100],"events":events}
    (ROOT/"recovery_results.json").write_text(json.dumps(out,ensure_ascii=False,indent=2))
    fields=["ticker","name","sources","groups","category","leveraged","peak_date","trough_date","recovery_ath_date",
      "drawdown_pct","decay_days","decay_months","half_recovery_date","half_recovery_days",
      "half_recovery_months","status"]
    with (ROOT/"recovery_events.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore"); writer.writeheader()
        for event in events:
            row=dict(event); row["sources"]=",".join(row["sources"]); row["groups"]=",".join(row["groups"])
            writer.writerow(row)
    print(json.dumps({"universe":out["universe"],"coverage_pct":out["coverage_pct"],
      "events_total":out["events_total"],"decay_months":out["decay_months"],
      "half_recovery_months":out["half_recovery_months"],"sensitivity":sensitivity},ensure_ascii=False,indent=2),flush=True)

if __name__ == "__main__": main()
