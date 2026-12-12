// static/js/dashboard.js
// Dashboard overview, editable notes, pre-buy checklist, tool summary cards,
// and live auto-refreshing database schema inspector.

window.Dashboard = {
    async show() {
        const container = document.getElementById("results");
        container.innerHTML = `<div style="padding:8px; color:#aaa;">Loading dashboard…</div>`;

        if (!Object.keys(window.AppSettings || {}).length && window.loadAppSettings) {
            await window.loadAppSettings();
        }

        // Fetch system status and open holdings summary in parallel
        const [status, holdings] = await Promise.all([
            fetch("/status").then(r => r.json()).catch(() => ({})),
            fetch("/holdings/list").then(r => r.json()).catch(() => ({ holdings: [] }))
        ]);

        const openHoldings = (holdings.holdings || []).filter(h => h.status === "open");
        const openCount = openHoldings.length;
        let totalPnl = 0;
        openHoldings.forEach(h => {
            const marks = h.marks || [];
            const live = marks.length ? marks[marks.length - 1] : null;
            if (live && live.pnl_net != null) totalPnl += live.pnl_net;
        });

        const lastBg = status.last_background_update
            ? this.formatDate(status.last_background_update)
            : "—";
        const metricsUpdated = status.screener_metrics_updated
            ? this.formatDate(status.screener_metrics_updated)
            : "—";
        const dailyClosesLast = status.daily_closes_last || "—";
        const constituents = status.constituents || "—";

        // Load persisted scratchpad notes
        const savedNotes = getSetting("dashboard_notes", "");

        container.innerHTML = `
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(340px, 1fr)); gap:16px; padding:8px;">

                <!-- Overview -->
                <div class="card">
                    <h3>Ape-Stock Overview</h3>
                    <p>ape-stock is a personal decision-support tool for discretionary trading. It does not place trades or promise predictions.</p>
                    <p>Its job is to shrink a noisy universe into a short, ranked list of higher-quality candidates and give you a clean place to research, track, and monitor positions.</p><br>
                    <p><strong>Core workflow</strong></p>
                    <p>Risers / Fallers (Tool 8) → Screeners (Tool 12) → Watchlists &amp; BHSAR (Tool 7) → Grok-It! research (Tool 11) → Holdings Tracker (Tool 3) → Portfolio (Tool 5).</p><br>
                </div>

                <!-- Notes -->
                <div class="card" id="notes-card">
                    <h3>Notes</h3>
                    <h3><a href="/rules" target="_blank" rel="noopener">3MGApesAct Action Rules</a></h3>
                    <div id="notes-display" style="white-space:pre-wrap; min-height:80px; font-size:0.9rem; line-height:1.45;">${this.escapeHtml(savedNotes) || "<span style='color:#666;'>No notes yet.</span>"}</div>
                    <textarea id="notes-edit" style="display:none; width:100%; min-height:120px; background:#0d1b2a; color:white; border:1px solid rgba(255,255,255,0.15); border-radius:4px; padding:8px; font-family:inherit; font-size:0.9rem; resize:vertical;">${savedNotes}</textarea>
                    <div style="text-align:right; margin-top:8px;">
                        <button id="notes-toggle" class="mini-btn" style="background:#1e5c3a;">Edit</button>
                    </div>
                </div>

                <!-- Buy Checklist -->
                <div class="card">
                    <h3>Buy Check List</h3>
                    <div class="section" style="font-size:0.88rem; line-height:1.5;">
                        <strong>1. Screener &amp; BHSAR confirmation</strong><br>
                        □ Top tier of screener or BHSAR BUY / ACCUMULATE<br>
                        □ Still meets core technical conditions<br>
                        □ Note rank / score &amp; date<br><br>

                        <strong>2. Fundamental &amp; Grok-It! sense-check</strong><br>
                        □ PE / P/B not extreme<br>
                        □ Not a persistent loss-maker<br>
                        □ Adequate size &amp; liquidity<br><br>

                        <strong>3. News &amp; events (7–14 days)</strong><br>
                        □ No fresh profit warning / negative RNS<br>
                        □ No imminent earnings or ex-div surprise<br>
                        □ Sector news not contradictory<br><br>

                        <strong>4. Portfolio fit</strong><br>
                        □ Cash available<br>
                        □ Position size within limits<br>
                        □ Not over-exposed to sector<br><br>

                        <strong>5. Trade plan</strong><br>
                        □ Entry zone clear<br>
                        □ Invalidation level defined<br>
                        □ Rough target or review point<br><br>

                        <strong>6. Final go / no-go</strong><br>
                        □ Can explain why it is on the list<br>
                        □ Comfortable if it moves against me<br>
                        □ All boxes ticked (or consciously waived)
                    </div>
                </div>

                <!-- Tool 8 -->
                <div class="card">
                    <h3>Tool 8 — Risers / Fallers</h3>
                    <div class="section"><strong>Description</strong><br>
                    Surfaces the day’s biggest risers and fallers across the FTSE universe, with a simple Hit score and watchlist/screener indicators.</div>
                    <div class="section"><strong>Data</strong><br>
                    Risers: <span id="dash-risers">—</span><br>
                    Fallers: <span id="dash-fallers">—</span></div>
                </div>

                <!-- Tool 7 -->
                <div class="card">
                    <h3>Tool 7 — Watchlists (eToro Sync)</h3>
                    <div class="section"><strong>Description</strong><br>
                    Mirrors eToro watchlist constituents, step-refreshes prices during UK &amp; US market hours, and computes 0–100 BHSAR scores and entry/add/exit signals.</div>
                </div>

                <!-- Tool 3 -->
                <div class="card">
                    <h3>Tool 3 — Holdings Tracker</h3>
                    <div class="section"><strong>Description</strong><br>
                    Tracks simulated or paper positions with entry price, live marks, 14-day progression, and 5-min / daily sparkline charts.</div>
                    <div class="section"><strong>Data</strong><br>
                    Open holdings: ${openCount}<br>
                    Open P&amp;L (net): £${totalPnl.toFixed(2)}</div>
                </div>

                <!-- Tool 2 -->
                <div class="card">
                    <h3>Tool 2 — Ad-Hoc Scripts</h3>
                    <div class="section"><strong>Description</strong><br>
                    Run Python analysis and maintenance scripts (metrics updates, back-tests, grid searches) while pausing background polling.</div>
                </div>

                <!-- Spare Tool Slots (Retired Tools 4 & 6) -->
                <div class="card">
                    <h3>Tool 4 — Spare</h3>
                    <div class="section">Free to use if you can think of anything! 🤔</div>
                </div>
                <div class="card">
                    <h3>Tool 6 — Spare</h3>
                    <div class="section">Free to use if you can think of anything! 🤔</div>
                </div>

                <!-- General -->
                <div class="card">
                    <h3>General</h3>
                    <div class="section">
                    Last background update: ${lastBg}<br>
                    Constituents: ${constituents}<br>
                    Screener metrics updated: ${metricsUpdated}<br>
                    Daily closes last date: ${dailyClosesLast}
                    </div>
                </div>

                <!-- Database Schema (wide + live) -->
                <div class="card" id="schema-card" style="grid-column:1 / -1;">
                    <h3>Database Schema <span id="schema-meta" style="font-size:0.8rem; color:#7fdbff; font-weight:normal;"></span></h3>
                    <div class="section" id="schema-content" style="font-size:0.82rem; line-height:1.35;">
                        Loading…
                    </div>
                </div>

                <!-- Tech Stack -->
                <div class="card">
                    <h3>Tech Stack</h3>
                    <div class="section">
                    Python 3 + Flask<br>
                    SQLite (WAL)<br>
                    yfinance &amp; eToro API<br>
                    xAI Grok-It!<br>
                    Vanilla JS + CSS<br>
                    UK &amp; US timezone aware<br>
                    <br>
                    <a href="https://github.com/dev-learner/ape-stock" target="_blank" rel="noopener" style="color:#7fdbff;">GitHub repo</a>
                    </div>
                </div>

                <!-- Open Items -->
                <div class="card" style="grid-column:1 / -1;">
                    <h3>Open Items</h3>
                    <div class="section">
                        <ul>
                            <li>News / RNS presence or negative-keyword flag on screener and risers/fallers</li>
                            <li>Integrate or link reputable FTSE market analysis &amp; commentary (Sharecast daily roundups + AJ Bell market commentary)</li>
                            <li>Simple alerts for open positions (price drop, rank drop, MA loss)</li>
                            <li>Walk-forward version of the persistence ranking for more realistic testing</li>
                        </ul>
                    </div>
                </div>
            </div>
        `;

        // Initial schema load
        this.refreshSchema();

        // Notes Edit / Save toggle
        const notesToggle = document.getElementById("notes-toggle");
        const notesDisplay = document.getElementById("notes-display");
        const notesEdit = document.getElementById("notes-edit");
        if (notesToggle && notesDisplay && notesEdit) {
            notesToggle.addEventListener("click", async () => {
                const editing = notesEdit.style.display !== "none";
                if (editing) {
                    const val = notesEdit.value;
                    window.AppSettings.dashboard_notes = val;
                    notesDisplay.innerHTML = this.escapeHtml(val) || "<span style='color:#666;'>No notes yet.</span>";
                    notesEdit.style.display = "none";
                    notesDisplay.style.display = "";
                    notesToggle.textContent = "Edit";
                    try {
                        await fetch("/settings/save", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ dashboard_notes: val })
                        });
                    } catch (e) {
                        console.warn("Failed to save notes:", e);
                    }
                } else {
                    notesDisplay.style.display = "none";
                    notesEdit.style.display = "";
                    notesToggle.textContent = "Save";
                    notesEdit.focus();
                }
            });
        }

        // Populate risers/fallers counts if returned by /status
        if (status.risers != null) {
            const el = document.getElementById("dash-risers");
            if (el) el.textContent = status.risers;
        }
        if (status.fallers != null) {
            const el = document.getElementById("dash-fallers");
            if (el) el.textContent = status.fallers;
        }
    },

    /**
     * Fetch `/schema` and render table row counts, column types, and latest values,
     * flashing individual cells when a value changes between auto-refresh ticks.
     */
    async refreshSchema() {
        const el = document.getElementById("schema-content");
        const meta = document.getElementById("schema-meta");
        if (!el) return;

        try {
            const schemaRes = await fetch("/schema");
            if (!schemaRes.ok) {
                throw new Error(`HTTP ${schemaRes.status}`);
            }
            const schema = await schemaRes.json();

            if (meta && schema.db_size_mb != null) {
                meta.textContent = `(${schema.db_size_mb} MB)`;
            }

            if (!this._prevLatest) this._prevLatest = {};

            let newHtml = "No tables found";
            const changedCells = [];

            if (schema.tables && Array.isArray(schema.tables) && schema.tables.length) {
                newHtml = schema.tables.map(t => {
                    const latest = t.latest || {};
                    const tableKey = t.table;
                    if (!this._prevLatest[tableKey]) this._prevLatest[tableKey] = {};

                    const cols = (t.columns || []).map(c => {
                        let val = latest[c.name];
                        const rawVal = val;
                        if (val == null) val = "—";
                        else if (typeof val === "number") val = val.toLocaleString();
                        else val = String(val).length > 60 ? String(val).slice(0, 57) + "…" : String(val);

                        const prev = this._prevLatest[tableKey][c.name];
                        const changed = prev !== undefined && String(prev) !== String(rawVal);
                        if (changed) {
                            changedCells.push(`${tableKey}::${c.name}`);
                        }
                        this._prevLatest[tableKey][c.name] = rawVal;

                        const cellId = `latest-${tableKey}-${c.name}`.replace(/[^a-zA-Z0-9_-]/g, "_");
                        return `
                            <tr>
                                <td style="padding:3px 12px 3px 0; color:#e0e0e0; white-space:nowrap; border-bottom:1px solid rgba(255,255,255,0.04);">${c.name || ""}</td>
                                <td style="padding:3px 12px 3px 0; color:#aaa; white-space:nowrap; border-bottom:1px solid rgba(255,255,255,0.04);">${c.type || "—"}</td>
                                <td id="${cellId}" style="padding:3px 0; color:#7fdbff; white-space:nowrap; border-bottom:1px solid rgba(255,255,255,0.04);">${this.escapeHtml(val)}</td>
                            </tr>
                        `;
                    }).join("");

                    return `
                        <div style="margin-bottom:14px; background:#0d1b2a; border:1px solid rgba(127,219,255,0.2); border-radius:6px; overflow:hidden;">
                            <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 14px; background:rgba(127,219,255,0.08); border-bottom:1px solid rgba(127,219,255,0.15);">
                                <strong style="color:#7fdbff; font-size:0.95rem;">${t.table || ""}</strong>
                                <span style="color:#aaa; font-size:0.8rem;">${(t.rows || 0).toLocaleString()} rows</span>
                            </div>
                            <div style="padding:8px 14px 10px; overflow-x:auto;">
                                <table style="width:100%; border-collapse:collapse; font-size:0.82rem;">
                                    <thead>
                                        <tr>
                                            <th style="text-align:left; padding:4px 12px 4px 0; color:#7fdbff; width:200px; white-space:nowrap;">Column</th>
                                            <th style="text-align:left; padding:4px 12px 4px 0; color:#7fdbff; width:100px; white-space:nowrap;">Type</th>
                                            <th style="text-align:left; padding:4px 0; color:#7fdbff; white-space:nowrap;">Latest</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        ${cols}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    `;
                }).join("");
            }

            el.innerHTML = newHtml;

            changedCells.forEach(key => {
                const [table, col] = key.split("::");
                const cellId = `latest-${table}-${col}`.replace(/[^a-zA-Z0-9_-]/g, "_");
                const cell = document.getElementById(cellId);
                if (cell) this.flashCell(cell);
            });

        } catch (e) {
            console.error("Schema refresh failed:", e);
            el.textContent = "Schema unavailable";
            if (meta) meta.textContent = "";
        }
    },

    /**
     * Briefly pulse a schema table cell when its latest value updates.
     */
    flashCell(cell) {
        if (!cell) return;
        cell.style.transition = "none";
        cell.style.backgroundColor = "rgba(127, 219, 255, 0.35)";
        cell.style.color = "#fff";
        setTimeout(() => {
            cell.style.transition = "background-color 1.6s ease-out, color 1.6s ease-out";
            cell.style.backgroundColor = "";
            cell.style.color = "#7fdbff";
        }, 50);
        setTimeout(() => {
            cell.style.transition = "";
        }, 1700);
    },

    /**
     * Format an ISO timestamp string into UK local date/time.
     */
    formatDate(iso) {
        if (!iso) return "—";
        try {
            const d = new Date(iso);
            return d.toLocaleString("en-GB", { timeZone: "Europe/London" });
        } catch (e) {
            return iso;
        }
    },

    /**
     * Safely escape arbitrary text for HTML injection.
     */
    escapeHtml(text) {
        if (!text) return "";
        const div = document.createElement("div");
        div.textContent = text;
        return div.innerHTML;
    }
};

// Hook into the global auto-refresh cycle so schema updates while Dashboard is visible
const originalRefreshVisible = window.refreshVisible;
window.refreshVisible = async function () {
    if (typeof originalRefreshVisible === "function") {
        await originalRefreshVisible();
    }
    if (window.AppState && window.AppState.currentTool === "dashboard" && window.Dashboard && typeof window.Dashboard.refreshSchema === "function") {
        window.Dashboard.refreshSchema();
    }
};