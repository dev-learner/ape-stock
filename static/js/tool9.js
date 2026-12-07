// static/js/tool9.js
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
        rank_window: "35",
        rank_presence: "50",
        rank_cutoff: "12",
        pe_min: "5",
        pe_max: "40",
        pb_max: "4",
        require_dividend: "0",
        use_valuation: "0",
        cand_rank_max: "12",
        cand_pe_min: "5",
        cand_pe_max: "40",
        cand_pb_max: "4",
        cand_require_div: "0",
        rsiOversold: "30",
        rsiOverbought: "70",
        rsiLength: "7",
        rec_lookback_months: "12",
        rec_min_drawdown: "35",
        rec_min_bounce: "15",
        rec_require_50ma: "1",
        rec_min_mcap: "500",
        rec_min_price: "50",
        weight_base: "30",
        weight_ta: "25",
        weight_fund: "25",
        weight_persistence: "10",
        weight_recovery: "10",
        fund_style: "growth",
        fund_rev: "30",
        fund_margin: "25",
        fund_roe: "20",
        fund_pe: "15",
        fund_pb: "5",
        fund_div: "5",
        mg3_price: "0",
        mg3_3m: "10",
        mg3_6m: "15",
        mg3_w_roc3m: "25",
        mg3_w_skip: "10",
        mg3_w_ma: "25",
        mg3_w_adx: "10",
        mg3_w_accel: "12",
        mg3_w_52w: "8",
        mg3_w_vol: "8"
    },

    FUND_DEFAULTS: {
        growth:   { rev: 30, margin: 25, roe: 20, pe: 15, pb: 5,  div: 5 },
        balanced: { rev: 15, margin: 20, roe: 25, pe: 15, pb: 15, div: 10 },
        income:   { rev: 10, margin: 15, roe: 20, pe: 15, pb: 10, div: 30 },
        quality:  { rev: 15, margin: 25, roe: 30, pe: 15, pb: 10, div: 5 }
    },

    activeMg3Preset: "ALL",

    // In window.Tool9.MG3_DEFAULTS:
    MG3_DEFAULTS: {
        "250": {
            mg3_price: "0",
            mg3_3m: "10",
            mg3_6m: "15",
            mg3_w_roc3m: "25",
            mg3_w_skip: "10",
            mg3_w_ma: "25",
            mg3_w_adx: "10",
            mg3_w_accel: "12",
            mg3_w_52w: "8",
            mg3_w_vol: "8"
        },
        "100": {
            mg3_price: "0",
            mg3_3m: "10",
            mg3_6m: "15",
            mg3_w_roc3m: "25",
            mg3_w_skip: "10",
            mg3_w_ma: "25",
            mg3_w_adx: "10",
            mg3_w_accel: "12",
            mg3_w_52w: "8",
            mg3_w_vol: "8"
        },
        "ALL": {
            mg3_price: "0",
            mg3_3m: "10",
            mg3_6m: "15",
            mg3_w_roc3m: "25",
            mg3_w_skip: "10",
            mg3_w_ma: "25",
            mg3_w_adx: "10",
            mg3_w_accel: "12",
            mg3_w_52w: "8",
            mg3_w_vol: "8"
        }
    },

    async show() {
        const container = document.getElementById("results");
        container.innerHTML = `
            <div class="settings-page" style="max-width:1100px; margin:0 auto; padding:8px 0;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                    <h1 style="margin:0;">Settings</h1>
                    <button id="saveBtn" class="mini-btn" style="background:#1e5c3a; padding:8px 16px;">Save Settings</button>
                </div>
                <div id="settings-msg" style="min-height:1.4em; margin-bottom:8px;"></div>

                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(320px, 1fr)); gap:16px;">

                    <div class="card">
                        <h3>Lists & Thresholds</h3>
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
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="lists">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Position & Costs</h3>
                        <label>Default Notional (£)</label>
                        <input type="number" id="notional" min="100" step="50">
                        <label>Stamp Duty (%)</label>
                        <input type="number" id="stampPct" min="0" max="5" step="0.1">
                        <label>Tracker Close Target (%)</label>
                        <input type="number" id="trackerCloseTarget" min="1" max="10" step="0.5">
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="position">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Ranking</h3>
                        <label>Persistence window (days)</label>
                        <input type="number" id="rankWindow" min="5" max="120" step="1">
                        <label>Minimum presence (%)</label>
                        <input type="number" id="rankPresence" min="10" max="100" step="1">
                        <label>Rank cut-off</label>
                        <input type="number" id="rankCutoff" min="5" max="50" step="1">
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="ranking">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Valuation Filters (Tool 4)</h3>
                        <label style="display:flex; align-items:center; gap:8px;">
                            Use valuation filters <input type="checkbox" id="useValuation">
                        </label>
                        <label>Trailing PE min</label>
                        <input type="number" id="peMin" min="0" max="100" step="0.5">
                        <label>Trailing PE max</label>
                        <input type="number" id="peMax" min="0" max="200" step="0.5">
                        <label>Price / Book max</label>
                        <input type="number" id="pbMax" min="0" max="20" step="0.1">
                        <label>Require positive dividend yield</label>
                        <select id="requireDividend">
                            <option value="1">Yes</option>
                            <option value="0">No</option>
                        </select>
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="valuation">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Candidates (Tool 7)</h3>
                        <label>Rank cut-off (max)</label>
                        <input type="number" id="candRankMax" min="1" max="100" step="1">
                        <label>Trailing PE min</label>
                        <input type="number" id="candPeMin" min="0" max="100" step="0.5">
                        <label>Trailing PE max</label>
                        <input type="number" id="candPeMax" min="0" max="200" step="0.5">
                        <label>Price / Book max</label>
                        <input type="number" id="candPbMax" min="0" max="20" step="0.1">
                        <label>Require positive dividend yield</label>
                        <select id="candRequireDiv">
                            <option value="0">No</option>
                            <option value="1">Yes</option>
                        </select>
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="candidates">Restore Defaults</button>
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
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="rsi">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Recovery Screen</h3>
                        <label>Look-back (months)</label>
                        <input type="number" id="recLookbackMonths" min="3" max="24" step="1">
                        <label>Min drawdown (%)</label>
                        <input type="number" id="recMinDrawdown" min="10" max="80" step="1">
                        <label>Min bounce (%)</label>
                        <input type="number" id="recMinBounce" min="5" max="50" step="1">
                        <label>Require above 50-day MA</label>
                        <select id="recRequire50ma">
                            <option value="1">Yes</option>
                            <option value="0">No</option>
                        </select>
                        <label>Min market cap (£m)</label>
                        <input type="number" id="recMinMcap" min="0" step="50">
                        <label>Min current price (pence)</label>
                        <input type="number" id="recMinPrice" min="0" step="10">
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="recovery">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Weightings</h3>
                        <label>Base (%)</label>
                        <input type="number" id="weightBase" min="0" max="100" step="1">
                        <label>TA (%)</label>
                        <input type="number" id="weightTa" min="0" max="100" step="1">
                        <label>Fundamentals (%)</label>
                        <input type="number" id="weightFund" min="0" max="100" step="1">
                        <label>Persistence (%)</label>
                        <input type="number" id="weightPersistence" min="0" max="100" step="1">
                        <label>Recovery (%)</label>
                        <input type="number" id="weightRecovery" min="0" max="100" step="1">
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="weightings">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <h3>Fundamentals Style</h3>
                        <label>Style</label>
                        <select id="fundStyle">
                            <option value="growth">Growth</option>
                            <option value="balanced">Balanced</option>
                            <option value="income">Income</option>
                            <option value="quality">Quality</option>
                        </select>
                        <label>Rev Growth</label>
                        <input type="number" id="fundRev" min="0" max="100" step="1">
                        <label>Op Margin</label>
                        <input type="number" id="fundMargin" min="0" max="100" step="1">
                        <label>ROE</label>
                        <input type="number" id="fundRoe" min="0" max="100" step="1">
                        <label>PE</label>
                        <input type="number" id="fundPe" min="0" max="100" step="1">
                        <label>P/B</label>
                        <input type="number" id="fundPb" min="0" max="100" step="1">
                        <label>Div Yield</label>
                        <input type="number" id="fundDiv" min="0" max="100" step="1">
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="fundstyle">Restore Defaults</button>
                        </div>
                    </div>

                    <div class="card">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                            <h3 style="margin:0;">3MGApes (3-Month Technical)</h3>
                            <div style="display:flex; gap:4px;">
                                <button type="button" class="mini-btn mg3-preset" data-preset="100">100</button>
                                <button type="button" class="mini-btn mg3-preset" data-preset="250">250</button>
                                <button type="button" class="mini-btn mg3-preset active" data-preset="ALL">All</button>
                            </div>
                        </div>
                        <p class="hint" style="font-size:0.85em; color:#94a3b8; margin-top:0;">Weights should total 100. Set filters to 0 to disable.</p>
                        <label>Exchange</label>
                        <select id="mg3Exch">
                            <option value="ALL">All (100 &amp; 250)</option>
                            <option value="100">FTSE 100</option>
                            <option value="250">FTSE 250</option>
                        </select>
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
                        <div style="text-align:right; margin-top:12px;">
                            <button class="mini-btn restore" data-section="mg3apes">Restore Defaults</button>
                        </div>
                    </div>

                </div>
            </div>`;

        await this.loadSettings();
        this.bindEvents();
    },

    loadFundDefaults(style) {
        const d = this.FUND_DEFAULTS[style] || this.FUND_DEFAULTS.growth;
        const set = (id, val) => {
            const el = document.getElementById(id);
            if (el) el.value = val;
        };
        set("fundRev", d.rev);
        set("fundMargin", d.margin);
        set("fundRoe", d.roe);
        set("fundPe", d.pe);
        set("fundPb", d.pb);
        set("fundDiv", d.div);
    },

    applyMg3Preset(preset) {
            const keyPreset = this.MG3_DEFAULTS[preset] ? preset : "ALL";
            this.activeMg3Preset = keyPreset;
            const d = this.MG3_DEFAULTS[keyPreset];

            const exchEl = document.getElementById("mg3Exch");
            if (exchEl) exchEl.value = keyPreset;

            const fields = {
                mg3Price: "mg3_price",
                mg3_3m: "mg3_3m",
                mg3_6m: "mg3_6m",
                mg3WRoc3m: "mg3_w_roc3m",
                mg3WSkip: "mg3_w_skip",
                mg3WMa: "mg3_w_ma",
                mg3WAdx: "mg3_w_adx",
                mg3WAccel: "mg3_w_accel",
                mg3W52w: "mg3_w_52w",
                mg3WVol: "mg3_w_vol"
            };

            Object.entries(fields).forEach(([id, key]) => {
                const el = document.getElementById(id);
                if (el && d[key] != null) el.value = d[key];
            });

            document.querySelectorAll(".mg3-preset").forEach(btn => {
                btn.classList.toggle("active", btn.dataset.preset === keyPreset);
            });
        },
            
    bindEvents() {
        document.getElementById("saveBtn").onclick = () => this.saveSettings();

        document.querySelectorAll(".restore").forEach(btn => {
            btn.onclick = () => this.restoreSection(btn.dataset.section);
        });

        document.getElementById("fundStyle")?.addEventListener("change", (e) => {
            this.loadFundDefaults(e.target.value);
        });

        document.getElementById("mg3Exch")?.addEventListener("change", (e) => {
            this.applyMg3Preset(e.target.value);
        });        

        document.querySelectorAll(".mg3-preset").forEach(btn => {
            btn.onclick = () => this.applyMg3Preset(btn.dataset.preset);
        });
    },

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
            set("rankWindow", "rank_window");
            set("rankPresence", "rank_presence");
            set("rankCutoff", "rank_cutoff");
            set("peMin", "pe_min");
            set("peMax", "pe_max");
            set("pbMax", "pb_max");
            set("requireDividend", "require_dividend");
            set("candRankMax", "cand_rank_max");
            set("candPeMin", "cand_pe_min");
            set("candPeMax", "cand_pe_max");
            set("candPbMax", "cand_pb_max");
            set("candRequireDiv", "cand_require_div");
            set("rsiOversold", "rsiOversold");
            set("rsiOverbought", "rsiOverbought");
            set("rsiLength", "rsiLength");
            set("recLookbackMonths", "rec_lookback_months");
            set("recMinDrawdown", "rec_min_drawdown");
            set("recMinBounce", "rec_min_bounce");
            set("recRequire50ma", "rec_require_50ma");
            set("recMinMcap", "rec_min_mcap");
            set("recMinPrice", "rec_min_price");
            set("weightBase", "weight_base");
            set("weightTa", "weight_ta");
            set("weightFund", "weight_fund");
            set("weightPersistence", "weight_persistence");
            set("weightRecovery", "weight_recovery");

            const style = merged.fund_style || "growth";
            const styleEl = document.getElementById("fundStyle");
            if (styleEl) styleEl.value = style;
            this.loadFundDefaults(style);
            set("fundRev", "fund_rev");
            set("fundMargin", "fund_margin");
            set("fundRoe", "fund_roe");
            set("fundPe", "fund_pe");
            set("fundPb", "fund_pb");
            set("fundDiv", "fund_div");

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

            const useVal = document.getElementById("useValuation");
            if (useVal) useVal.checked = (merged.use_valuation === "1");
        } catch (e) {
            console.warn("Could not load settings", e);
        }
    },

    restoreSection(section) {
        const map = {
            lists: ["listLimit", "riserPct", "fallerPct", "hitThreshold", "hitVolumeRatio"],
            position: ["notional", "stampPct", "trackerCloseTarget"],
            ranking: ["rankWindow", "rankPresence", "rankCutoff"],
            valuation: ["peMin", "peMax", "pbMax", "requireDividend"],
            candidates: ["candRankMax", "candPeMin", "candPeMax", "candPbMax", "candRequireDiv"],
            rsi: ["rsiOversold", "rsiOverbought", "rsiLength"],
            recovery: ["recLookbackMonths", "recMinDrawdown", "recMinBounce", "recRequire50ma", "recMinMcap", "recMinPrice"],
            weightings: ["weightBase", "weightTa", "weightFund", "weightPersistence", "weightRecovery"],
            fundstyle: ["fundStyle", "fundRev", "fundMargin", "fundRoe", "fundPe", "fundPb", "fundDiv"],
            mg3apes: ["mg3Price", "mg3_3m", "mg3_6m", "mg3WRoc3m", "mg3WSkip", "mg3WMa", "mg3WAdx", "mg3WAccel", "mg3W52w", "mg3WVol"]
        };
        const ids = map[section] || [];
        ids.forEach(id => {
            const key = this.idToKey(id);
            const el = document.getElementById(id);
            if (el && this.defaults[key] != null) el.value = this.defaults[key];
        });
        if (section === "fundstyle") {
            this.loadFundDefaults(document.getElementById("fundStyle").value);
        }
        
        if (section === "mg3apes") {
            this.applyMg3Preset(this.activeMg3Preset);
            this.saveSettings();
        }
    },

    idToKey(id) {
        const map = {
            fundStyle: "fund_style",
            fundRev: "fund_rev",
            fundMargin: "fund_margin",
            fundRoe: "fund_roe",
            fundPe: "fund_pe",
            fundPb: "fund_pb",
            fundDiv: "fund_div",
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
            rank_window: document.getElementById("rankWindow").value,
            rank_presence: document.getElementById("rankPresence").value,
            rank_cutoff: document.getElementById("rankCutoff").value,
            pe_min: document.getElementById("peMin").value,
            pe_max: document.getElementById("peMax").value,
            pb_max: document.getElementById("pbMax").value,
            require_dividend: document.getElementById("requireDividend").value,
            use_valuation: document.getElementById("useValuation").checked ? "1" : "0",
            cand_rank_max: document.getElementById("candRankMax").value,
            cand_pe_min: document.getElementById("candPeMin").value,
            cand_pe_max: document.getElementById("candPeMax").value,
            cand_pb_max: document.getElementById("candPbMax").value,
            cand_require_div: document.getElementById("candRequireDiv").value,
            rsiOversold: document.getElementById("rsiOversold").value,
            rsiOverbought: document.getElementById("rsiOverbought").value,
            rsiLength: document.getElementById("rsiLength").value,
            rec_lookback_months: document.getElementById("recLookbackMonths").value,
            rec_min_drawdown: document.getElementById("recMinDrawdown").value,
            rec_min_bounce: document.getElementById("recMinBounce").value,
            rec_require_50ma: document.getElementById("recRequire50ma").value,
            rec_min_mcap: document.getElementById("recMinMcap").value,
            rec_min_price: document.getElementById("recMinPrice").value,
            weight_base: document.getElementById("weightBase").value,
            weight_ta: document.getElementById("weightTa").value,
            weight_fund: document.getElementById("weightFund").value,
            weight_persistence: document.getElementById("weightPersistence").value,
            weight_recovery: document.getElementById("weightRecovery").value,
            fund_style: document.getElementById("fundStyle").value,
            fund_rev: document.getElementById("fundRev").value,
            fund_margin: document.getElementById("fundMargin").value,
            fund_roe: document.getElementById("fundRoe").value,
            fund_pe: document.getElementById("fundPe").value,
            fund_pb: document.getElementById("fundPb").value,
            fund_div: document.getElementById("fundDiv").value,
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
                headers: {"Content-Type": "application/json"},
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
