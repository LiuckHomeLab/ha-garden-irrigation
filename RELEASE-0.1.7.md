## 0.1.7

Parità con il vecchio package YAML `irrigazione`, rimosso:

- Avviso prima dell'avvio programmato (predefinito 3 minuti, configurabile
  da Configura e dalla card, 0 = avvio immediato) con notifica e pulsanti
  Avvia ora / +10 minuti / +30 minuti / Annulla. L'avvio in attesa sopravvive
  al riavvio di Home Assistant e il posticipo dalla card si somma all'orario
  previsto invece di partire da adesso.
- Notifica di pausa con pulsanti Riprendi / Annulla e notifica di ripresa;
  riconosciute anche le vecchie azioni `IRRIGAZIONE_*` del package.
- Pausa automatica se la valvola della zona in corso viene chiusa a mano o
  va offline, con 90 secondi di grazia dopo l'apertura.
- Durante la pausa le valvole riaperte vengono richiuse; timeout pausa
  configurabile (predefinito 60 minuti, 0 = nessuno) con annullamento.
- Watchdog: al riavvio di Home Assistant tutte le valvole vengono chiuse
  sempre, anche senza un ciclo in corso.
