# DCR — Dynamic Contrarian Rotation

Sezione sperimentale autonoma del repository IWVL. Non modifica il motore IWVL, i suoi segnali, i file JSON o il workflow esistente.

## Obiettivo
Confrontare con dati storici:
1. Momentum (ranking 12-1 mesi).
2. Contrarian con conferma (ETF deboli a 12 mesi ma in recupero a 3 mesi).
3. DCR dinamico: momentum/contrarian in regime favorevole; monetario in regime difensivo.
4. ACWI come benchmark azionario globale.

## Stato iniziale: prototipo tecnico
L'universo in `universe.json` è un paniere pilota di ETF quotati in Europa, non ancora un censimento completo di tutti gli ETF UCITS. I risultati non vanno interpretati come prova di efficacia finché universo, copertura storica, costi e bias di selezione non saranno verificati.

## Metodo
- Frequenza: mensile, decisione a fine mese e applicazione dal mese successivo.
- Selezione: 5 ETF, pesi uguali.
- Momentum: rendimento 12 mesi escluso l'ultimo mese.
- Contrarian: rendimento 12 mesi negativo e rendimento 3 mesi positivo; ordinamento per recupero a 3 mesi.
- Regime: ACWI sopra la media mobile mensile a 10 mesi e rendimento a 3 mesi positivo = rischio attivo; altrimenti XEON.
- DCR: in regime attivo combina 75% momentum e 25% contrarian; in difensivo passa a XEON.
- Costi iniziali: 10 punti base sul turnover a ogni ribilanciamento (ipotesi da sottoporre a sensibilità).
- Prezzi rettificati Yahoo Finance; dati mancanti esclusi senza ricostruzioni artificiali.

## Controlli da completare prima di considerare i risultati
- Ampliare e verificare l'universo UCITS, inclusi ETF cessati e share class.
- Controllare date di lancio, copertura e survivorship bias.
- Confrontare costi 5/10/20/30 bps, 3/5/10 anni e massimo storico comune.
- Walk-forward e out-of-sample; nessun parametro ottimizzato sul periodo di test.
- Confronto con ACWI e buy-and-hold; CAGR, drawdown, Sharpe, volatilità, turnover e anni negativi.

Il primo run è manuale. Nessuna schedulazione automatica finché il processo dati non supera i controlli.
