// static/js/tool9.js
// Tool 9 — Settings view for list thresholds, position/cost defaults,
// RSI parameters, and 3MGApes technical screener defaults.

window.Tool9 = {
    defaults: {
        listLimit: "25",
        riserPct: "3",
        fallerPct: "3",
        hitThreshold: "50",
        hitVolumeRatio: "1.5",
        notional: "500",
        stampPct: "0.5",
        tracker_close_target: "3",
        rsiOversold: "30",
        rsiOverbought: "70",
        rsiLength: "7",
        mg3_exch: "ALL",
        mg3_price: "0",
        mg3_3m: "10",
        mg3_6m: "50",
        mg3_w_roc3m: "35",
        mg3_w_skip: "22",
        mg3_w_ma: "11",
        mg3_w_adx: "3",
        mg3_w_accel: "29",
        mg3_w_52w: "0",
        mg3_w_vol: "0"
    },

    /**
     * Render the active settings cards, hydrate saved values, and bind events.
     */
    async show() {
        const container = document.getElementById("results");
        container.innerHTML = `
            <div class="settings-page">
                <div class="settings-header">
                    <h1>Settings</h1>
                    <button id="saveBtn" class="mini-btn" style="background:#1e5c3a; padding:8px 16px;">Save Settings</button>
                </div>
                <div id="settings-msg" style="min-height:1.4em; margin-bottom:8px;"></div>

                <div class="settings-grid">

                    <div class="card">
                        <h3>Lists &amp; Thresholds</h3>
                        <label>Limit Lists</label>
                        <select id="listLimit">
                            <option value="5">5</option>
                            <option value="10">10</option>
                            <option value="15">15</option>
                            <option value="20">20</option>
                            <option value="25">25</option>
                            <option value="all">All</option>
                        </select>
                        <label>Riser % threshold</label>
                        <input type="number" id="riserPct" min="0" max="20" step="0.5">
                        <label>Faller % threshold</label>
                        <input type="number" id="fallerPct" min="0" max="20" step="0.5">
                        <label>Hit threshold (%)</label>
                        <input type="number" id="hitThreshold" min="0" max="100" step="5">
                        <label>Hit volume ratio (×)</label>
                        <input type="number" id="hitVolumeRatio" min="0.5" max="10" step="0.1">
                        <div class="settings-card-footer">
                            <button class="mini-btn restore" data-section="lists">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Position &amp; Costs</h3>
                        <label>Default Notional (£)</label>
                        <input type="number" id="notional" min="100" step="50">
                        <label>Stamp Duty (%)</label>
                        <input type="number" id="stampPct" min="0" max="5" step="0.1">
                        <label>Tracker Close Target (%)</label>
                        <input type="number" id="trackerCloseTarget" min="1" max="10" step="0.5">
                        <div class="settings-card-footer">
                            <button class="mini-btn restore" data-section="position">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>RSI Settings</h3>
                        <label>Oversold Below</label>
                        <input type="number" id="rsiOversold" min="1" max="50" step="1">
                        <label>Overbought Above</label>
                        <input type="number" id="rsiOverbought" min="50" max="100" step="1">
                        <label>Length</label>
                        <input type="number" id="rsiLength" min="1" max="30" step="1">
                        <div class="settings-card-footer">
                            <button class="mini-btn restore" data-section="rsi">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>3MGApes (3-Month Technical)</h3>
                        <p class="hint">Weights total 100 (All exchanges). Set filters to 0 to disable.</p>
                        <label>Max Price</label>
                        <input type="number" id="mg3Price" min="0" step="10">
                        <label>Min 3m %</label>
                        <input type="number" id="mg3_3m" step="1">
                        <label>Min 6m %</label>
                        <input type="number" id="mg3_6m" step="1">
                        <label>3m Return Weight</label>
                        <input type="number" id="mg3WRoc3m" min="0" max="100" step="1">
                        <label>Skip-ROC Weight</label>
                        <input type="number" id="mg3WSkip" min="0" max="100" step="1">
                        <label>50/200 MA Weight</label>
                        <input type="number" id="mg3WMa" min="0" max="100" step="1">
                        <label>ADX(14) Weight</label>
                        <input type="number" id="mg3WAdx" min="0" max="100" step="1">
                        <label>MACD/RSI Weight</label>
                        <input type="number" id="mg3WAccel" min="0" max="100" step="1">
                        <label>52w High Weight</label>
                        <input type="number" id="mg3W52w" min="0" max="100" step="1">
                        <label>Vol/ATR Weight</label>
                        <input type="number" id="mg3WVol" min="0" max="100" step="1">
                        <div class="settings-card-footer">
                            <button class="mini-btn restore" data-section="mg3apes">Restore Defaults</button>
                        </div>
                    </div>

                </div>
            </div>`;

        await this.loadSettings();
        this.bindEvents();
    },

    /**
     * Attach save and per-card restore-defaults listeners.
     */
    bindEvents() {
        document.getElementById("saveBtn").onclick = () => this.saveSettings();

        document.querySelectorAll(".restore").forEach(btn => {
            btn.onclick = () => this.restoreSection(btn.dataset.section);
        });
    },

    /**
     * Fetch saved settings from `/settings/get`, merge with defaults, and fill inputs.
     */
    async loadSettings() {
        try {
            const res = await fetch("/settings/get");
            const s = res.ok ? await res.json() : {};
            const merged = { ...this.defaults, ...s };

            const set = (id, key) => {
                const el = document.getElementById(id);
                if (el && merged[key] != null) el.value = merged[key];
            };

            set("listLimit", "listLimit");
            set("riserPct", "riserPct");
            set("fallerPct", "fallerPct");
            set("hitThreshold", "hitThreshold");
            set("hitVolumeRatio", "hitVolumeRatio");
            set("notional", "notional");
            set("stampPct", "stampPct");
            set("trackerCloseTarget", "tracker_close_target");
            set("rsiOversold", "rsiOversold");
            set("rsiOverbought", "rsiOverbought");
            set("rsiLength", "rsiLength");

            set("mg3Price", "mg3_price");
            set("mg3_3m", "mg3_3m");
            set("mg3_6m", "mg3_6m");
            set("mg3WRoc3m", "mg3_w_roc3m");
            set("mg3WSkip", "mg3_w_skip");
            set("mg3WMa", "mg3_w_ma");
            set("mg3WAdx", "mg3_w_adx");
            set("mg3WAccel", "mg3_w_accel");
            set("mg3W52w", "mg3_w_52w");
            set("mg3WVol", "mg3_w_vol");
        } catch (e) {
            console.warn("Could not load settings", e);
        }
    },

    /**
     * Reset a single settings card back to `this.defaults`.
     * Does not auto-save until the user clicks "Save Settings".
     */
    restoreSection(section) {
        const map = {
            lists: ["listLimit", "riserPct", "fallerPct", "hitThreshold", "hitVolumeRatio"],
            position: ["notional", "stampPct", "trackerCloseTarget"],
            rsi: ["rsiOversold", "rsiOverbought", "rsiLength"],
            mg3apes: ["mg3Price", "mg3_3m", "mg3_6m", "mg3WRoc3m", "mg3WSkip", "mg3WMa", "mg3WAdx", "mg3WAccel", "mg3W52w", "mg3WVol"]
        };
        const ids = map[section] || [];
        ids.forEach(id => {
            const key = this.idToKey(id);
            const el = document.getElementById(id);
            if (el && this.defaults[key] != null) el.value = this.defaults[key];
        });
    },

    /**
     * Map DOM input IDs to backend setting keys.
     */
    idToKey(id) {
        const map = {
            mg3Price: "mg3_price",
            mg3WRoc3m: "mg3_w_roc3m",
            mg3WSkip: "mg3_w_skip",
            mg3WMa: "mg3_w_ma",
            mg3WAdx: "mg3_w_adx",
            mg3WAccel: "mg3_w_accel",
            mg3W52w: "mg3_w_52w",
            mg3WVol: "mg3_w_vol"
        };
        return map[id] || id.replace(/([A-Z])/g, "_$1").toLowerCase();
    },

    /**
     * Collect all active settings inputs and persist them to `/settings/save`.
     */
    async saveSettings() {
        const payload = {
            listLimit: document.getElementById("listLimit").value,
            riserPct: document.getElementById("riserPct").value,
            fallerPct: document.getElementById("fallerPct").value,
            hitThreshold: document.getElementById("hitThreshold").value,
            hitVolumeRatio: document.getElementById("hitVolumeRatio").value,
            notional: document.getElementById("notional").value,
            stampPct: document.getElementById("stampPct").value,
            tracker_close_target: document.getElementById("trackerCloseTarget").value,
            rsiOversold: document.getElementById("rsiOversold").value,
            rsiOverbought: document.getElementById("rsiOverbought").value,
            rsiLength: document.getElementById("rsiLength").value,
            mg3_exch: "ALL",
            mg3_price: document.getElementById("mg3Price").value,
            mg3_3m: document.getElementById("mg3_3m").value,
            mg3_6m: document.getElementById("mg3_6m").value,
            mg3_w_roc3m: document.getElementById("mg3WRoc3m").value,
            mg3_w_skip: document.getElementById("mg3WSkip").value,
            mg3_w_ma: document.getElementById("mg3WMa").value,
            mg3_w_adx: document.getElementById("mg3WAdx").value,
            mg3_w_accel: document.getElementById("mg3WAccel").value,
            mg3_w_52w: document.getElementById("mg3W52w").value,
            mg3_w_vol: document.getElementById("mg3WVol").value
        };

        try {
            const res = await fetch("/settings/save", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const msg = document.getElementById("settings-msg");
            if (res.ok) {
                window.AppSettings = { ...window.AppSettings, ...payload };
                msg.textContent = "Settings saved";
                msg.style.color = "#4ade80";
            } else {
                msg.textContent = "Save failed";
                msg.style.color = "#f87171";
            }
            setTimeout(() => { msg.textContent = ""; }, 2000);
        } catch (e) {
            document.getElementById("settings-msg").textContent = "Save error";
        }
    }
};