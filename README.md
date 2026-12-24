# IWVL — iShares Edge MSCI World Value Factor

Repository dedicato esclusivamente all'ETF **IWVL** (iShares Edge MSCI World Value Factor UCITS ETF).

## Componenti

- `index.html`: dashboard e grafico principale.
- `iwvl_fetch.py`: scarica lo storico di IWVL.MI e genera i dati.
- `engine_scannerv3.py`: motore tecnico dedicato all'ETF.
- `iwvl.json`: riepilogo, segnali e stato dei motori.
- `data/charts/IWVL_MI.json`: serie storiche e indicatori del grafico.
- `regole/`: scheda delle regole operative.
- `pac_iwvl.py` e `pac_iwvl.json`: motore e risultati del confronto PAC.
- `pac.html`: pagina dedicata al confronto delle strategie PAC.
- `.github/workflows/update-iwvl.yml`: aggiornamento automatico e avvio manuale.

## Indicatori KAMA aggiunti

- **KAMA 5**: Kaufman Adaptive Moving Average a 5 periodi, parametri fast 2 / slow 30.
- **KAMA Cloud**: fascia costruita con 19 KAMA (periodi 5–90 a passi di 5 e 100), calcolate su HLC3; include le due linee derivate e la classificazione bullish/bearish.
- **Motore KAMA5 + Cloud**: BUY quando il prezzo supera il massimo delle 5 barre precedenti e la Cloud è bullish; SELL quando rompe il minimo delle 5 barre precedenti o la Cloud diventa bearish; altrimenti HOLD.

Il motore KAMA5 + Cloud è separato dai segnali BUY2/BUY3/SELL/STOP già presenti: non li modifica e non li sovrascrive.

## Aggiornamento

Il workflow aggiorna i dati nei giorni di borsa e può essere lanciato manualmente da GitHub Actions. Le modifiche a `engine_scannerv3.py`, `iwvl_fetch.py` o alle dipendenze avviano anche un aggiornamento dati.

**Nota di manutenzione:** `engine_scannerv3.py` è una versione dedicata a IWVL. Non sostituirla con una copia generica del motore azionario, altrimenti si perderebbero le estensioni KAMA5 e KAMA Cloud.

## Laboratorio PAC IWVL

Il backtest usa fino a 10 anni di storico, rata mensile di 300 euro e acquisto alla prima chiusura disponibile dal giorno 15. Confronta Buy & Hold lump sum, PAC fisso, PAC dinamico con moltiplicatori legati al drawdown e PAC condizionato da KAMA5 + Cloud. Tutte le strategie PAC hanno lo stesso totale versato; i risultati sono teorici e al lordo di costi, spread e imposte.

## KAMA CLOUD ELASTIC 2.0

Protocollo di integrazione e controlli: [docs/KAMA_CLOUD_ELASTIC_2_0.md](docs/KAMA_CLOUD_ELASTIC_2_0.md). PredictorChatGPT resta il repository master. Il modulo è sperimentale, separato dai motori esistenti e non abilita segnali operativi finché dati, parità, backtest e holdout non sono verificati.
