// static/js/core.js
// Shared global state, settings loader, table sorting, sparkline rendering,
// market-hours detection (UK & US), and auto-refresh orchestration.

window.AppState = {
    selectedRisers: new Set(),
    selectedFallers: new Set(),
    filterSelectedRisers: false,
    filterSelectedFallers: false,
    sortState: { risers: { key: null, dir: 1 }, fallers: { key: null, dir: 1 } },
    currentTool: null,
    wlSort: { key: null, dir: 1 },
    wlPrevOrder: null,
    rawRisers: [],
    rawFallers: [],
    currentRisersIndex: "ALL",
    currentFallersIndex: "ALL",
    pollOrder: JSON.parse(localStorage.getItem("pollOrder") || "null"),
    pollActive: localStorage.getItem("pollActive") === "true",
    pollSort: JSON.parse(localStorage.getItem("pollSort") || "null"),
    pollPrices: JSON.parse(localStorage.getItem("pollPrices") || "null"),
    expandSelectedRisers: false,
    expandSelectedFallers: false,
};

window.AppSettings = {};

/**
 * Fetch persisted application settings from the backend into window.AppSettings.
 */
async function loadAppSettings() {
    try {
        const res = await fetch("/settings/get");
        if (res.ok) {
            window.AppSettings = await res.json();
        }
    } catch (e) {
        console.warn("Could not load AppSettings:", e);
    }
    return window.AppSettings;
}

/**
 * Retrieve a setting from in-memory AppSettings, falling back to localStorage or default.
 */
function getSetting(key, fallback = null) {
    if (window.AppSettings && window.AppSettings[key] != null) {
        return window.AppSettings[key];
    }
    const local = localStorage.getItem(key);
    return local != null ? local : fallback;
}

loadAppSettings();

/**
 * Format prices with adaptive decimal precision or integer volumes with thousand separators.
 */
function formatNumber(value, type = "price") {
    if (value == null || isNaN(value)) return "";
    const abs = Math.abs(value);
    if (type === "volume") return value.toLocaleString();
    let decimals = 2;
    if (abs === 0) decimals = 2;
    else if (abs < 0.0001) decimals = 6;
    else if (abs < 0.01) decimals = 4;
    else if (abs < 1) decimals = 3;
    return value.toLocaleString(undefined, {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
    });
}

/**
 * Convert a local ticker (e.g. HLMA.L) into a TradingView-compatible exchange symbol.
 */
function tradingViewSymbol(symbol, indexKey) {
    if (!symbol) return "";
    if (indexKey === "100" || indexKey === "250" || (indexKey && (indexKey.includes("100") || indexKey.includes("250")))) {
        const clean = symbol.replace(/\.(L|IL)$/i, "");
        return `LSE:${clean}`;
    }
    return symbol;
}

/**
 * Build an external TradingView chart link for a given symbol.
 */
function buildSymbolLink(symbol, indexKey) {
    const tvSym = tradingViewSymbol(symbol, indexKey);
    return `<a href="https://www.tradingview.com/chart/w4mAadQ7/?symbol=${encodeURIComponent(tvSym)}" target="_blank" rel="noopener">${symbol}</a>`;
}

/**
 * Bind checkbox selection changes inside a container to a tracking Set.
 */
function attachCheckboxListeners(containerId, selectedSet) {
    document.querySelectorAll(`#${containerId} input[type=checkbox]`).forEach(cb => {
        cb.addEventListener("change", () => {
            if (cb.checked) selectedSet.add(cb.dataset.symbol);
            else selectedSet.delete(cb.dataset.symbol);
        });
    });
}

/**
 * Enable click-to-sort on table headers with `data-key`, keeping `.details-row` pairs intact.
 */
function makeTableSortable(table, options = {}) {
    if (!table) return;
    const getVal = options.getValue || ((cell) => cell.textContent.trim());
    let sortKey = null;
    let sortDir = 1;

    table.querySelectorAll("th[data-key]").forEach(th => {
        th.style.cursor = "pointer";
        th.addEventListener("click", () => {
            const key = th.dataset.key;
            if (sortKey === key) sortDir *= -1;
            else { sortKey = key; sortDir = 1; }

            const tbody = table.querySelector("tbody");
            const rows = [...tbody.querySelectorAll("tr")];
            const colIndex = th.cellIndex;

            rows.sort((a, b) => {
                if (a.classList.contains("details-row") || b.classList.contains("details-row")) return 0;

                const cellA = a.children[colIndex];
                const cellB = b.children[colIndex];
                if (!cellA || !cellB) return 0;

                let va = getVal(cellA);
                let vb = getVal(cellB);

                const aEmpty = va === "" || va == null;
                const bEmpty = vb === "" || vb == null;
                if (aEmpty && bEmpty) return 0;
                if (aEmpty) return 1;
                if (bEmpty) return -1;

                // Prefer numeric comparison when both cell values represent clean numbers
                const na = parseFloat(String(va).replace(/[^0-9.-]/g, ""));
                const nb = parseFloat(String(vb).replace(/[^0-9.-]/g, ""));
                const aNum = !isNaN(na) && String(va).match(/^[\d,.-]+$/);
                const bNum = !isNaN(nb) && String(vb).match(/^[\d,.-]+$/);

                if (aNum && bNum) return (na - nb) * sortDir;
                return String(va).localeCompare(String(vb), undefined, { numeric: true, sensitivity: "base" }) * sortDir;
            });

            // Re-append main rows alongside their associated expandable detail rows
            const details = [...tbody.querySelectorAll("tr.details-row")];
            rows.forEach(r => {
                if (r.classList.contains("details-row")) return;
                tbody.appendChild(r);
                const sym = r.dataset.symbol;
                const det = details.find(d => d.previousElementSibling === r || d.dataset.symbol === sym);
                if (det) tbody.appendChild(det);
            });

            // Update sort direction arrows without removing child input elements inside <th>
            table.querySelectorAll("th[data-key]").forEach(h => {
                [...h.childNodes].forEach(node => {
                    if (node.nodeType === Node.TEXT_NODE) {
                        node.textContent = node.textContent.replace(/ ↑| ↓/, "");
                    }
                });
            });
            th.appendChild(document.createTextNode(sortDir === 1 ? " ↑" : " ↓"));

            if (options.onSort) options.onSort(key, sortDir);
        });
    });
}

/**
 * Draw a compact sparkline chart on a <canvas> element.
 * Supports "line", "area", "gradient", "bars", and "winloss" styles.
 */
function drawSparkline(canvas, values, style = "line") {
    if (!canvas || !values || values.length < 2) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width = canvas.offsetWidth || 80;
    const h = canvas.height = canvas.offsetHeight || 24;
    ctx.clearRect(0, 0, w, h);
    const min = Math.min(...values);
    const max = Math.max(...values);
    const range = max - min || 1;
    const step = w / (values.length - 1);

    const points = values.map((v, i) => ({
        x: i * step,
        y: h - ((v - min) / range) * (h - 4) - 2
    }));

    ctx.lineWidth = 1.5;
    if (style === "bars") {
        points.forEach((p, i) => {
            const up = i === 0 || values[i] >= values[i - 1];
            ctx.fillStyle = up ? "#4ade80" : "#f87171";
            const barH = Math.abs(p.y - h / 2);
            ctx.fillRect(p.x - 1, Math.min(p.y, h / 2), 2, barH || 1);
        });
        return;
    }
    if (style === "winloss") {
        points.forEach((p, i) => {
            if (i === 0) return;
            ctx.fillStyle = values[i] >= values[i - 1] ? "#4ade80" : "#f87171";
            ctx.fillRect(p.x - 1, h / 2 - 3, 2, 6);
        });
        return;
    }

    ctx.beginPath();
    ctx.moveTo(points[0].x, points[0].y);
    points.forEach(p => ctx.lineTo(p.x, p.y));
    if (style === "gradient") {
        const grad = ctx.createLinearGradient(0, 0, w, 0);
        grad.addColorStop(0, "#4ade80");
        grad.addColorStop(1, "#f87171");
        ctx.strokeStyle = grad;
    } else {
        ctx.strokeStyle = values[values.length - 1] >= values[0] ? "#4ade80" : "#f87171";
    }
    ctx.stroke();

    if (style === "area") {
        ctx.lineTo(points[points.length - 1].x, h);
        ctx.lineTo(points[0].x, h);
        ctx.closePath();
        ctx.fillStyle = "rgba(74, 222, 128, 0.15)";
        ctx.fill();
    }
}

/**
 * Briefly highlight a table cell green or red when a live metric changes.
 */
function triggerFlash(cell, isPositive) {
    if (!cell) return;
    const color = isPositive ? "#4ade80" : "#f87171";
    cell.style.transition = "none";
    cell.style.backgroundColor = color;
    cell.style.color = "#0d1b2a";
    setTimeout(() => {
        cell.style.transition = "background-color 2.2s ease-out, color 2.2s ease-out";
        cell.style.backgroundColor = "";
        cell.style.color = "";
    }, 50);
    setTimeout(() => {
        cell.style.transition = "";
    }, 2300);
}

// ==============================================================================
// Market Hours Helpers (Timezone-Aware for UK LSE & US NYSE/Nasdaq)
// ==============================================================================

/**
 * Extract weekday (0=Sun..6=Sat) and minutes-since-midnight in a target IANA timezone.
 */
function getZonedParts(date = new Date(), timeZone = "Europe/London") {
    const fmt = new Intl.DateTimeFormat("en-GB", {
        timeZone,
        weekday: "short",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false
    });
    const parts = Object.fromEntries(
        fmt.formatToParts(date)
            .filter(p => p.type !== "literal")
            .map(p => [p.type, p.value])
    );
    const dayMap = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
    const day = dayMap[parts.weekday] ?? date.getDay();
    const minutes = (Number(parts.hour) % 24) * 60 + Number(parts.minute);
    return { day, minutes };
}

/**
 * Return true if regular weekday trading hours are active for "UK" (08:00-16:30 London)
 * or "US" (09:30-16:00 New York).
 */
function isMarketOpen(market = "UK", now = new Date()) {
    const m = String(market || "UK").toUpperCase();
    if (m === "US") {
        const { day, minutes } = getZonedParts(now, "America/New_York");
        return day >= 1 && day <= 5 && minutes >= (9 * 60 + 30) && minutes < (16 * 60);
    }
    const { day, minutes } = getZonedParts(now, "Europe/London");
    return day >= 1 && day <= 5 && minutes >= (8 * 60) && minutes < (16 * 60 + 30);
}

/**
 * Return true if either the UK or US equity market is currently in session.
 */
function isAnyTrackedMarketOpen(now = new Date()) {
    return isMarketOpen("UK", now) || isMarketOpen("US", now);
}

/**
 * Infer whether a ticker trades on UK (.L / .IL) or US exchanges.
 */
function getSymbolMarket(symbol = "") {
    const s = String(symbol || "").toUpperCase();
    if (s.endsWith(".L") || s.endsWith(".IL")) return "UK";
    return "US";
}

// ==============================================================================
// Auto-Refresh Timer & Top Status Bar Polling
// ==============================================================================

let refreshTimer = null;
let countdownInterval = null;
let secondsLeft = 0;
let lastFtseCurrent = null;
let ftseCountdownTimer = null;

/**
 * Stop the active view auto-refresh timer and clear the countdown label.
 */
function stopAutoRefresh() {
    clearInterval(refreshTimer);
    clearInterval(countdownInterval);
    refreshTimer = null;
    countdownInterval = null;
    const cd = document.getElementById("countdown");
    if (cd) cd.textContent = "";
}

/**
 * Start the periodic view auto-refresh cycle based on `updateDuration` setting.
 */
function startAutoRefresh() {
    stopAutoRefresh();
    const duration = parseInt(getSetting("updateDuration", "0"), 10);
    if (duration <= 0) return;
    secondsLeft = duration;
    document.getElementById("countdown").textContent = `Next refresh: ${secondsLeft}s`;
    countdownInterval = setInterval(() => {
        secondsLeft--;
        if (secondsLeft <= 0) secondsLeft = duration;
        document.getElementById("countdown").textContent = `Next refresh: ${secondsLeft}s`;
    }, 1000);
    refreshTimer = setInterval(() => {
        if (typeof window.refreshVisible === "function") window.refreshVisible();
    }, duration * 1000);
}

/**
 * Compute the next LSE weekday opening timestamp and label when FTSE is closed.
 */
function nextOpenDescription(nowIso) {
    if (!nowIso) return null;
    const ukNow = new Date(nowIso);
    const day = ukNow.getDay();
    const openToday = new Date(ukNow);
    openToday.setHours(8, 0, 0, 0);
    const closeToday = new Date(ukNow);
    closeToday.setHours(16, 30, 0, 0);

    let target = new Date(openToday);
    let label = "";

    if (day === 0) {
        label = "Opens [tomorrow in]:";
        target.setDate(target.getDate() + 1);
    } else if (day === 6) {
        label = "Opens [on Monday in]:";
        target.setDate(target.getDate() + 2);
    } else if (ukNow >= closeToday) {
        label = "Opens [tomorrow in]:";
        target.setDate(target.getDate() + 1);
        if (target.getDay() === 6) {
            label = "Opens [on Monday in]:";
            target.setDate(target.getDate() + 2);
        } else if (target.getDay() === 0) {
            label = "Opens [on Monday in]:";
            target.setDate(target.getDate() + 1);
        }
    } else if (ukNow < openToday) {
        label = "Opens [today in]:";
    } else {
        return null;
    }

    if (target <= ukNow) {
        target.setDate(target.getDate() + 1);
        while (target.getDay() === 0 || target.getDay() === 6) {
            target.setDate(target.getDate() + 1);
        }
        label = "Opens [next in]:";
    }

    return { label, target };
}

/**
 * Update the live HH:MM:SS countdown to the next FTSE open.
 */
function startFtseCountdown(target, labelEl) {
    if (ftseCountdownTimer) clearInterval(ftseCountdownTimer);
    function tick() {
        const diff = target - new Date();
        if (diff <= 0) {
            labelEl.textContent = "Open";
            clearInterval(ftseCountdownTimer);
            return;
        }
        const h = Math.floor(diff / 3600000);
        const m = Math.floor((diff % 3600000) / 60000);
        const s = Math.floor((diff % 60000) / 1000);
        labelEl.textContent = `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }
    tick();
    ftseCountdownTimer = setInterval(tick, 1000);
}

/**
 * Poll `/status` and update the top status bar with cache stats and FTSE price/countdown.
 */
async function updateCacheStatus() {
    try {
        const res = await fetch("/status");
        const data = await res.json();
        const last = data.last_update ? new Date(data.last_update).toLocaleTimeString() : "never";
        document.getElementById("cache-status").textContent =
            `Cache: ${data.symbols || 0} symbols · last update ${last}`;

        const ftse = data.ftse || {};
        const el = document.getElementById("ftse-status");
        const prevText = ftse.previous != null ? formatNumber(ftse.previous, "price") : "—";
        const prevCls = ftse.previous_was_up === true ? "positive" :
                        ftse.previous_was_up === false ? "negative" : "";

        if (ftse.is_open && ftse.current != null) {
            const currText = formatNumber(ftse.current, "price");
            const currCls = ftse.previous != null ? (ftse.current >= ftse.previous ? "positive" : "negative") : "";

            let changeText = "—";
            let changePctText = "—";
            let changeCls = "";

            if (ftse.previous != null && ftse.current != null) {
                const change = ftse.current - ftse.previous;
                const changePct = (change / ftse.previous) * 100;
                changeText = (change >= 0 ? "+" : "") + formatNumber(change, "price");
                changePctText = (changePct >= 0 ? "+" : "") + changePct.toFixed(2) + "%";
                changeCls = change >= 0 ? "positive" : "negative";
            }

            el.innerHTML = `
                FTSE Previous: <span class="${prevCls}">${prevText}</span>
                &nbsp;&nbsp;FTSE Current: <span id="ftse-current" class="${currCls}">${currText}</span>
                &nbsp;&nbsp;Change: <span class="${changeCls}">${changeText}</span>
                &nbsp;&nbsp;Change %: <span class="${changeCls}">${changePctText}</span>
            `;

            if (lastFtseCurrent != null && ftse.current !== lastFtseCurrent) {
                const cell = document.getElementById("ftse-current");
                if (cell) triggerFlash(cell, ftse.current > lastFtseCurrent);
            }
            lastFtseCurrent = ftse.current;
            if (ftseCountdownTimer) clearInterval(ftseCountdownTimer);
        } else {
            const info = nextOpenDescription(ftse.server_time);
            el.innerHTML = `
                FTSE Previous: <span class="${prevCls}">${prevText}</span>
                &nbsp;&nbsp;FTSE Current: Closed
                ${info ? ` - <span id="ftse-open-label"></span> <span id="ftse-countdown"></span>` : ""}
            `;

            if (info) {
                document.getElementById("ftse-open-label").textContent = info.label;
                startFtseCountdown(info.target, document.getElementById("ftse-countdown"));
            }
        }
    } catch (e) {}
}

/**
 * Refresh whichever active tool view supports live background polling.
 */
window.refreshVisible = async function () {
    // Tool 8: Risers / Fallers
    if (document.getElementById("risers-table") && window.Tool8 && window.AppState.currentTool === "8") {
        const body = {
            risers_index: window.AppState.currentRisersIndex || "ALL",
            fallers_index: window.AppState.currentFallersIndex || "ALL",
            limit: parseInt(getSetting("listLimit", "25"), 10)
        };
        const res = await fetch("/tool/8", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
        });
        const data = await res.json();
        if (window.Tool8 && data.result) {
            window.Tool8.render(data.result);
        }
    }

    // Tool 5: Portfolio
    if (window.AppState.currentTool === "5" && window.Tool5?.refreshPrices) {
        Tool5.refreshPrices();
    }

    // Tool 7: Watchlists (step-refresh 1 item when UK or US market is open)
    if (window.AppState.currentTool === "7" && window.Tool7?.refreshPrices) {
        if (isAnyTrackedMarketOpen()) {
            Tool7.refreshPrices({ requireOpenMarket: true });
        } else if (typeof Tool7.setStatus === "function") {
            Tool7.setStatus("Auto-refresh paused (UK & US markets closed)");
        }
    }
};

/**
 * Re-apply an active table sort only if row ordering actually changed (prevents flicker).
 */
function reapplySortIfChanged(table, key, dir) {
    if (!table || !key) return;
    const th = table.querySelector(`th[data-key="${key}"]`);
    if (!th) return;

    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    const rows = [...tbody.querySelectorAll("tr")];
    if (rows.length < 2) return;

    const colIndex = th.cellIndex;

    const sorted = [...rows].sort((a, b) => {
        let va = a.children[colIndex].textContent.trim();
        let vb = b.children[colIndex].textContent.trim();
        const na = parseFloat(String(va).replace(/[^0-9.-]/g, ""));
        const nb = parseFloat(String(vb).replace(/[^0-9.-]/g, ""));
        if (!isNaN(na) && !isNaN(nb)) return (na - nb) * dir;
        return String(va).localeCompare(String(vb)) * dir;
    });

    let same = true;
    for (let i = 0; i < rows.length; i++) {
        if (rows[i] !== sorted[i]) {
            same = false;
            break;
        }
    }
    if (same) return;

    sorted.forEach(r => tbody.appendChild(r));

    table.querySelectorAll("th[data-key]").forEach(h => {
        [...h.childNodes].forEach(node => {
            if (node.nodeType === Node.TEXT_NODE) {
                node.textContent = node.textContent.replace(/ ↑| ↓/, "");
            }
        });
    });
    th.appendChild(document.createTextNode(dir === 1 ? " ↑" : " ↓"));
}

// Export shared utilities onto window
window.formatNumber = formatNumber;
window.tradingViewSymbol = tradingViewSymbol;
window.buildSymbolLink = buildSymbolLink;
window.attachCheckboxListeners = attachCheckboxListeners;
window.makeTableSortable = makeTableSortable;
window.drawSparkline = drawSparkline;
window.triggerFlash = triggerFlash;
window.getZonedParts = getZonedParts;
window.isMarketOpen = isMarketOpen;
window.isAnyTrackedMarketOpen = isAnyTrackedMarketOpen;
window.getSymbolMarket = getSymbolMarket;
window.startAutoRefresh = startAutoRefresh;
window.stopAutoRefresh = stopAutoRefresh;
window.updateCacheStatus = updateCacheStatus;
window.reapplySortIfChanged = reapplySortIfChanged;
window.loadAppSettings = loadAppSettings;
window.getSetting = getSetting;