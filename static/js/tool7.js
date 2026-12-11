// static/js/tool7.js
window.Tool7 = {
    lastValues: {},
    isRefreshing: false,

    setStatus(msg) {
        const el = document.getElementById("wl-status-msg");
        if (el) el.textContent = msg;
    },

    async show() {
        await this.loadMarketIndicators();
        await this.render();
    },

    async loadMarketIndicators() {
        window.AppState = window.AppState || {};
        try {
            const res = await fetch("/tool/8", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    risers_index: window.AppState.currentRisersIndex || "ALL",
                    fallers_index: window.AppState.currentFallersIndex || "ALL",
                    limit: parseInt(getSetting("listLimit", "25"), 10)
                })
            });
            if (res.ok) {
                const data = await res.json();
                const r8 = data.result || {};
                window.AppState.rawRisers = (r8.risers || []).slice();
                window.AppState.rawFallers = (r8.fallers || []).slice();
            }
        } catch (_) {}
    },

    getRfIndicator(symbol) {
        const risersSet = new Set((window.AppState?.rawRisers || []).map(r => r.symbol));
        const fallersSet = new Set((window.AppState?.rawFallers || []).map(r => r.symbol));
        const inR = risersSet.has(symbol);
        const inF = fallersSet.has(symbol);
        if (inR && inF) return " ⚫";
        if (inR) return " 🟢";
        if (inF) return " 🔴";
        return "";
    },

    renderSparkline(values) {
        if (!Array.isArray(values) || values.length < 2) {
            return `<span style="color:#64748b;">—</span>`;
        }
        const width = 92;
        const height = 24;
        const pad = 2;
        const minV = Math.min(...values);
        const maxV = Math.max(...values);
        const span = maxV - minV || 1;
        const isUp = values[values.length - 1] >= values[0];
        const stroke = isUp ? "#22c55e" : "#ef4444";

        const pts = values.map((v, idx) => {
            const x = pad + (idx / (values.length - 1)) * (width - pad * 2);
            const y = height - pad - ((v - minV) / span) * (height - pad * 2);
            return `${x.toFixed(1)},${y.toFixed(1)}`;
        }).join(" ");

        const title = `1M: ${values[0].toFixed(2)} → ${values[values.length - 1].toFixed(2)} (click for 1Y + 20/200 MA)`;
        return `
            <svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" title="${title}" style="display:block; cursor:pointer;">
                <polyline fill="none" stroke="${stroke}" stroke-width="1.75" points="${pts}" />
            </svg>
        `;
    },

    calcMA(series, period) {
        const out = [];
        for (let i = 0; i < series.length; i++) {
            if (i < period - 1) {
                out.push(null);
            } else {
                let sum = 0;
                for (let j = 0; j < period; j++) sum += series[i - j];
                out.push(sum / period);
            }
        }
        return out;
    },

    drawModal1YChart(canvas, fullHistory, years = 1) {
        if (!canvas) return;
        const ctx = canvas.getContext("2d");
        const w = canvas.width;
        const h = canvas.height;
        ctx.clearRect(0, 0, w, h);

        const full = (Array.isArray(fullHistory) && fullHistory.length >= 2)
            ? fullHistory.map(Number)
            : [1, 1];
        const sliceCount = years === 10 ? full.length : (years === 5 ? 1260 : 252);
        const visible = full.slice(-sliceCount);
        const offset = Math.max(0, full.length - visible.length);

        const ma20Full = this.calcMA(full, 20);
        const ma200Full = this.calcMA(full, 200);
        const ma20 = ma20Full.slice(offset);
        const ma200 = ma200Full.slice(offset);

        const allVals = [...visible];
        ma20.forEach(v => { if (v != null && Number.isFinite(v)) allVals.push(v); });
        ma200.forEach(v => { if (v != null && Number.isFinite(v)) allVals.push(v); });

        const minV = Math.min(...allVals);
        const maxV = Math.max(...allVals);
        const span = maxV - minV || 1;
        const padX = 12;
        const padY = 14;
        const stepX = (w - padX * 2) / Math.max(visible.length - 1, 1);
        const toY = v => h - padY - ((v - minV) / span) * (h - padY * 2);

        const drawLine = (arr, color, width = 1.6) => {
            ctx.beginPath();
            ctx.strokeStyle = color;
            ctx.lineWidth = width;
            let started = false;
            arr.forEach((v, i) => {
                if (v == null || !Number.isFinite(v)) return;
                const x = padX + i * stepX;
                const y = toY(v);
                if (!started) { ctx.moveTo(x, y); started = true; }
                else ctx.lineTo(x, y);
            });
            ctx.stroke();
        };

        drawLine(visible, "#e2e8f0", 1.8);
        drawLine(ma20, "#38bdf8", 1.5);
        drawLine(ma200, "#facc15", 1.6);
    },

    async openSparklineModal(item) {
        let modal = document.getElementById("wl-spark-modal");
        if (!modal) {
            modal = document.createElement("div");
            modal.id = "wl-spark-modal";
            modal.className = "modal-overlay";
            modal.innerHTML = `
                <div class="modal-box" style="width:680px; max-width:95vw;">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:8px;">
                        <div>
                            <h3 id="wl-spark-title" style="margin:0;">Chart</h3>
                            <div style="font-size:0.8rem; color:#94a3b8; margin-top:2px;">
                                <span style="color:#e2e8f0;">— Price</span> &nbsp;
                                <span style="color:#38bdf8;">— 20 MA</span> &nbsp;
                                <span style="color:#facc15;">— 200 MA</span>
                            </div>
                        </div>
                        <div style="display:flex; gap:6px;">
                            <button class="mini-btn wl-period-btn active" data-years="1">1y</button>
                            <button class="mini-btn wl-period-btn" data-years="5">5y</button>
                            <button class="mini-btn wl-period-btn" data-years="10">10y</button>
                        </div>
                    </div>
                    <canvas id="wl-spark-canvas" width="640" height="240" style="width:100%; height:240px; background:#0d1b2a; border-radius:4px;"></canvas>
                    <div class="modal-actions">
                        <button class="mini-btn" id="wl-spark-close">Close</button>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);
            document.getElementById("wl-spark-close").onclick = () => modal.classList.remove("active");
            modal.addEventListener("click", e => { if (e.target === modal) modal.classList.remove("active"); });
        }

        document.getElementById("wl-spark-title").textContent = `${item.symbol} — ${item.name || item.symbol}`;
        modal.classList.add("active");

        let historySeries = Array.isArray(item.sparkline) ? item.sparkline : [];
        try {
            const hRes = await fetch(`/watchlists/history/${encodeURIComponent(item.symbol)}`);
            if (hRes.ok) {
                const hData = await hRes.json();
                if (Array.isArray(hData.prices) && hData.prices.length >= 2) {
                    historySeries = hData.prices;
                }
            }
        } catch (_) {}

        const canvas = document.getElementById("wl-spark-canvas");
        this.drawModal1YChart(canvas, historySeries, 1);

        modal.querySelectorAll(".wl-period-btn").forEach(btn => {
            btn.classList.toggle("active", btn.dataset.years === "1");
            btn.onclick = () => {
                modal.querySelectorAll(".wl-period-btn").forEach(b => b.classList.remove("active"));
                btn.classList.add("active");
                this.drawModal1YChart(canvas, historySeries, parseInt(btn.dataset.years, 10));
            };
        });
    },

    fmtPct(val, digits = 1) {
        if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
        const num = Number(val);
        const cls = num > 0 ? "positive" : (num < 0 ? "negative" : "");
        const sign = num > 0 ? "+" : "";
        return `<span class="${cls}">${sign}${num.toFixed(digits)}%</span>`;
    },

    fmtMoney(val, digits = 2, signed = false) {
        if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
        const num = Number(val);
        const cls = num > 0 ? "positive" : (num < 0 ? "negative" : "");
        const sign = signed && num > 0 ? "+" : "";
        return `<span class="${cls}">${sign}£${num.toFixed(digits)}</span>`;
    },

    fmtPositions(item) {
        if (!item.in_portfolio || !item.qty || Number(item.qty) <= 0) {
            return `<span style="color:#64748b;">No</span>`;
        }
        const qtyNum = Number(item.qty);
        const qtyStr = Number.isInteger(qtyNum) ? String(qtyNum) : qtyNum.toFixed(2);
        const avgStr = item.avg_cost != null ? `£${Number(item.avg_cost).toFixed(2)}` : "—";
        return `<span class="positive">${qtyStr} @ ${avgStr}</span>`;
    },

    applyFlashIfChanged(cell, key, newVal, formatterHtml) {
        if (!cell || newVal === null || newVal === undefined || Number.isNaN(Number(newVal))) return;
        const num = Number(newVal);
        const prev = this.lastValues[key];
        if (formatterHtml) {
            cell.innerHTML = formatterHtml(num);
        } else {
            cell.textContent = num.toFixed(2);
        }
        if (prev !== undefined && prev !== num && typeof triggerFlash === "function") {
            triggerFlash(cell, num > prev);
        }
        this.lastValues[key] = num;
    },

    fmtBhsarBadge(signal, reason = "") {
        const sig = String(signal || "—").trim().toUpperCase();
        const styles = {
            BUY:        "background:rgba(34,197,94,0.18); color:#4ade80; border:1px solid rgba(34,197,94,0.45);",
            ACC:        "background:rgba(56,189,248,0.18); color:#38bdf8; border:1px solid rgba(56,189,248,0.45);",
            HOLD:       "background:rgba(148,163,184,0.15); color:#cbd5e1; border:1px solid rgba(148,163,184,0.35);",
            SELL:       "background:rgba(248,113,113,0.18); color:#f87171; border:1px solid rgba(248,113,113,0.45);",
        };
        if (!styles[sig]) {
            return `<span style="color:#64748b;" title="${(reason || "").replace(/"/g, "&quot;")}">—</span>`;
        }
        const safeTitle = (reason || sig).replace(/"/g, "&quot;");
        return `<span title="${safeTitle}" style="display:inline-block; padding:2px 7px; border-radius:4px; font-size:0.78rem; font-weight:600; ${styles[sig]}">${sig}</span>`;
    },

    async render(statusMsg = "") {
        const container = document.getElementById("results");
        if (!container) return;

        const res = await fetch("/watchlists");
        const data = res.ok ? await res.json() : { items: [] };
        const items = data.items || [];
        const itemMap = Object.fromEntries(items.map(it => [it.symbol, it]));

        container.innerHTML = `
            <div style="padding:16px;">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:12px;">
                    <div>
                        <h2 style="margin:0;">Watchlists (eToro Sync)</h2>
                        <p style="margin:4px 0 0; color:#94a3b8; font-size:0.9rem;">
                            Mirrors eToro watchlist constituents • 1-item round-robin refresh every 30s • 🟢 Risers / 🔴 Fallers / ⚫ Both.
                            <span id="wl-status-msg" style="color:#38bdf8; margin-left:8px;">${statusMsg}</span>
                        </p>
                    </div>
                    <div style="display:flex; gap:8px;">
                        <button id="btn-sync-apes" class="mini-btn btn-buy">Sync 'apes' Watchlist</button>
                        <button id="btn-step-refresh" class="mini-btn">Step Refresh (1)</button>
                        <button id="btn-reload-wl" class="mini-btn">Reload</button>
                    </div>
                </div>

                <table class="data-table" id="watchlist-table">
                    <thead>
                        <tr>
                            <th data-key="symbol">Symbol</th>
                            <th data-key="name">Name</th>
                            <th data-key="qty">Positions</th>
                            <th data-key="cost_gbp">Cost</th>
                            <th data-key="value_gbp">Value</th>
                            <th data-key="pnl_gbp">P/L</th>
                            <th data-key="bhsar_score">Score</th>
                            <th data-key="bhsar_signal">BHSAR</th>
                            <th data-key="last_price">Price</th>
                            <th data-key="day_change_pct">Day %</th>
                            <th data-key="ret_3m">3m %</th>
                            <th data-key="ret_6m">6m %</th>
                            <th data-key="pct_from_50ma">50MA %</th>
                            <th data-key="pct_from_200ma">200MA %</th>
                            <th>Sparkline (1M)</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${items.length ? items.map(it => {
                            const dot = this.getRfIndicator(it.symbol);
                            const pCls = it.last_price > 0 ? "positive" : (it.last_price < 0 ? "negative" : "");
                            return `
                            <tr data-symbol="${it.symbol}">
                                <td><strong>${it.symbol}${dot}</strong></td>
                                <td title="${it.name || ""}">${(it.name || "").substring(0, 28)}</td>
                                <td>${this.fmtPositions(it)}</td>
                                <td class="live-cost" data-symbol="${it.symbol}">${this.fmtMoney(it.cost_gbp, 2, false)}</td>
                                <td class="live-value" data-symbol="${it.symbol}">${this.fmtMoney(it.value_gbp, 2, false)}</td>
                                <td class="live-pnl" data-symbol="${it.symbol}">${this.fmtMoney(it.pnl_gbp, 2, true)}</td>
                                <td class="live-score" data-symbol="${it.symbol}" title="${(it.bhsar_reason || "").replace(/"/g, "&quot;")}">${it.bhsar_score != null ? Number(it.bhsar_score).toFixed(0) : "—"}</td>
                                <td class="live-signal" data-symbol="${it.symbol}">${this.fmtBhsarBadge(it.bhsar_signal, it.bhsar_reason)}</td>
                                <td class="live-price ${pCls}" data-symbol="${it.symbol}">${it.last_price != null ? Number(it.last_price).toFixed(2) : "—"}</td>
                                <td class="live-day" data-symbol="${it.symbol}">${this.fmtPct(it.day_change_pct, 2)}</td>
                                <td>${this.fmtPct(it.ret_3m, 1)}</td>
                                <td>${this.fmtPct(it.ret_6m, 1)}</td>
                                <td>${this.fmtPct(it.pct_from_50ma, 1)}</td>
                                <td>${this.fmtPct(it.pct_from_200ma, 1)}</td>
                                <td class="live-spark" data-symbol="${it.symbol}">${this.renderSparkline(it.sparkline)}</td>
                            </tr>`;
                        }).join("") : `
                            <tr>
                                <td colspan="15" style="text-align:center; color:#94a3b8; padding:20px;">
                                    No watchlist rows yet. Click <strong>Sync 'apes' Watchlist</strong> to pull from eToro.
                                </td>
                            </tr>
                        `}
                    </tbody>
                </table>
            </div>
        `;

        items.forEach(it => {
            if (it.last_price != null) this.lastValues[`${it.symbol}:price`] = Number(it.last_price);
            if (it.day_change_pct != null) this.lastValues[`${it.symbol}:day`] = Number(it.day_change_pct);
            if (it.value_gbp != null) this.lastValues[`${it.symbol}:val`] = Number(it.value_gbp);
            if (it.pnl_gbp != null) this.lastValues[`${it.symbol}:pnl`] = Number(it.pnl_gbp);
        });

        document.querySelectorAll("#watchlist-table .live-spark").forEach(cell => {
            cell.addEventListener("click", () => {
                const sym = cell.dataset.symbol;
                if (itemMap[sym]) this.openSparklineModal(itemMap[sym]);
            });
        });

        if (window.makeTableSortable) {
            makeTableSortable(document.getElementById("watchlist-table"));
        }

        document.getElementById("btn-sync-apes").onclick = async () => {
            const btn = document.getElementById("btn-sync-apes");
            btn.disabled = true;
            btn.textContent = "Syncing...";
            try {
                const r = await fetch("/watchlists/sync?name=apes", { method: "POST" });
                const out = await r.json();
                if (!r.ok || !out.ok) {
                    await this.render(`Sync failed: ${out.error || r.statusText}`);
                } else {
                    await this.render(`Synced '${out.watchlist_name}' (${out.count} items).`);
                }
            } catch (err) {
                await this.render(`Sync error: ${err.message}`);
            }
        };

        document.getElementById("btn-step-refresh").onclick = () => this.refreshPrices();
        document.getElementById("btn-reload-wl").onclick = () => this.render("Reloaded from DB.");
    },

    async refreshPrices(options = {}) {
        const { requireOpenMarket = false } = options;
        if (this.isRefreshing) return;
        if (requireOpenMarket && typeof window.isAnyTrackedMarketOpen === "function" && !window.isAnyTrackedMarketOpen()) {
            this.setStatus("Auto-refresh paused (markets closed)");
            return;
        }

        this.isRefreshing = true;
        try {
            const res = await fetch("/watchlists/refresh-next", { method: "POST" });
            if (!res.ok) return;
            const out = await res.json();
            if (!out.ok || !out.symbol) return;

            const sym = out.symbol;
            const priceCell = document.querySelector(`.live-price[data-symbol="${sym}"]`);
            const dayCell = document.querySelector(`.live-day[data-symbol="${sym}"]`);
            const valCell = document.querySelector(`.live-value[data-symbol="${sym}"]`);
            const pnlCell = document.querySelector(`.live-pnl[data-symbol="${sym}"]`);
            const sparkCell = document.querySelector(`.live-spark[data-symbol="${sym}"]`);

            this.applyFlashIfChanged(priceCell, `${sym}:price`, out.last_price, n => n.toFixed(2));
            this.applyFlashIfChanged(dayCell, `${sym}:day`, out.day_change_pct, n => this.fmtPct(n, 2));

            const wlRes = await fetch("/watchlists");
            if (wlRes.ok) {
                const wlData = await wlRes.json();
                const rowItem = (wlData.items || []).find(x => x.symbol === sym);
                if (rowItem) {
                    this.applyFlashIfChanged(valCell, `${sym}:val`, rowItem.value_gbp, n => this.fmtMoney(n, 2, false));
                    this.applyFlashIfChanged(pnlCell, `${sym}:pnl`, rowItem.pnl_gbp, n => this.fmtMoney(n, 2, true));
                }
            }

            if (sparkCell && Array.isArray(out.sparkline) && out.sparkline.length >= 2) {
                sparkCell.innerHTML = this.renderSparkline(out.sparkline);
            }

            const tStr = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
            const mktLabel = typeof window.getSymbolMarket === "function" ? ` [${window.getSymbolMarket(sym)}]` : "";
            this.setStatus(`Updated ${sym}${mktLabel} (${tStr})`);
        } catch (_) {
        } finally {
            this.isRefreshing = false;
        }
    }
};