// Giardino card — custom:giardino-card
// VERSION deve restare allineata a manifest.json / const.py (cache card).
const VERSION = "0.1.1";

class GiardinoCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
    this._entity = this._config.entity || "sensor.giardino_stato";
  }
  set hass(hass) {
    this._hass = hass;
    this._render();
  }
  getCardSize() { return 5; }
  static getStubConfig() { return { entity: "sensor.giardino_stato" }; }

  _call(domain, service, data) {
    this._hass.callService(domain, service, data || {});
  }
  _esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, c =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  _fmtNext(iso) {
    if (!iso) return "—";
    const d = new Date(iso), now = new Date();
    const giorni = ["dom", "lun", "mar", "mer", "gio", "ven", "sab"];
    const ora = d.toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
    const sameDay = d.toDateString() === now.toDateString();
    const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1);
    const label = sameDay ? "Oggi" : (d.toDateString() === tomorrow.toDateString() ? "Domani" : giorni[d.getDay()]);
    return `${label} ${ora}`;
  }

  _render() {
    if (!this._hass) return;
    const st = this._hass.states[this._entity];
    if (!st) {
      this.innerHTML = `<ha-card><div style="padding:16px">Entità ${this._esc(this._entity)} non trovata</div></ha-card>`;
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
        <span class="g-zone-name">${this._esc(z.name)}</span>
        <span class="g-zone-state">${z.active ? "In irrigazione" :
          (z.valve_state === "unavailable" || z.valve_state === "unknown" ? "Non disponibile" : "In attesa")}</span>
      </div>`).join("");
    const progress = a.progresso_pct != null ? `
      <div class="g-progress"><div style="width:${a.progresso_pct}%"></div></div>
      <div class="g-progress-label">${this._esc((a.zone_attive || []).join(", ") || a.ciclo || "")}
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
      .g-actions{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:16px}
      .g-action{border:0;border-radius:14px;padding:11px 6px;background:var(--secondary-background-color);
        color:var(--primary-text-color);font:inherit;font-size:12px;font-weight:650;cursor:pointer}
      .g-action.primary{background:var(--success-color,#2e7d32);color:#fff}
      .g-action.danger{background:rgba(219,68,55,.14);color:var(--error-color,#c62828)}
      .g-action:disabled{opacity:.4;cursor:default}
      .g-foot{display:flex;justify-content:space-between;align-items:center;margin-top:14px;
        font-size:12px;color:var(--secondary-text-color)}
      .g-toggle{border:0;border-radius:99px;padding:7px 12px;font:inherit;font-size:12px;font-weight:650;
        cursor:pointer;background:var(--secondary-background-color);color:var(--primary-text-color)}
      .g-toggle.on{background:rgba(60,170,110,.15);color:var(--success-color,#278653)}
    </style>
    <div class="g-card">
      <div class="g-hero">
        <div class="g-head">
          <div class="g-title">🌱 Irrigazione</div>
          <span class="g-pill ${running ? "on" : paused ? "pause" : ""}">${this._esc(stato)}</span>
        </div>
        <div class="g-next">
          <div class="lbl">PROSSIMA IRRIGAZIONE</div>
          <div class="val">${a.master_enabled ? this._fmtNext(a.prossima_irrigazione) : "Disattivata"}</div>
          ${prossimo && a.master_enabled ? `<div class="sub">${prossimo.mode === "insieme" ? "Insieme" : "In sequenza"} · ${prossimo.durata_totale_minuti} min totali</div>` : ""}
        </div>
        ${progress}
      </div>
      <div class="g-body">
        ${zone}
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
          ${battery ? `<span>🔋 ${this._esc(battery.state)}%</span>` : ""}
        </div>
      </div>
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
      });
    });
  }
}
customElements.define("giardino-card", GiardinoCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "giardino-card",
  name: "Giardino",
  description: "Centralina irrigazione: stato, zone, prossima irrigazione e comandi.",
});
console.info(`%c GIARDINO-CARD %c v${VERSION} `, "background:#2e7d32;color:#fff", "");
