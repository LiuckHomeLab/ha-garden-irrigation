## 0.1.9

Bilancio idrico, anomalia portata/perdita e pulizia warning sensore litri.
Entrambe le funzioni nuove sono **spente di default** e configurabili da
*Configura → Impostazioni generali*, dalla card o da
`giardino.update_general`; le configurazioni esistenti restano valide e
invariate finché non le attivi. Nessun servizio notifiche predefinito.

- **Warning `state_class` corretto**: `sensor.giardino_ultimo_ciclo_litri`
  non usa più `device_class: water` (ammessa solo con
  `total`/`total_increasing`) con `state_class: measurement`; resta
  misura in litri. I sensori litri stagionali (`total` + `last_reset`)
  erano già validi.
- **Bilancio idrico** (opzionale): modello semplice e spiegabile
  `min(capacità terreno, pioggia passata + peso% × prevista) − ET stimata`,
  con pioggia passata da sensore mm opzionale (deve rappresentare la
  finestra configurata, predefinito 2 giorni), pioggia prevista e
  temperatura dall'entità meteo già configurata (o sensore temperatura
  dedicato), ET stimata dalla sola temperatura con coefficiente
  regolabile, e veto umidità terreno/pioggia in corso come prima.
  Soglia di salto (predefinito 4 mm), capacità (15 mm), peso prevista
  (80%), coefficiente ET e finestra sono configurabili; azione
  salta/posticipa come il salto pioggia. La decisione con motivo e dati
  mancanti sta in card, negli attributi e in
  `sensor.giardino_bilancio_idrico` (creato all'attivazione, aggiornato
  a ogni avvio programmato e al massimo ogni 30 minuti a ciclo fermo).
  Dati mancanti non bloccano mai l'irrigazione; **avvio manuale mai
  bloccato**. Se attivo sostituisce la regola pioggia semplice.
- **Anomalia portata/perdita** (opzionale, solo segnalazione): con un
  sensore portata istantanea (L/min) o consumo cumulativo (L, portata
  derivata su finestra) rileva flusso fuori dal ciclo oltre soglia per
  N minuti, portata anomala alta/bassa rispetto alla somma delle
  portate dichiarate delle zone attive oltre la deviazione % (dopo il
  tempo di conferma; attesa ignota = nessun confronto inventato) e
  flusso continuo oltre il limite (0 = tetto durata zona). Segnala con
  `binary_sensor.giardino_anomalia_portata`,
  `sensor.giardino_portata_misurata`, evento
  `giardino_anomalia_portata`, attributi in card e notifica opzionale
  una volta per anomalia (solo se hai configurato un servizio
  notifiche). **Nessuna chiusura automatica delle valvole** oltre alle
  sicurezze esistenti.
- Card aggiornata: sezioni Bilancio idrico e Anomalia portata in
  configurazione, ultima decisione e anomalia attiva in plancia.

Limiti dichiarati: il bilancio è una stima da pioggia/temperatura, non
una misura del terreno; l'ET da sola temperatura è approssimata; la
pioggia passata dipende dal sensore scelto e dalla sua finestra reale.
