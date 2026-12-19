// Giardino card — custom:giardino-card + custom:giardino-summary-card
// VERSION deve restare allineata a manifest.json / const.py (cache card).
const VERSION = "0.1.9";
const DEFAULT_ENTITY = "sensor.giardino_irrigazione_stato";
const DAY_LETTERS = ["L", "M", "M", "G", "V", "S", "D"];
const DAY_SHORT = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"];

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmtNext(iso) {
  if (!iso) return "—";
  const d = new Date(iso), now = new Date();
  const giorni = ["dom", "lun", "mar", "mer", "gio", "ven", "sab"];
  const ora = d.toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1);
  const label = d.toDateString() === now.toDateString() ? "Oggi"
    : d.toDateString() === tomorrow.toDateString() ? "Domani" : giorni[d.getDay()];
  return `${label} ${ora}`;
}
function weekdaysSummary(days) {
  const d = [...(days || [])].sort((a, b) => a - b);
  if (!d.length || d.length === 7) return "Tutti i giorni";
  if (d.join() === "0,1,2,3,4") return "Lun–Ven";
  if (d.join() === "5,6") return "Sab–Dom";
  return d.map(i => DAY_SHORT[i]).join(", ");
}

class GiardinoCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entity = this._config.entity || DEFAULT_ENTITY;
    this._ui = this._ui || { configOpen: false, edit: null, error: null, busy: false };
  }
  set hass(hass) {
    this._hass = hass;
    // Con un form aperto non ri-renderizzare: si perderebbero i campi.
    if (this._ui && this._ui.edit) return;
    this._render();
  }
  getCardSize() { return this._ui && this._ui.configOpen ? 12 : 5; }
  static getStubConfig() { return { entity: DEFAULT_ENTITY }; }

  _call(domain, service, data) {
    return this._hass.callService(domain, service, data || {});
  }
  async _configCall(service, data) {
    this._ui.busy = true; this._ui.error = null;
    try {
      await this._call("giardino", service, data);
      this._ui.edit = null;
    } catch (err) {
      this._ui.error = (err && err.message) || String(err);
    } finally {
      this._ui.busy = false;
      this._render();
    }
  }

  // -- configurazione --------------------------------------------------
  _configHtml(a) {
    const ui = this._ui;
    const zoneRows = (a.zone || []).map(z => `
      <div class="g-crow">
        <div class="g-cmain"><b>${esc(z.name)}</b>
          <div class="g-csub">${esc(z.valve)}${z.flow_lpm ? ` · ${z.flow_lpm} L/min` : " · portata ignota"}${z.litri_stagione != null ? ` · stagione ~${Math.round(z.litri_stagione)} L` : ""}${z.minuti_stagione ? ` · ${Math.round(z.minuti_stagione)} min` : ""}</div></div>
        <button class="g-iconbtn" data-cfg="edit-zone" data-id="${esc(z.id)}" title="Modifica">✏️</button>
        <button class="g-iconbtn" data-cfg="del-zone" data-id="${esc(z.id)}" data-name="${esc(z.name)}" title="Elimina">🗑️</button>
      </div>`).join("");
    const schedRows = (a.orari || []).map(s => {
      const minuti = Object.entries(s.zone || {})
        .map(([nome, m]) => `${esc(nome)}: ${m} min`).join(" · ");
      return `
      <div class="g-crow ${s.enabled ? "" : "off"}">
        <div class="g-cmain"><b>${esc(s.time)}</b> · ${s.mode === "insieme" ? "Insieme" : "In sequenza"}
          <div class="g-csub">${weekdaysSummary(s.weekdays)}${minuti ? " · " + minuti : ""}</div></div>
        <button class="g-iconbtn ${s.enabled ? "on" : ""}" data-cfg="toggle-sched" data-id="${esc(s.id)}"
          data-enabled="${s.enabled ? "1" : ""}" title="${s.enabled ? "Disattiva" : "Attiva"}">⏻</button>
        <button class="g-iconbtn" data-cfg="edit-sched" data-id="${esc(s.id)}" title="Modifica">✏️</button>
        <button class="g-iconbtn" data-cfg="del-sched" data-id="${esc(s.id)}" data-name="${esc(s.time)}" title="Elimina">🗑️</button>
      </div>`;
    }).join("");
    return `
    <div class="g-config">
      <div class="g-ctitle">🌱 Giardino — Configurazione</div>
      ${ui.error ? `<div class="g-cerror">⚠️ ${esc(ui.error)}</div>` : ""}
      <div class="g-csec">Zone</div>
      ${zoneRows || `<div class="g-csub">Nessuna zona</div>`}
      ${ui.edit && ui.edit.kind === "zone" ? this._zoneFormHtml() :
        `<div><button class="g-btn" data-cfg="add-zone">+ Aggiungi zona</button></div>`}
      <div class="g-csec">Orari</div>
      ${schedRows || `<div class="g-csub">Nessun orario</div>`}
      ${ui.edit && ui.edit.kind === "schedule" ? this._scheduleFormHtml(a) :
        `<div><button class="g-btn" data-cfg="add-sched">+ Aggiungi orario</button></div>`}
      <div class="g-csec">Generale</div>
      ${ui.edit && ui.edit.kind === "general" ? this._generalFormHtml() : `
      <div class="g-crow">
        <div class="g-cmain">Notifiche<div class="g-csub">${esc(a.notify_service || "Nessuna")}</div></div>
        <div class="g-cmain">Batteria timer<div class="g-csub">${esc(a.battery_entity || "Nessuna")}</div></div>
        <button class="g-iconbtn" data-cfg="edit-general" title="Modifica">✏️</button>
      </div>
      <div class="g-crow">
        <div class="g-cmain">🌧️ Salto pioggia / terreno bagnato
          <div class="g-csub">${a.rain_skip_enabled
            ? `${a.rain_action === "posticipa" ? `Posticipa di ${a.rain_postpone_hours ?? 24} ore` : "Salta l'orario"} · ${esc(a.weather_entity || "niente meteo")} · previsti ≥ ${a.rain_forecast_mm ?? 2} mm/${a.rain_forecast_hours ?? 12}h${a.soil_moisture_entity ? ` · terreno ≥ ${a.soil_threshold_pct ?? 60}%` : ""}`
            : "Spento"}</div></div>
        <button class="g-iconbtn" data-cfg="edit-general" title="Modifica">✏️</button>
      </div>
      <div class="g-crow">
        <div class="g-cmain">⚖️ Bilancio idrico
          <div class="g-csub">${a.water_balance_enabled
            ? `Salta sopra ${a.balance_threshold_mm ?? 4} mm · capacità ${a.balance_capacity_mm ?? 15} mm · prevista x${a.balance_forecast_weight_pct ?? 80}% · ET x${a.balance_et_factor ?? 1}/${a.balance_lookback_days ?? 2} giorni${a.past_rain_entity ? ` · passata ${esc(a.past_rain_entity)}` : ""}${a.ultima_decisione_bilancio ? `<br>Ultima decisione: ${esc(a.ultima_decisione_bilancio.reason || "")}` : ""}`
            : "Spento (vale la regola pioggia semplice)"}</div></div>
        <button class="g-iconbtn" data-cfg="edit-general" title="Modifica">✏️</button>
      </div>
      <div class="g-crow">
        <div class="g-cmain">🚨 Anomalia portata / perdita
          <div class="g-csub">${a.flow_anomaly_enabled && a.flow_sensor_entity
            ? `${esc(a.flow_sensor_entity)} (${a.flow_sensor_type === "consumo" ? "consumo cumulativo" : "portata"}) · fuori ciclo >${a.flow_idle_threshold_lpm ?? 0.5} L/min per ${a.flow_idle_minutes ?? 5} min · deviazione >${a.flow_deviation_pct ?? 50}% · solo segnalazione, nessuna chiusura automatica${a.anomalia_portata && a.anomalia_portata.attiva ? `<br>⚠️ ${esc((a.anomalia_portata.motivi || []).join("; "))}` : ""}`
            : "Spenta"}</div></div>
        <button class="g-iconbtn" data-cfg="edit-general" title="Modifica">✏️</button>
      </div>
      <div class="g-crow">
        <div class="g-cmain">💧 Stagione
          <div class="g-csub">${a.stagione ? `${a.stagione.litri != null ? `~${Math.round(a.stagione.litri)} L stimati${a.stagione.litri_completi ? "" : " (parziali)"} · ` : ""}${Math.round(a.stagione.minuti || 0)} min · ${a.stagione.cicli || 0} cicli${a.season_reset_month ? ` · reset automatico mese ${a.season_reset_month}` : ""}` : "—"}</div></div>
        <button class="g-btn ghost" data-cfg="reset-season">Reset stagione</button>
      </div>`}
    </div>`;
  }
  _formButtons() {
    return `<div class="g-cbtns">
      <button class="g-btn" data-cfg="save" ${this._ui.busy ? "disabled" : ""}>Salva</button>
      <button class="g-btn ghost" data-cfg="cancel">Annulla</button>
    </div>`;
  }
  _zoneFormHtml() {
    const e = this._ui.edit;
    return `<div class="g-cform">
      <div class="g-csec">${e.id ? "Modifica zona" : "Nuova zona"}</div>
      <label class="g-clabel">Nome
        <input class="g-cinput" data-field="name" type="text" value="${esc(e.name)}"></label>
      <label class="g-clabel">Valvola
        <div data-picker="valve"></div></label>
      <label class="g-clabel">Portata (L/min, vuoto = ignota, niente stima litri)
        <input class="g-cinput" data-field="flow_lpm" type="number"
          min="0" max="500" step="0.1" value="${esc(e.flow_lpm ?? "")}"></label>
      ${this._formButtons()}
    </div>`;
  }
  _scheduleFormHtml(a) {
    const e = this._ui.edit;
    const chips = DAY_LETTERS.map((letter, i) =>
      `<button class="g-chip ${e.weekdays.includes(i) ? "on" : ""}" data-day="${i}">${letter}</button>`).join("");
    const minutes = (a.zone || []).map(z => `
      <label class="g-clabel">${esc(z.name)} minuti
        <input class="g-cinput" data-minutes="${esc(z.id)}" type="number" min="0" max="480" step="1"
          value="${esc(e.minutes[z.id] ?? 0)}"></label>`).join("");
    return `<div class="g-cform">
      <div class="g-csec">${e.id ? "Modifica orario" : "Nuovo orario"}</div>
      <div class="g-cgrid">
        <label class="g-clabel">Ora
          <input class="g-cinput" data-field="time" type="time" value="${esc(e.time)}"></label>
        <label class="g-clabel">Modalità
          <select class="g-cinput" data-field="mode">
            <option value="sequenza" ${e.mode === "sequenza" ? "selected" : ""}>In sequenza</option>
            <option value="insieme" ${e.mode === "insieme" ? "selected" : ""}>Insieme</option>
          </select></label>
      </div>
      <div class="g-days">${chips}</div>
      <div class="g-cgrid">${minutes}</div>
      ${this._formButtons()}
    </div>`;
  }
  _generalFormHtml() {
    const e = this._ui.edit;
    return `<div class="g-cform">
      <div class="g-csec">Generale</div>
      <label class="g-clabel">Servizio notifiche (vuoto = nessuna)
        <input class="g-cinput" data-field="notify_service" type="text"
          placeholder="notify.nome_servizio" value="${esc(e.notify_service)}"></label>
      <label class="g-clabel">Sensore batteria timer
        <div data-picker="battery_entity"></div></label>
      <label class="g-clabel">Durata massima per zona (minuti)
        <input class="g-cinput" data-field="max_minutes_per_zone" type="number"
          min="1" max="480" step="1" value="${esc(e.max_minutes_per_zone)}"></label>
      <div class="g-cgrid">
        <label class="g-clabel">Avviso prima dell'avvio (minuti, 0 = nessuno)
          <input class="g-cinput" data-field="pre_start_warning_minutes" type="number"
            min="0" max="60" step="1" value="${esc(e.pre_start_warning_minutes)}"></label>
        <label class="g-clabel">Timeout pausa (minuti, 0 = nessuno)
          <input class="g-cinput" data-field="pause_timeout_minutes" type="number"
            min="0" max="1440" step="1" value="${esc(e.pause_timeout_minutes)}"></label>
      </div>
      <div class="g-csec">🌧️ Pioggia / terreno bagnato</div>
      <label class="g-check">
        <input data-field="rain_skip_enabled" type="checkbox" ${e.rain_skip_enabled ? "checked" : ""}>
        Salta o posticipa se piove o il terreno è bagnato</label>
      <label class="g-clabel">Entità meteo
        <div data-picker="weather_entity"></div></label>
      <div class="g-cgrid">
        <label class="g-clabel">Pioggia prevista soglia (mm)
          <input class="g-cinput" data-field="rain_forecast_mm" type="number"
            min="0" max="100" step="0.5" value="${esc(e.rain_forecast_mm)}"></label>
        <label class="g-clabel">Finestra previsione (ore)
          <input class="g-cinput" data-field="rain_forecast_hours" type="number"
            min="1" max="72" step="1" value="${esc(e.rain_forecast_hours)}"></label>
      </div>
      <label class="g-clabel">Sensore umidità terreno
        <div data-picker="soil_moisture_entity"></div></label>
      <div class="g-cgrid">
        <label class="g-clabel">Terreno bagnato sopra (%)
          <input class="g-cinput" data-field="soil_threshold_pct" type="number"
            min="0" max="100" step="1" value="${esc(e.soil_threshold_pct)}"></label>
        <label class="g-clabel">Se bagnato
          <select class="g-cinput" data-field="rain_action">
            <option value="salta" ${e.rain_action === "salta" ? "selected" : ""}>Salta l'orario</option>
            <option value="posticipa" ${e.rain_action === "posticipa" ? "selected" : ""}>Posticipa</option>
          </select></label>
      </div>
      <label class="g-clabel">Posticipo (ore)
        <input class="g-cinput" data-field="rain_postpone_hours" type="number"
          min="1" max="168" step="1" value="${esc(e.rain_postpone_hours)}"></label>
      <div class="g-csec">⚖️ Bilancio idrico</div>
      <label class="g-check">
        <input data-field="water_balance_enabled" type="checkbox" ${e.water_balance_enabled ? "checked" : ""}>
        Usa il bilancio idrico al posto della regola pioggia semplice (solo avvii programmati, manuale mai bloccato)</label>
      <label class="g-clabel">Sensore pioggia passata (mm nella finestra sotto)
        <div data-picker="past_rain_entity"></div></label>
      <label class="g-clabel">Sensore temperatura per ET stimata (vuoto = meteo)
        <div data-picker="temperature_entity"></div></label>
      <div class="g-cgrid">
        <label class="g-clabel">Salta sopra bilancio (mm)
          <input class="g-cinput" data-field="balance_threshold_mm" type="number"
            min="0" max="100" step="0.5" value="${esc(e.balance_threshold_mm)}"></label>
        <label class="g-clabel">Capacità terreno (mm)
          <input class="g-cinput" data-field="balance_capacity_mm" type="number"
            min="0" max="200" step="1" value="${esc(e.balance_capacity_mm)}"></label>
        <label class="g-clabel">Peso pioggia prevista (%)
          <input class="g-cinput" data-field="balance_forecast_weight_pct" type="number"
            min="0" max="100" step="5" value="${esc(e.balance_forecast_weight_pct)}"></label>
        <label class="g-clabel">Coefficiente ET
          <input class="g-cinput" data-field="balance_et_factor" type="number"
            min="0" max="3" step="0.1" value="${esc(e.balance_et_factor)}"></label>
        <label class="g-clabel">Finestra passata/ET (giorni)
          <input class="g-cinput" data-field="balance_lookback_days" type="number"
            min="0" max="14" step="0.5" value="${esc(e.balance_lookback_days)}"></label>
      </div>
      <div class="g-csec">🚨 Anomalia portata / perdita</div>
      <label class="g-check">
        <input data-field="flow_anomaly_enabled" type="checkbox" ${e.flow_anomaly_enabled ? "checked" : ""}>
        Segnala flusso fuori ciclo, portata anomala e durata eccessiva (mai chiusura automatica)</label>
      <label class="g-clabel">Sensore portata/consumo acqua
        <div data-picker="flow_sensor_entity"></div></label>
      <label class="g-clabel">Tipo sensore
        <select class="g-cinput" data-field="flow_sensor_type">
          <option value="portata" ${e.flow_sensor_type === "consumo" ? "" : "selected"}>Portata istantanea (L/min)</option>
          <option value="consumo" ${e.flow_sensor_type === "consumo" ? "selected" : ""}>Consumo cumulativo (L)</option>
        </select></label>
      <label class="g-check">
        <input data-field="flow_anomaly_notify" type="checkbox" ${e.flow_anomaly_notify ? "checked" : ""}>
        Notifica anomalia (serve il servizio notifiche sopra)</label>
      <div class="g-cgrid">
        <label class="g-clabel">Fuori ciclo sopra (L/min)
          <input class="g-cinput" data-field="flow_idle_threshold_lpm" type="number"
            min="0" max="500" step="0.1" value="${esc(e.flow_idle_threshold_lpm)}"></label>
        <label class="g-clabel">Fuori ciclo per (minuti)
          <input class="g-cinput" data-field="flow_idle_minutes" type="number"
            min="0" max="1440" step="1" value="${esc(e.flow_idle_minutes)}"></label>
        <label class="g-clabel">Deviazione anomala (%)
          <input class="g-cinput" data-field="flow_deviation_pct" type="number"
            min="0" max="500" step="5" value="${esc(e.flow_deviation_pct)}"></label>
        <label class="g-clabel">Conferma deviazione (secondi)
          <input class="g-cinput" data-field="flow_grace_seconds" type="number"
            min="0" max="3600" step="10" value="${esc(e.flow_grace_seconds)}"></label>
        <label class="g-clabel">Flusso continuo max (min, 0 = tetto zona)
          <input class="g-cinput" data-field="flow_max_continuous_minutes" type="number"
            min="0" max="1440" step="5" value="${esc(e.flow_max_continuous_minutes)}"></label>
      </div>
      <label class="g-clabel">Reset stagione automatico (mese 1-12, 0 = solo manuale)
        <input class="g-cinput" data-field="season_reset_month" type="number"
          min="0" max="12" step="1" value="${esc(e.season_reset_month ?? 0)}"></label>
      ${this._formButtons()}
    </div>`;
  }
  _mountPickers() {
    const e = this._ui.edit;
    if (!e) return;
    this.querySelectorAll("[data-picker]").forEach(container => {
      const field = container.dataset.picker;
      const domains = field === "valve" ? ["valve", "switch"]
        : field === "weather_entity" ? ["weather"] : ["sensor"];
      if (customElements.get("ha-entity-picker")) {
        const picker = document.createElement("ha-entity-picker");
        picker.hass = this._hass;
        picker.includeDomains = domains;
        picker.value = e[field] || "";
        picker.allowCustomEntity = true;
        picker.addEventListener("value-changed", ev => { e[field] = ev.detail.value || ""; });
        container.appendChild(picker);
      } else {
        const options = Object.keys(this._hass.states)
          .filter(id => domains.includes(id.split(".")[0])).sort();
        container.innerHTML = `
          <input class="g-cinput" type="text" list="g-dl-${field}" value="${esc(e[field] || "")}"
            placeholder="${domains[0]}.…">
          <datalist id="g-dl-${field}">${options.map(id => `<option value="${esc(id)}">`).join("")}</datalist>`;
        container.querySelector("input").addEventListener("input", ev => { e[field] = ev.target.value; });
      }
    });
  }
  _bindConfig(a) {
    const ui = this._ui;
    this.querySelectorAll("[data-cfg]").forEach(btn => {
      btn.addEventListener("click", async () => {
        const act = btn.dataset.cfg, id = btn.dataset.id;
        if (act === "add-zone") {
          ui.edit = { kind: "zone", id: null, name: "", valve: "", flow_lpm: "" };
        } else if (act === "edit-zone") {
          const z = (a.zone || []).find(x => x.id === id);
          ui.edit = { kind: "zone", id, name: z.name, valve: z.valve, flow_lpm: z.flow_lpm ?? "" };
        } else if (act === "reset-season") {
          if (!confirm("Azzerare il riepilogo stagionale (litri, minuti, cicli)? La stagione chiusa resta come istantanea.")) return;
          return this._configCall("reset_stagione", {});
        } else if (act === "del-zone") {
          if (!confirm(`Eliminare la zona "${btn.dataset.name}"? Verrà tolta anche dagli orari.`)) return;
          return this._configCall("remove_zone", { zone_id: id });
        } else if (act === "add-sched") {
          ui.edit = { kind: "schedule", id: null, time: "22:00", mode: "sequenza",
            weekdays: [0, 1, 2, 3, 4, 5, 6], minutes: {}, enabled: true };
        } else if (act === "edit-sched") {
          const s = (a.orari || []).find(x => x.id === id);
          ui.edit = { kind: "schedule", id, time: s.time, mode: s.mode,
            weekdays: (s.weekdays && s.weekdays.length) ? [...s.weekdays] : [0,1,2,3,4,5,6], minutes: { ...(s.zone_minuti || {}) },
            enabled: s.enabled !== false };
        } else if (act === "del-sched") {
          if (!confirm(`Eliminare l'orario delle ${btn.dataset.name}?`)) return;
          return this._configCall("remove_schedule", { schedule_id: id });
        } else if (act === "toggle-sched") {
          return this._configCall("set_schedule_enabled",
            { schedule_id: id, enabled: !btn.dataset.enabled });
        } else if (act === "edit-general") {
          ui.edit = { kind: "general", notify_service: a.notify_service || "",
            battery_entity: a.battery_entity || "",
            max_minutes_per_zone: a.max_minutes_per_zone ?? 240,
            pre_start_warning_minutes: a.pre_start_warning_minutes ?? 3,
            pause_timeout_minutes: a.pause_timeout_minutes ?? 60,
            weather_entity: a.weather_entity || "",
            rain_skip_enabled: !!a.rain_skip_enabled,
            rain_forecast_mm: a.rain_forecast_mm ?? 2,
            rain_forecast_hours: a.rain_forecast_hours ?? 12,
            soil_moisture_entity: a.soil_moisture_entity || "",
            soil_threshold_pct: a.soil_threshold_pct ?? 60,
            rain_action: a.rain_action || "salta",
            rain_postpone_hours: a.rain_postpone_hours ?? 24,
            water_balance_enabled: !!a.water_balance_enabled,
            past_rain_entity: a.past_rain_entity || "",
            temperature_entity: a.temperature_entity || "",
            balance_threshold_mm: a.balance_threshold_mm ?? 4,
            balance_capacity_mm: a.balance_capacity_mm ?? 15,
            balance_forecast_weight_pct: a.balance_forecast_weight_pct ?? 80,
            balance_et_factor: a.balance_et_factor ?? 1,
            balance_lookback_days: a.balance_lookback_days ?? 2,
            flow_sensor_entity: a.flow_sensor_entity || "",
            flow_sensor_type: a.flow_sensor_type || "portata",
            flow_anomaly_enabled: !!a.flow_anomaly_enabled,
            flow_anomaly_notify: a.flow_anomaly_notify !== false,
            flow_idle_threshold_lpm: a.flow_idle_threshold_lpm ?? 0.5,
            flow_idle_minutes: a.flow_idle_minutes ?? 5,
            flow_deviation_pct: a.flow_deviation_pct ?? 50,
            flow_grace_seconds: a.flow_grace_seconds ?? 60,
            flow_max_continuous_minutes: a.flow_max_continuous_minutes ?? 0,
            season_reset_month: a.season_reset_month ?? 0 };
        } else if (act === "cancel") {
          ui.edit = null; ui.error = null;
        } else if (act === "save") {
          return this._saveEdit();
        }
        ui.error = null;
        this._render();
      });
    });
    this.querySelectorAll("[data-field]").forEach(input => {
      const read = () => {
        ui.edit[input.dataset.field] =
          input.type === "checkbox" ? input.checked : input.value;
      };
      input.addEventListener("input", read);
      input.addEventListener("change", read);
    });
    this.querySelectorAll("[data-minutes]").forEach(input => {
      input.addEventListener("input", () => {
        ui.edit.minutes[input.dataset.minutes] = Number(input.value || 0);
      });
    });
    this.querySelectorAll("[data-day]").forEach(chip => {
      chip.addEventListener("click", () => {
        const day = Number(chip.dataset.day);
        const days = ui.edit.weekdays;
        ui.edit.weekdays = days.includes(day)
          ? days.filter(d => d !== day) : [...days, day].sort((x, y) => x - y);
        this._render();
      });
    });
    this._mountPickers();
  }
  _saveEdit() {
    const e = this._ui.edit;
    if (!e) return;
    if (e.kind === "zone") {
      if (!e.name.trim() || !e.valve) {
        this._ui.error = "Nome e valvola sono obbligatori"; this._render(); return;
      }
      const flow = String(e.flow_lpm ?? "").trim();
      const data = { name: e.name.trim(), valve: e.valve,
        flow_lpm: flow === "" ? null : Number(flow) };
      return this._configCall(e.id ? "update_zone" : "add_zone",
        e.id ? { zone_id: e.id, ...data } : data);
    }
    if (e.kind === "schedule") {
      if (!e.weekdays.length) {
        this._ui.error = "Seleziona almeno un giorno"; this._render(); return;
      }
      const zones = {};
      Object.entries(e.minutes).forEach(([zid, m]) => { if (Number(m) > 0) zones[zid] = Number(m); });
      if (!Object.keys(zones).length) {
        this._ui.error = "Almeno una zona con minuti > 0"; this._render(); return;
      }
      const data = { time: e.time, weekdays: e.weekdays, mode: e.mode,
        zones, enabled: e.enabled !== false };
      return this._configCall(e.id ? "update_schedule" : "add_schedule",
        e.id ? { schedule_id: e.id, ...data } : data);
    }
    if (e.kind === "general") {
      return this._configCall("update_general", {
        notify_service: (e.notify_service || "").trim(),
        battery_entity: e.battery_entity || "",
        max_minutes_per_zone: Number(e.max_minutes_per_zone || 240),
        pre_start_warning_minutes: Number(e.pre_start_warning_minutes ?? 3),
        pause_timeout_minutes: Number(e.pause_timeout_minutes ?? 60),
        weather_entity: e.weather_entity || "",
        rain_skip_enabled: !!e.rain_skip_enabled,
        rain_forecast_mm: Number(e.rain_forecast_mm ?? 2),
        rain_forecast_hours: Number(e.rain_forecast_hours || 12),
        soil_moisture_entity: e.soil_moisture_entity || "",
        soil_threshold_pct: Number(e.soil_threshold_pct ?? 60),
        rain_action: e.rain_action || "salta",
        rain_postpone_hours: Number(e.rain_postpone_hours || 24),
        water_balance_enabled: !!e.water_balance_enabled,
        past_rain_entity: e.past_rain_entity || "",
        temperature_entity: e.temperature_entity || "",
        balance_threshold_mm: Number(e.balance_threshold_mm ?? 4),
        balance_capacity_mm: Number(e.balance_capacity_mm ?? 15),
        balance_forecast_weight_pct: Number(e.balance_forecast_weight_pct ?? 80),
        balance_et_factor: Number(e.balance_et_factor ?? 1),
        balance_lookback_days: Number(e.balance_lookback_days ?? 2),
        flow_sensor_entity: e.flow_sensor_entity || "",
        flow_sensor_type: e.flow_sensor_type || "portata",
        flow_anomaly_enabled: !!e.flow_anomaly_enabled,
        flow_anomaly_notify: !!e.flow_anomaly_notify,
        flow_idle_threshold_lpm: Number(e.flow_idle_threshold_lpm ?? 0.5),
        flow_idle_minutes: Number(e.flow_idle_minutes ?? 5),
        flow_deviation_pct: Number(e.flow_deviation_pct ?? 50),
        flow_grace_seconds: Number(e.flow_grace_seconds ?? 60),
        flow_max_continuous_minutes: Number(e.flow_max_continuous_minutes ?? 0),
        season_reset_month: Number(e.season_reset_month ?? 0),
      });
    }
  }

  _render() {
    if (!this._hass) return;
    const st = this._hass.states[this._entity];
    if (!st) {
      this.innerHTML = `<ha-card><div style="padding:16px">Entità ${esc(this._entity)} non trovata</div></ha-card>`;
      return;
    }
    const a = st.attributes || {};
    const stato = st.state;
    const running = stato === "In corso";
    const paused = stato === "In pausa";
    const battery = a.battery_entity ? this._hass.states[a.battery_entity] : null;
    const prossimo = a.prossimo_orario;
    const zone = (a.zone || []).map(z => `
      <div class="g-zone ${z.active ? "active" : ""}">
        <span class="g-dot"></span>
        <span class="g-zone-name">${esc(z.name)}</span>
        <span class="g-zone-state">${z.active ? "In irrigazione" :
          (z.valve_state === "unavailable" || z.valve_state === "unknown" ? "Non disponibile" : "In attesa")}${z.litri_stagione != null ? ` · stagione ~${Math.round(z.litri_stagione)} L` : ""}</span>
      </div>`).join("");
    const progress = a.progresso_pct != null ? `
      <div class="g-progress"><div style="width:${a.progresso_pct}%"></div></div>
      <div class="g-progress-label">${esc((a.zone_attive || []).join(", ") || a.ciclo || "")}
        · ${a.tempo_rimanente_minuti} min rimanenti</div>` : "";

    this.innerHTML = `
    <style>
      .g-card{overflow:hidden;border-radius:24px;background:var(--ha-card-background,var(--card-background-color));
        border:1px solid var(--divider-color);box-shadow:var(--ha-card-box-shadow,none);
        color:var(--primary-text-color);font-family:var(--primary-font-family,Arial,sans-serif)}
      .g-hero{padding:20px;background:linear-gradient(145deg,var(--secondary-background-color),var(--ha-card-background,var(--card-background-color)))}
      .g-head{display:flex;justify-content:space-between;align-items:center;gap:12px}
      .g-title{font-size:20px;font-weight:750}
      .g-pill{font-size:10px;font-weight:750;letter-spacing:.3px;padding:7px 10px;border-radius:99px;
        background:var(--secondary-background-color);color:var(--secondary-text-color);white-space:nowrap}
      .g-pill.on{background:rgba(60,170,110,.15);color:var(--success-color,#278653)}
      .g-pill.pause{background:rgba(230,155,45,.15);color:var(--warning-color,#a66a00)}
      .g-next{margin-top:14px;background:var(--secondary-background-color);border-radius:14px;padding:12px 14px}
      .g-next .lbl{font-size:10px;letter-spacing:.6px;color:var(--secondary-text-color)}
      .g-next .val{font-size:19px;font-weight:750;margin-top:2px}
      .g-next .sub{font-size:12px;color:var(--secondary-text-color);margin-top:2px}
      .g-body{padding:14px 20px 20px}
      .g-zone{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:12px;
        background:var(--secondary-background-color);margin-top:8px}
      .g-dot{width:9px;height:9px;border-radius:99px;background:var(--disabled-text-color,#888);flex:none}
      .g-zone.active .g-dot{background:var(--success-color,#4caf50);box-shadow:0 0 0 4px rgba(60,170,110,.18)}
      .g-zone-name{font-weight:650;flex:1}
      .g-zone-state{font-size:12px;color:var(--secondary-text-color)}
      .g-progress{height:8px;border-radius:99px;background:var(--secondary-background-color);margin-top:14px;overflow:hidden}
      .g-progress>div{height:100%;background:var(--success-color,#4caf50);border-radius:99px;transition:width .5s}
      .g-progress-label{font-size:12px;color:var(--secondary-text-color);margin-top:6px}
      .g-rain{font-size:12px;color:var(--secondary-text-color);margin-top:10px}
      .g-check{display:flex;gap:10px;align-items:center;font-size:14px;cursor:pointer}
      .g-check input{width:20px;height:20px;accent-color:var(--success-color,#2e7d32)}
      .g-actions{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:16px}
      .g-action{border:0;border-radius:14px;padding:11px 6px;background:var(--secondary-background-color);
        color:var(--primary-text-color);font:inherit;font-size:12px;font-weight:650;cursor:pointer}
      .g-action.primary{background:var(--success-color,#2e7d32);color:#fff}
      .g-action.danger{background:rgba(219,68,55,.14);color:var(--error-color,#c62828)}
      .g-action:disabled{opacity:.4;cursor:default}
      .g-foot{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:14px;
        font-size:12px;color:var(--secondary-text-color)}
      .g-toggle{border:0;border-radius:99px;padding:7px 12px;font:inherit;font-size:12px;font-weight:650;
        cursor:pointer;background:var(--secondary-background-color);color:var(--primary-text-color)}
      .g-toggle.on{background:rgba(60,170,110,.15);color:var(--success-color,#278653)}
      .g-config{border-top:1px solid var(--divider-color);padding:16px 20px 20px;display:grid;gap:10px}
      .g-ctitle{font-weight:800;font-size:17px}
      .g-csec{font-weight:700;margin-top:6px}
      .g-crow{display:flex;justify-content:space-between;align-items:center;gap:8px;
        background:var(--secondary-background-color);border-radius:14px;padding:12px}
      .g-crow.off{opacity:.55}
      .g-cmain{flex:1;min-width:0}
      .g-csub{font-size:13px;color:var(--secondary-text-color);overflow-wrap:anywhere}
      .g-cerror{background:rgba(219,68,55,.14);color:var(--error-color,#c62828);
        border-radius:12px;padding:10px 12px;font-size:13px}
      .g-iconbtn{border:0;background:transparent;font-size:17px;cursor:pointer;padding:6px;
        color:var(--secondary-text-color);flex:none}
      .g-iconbtn.on{color:var(--success-color,#4caf50)}
      .g-btn{border:0;background:var(--success-color,#2e7d32);color:#fff;border-radius:999px;
        padding:9px 16px;font:inherit;font-weight:700;cursor:pointer}
      .g-btn.ghost{background:var(--secondary-background-color);color:var(--primary-text-color)}
      .g-btn:disabled{opacity:.5}
      .g-cform{display:grid;gap:12px;background:var(--secondary-background-color);
        border-radius:14px;padding:14px}
      .g-cgrid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
      .g-clabel{display:grid;gap:6px;font-size:13px;color:var(--secondary-text-color)}
      .g-cinput{background:var(--ha-card-background,var(--card-background-color));
        color:var(--primary-text-color);border:1px solid var(--divider-color);
        border-radius:12px;padding:10px;font:inherit;width:100%;box-sizing:border-box}
      .g-days{display:flex;gap:6px;flex-wrap:wrap}
      .g-chip{width:36px;height:36px;border:0;border-radius:50%;cursor:pointer;font:inherit;
        font-weight:700;background:var(--ha-card-background,var(--card-background-color));
        color:var(--secondary-text-color);opacity:.65}
      .g-chip.on{background:var(--success-color,#2e7d32);color:#fff;opacity:1}
      .g-cbtns{display:flex;gap:8px}
    </style>
    <div class="g-card">
      <div class="g-hero">
        <div class="g-head">
          <div class="g-title">🌱 Irrigazione</div>
          <span class="g-pill ${running ? "on" : paused ? "pause" : ""}">${esc(stato)}</span>
        </div>
        <div class="g-next">
          <div class="lbl">PROSSIMA IRRIGAZIONE</div>
          <div class="val">${a.master_enabled ? fmtNext(a.prossima_irrigazione) : "Disattivata"}</div>
          ${prossimo && a.master_enabled ? `<div class="sub">${prossimo.mode === "insieme" ? "Insieme" : "In sequenza"} · ${prossimo.durata_totale_minuti} min totali${prossimo.stima_litri != null ? ` · ~${Math.round(prossimo.stima_litri)} L stimati` : ""}</div>` : ""}
        </div>
        ${progress}
        ${a.rain_skip_enabled ? `<div class="g-rain">🌧️ Salto pioggia attivo${a.ultimo_salto ? ` · ultimo ${a.ultimo_salto.action === "posticipa" ? "posticipo" : "salto"} ${fmtNext(a.ultimo_salto.when).toLowerCase()}: ${esc(a.ultimo_salto.reason || "")}` : ""}</div>` : ""}
        ${a.water_balance_enabled && a.ultima_decisione_bilancio ? `<div class="g-rain">⚖️ Bilancio idrico: ${esc(a.ultima_decisione_bilancio.reason || "")}</div>` : ""}
        ${a.anomalia_portata && a.anomalia_portata.attiva ? `<div class="g-rain">⚠️ Anomalia portata: ${esc((a.anomalia_portata.motivi || []).join("; "))}</div>` : ""}
      </div>
      <div class="g-body">
        ${zone}
        ${a.stagione && (a.stagione.cicli || a.stagione.minuti) ? `<div class="g-rain">💧 Stagione: ${a.stagione.litri != null ? `~${Math.round(a.stagione.litri)} L stimati${a.stagione.litri_completi ? "" : " (parziali)"} · ` : ""}${Math.round(a.stagione.minuti || 0)} min · ${a.stagione.cicli || 0} cicli${a.ultimo_ciclo && a.ultimo_ciclo.litri != null ? ` · ultimo ciclo ~${Math.round(a.ultimo_ciclo.litri)} L` : ""}</div>` : ""}
        <div class="g-actions">
          ${running
            ? `<button class="g-action" data-act="pausa">Pausa</button>`
            : paused
              ? `<button class="g-action primary" data-act="riprendi">Riprendi</button>`
              : `<button class="g-action primary" data-act="avvia">Avvia</button>`}
          <button class="g-action" data-act="posticipa10" ${running || paused ? "disabled" : ""}>+10 min</button>
          <button class="g-action" data-act="posticipa30" ${running || paused ? "disabled" : ""}>+30 min</button>
          <button class="g-action danger" data-act="annulla" ${running || paused ? "" : "disabled"}>Stop</button>
        </div>
        <div class="g-foot">
          <button class="g-toggle ${a.master_enabled ? "on" : ""}" data-act="master">
            Automatica ${a.master_enabled ? "attiva" : "spenta"}</button>
          ${battery ? `<span>🔋 ${esc(battery.state)}%</span>` : ""}
          <button class="g-toggle ${this._ui.configOpen ? "on" : ""}" data-act="config">
            ⚙️ Configurazione</button>
        </div>
      </div>
      ${this._ui.configOpen ? this._configHtml(a) : ""}
    </div>`;

    this.querySelectorAll("[data-act]").forEach(btn => {
      btn.addEventListener("click", () => {
        const act = btn.dataset.act;
        if (act === "avvia") this._call("giardino", "avvia_orario");
        else if (act === "pausa") this._call("giardino", "pausa");
        else if (act === "riprendi") this._call("giardino", "riprendi");
        else if (act === "annulla") this._call("giardino", "annulla");
        else if (act === "posticipa10") this._call("giardino", "posticipa", { minutes: 10 });
        else if (act === "posticipa30") this._call("giardino", "posticipa", { minutes: 30 });
        else if (act === "master")
          this._call("switch", a.master_enabled ? "turn_off" : "turn_on",
            { entity_id: "switch.giardino_irrigazione_automatica" });
        else if (act === "config") {
          this._ui.configOpen = !this._ui.configOpen;
          if (!this._ui.configOpen) { this._ui.edit = null; this._ui.error = null; }
          this._render();
        }
      });
    });
    if (this._ui.configOpen) this._bindConfig(a);
  }
}
customElements.define("giardino-card", GiardinoCard);

class GiardinoSummaryCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entity = this._config.entity || DEFAULT_ENTITY;
    this._path = this._config.navigation_path || "/stanze-giardino/0";
  }
  set hass(hass) {
    this._hass = hass;
    this._render();
  }
  getCardSize() { return 1; }
  static getStubConfig() { return { entity: DEFAULT_ENTITY }; }

  _render() {
    if (!this._hass) return;
    const st = this._hass.states[this._entity];
    let color = "#9e9e9e", sub = "Non disponibile";
    if (st) {
      const a = st.attributes || {};
      const zona = (a.zona_corrente && a.zona_corrente.length)
        ? a.zona_corrente.join(", ")
        : (a.zone_attive || []).join(", ");
      if (st.state === "Disattivata" || !a.master_enabled) {
        color = "#9e9e9e"; sub = "Disattivata";
      } else if (st.state === "In corso" || st.state === "In esecuzione") {
        color = "#4caf50";
        sub = `${zona || "In corso"} • ${a.tempo_rimanente_minuti ?? 0} min rimanenti`;
      } else if (st.state === "In pausa") {
        color = "#ff9800";
        sub = `In pausa${zona ? " • " + zona : ""}`;
      } else if (st.state === "Posticipata") {
        color = "#2196f3";
        sub = `Posticipata • riparte ${fmtNext(a.prossima_irrigazione).toLowerCase()}`;
      } else {
        color = "#2196f3";
        sub = a.prossima_irrigazione
          ? `Prossima irrigazione: ${fmtNext(a.prossima_irrigazione).toLowerCase()}`
          : "In attesa";
      }
    }
    this.innerHTML = `
    <style>
      .gs-card{display:flex;gap:12px;align-items:center;cursor:pointer;border-radius:24px;
        padding:12px;background:var(--ha-card-background,var(--card-background-color));
        border:0;box-shadow:var(--ha-card-box-shadow,none);
        color:var(--primary-text-color);font-family:var(--primary-font-family,Arial,sans-serif)}
      .gs-icon{width:44px;height:44px;border-radius:50%;display:grid;place-items:center;
        font-size:24px;background:transparent;flex:none}
      .gs-title{font-weight:700;font-size:14px}
      .gs-sub{font-size:13px;color:var(--secondary-text-color)}
    </style>
    <div class="gs-card" role="button" title="Apri Giardino">
      <div class="gs-icon"><svg viewBox="0 0 24 24" width="26" height="26"><path fill="${color}" d="M12 2.7c3.2 4.1 6.5 8.3 6.5 11.8a6.5 6.5 0 1 1-13 0C5.5 11 8.8 6.8 12 2.7z"/></svg></div>
      <div>
        <div class="gs-title">Irrigazione</div>
        <div class="gs-sub">${esc(sub)}</div>
      </div>
    </div>`;
    this.querySelector(".gs-card").addEventListener("click", () => {
      history.pushState(null, "", this._path);
      window.dispatchEvent(new CustomEvent("location-changed"));
    });
  }
}
customElements.define("giardino-summary-card", GiardinoSummaryCard);

window.customCards = window.customCards || [];
window.customCards.push(
  {
    type: "giardino-card",
    name: "Giardino",
    description: "Centralina irrigazione: stato, zone, prossima irrigazione, comandi e configurazione.",
  },
  {
    type: "giardino-summary-card",
    name: "Giardino (riepilogo)",
    description: "Card compatta irrigazione per la Home: stato a colpo d'occhio, tocco per aprire la plancia Giardino.",
  }
);
console.info(`%c GIARDINO-CARD %c v${VERSION} `, "background:#2e7d32;color:#fff", "");
