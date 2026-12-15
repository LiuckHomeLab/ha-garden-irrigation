# Giardino v0.1.2

- Card riepilogo `custom:giardino-summary-card` per la Home: icona colorata per stato (grigia disattivata, verde in corso con zona e minuti rimanenti, arancione in pausa, blu in attesa/posticipata con prossima irrigazione), tocco per aprire la plancia Giardino (`navigation_path` configurabile).
- Configurazione in plancia: sezione ⚙️ Configurazione nella card Giardino per aggiungere/modificare/eliminare zone e orari, attivare/disattivare un orario e cambiare impostazioni generali, senza passare da Impostazioni → Configura.
- Nuovi servizi admin `giardino.add_zone`, `update_zone`, `remove_zone`, `add_schedule`, `update_schedule`, `remove_schedule`, `set_schedule_enabled`, `update_general`: stessa fonte di verità dell'options flow, validazione con messaggi in italiano.
- Attributi sensore stato estesi: minuti per `zone_id` (`zone_minuti`), zona corrente anche in pausa, durata massima; `notify_service` espone il valore reale (vuoto = nessuna notifica).
