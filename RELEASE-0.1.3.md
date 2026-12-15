# Giardino v0.1.3

- **Salto pioggia / terreno bagnato** (opzionale, spento di default): prima di un avvio programmato, se piove, se la previsione supera la soglia mm nella finestra scelta, o se il sensore umidità terreno è sopra soglia, l'orario viene **saltato** o **posticipato** di N ore, con notifica ⏭️ e motivo.
- Configurabile da card (⚙️ Configurazione → Generale), da *Configura* e dal servizio `giardino.update_general`: entità meteo, soglia mm e finestra ore, sensore terreno e soglia %, azione salta/posticipa, ore di posticipo.
- Previsione via `weather.get_forecasts` (oraria, fallback giornaliera); errori o entità non disponibili non bloccano mai l'irrigazione.
- Avvio manuale mai bloccato. Ultimo salto/posticipo con motivo visibile in card e negli attributi (`ultimo_salto`), persistente al riavvio insieme al posticipo in attesa.
