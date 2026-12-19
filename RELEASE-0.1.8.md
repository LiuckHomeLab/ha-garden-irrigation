## 0.1.8

Portata per zona, litri stimati e riepilogo stagionale:

- **Portata opzionale per zona (L/min)**, configurabile da *Configura*
  (aggiungi/modifica zona), dalla card e dai servizi
  `giardino.add_zone` / `giardino.update_zone` (`flow_lpm`; assente =
  invariata, vuoto/0 = svuotata, portata ignota). Configurazioni
  esistenti senza portata restano valide.
- **Stima litri per ciclo**: minuti effettivi × portata, in notifica di
  avvio/fine/annullamento, negli eventi e negli attributi (prossimo
  orario, orari, ciclo in corso). Se una zona attiva ha portata ignota
  la stima totale si omette invece di mostrare un totale parziale.
- **Riepilogo stagionale persistente** (storage): litri stimati, minuti
  e cicli per zona e totali, ultimo ciclo; registrato a fine ciclo e
  all'annullamento con i minuti effettivamente irrigati (pausa esclusa).
  Sensori dedicati `sensor.giardino_litri_stagione`,
  `sensor.giardino_minuti_stagione`, `sensor.giardino_cicli_stagione`,
  `sensor.giardino_ultimo_ciclo_litri` e per zona con portata
  `sensor.giardino_zona_<id>_litri_stagione`.
- **Reset stagione**: pulsante *Reset stagione irrigazione*, servizio
  `giardino.reset_stagione` (solo amministratori), pulsante in card, o
  reset automatico il 1° del mese scelto nelle impostazioni generali
  (predefinito 0 = solo manuale). La stagione chiusa resta come
  istantanea negli attributi.
- Card aggiornata: portata nel form zona, litri/minuti stagionali per
  zona, riga stagione e stima litri del prossimo orario.
- Nessun servizio notifiche predefinito per le nuove installazioni
  (vuoto = nessuna notifica finché non configurato).

Pre-avvio, pausa, timeout e watchdog riavvio invariati. Le stime sono
da portata dichiarata, non misure: un ciclo interrotto dal riavvio di
Home Assistant mentre è in corso non viene registrato (minuti effettivi
ignoti); se era in pausa, i minuti salvati vengono registrati.
