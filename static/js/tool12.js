// static/js/tool12.js
// Tool 12 — Pure Screeners
// Growth + ApeStocks + 3MGApes

function renderActionBadge(action) {
    const map = {
        BUY:        { cls: "act-buy",  label: "Buy" },
        ACCUMULATE: { cls: "act-acc",  label: "Acc." },
        HOLD:       { cls: "act-hold", label: "Hold" },
        REDUCE:     { cls: "act-red",  label: "Red." },
        SELL:       { cls: "act-sell", label: "Sell" },
    };
    const item = map[String(action || "").trim().toUpperCase()];
    if (!item) {
        return `<td style="text-align:center; color:#64748b;">&mdash;</td>`;
    }
    return `<td style="text-align:center;"><span class="act-badge ${item.cls}">${item.label}</span></td>`;
}

window.Tool12 = {
    screener: "growth",
    exchFilter: "ALL",
    flashLocked: false,
    snapshotUpdatedAt: null,

    async show() {
        const container = document.getElementById("results");
        container.innerHTML = `<div style="padding:16px; color:#aaa;">Loading ${this.screener}…</div>`;

        const isApe = this.screener === "apestocks";
        const isMg3 = this.screener === "3mgapes";
        const useTechTable = isApe || isMg3;

        const baseEndpoint = isApe
            ? "/screens/apestocks"
            : isMg3
                ? "/screens/3mgapes"
                : "/screens/growth";

        const endpoint = isMg3 && this.exchFilter && this.exchFilter !== "ALL"
            ? `${baseEndpoint}?exch=${encodeURIComponent(this.exchFilter)}`
            : baseEndpoint;

        try {
            const requests = [
                fetch(endpoint),
                fetch("/settings/get")
            ];

            if (useTechTable) {
                const t8Body = {
                    risers_index: window.AppState.currentRisersIndex || "ALL",
                    fallers_index: window.AppState.currentFallersIndex || "ALL",
                    limit: parseInt(getSetting("listLimit", "25"), 10)
                };
                requests.push(
                    fetch("/tool/8", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(t8Body)
                    })
                );
            }

            const [dataRes, settingsRes, t8Res] = await Promise.all(requests);
            if (!dataRes.ok) {
                throw new Error(`Screener request failed (${dataRes.status})`);
            }

            const data = await dataRes.json();
            const settings = settingsRes.ok ? await settingsRes.json() : {};
            if (settingsRes.ok) {
                window.AppSettings = { ...window.AppSettings, ...settings };
            }

            if (useTechTable && t8Res && t8Res.ok) {
                const t8Data = await t8Res.json();
                const res8 = t8Data.result || {};
                window.AppState.rawRisers = (res8.risers || []).slice();
                window.AppState.rawFallers = (res8.fallers || []).slice();
            }

            this.render(data.rows || [], settings);
        } catch (e) {
            container.innerHTML = `<div style="padding:16px; color:#f87171;">Failed to load screener: ${e}</div>`;
        }
    },

    getFilteredRows(rows) {
        if (this.screener !== "3mgapes" || !this.exchFilter || this.exchFilter === "ALL") {
            return rows;
        }
        return rows.filter(r => {
            if (r.action) return true;
            const ex = (r.exch || "").toString();
            return ex === this.exchFilter || ex.split("/").includes(this.exchFilter);
        });
    },

    render(rows, settings = {}) {
            const container = document.getElementById("results");
            const isApe = this.screener === "apestocks";
            const isMg3 = this.screener === "3mgapes";
            const useTechTable = isApe || isMg3;
            const fmt = (v, dec = 1) => v != null ? Number(v).toFixed(dec) : "";

            const renderActionCell = (action) => {
                const map = {
                    BUY:        { cls: "act-buy",  label: "Buy" },
                    ACCUMULATE: { cls: "act-acc",  label: "Acc." },
                    HOLD:       { cls: "act-hold", label: "Hold" },
                    REDUCE:     { cls: "act-red",  label: "Red." },
                    SELL:       { cls: "act-sell", label: "Sell" }
                };
                const item = map[String(action || "").trim().toUpperCase()];
                if (!item) {
                    return `<td style="text-align:center; color:#64748b;">&mdash;</td>`;
                }
                return `<td style="text-align:center;"><span class="act-badge ${item.cls}">${item.label}</span></td>`;
            };

            const visibleRows = this.getFilteredRows(rows);

            const risersSet = new Set((window.AppState.rawRisers || []).map(r => r.symbol));
            const fallersSet = new Set((window.AppState.rawFallers || []).map(r => r.symbol));

            const wRev    = (settings.fund_rev    ?? "30").toString();
            const wMargin = (settings.fund_margin ?? "25").toString();
            const wRoe    = (settings.fund_roe    ?? "20").toString();
            const wPe     = (settings.fund_pe     ?? "15").toString();
            const wPb     = (settings.fund_pb     ?? "5").toString();
            const wDiv    = (settings.fund_div    ?? "5").toString();

            const t3m    = (settings.ape_3m    ?? "20").toString();
            const t6m    = (settings.ape_6m    ?? "20").toString();
            const tPrice = (settings.ape_price ?? "0").toString();

            const mg3Price   = (settings.mg3_price   ?? "0").toString();
            const mg3_3m     = (settings.mg3_3m      ?? "0").toString();
            const mg3_6m     = (settings.mg3_6m      ?? "0").toString();
            const mg3WRoc3m  = (settings.mg3_w_roc3m ?? "20").toString();
            const mg3WSkip   = (settings.mg3_w_skip  ?? "10").toString();
            const mg3WMa     = (settings.mg3_w_ma    ?? "25").toString();
            const mg3WAdx    = (settings.mg3_w_adx   ?? "10").toString();
            const mg3WAccel  = (settings.mg3_w_accel ?? "15").toString();
            const mg3W52w    = (settings.mg3_w_52w   ?? "10").toString();
            const mg3WVol    = (settings.mg3_w_vol   ?? "10").toString();

            const selectedParams = isMg3 ? [
                ["Exch", this.exchFilter],
                ["Max Price", Number(mg3Price) > 0 ? mg3Price : "Off"],
                ["Min 3m %", mg3_3m],
                ["Min 6m %", mg3_6m],
                ["W:3m", mg3WRoc3m],
                ["W:Skip", mg3WSkip],
                ["W:MA", mg3WMa],
                ["W:ADX", mg3WAdx],
                ["W:Accel", mg3WAccel],
                ["W:52w", mg3W52w],
                ["W:Vol", mg3WVol]
            ] : isApe ? [
                ["Max Price", tPrice],
                ["3m %", t3m],
                ["6m %", t6m],
                ["50ma", settings.ape_50ma ?? "20"],
                ["200ma", settings.ape_200ma ?? "15"],
                ["52w", settings.ape_52w ?? "10"],
                ["Mkt Cap", settings.ape_mcap ?? "1000"]
            ] : [
                ["Rev", wRev],
                ["Margin", wMargin],
                ["ROE", wRoe],
                ["PE", wPe],
                ["P/B", wPb],
                ["Div", wDiv]
            ];

            const selectedOnText = selectedParams
                .map(([p, v]) => `${p} ${v}`)
                .join(", ");

            const tableRows = visibleRows.map(r => {
                if (useTechTable) {
                    const inRisers = risersSet.has(r.symbol);
                    const inFallers = fallersSet.has(r.symbol);
                    let indicator = "";
                    if (inRisers && inFallers) indicator = " ⚫";
                    else if (inRisers) indicator = " 🟢";
                    else if (inFallers) indicator = " 🔴";

                    const exchCell = isMg3
                        ? `<td>${r.exch || ""}</td>`
                        : "";

                    const scoreAndActionCells = isMg3
                        ? `<td class="num">${fmt(r.mg3_score, 1)}</td>${renderActionCell(r.action)}`
                        : "";

                    return `
                        <tr>
                            <td>${r.symbol}${indicator}</td>
                            <td>${(r.name || "").substring(0, 28)}</td>
                            ${exchCell}
                            ${scoreAndActionCells}
                            <td class="num">${r.price != null ? formatNumber(r.price) : ""}</td>
                            <td class="num ${(r.change_pct || 0) >= 0 ? "positive" : "negative"}">${r.change_pct != null ? r.change_pct.toFixed(2) + "%" : ""}</td>
                            <td class="num">${fmt(r.ret_3m, 1)}</td>
                            <td class="num">${fmt(r.ret_6m, 1)}</td>
                            <td class="num">${fmt(r.pct_from_50ma, 1)}</td>
                            <td class="num">${fmt(r.pct_from_200ma, 1)}</td>
                            <td class="num">${fmt(r.dist_52w_high, 1)}</td>
                            <td class="num">${r.market_cap ? (r.market_cap / 1e9).toFixed(2) + "bn" : ""}</td>
                            <td><canvas class="spark composite-spark" width="120" height="32"
                                        data-prices="${JSON.stringify((r.prices || []).slice(-252))}"
                                        data-symbol="${r.symbol}"
                                        data-name="${(r.name || "").replace(/"/g, "&quot;")}"
                                        style="cursor:pointer;"></canvas></td>
                            <td style="text-align:center;"><input type="checkbox" data-symbol="${r.symbol}"></td>
                        </tr>`;
                }
                return `
                    <tr>
                        <td>${r.symbol}</td>
                        <td>${(r.name || "").substring(0, 28)}</td>
                        <td>${r.sector || ""}</td>
                        <td class="num">${r.rank ?? ""}</td>
                        <td class="num">${fmt(r.revenue_growth, 1)}</td>
                        <td class="num">${fmt(r.profit_margin, 1)}</td>
                        <td class="num">${fmt(r.roe, 1)}</td>
                        <td class="num">${fmt(r.pe_trailing, 1)}</td>
                        <td class="num">${fmt(r.price_to_book, 2)}</td>
                        <td class="num">${fmt(r.dividend_yield, 2)}</td>
                        <td class="num">${r.price != null ? formatNumber(r.price) : ""}</td>
                        <td class="num ${(r.change_pct || 0) >= 0 ? "positive" : "negative"}">${r.change_pct != null ? r.change_pct.toFixed(2) + "%" : ""}</td>
                        <td><canvas class="spark composite-spark" width="120" height="32"
                                    data-prices="${JSON.stringify((r.prices || []).slice(-252))}"
                                    data-symbol="${r.symbol}"
                                    data-name="${(r.name || "").replace(/"/g, "&quot;")}"
                                    style="cursor:pointer;"></canvas></td>
                        <td style="text-align:center;"><input type="checkbox" data-symbol="${r.symbol}"></td>
                    </tr>`;
            }).join("");

            const headerInputs = isApe ? `
                <th data-key="price" class="num">Price<br>
                    <input type="number" id="t-price" value="${tPrice}" step="10" style="width:60px; font-size:0.8rem;" title="Exclude stocks above this price"></th>
                <th data-key="change_pct" class="num">Day %</th>
                <th data-key="ret_3m" class="num">3 m%<br>
                    <input type="number" id="t-3m" value="${t3m}" step="1" style="width:48px; font-size:0.8rem;"></th>
                <th data-key="ret_6m" class="num">6 m%<br>
                    <input type="number" id="t-6m" value="${t6m}" step="1" style="width:48px; font-size:0.8rem;"></th>
                <th data-key="pct_from_50ma" class="num">50ma</th>
                <th data-key="pct_from_200ma" class="num">200ma</th>
                <th data-key="dist_52w_high" class="num">52w</th>
                <th data-key="market_cap" class="num">Mkt Cap</th>
            ` : isMg3 ? `
                <th data-key="mg3_score" class="num" title="Weights: 3m=${mg3WRoc3m}, Skip=${mg3WSkip}, MA=${mg3WMa}, ADX=${mg3WAdx}, Accel=${mg3WAccel}, 52w=${mg3W52w}, Vol=${mg3WVol}">3M Score</th>
                <th data-key="action" style="text-align:center;">Action</th>
                <th data-key="price" class="num">Price<br>
                    <input type="number" id="mg3-price" value="${mg3Price}" step="10" style="width:60px; font-size:0.8rem;" title="Exclude stocks above this price"></th>
                <th data-key="change_pct" class="num">Day %</th>
                <th data-key="ret_3m" class="num">3 m%<br>
                    <input type="number" id="mg3-3m" value="${mg3_3m}" step="1" style="width:48px; font-size:0.8rem;"></th>
                <th data-key="ret_6m" class="num">6 m%<br>
                    <input type="number" id="mg3-6m" value="${mg3_6m}" step="1" style="width:48px; font-size:0.8rem;"></th>
                <th data-key="pct_from_50ma" class="num">50ma</th>
                <th data-key="pct_from_200ma" class="num">200ma</th>
                <th data-key="dist_52w_high" class="num">52w</th>
                <th data-key="market_cap" class="num">Mkt Cap</th>
            ` : `
                <th class="num">Rev Growth<br><input type="number" id="w-rev" value="${wRev}" min="0" max="100" step="1" style="width:42px; font-size:0.8rem;"></th>
                <th class="num">Op Margin<br><input type="number" id="w-margin" value="${wMargin}" min="0" max="100" step="1" style="width:42px; font-size:0.8rem;"></th>
                <th class="num">ROE<br><input type="number" id="w-roe" value="${wRoe}" min="0" max="100" step="1" style="width:42px; font-size:0.8rem;"></th>
                <th class="num">PE<br><input type="number" id="w-pe" value="${wPe}" min="0" max="100" step="1" style="width:42px; font-size:0.8rem;"></th>
                <th class="num">P/B<br><input type="number" id="w-pb" value="${wPb}" min="0" max="100" step="1" style="width:42px; font-size:0.8rem;"></th>
                <th class="num">Div Yield<br><input type="number" id="w-div" value="${wDiv}" min="0" max="100" step="1" style="width:42px; font-size:0.8rem;"></th>
            `;

            const exchHeader = isMg3 ? `
                <th data-key="exch">Exch.<br>
                    <select id="exch-filter" class="mini-btn" style="font-size:0.78rem; padding:1px 4px;">
                        <option value="ALL" ${this.exchFilter === "ALL" ? "selected" : ""}>All</option>
                        <option value="100" ${this.exchFilter === "100" ? "selected" : ""}>100</option>
                        <option value="250" ${this.exchFilter === "250" ? "selected" : ""}>250</option>
                    </select>
                </th>` : "";

            container.innerHTML = `
                <div class="region-bar" style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                    <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap;">
                        <h3 style="margin:0;">Screener:</h3>
                        <select id="screener-select" class="mini-btn">
                            <option value="growth" ${this.screener === "growth" ? "selected" : ""}>Growth</option>
                            <option value="apestocks" ${this.screener === "apestocks" ? "selected" : ""}>ApeStocks</option>
                            <option value="3mgapes" ${this.screener === "3mgapes" ? "selected" : ""}>3MGApes</option>
                        </select>
                        <span id="selected-on" style="font-size:18px; color:#94a3b8;">Metrics: ${selectedOnText}</span>
                    </div>
                    <div style="display:flex; gap:8px;">
                        <button id="expand-btn" class="mini-btn">Expand</button>
                        <button id="add-to-tracker" class="mini-btn" style="background:#1e5c3a;">Track!</button>
                    </div>
                </div>
                <table class="data-table" id="screens-table">
                    <thead>
                        <tr>
                            <th data-key="symbol">Symbol</th>
                            <th data-key="name">Name</th>
                            ${exchHeader}
                            ${useTechTable ? "" : "<th>Sector</th><th class='num'>Rank</th>"}
                            ${useTechTable ? headerInputs : ""}
                            ${useTechTable ? "" : headerInputs + "<th class='num'>Price</th><th class='num'>Day %</th>"}
                            <th>Sparkline</th>
                            <th style="text-align:center;"><input type="checkbox" id="select-all" title="Select / deselect all"></th>
                        </tr>
                    </thead>
                    <tbody>
                        ${tableRows || `<tr><td colspan="16">No data.</td></tr>`}
                    </tbody>
                </table>
                <div id="spark-modal" class="modal-overlay">
                    <div class="modal-box" style="width:640px; max-width:95vw;">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                            <h3 id="spark-modal-title" style="margin:0;">Sparkline</h3>
                            <div style="display:flex; gap:6px;">
                                <button class="mini-btn period-btn active" data-years="1">1y</button>
                                <button class="mini-btn period-btn" data-years="5">5y</button>
                                <button class="mini-btn period-btn" data-years="10">10y</button>
                            </div>
                        </div>
                        <canvas id="spark-modal-canvas" width="600" height="220" style="width:100%; height:220px; background:#0d1b2a; border-radius:4px;"></canvas>
                        <div class="modal-actions">
                            <button class="mini-btn" id="spark-modal-close">Close</button>
                        </div>
                    </div>
                </div>
            `;

            const exchSelect = document.getElementById("exch-filter");
            if (exchSelect) {
                exchSelect.addEventListener("click", e => e.stopPropagation());
                exchSelect.addEventListener("change", e => {
                    this.exchFilter = e.target.value;
                    if (window.Tool9) window.Tool9.activeMg3Preset = this.exchFilter;
                    this.render(rows, settings);
                });
            }

            document.querySelectorAll("canvas.composite-spark").forEach(canvas => {
                try {
                    const prices = JSON.parse(canvas.dataset.prices || "[]");
                    this.drawSparkline(canvas, prices, null, this.screener, true);
                    canvas.addEventListener("click", () => {
                        const fullPrices = rows.find(x => x.symbol === canvas.dataset.symbol)?.prices || [];
                        this.openSparkModal(canvas.dataset.symbol, canvas.dataset.name, fullPrices);
                    });
                } catch (e) { console.warn(e); }
            });

            const modal = document.getElementById("spark-modal");
            document.getElementById("spark-modal-close")?.addEventListener("click", () => modal.classList.remove("active"));
            modal?.addEventListener("click", e => { if (e.target === modal) modal.classList.remove("active"); });

            if (window.makeTableSortable) makeTableSortable(document.getElementById("screens-table"));

            document.getElementById("select-all")?.addEventListener("change", e => {
                document.querySelectorAll("#screens-table tbody input[type=checkbox]").forEach(cb => cb.checked = e.target.checked);
            });

            let expanded = false;
            document.getElementById("expand-btn")?.addEventListener("click", () => {
                expanded = !expanded;
                document.getElementById("expand-btn").classList.toggle("active", expanded);
                this.toggleExpand(visibleRows, expanded);
            });

            document.getElementById("add-to-tracker")?.addEventListener("click", async () => {
                const checked = [...document.querySelectorAll("#screens-table tbody input[type=checkbox]:checked")];
                if (!checked.length) return;
                const notional = parseFloat(getSetting("notional", "500"));
                const stamp = parseFloat(getSetting("stampPct", "0.5"));
                let added = 0;
                for (const cb of checked) {
                    const sym = cb.dataset.symbol;
                    const row = visibleRows.find(r => r.symbol === sym);
                    if (!row || row.price == null) continue;
                    const res = await fetch("/holdings/open", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ symbol: sym, price: row.price, notional, stamp_pct: stamp })
                    });
                    if (res.ok || res.status === 409) added++;
                }
                alert(`Processed ${added} name(s)`);
            });

            document.getElementById("screener-select")?.addEventListener("change", e => {
                this.screener = e.target.value;
                if (this.screener !== "3mgapes") {
                    this.exchFilter = "ALL";
                }
                this.show();
            });

            const weightMap = isApe ? {
                "t-price": "ape_price",
                "t-3m": "ape_3m",
                "t-6m": "ape_6m"
            } : isMg3 ? {
                "mg3-price": "mg3_price",
                "mg3-3m": "mg3_3m",
                "mg3-6m": "mg3_6m"
            } : {
                "w-rev": "fund_rev",
                "w-margin": "fund_margin",
                "w-roe": "fund_roe",
                "w-pe": "fund_pe",
                "w-pb": "fund_pb",
                "w-div": "fund_div"
            };

            Object.keys(weightMap).forEach(id => {
                const el = document.getElementById(id);
                if (!el) return;
                el.addEventListener("click", e => e.stopPropagation());
                el.addEventListener("change", async () => {
                    const payload = {};
                    Object.entries(weightMap).forEach(([inputId, key]) => {
                        const input = document.getElementById(inputId);
                        if (input) payload[key] = input.value;
                    });
                    try {
                        await fetch("/settings/save", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify(payload)
                        });
                        window.AppSettings = { ...window.AppSettings, ...payload };
                        this.show();
                    } catch (e) { console.warn(e); }
                });
            });
        },

    toggleExpand(rows, expanded) {
        document.querySelectorAll(".detail-row").forEach(el => el.remove());
        if (!expanded) return;

        const checked = [...document.querySelectorAll("#screens-table tbody input[type=checkbox]:checked")];
        checked.forEach(cb => {
            const sym = cb.dataset.symbol;
            const row = rows.find(r => r.symbol === sym);
            if (!row) return;
            const tr = cb.closest("tr");

            const fmt = (v, dec = 1, suffix = "") =>
                v != null ? Number(v).toFixed(dec) + suffix : "—";

            const description = row.description || "No description available.";

            const detailRow = document.createElement("tr");
            detailRow.className = "detail-row";
            detailRow.innerHTML = `
                <td colspan="15" style="background:#000000; padding:0;">
                    <div style="display:flex; gap:0;">
                        <div style="flex:1; padding:10px 16px;">
                            <div style="display:flex; flex-wrap:wrap; gap:18px 28px; font-size:0.88rem; line-height:1.6; margin-bottom:8px;">
                                <span><strong style="color:#7fdbff;">TA</strong></span>
                                <span>3m <strong>${fmt(row.ret_3m, 1, "%")}</strong></span>
                                <span>6m <strong>${fmt(row.ret_6m, 1, "%")}</strong></span>
                                <span>vs 50MA <strong>${fmt(row.pct_from_50ma, 1, "%")}</strong></span>
                                <span>vs 200MA <strong>${fmt(row.pct_from_200ma, 1, "%")}</strong></span>
                                <span>Dist 52w <strong>${fmt(row.dist_52w_high, 1, "%")}</strong></span>
                                <span>Vol 20d <strong>${fmt(row.vol_20d, 1)}</strong></span>
                            </div>
                            <div style="display:flex; flex-wrap:wrap; gap:18px 28px; font-size:0.88rem; line-height:1.6;">
                                <span><strong style="color:#7fdbff;">Fund</strong></span>
                                <span>PE <strong>${fmt(row.pe_trailing, 1)}</strong></span>
                                <span>Fwd PE <strong>${fmt(row.pe_forward, 1)}</strong></span>
                                <span>P/B <strong>${fmt(row.price_to_book, 2)}</strong></span>
                                <span>Yield <strong>${fmt(row.dividend_yield, 2, "%")}</strong></span>
                                <span>ROE <strong>${fmt(row.roe, 1, "%")}</strong></span>
                                <span>Margin <strong>${fmt(row.profit_margin, 1, "%")}</strong></span>
                                <span>Rev Growth <strong>${fmt(row.revenue_growth, 1, "%")}</strong></span>
                            </div>
                        </div>
                        <div style="width:600px; border-left:1px solid #333; padding:10px 14px; font-size:0.85rem; line-height:1.5; background:#111;">
                            <strong style="color:#7fdbff;">Company Description:</strong><br>
                            ${description}
                        </div>
                    </div>
                </td>
            `;
            tr.after(detailRow);
        });
    },

    drawSparkline(canvas, visiblePrices, fullPrices = null, screener = "growth", mini = false) {
        if (!canvas || !visiblePrices || visiblePrices.length < 2) return;

        const ctx = canvas.getContext("2d");
        const w = canvas.width;
        const h = canvas.height;
        ctx.clearRect(0, 0, w, h);

        const prices = visiblePrices.map(Number);
        const full = (fullPrices && fullPrices.length) ? fullPrices.map(Number) : prices;

        const min = Math.min(...prices);
        const max = Math.max(...prices);
        const range = max - min || 1;
        const step = w / Math.max(prices.length - 1, 1);

        const toY = v => h - ((v - min) / range) * (h - 4) - 2;

        if (mini) {
            const ma3 = [];
            for (let i = 0; i < prices.length; i++) {
                if (i < 2) ma3.push(prices[i]);
                else ma3.push((prices[i] + prices[i - 1] + prices[i - 2]) / 3);
            }

            ctx.beginPath();
            ctx.strokeStyle = "#7fdbff";
            ctx.lineWidth = 1.8;
            ma3.forEach((v, i) => {
                const x = i * step;
                const y = toY(v);
                if (i === 0) ctx.moveTo(x, y);
                else ctx.lineTo(x, y);
            });
            ctx.stroke();
            return;
        }

        const calcMA = (series, period) => {
            const ma = [];
            for (let i = 0; i < series.length; i++) {
                if (i < period - 1) {
                    ma.push(null);
                } else {
                    let sum = 0;
                    for (let j = 0; j < period; j++) sum += series[i - j];
                    ma.push(sum / period);
                }
            }
            return ma;
        };

        const ma50Full = calcMA(full, 50);
        const ma200Full = calcMA(full, 200);
        const offset = full.length - prices.length;
        const ma50 = ma50Full.slice(offset);
        const ma200 = ma200Full.slice(offset);

        ctx.beginPath();
        ctx.strokeStyle = "#e74c3c";
        ctx.lineWidth = 1.5;
        prices.forEach((v, i) => {
            const x = i * step;
            const y = toY(v);
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        });
        ctx.stroke();

        ctx.beginPath();
        ctx.strokeStyle = "#3498db";
        ctx.lineWidth = 1.2;
        let started = false;
        ma50.forEach((v, i) => {
            if (v == null) return;
            const x = i * step;
            const y = toY(v);
            if (!started) { ctx.moveTo(x, y); started = true; }
            else ctx.lineTo(x, y);
        });
        ctx.stroke();

        ctx.beginPath();
        ctx.strokeStyle = "#f1c40f";
        ctx.lineWidth = 1.2;
        started = false;
        ma200.forEach((v, i) => {
            if (v == null) return;
            const x = i * step;
            const y = toY(v);
            if (!started) { ctx.moveTo(x, y); started = true; }
            else ctx.lineTo(x, y);
        });
        ctx.stroke();

        if (screener === "growth" && prices.length >= 20) {
            const n = prices.length;
            let sumX = 0, sumY = 0, sumXY = 0, sumXX = 0;
            for (let i = 0; i < n; i++) {
                sumX += i;
                sumY += prices[i];
                sumXY += i * prices[i];
                sumXX += i * i;
            }
            const slope = (n * sumXY - sumX * sumY) / (n * sumXX - sumX * sumX);
            const intercept = (sumY - slope * sumX) / n;

            if (slope > 0) {
                ctx.beginPath();
                ctx.strokeStyle = "#ffffff";
                ctx.lineWidth = 1;
                ctx.setLineDash([4, 3]);
                for (let i = 0; i < n; i++) {
                    const y = toY(intercept + slope * i);
                    const x = i * step;
                    if (i === 0) ctx.moveTo(x, y);
                    else ctx.lineTo(x, y);
                }
                ctx.stroke();
                ctx.setLineDash([]);
            }
        }
    },

    openSparkModal(symbol, name, fullPrices) {
        const modal = document.getElementById("spark-modal");
        const title = document.getElementById("spark-modal-title");
        const canvas = document.getElementById("spark-modal-canvas");
        title.textContent = `${symbol} — ${name}`;
        modal.classList.add("active");

        const draw = (years) => {
            let visible;
            if (years === 10) visible = fullPrices;
            else if (years === 5) visible = fullPrices.slice(-1260);
            else visible = fullPrices.slice(-252);

            const ctx = canvas.getContext("2d");
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            this.drawSparkline(canvas, visible.length ? visible : [1, 1], fullPrices, this.screener, false);
        };

        draw(1);
        document.querySelectorAll(".period-btn").forEach(btn => {
            btn.classList.toggle("active", btn.dataset.years === "1");
            btn.onclick = () => {
                document.querySelectorAll(".period-btn").forEach(b => b.classList.remove("active"));
                btn.classList.add("active");
                draw(parseInt(btn.dataset.years, 10));
            };
        });
    }
};

// Place this right after `window.Tool12 = { ... };` in tool12.js
document.addEventListener("click", async (e) => {
    const lockBtn = e.target.closest("#toggle-flash-lock");
    if (!lockBtn || !window.Tool12) return;

    e.preventDefault();
    const nextLocked = !window.Tool12.flashLocked;
    lockBtn.disabled = true;

    try {
        const res = await fetch("/screens/3mgapes/lock", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ locked: nextLocked })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const out = await res.json();
        window.Tool12.flashLocked = Boolean(out.flash_locked);
        await window.Tool12.show();
    } catch (err) {
        console.error("Failed to toggle flash lock:", err);
    } finally {
        lockBtn.disabled = false;
    }
});