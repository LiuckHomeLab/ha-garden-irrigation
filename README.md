# Giardino

Centralina di irrigazione per Home Assistant: zone e orari variabili,
configurati interamente da interfaccia, senza package YAML.

![Card Giardino](docs/images/card-giardino.png)
<!-- TODO prima della release: screenshot reale della card in docs/images/card-giardino.png -->

## Funzioni

- **Zone variabili**: aggiungi/rimuovi zone da *Configura* (nome + valvola).
- **Orari variabili**: ora, giorni della settimana, modalità **insieme**
  (tutte le zone partono insieme, ognuna si chiude alla sua durata) o
  **in sequenza** (una alla volta, in ordine). La **durata sta nell'orario**:
  la stessa zona può irrigare 10 minuti la sera e 5 la mattina.
- Sensori: stato, zona corrente, tempo rimanente, prossima irrigazione,
  stato per zona. Interruttore generale *Irrigazione automatica*.
- Pulsanti e servizi: avvia orario, avvia zona singola, pausa, riprendi,
  zona successiva, annulla, posticipa 10/30 minuti.
- **Salto pioggia / terreno bagnato** (opzionale, spento di default):
  prima di un avvio programmato controlla entità meteo (pioggia in corso
  o prevista sopra soglia mm nella finestra scelta, via
  `weather.get_forecasts`) e sensore umidità terreno (sopra soglia %);
  se bagnato **salta** l'orario o lo **posticipa** di N ore, con notifica
  ⏭️ e motivo in card. Avvio manuale mai bloccato; meteo/sensore non
  disponibili non bloccano l'irrigazione.
- **Avviso prima dell'avvio programmato** (predefinito 3 minuti, 0 = nessuno):
  notifica con pulsanti *Avvia ora*, *+10 minuti*, *+30 minuti* e *Annulla*;
  senza intervento il ciclo parte allo scadere dell'avviso. Anche la pausa
  notifica con pulsanti *Riprendi* e *Annulla*.
- Sicurezze: tetto di durata per zona, chiusura di tutte le valvole a
  fine/annulla e sempre al riavvio di Home Assistant, pausa automatica se
  una valvola viene chiusa a mano o va offline (90 secondi di grazia dopo
  l'apertura), chiusura di valvole riaperte durante la pausa, timeout pausa
  (predefinito 60 minuti, 0 = nessuno) con annullamento del ciclo.
- Card Lovelace incluse: `custom:giardino-card` (con sezione
  ⚙️ **Configurazione** in plancia: zone, orari e impostazioni generali
  senza passare da *Configura*) e `custom:giardino-summary-card`
  (compatta, per la Home, icona colorata per stato).

## Installazione

Dal Marketplace/HACS aggiungendo questo repository, oppure copia manuale di
`custom_components/giardino` in `/config/custom_components/`. Poi
*Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Giardino*:
prima zona, servizio notifiche (predefinito `notify.famiglia`) e sensore
batteria opzionale. Altre zone e orari da *Configura*.

## Card

```yaml
type: custom:giardino-card
entity: sensor.giardino_irrigazione_stato
```

Card compatta per la Home (tocco = apre la plancia Giardino):

```yaml
type: custom:giardino-summary-card
entity: sensor.giardino_irrigazione_stato
navigation_path: /stanze-giardino/0  # opzionale
```

## Servizi

`giardino.avvia_orario`, `giardino.avvia_zona` (zone_id, minutes),
`giardino.pausa`, `giardino.riprendi`, `giardino.zona_successiva`,
`giardino.annulla`, `giardino.posticipa` (minutes).

Servizi di configurazione (solo amministratori, usati dalla card):
`giardino.add_zone`, `giardino.update_zone`, `giardino.remove_zone`,
`giardino.add_schedule`, `giardino.update_schedule`,
`giardino.remove_schedule`, `giardino.set_schedule_enabled`,
`giardino.update_general`.
