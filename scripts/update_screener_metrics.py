# scripts/update_screener_metrics.py
# NAME: Update Screener Metrics
# DESC: Computes and stores technical metrics used by screeners (3MGApes / Tool 4 / Tool 12).
# DETAIL: Calculates 3m/6m ROC, skip-period ROC, 50/200 MA position, 52w high distance,
#         20d volatility, RSI(14), MACD, ADX(14), ATR%, RVOL(20), OBV slope(20),
#         and sector-relative performance. Writes latest snapshot to technicals.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: scores

import math
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
DB_PATH = Path(__file__).parent.parent / "ape_stock.db"


def ema_series(values, period):
    """Exponential moving average series aligned to `values` (returns list of floats or None)."""
    n = len(values)
    out = [None] * n
    if n < period or period <= 0:
        return out
    alpha = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        val = (values[i] - prev) * alpha + prev
        out[i] = val
        prev = val
    return out


def rsi_wilder(closes, period=14):
    """Wilder's RSI series aligned to `closes`."""
    n = len(closes)
    out = [None] * n
    if n <= period:
        return out

    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        if closes[i - 1] is None or closes[i] is None:
            continue
        diff = closes[i] - closes[i - 1]
        if diff > 0:
            gains[i] = diff
        elif diff < 0:
            losses[i] = -diff

    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period

    def calc_rsi(g, l):
        if l == 0:
            return 100.0 if g > 0 else 50.0
        rs = g / l
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = calc_rsi(avg_gain, avg_loss)
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i] = calc_rsi(avg_gain, avg_loss)
    return out


def macd_series(closes, fast=12, slow=26, signal=9):
    """Returns (macd_line, signal_line, histogram) lists aligned to `closes`."""
    n = len(closes)
    macd_line = [None] * n
    signal_line = [None] * n
    hist = [None] * n

    ema_fast = ema_series(closes, fast)
    ema_slow = ema_series(closes, slow)

    valid_indices = []
    valid_macd = []
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            m = ema_fast[i] - ema_slow[i]
            macd_line[i] = m
            valid_indices.append(i)
            valid_macd.append(m)

    if len(valid_macd) >= signal:
        sig_valid = ema_series(valid_macd, signal)
        for idx_pos, orig_i in enumerate(valid_indices):
            s_val = sig_valid[idx_pos]
            if s_val is not None:
                signal_line[orig_i] = s_val
                hist[orig_i] = macd_line[orig_i] - s_val

    return macd_line, signal_line, hist


def adx_and_atr_pct(highs, lows, closes, period=14):
    """Computes latest ADX(14) and ATR%(14) using OHLC when available."""
    n = len(closes)
    if n <= period:
        return None, None

    # Check if high/low are usable
    has_hl = all(
        highs[i] is not None and lows[i] is not None and closes[i] is not None
        for i in range(n)
    )
    if not has_hl:
        return None, None

    tr = [0.0] * n
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n

    for i in range(1, n):
        h, l, prev_c = highs[i], lows[i], closes[i - 1]
        prev_h, prev_l = highs[i - 1], lows[i - 1]
        tr[i] = max(h - l, abs(h - prev_c), abs(l - prev_c))

        up_move = h - prev_h
        down_move = prev_l - l
        if up_move > down_move and up_move > 0:
            plus_dm[i] = up_move
        if down_move > up_move and down_move > 0:
            minus_dm[i] = down_move

    atr_sm = sum(tr[1 : period + 1]) / period
    plus_dm_sm = sum(plus_dm[1 : period + 1]) / period
    minus_dm_sm = sum(minus_dm[1 : period + 1]) / period

    dx_vals = []
    for i in range(period + 1, n):
        atr_sm = (atr_sm * (period - 1) + tr[i]) / period
        plus_dm_sm = (plus_dm_sm * (period - 1) + plus_dm[i]) / period
        minus_dm_sm = (minus_dm_sm * (period - 1) + minus_dm[i]) / period

        if atr_sm > 0:
            plus_di = 100.0 * (plus_dm_sm / atr_sm)
            minus_di = 100.0 * (minus_dm_sm / atr_sm)
            di_sum = plus_di + minus_di
            if di_sum > 0:
                dx_vals.append(100.0 * abs(plus_di - minus_di) / di_sum)

    adx_val = None
    if len(dx_vals) >= period:
        adx_sm = sum(dx_vals[:period]) / period
        for d in dx_vals[period:]:
            adx_sm = (adx_sm * (period - 1) + d) / period
        adx_val = adx_sm

    atr_pct_val = (atr_sm / closes[-1] * 100.0) if (atr_sm and closes[-1]) else None
    return adx_val, atr_pct_val


def volume_metrics(closes, volumes, window=20):
    """Computes RVOL(20) and normalized 20-day OBV slope."""
    n = len(closes)
    if n < window + 2 or not volumes or len(volumes) != n:
        return None, None

    clean_vols = [v for v in volumes[-window:] if v is not None and v >= 0]
    latest_vol = volumes[-1]
    rvol = None
    if len(clean_vols) == window and latest_vol is not None:
        avg_vol = sum(clean_vols) / window
        if avg_vol > 0:
            rvol = latest_vol / avg_vol

    obv = [0.0] * n
    for i in range(1, n):
        v = volumes[i] if volumes[i] is not None else 0
        if closes[i] > closes[i - 1]:
            obv[i] = obv[i - 1] + v
        elif closes[i] < closes[i - 1]:
            obv[i] = obv[i - 1] - v
        else:
            obv[i] = obv[i - 1]

    obv_slope = None
    obv_win = obv[-window:]
    denom = sum(abs(v) for v in obv_win)
    if denom > 0:
        obv_slope = ((obv_win[-1] - obv_win[0]) / denom) * 100.0

    return rvol, obv_slope


def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    print("Loading daily OHLCV...")
    cur.execute("""
        SELECT symbol, date, open, high, low, close, volume
        FROM daily_closes
        WHERE close IS NOT NULL
        ORDER BY symbol, date
    """)
    by_sym = defaultdict(list)
    for r in cur.fetchall():
        by_sym[r["symbol"]].append({
            "date": r["date"],
            "open": r["open"],
            "high": r["high"],
            "low": r["low"],
            "close": float(r["close"]),
            "volume": r["volume"],
        })

    print("Loading sectors...")
    cur.execute("SELECT symbol, sector FROM fundamentals WHERE sector IS NOT NULL")
    sectors = {r["symbol"]: r["sector"] for r in cur.fetchall()}

    print("Computing metrics...")
    updates = []
    sector_1d = defaultdict(list)
    sector_5d = defaultdict(list)

    for sym, bars in by_sym.items():
        n = len(bars)
        if n < 30:
            continue

        closes = [b["close"] for b in bars]
        highs = [b["high"] for b in bars]
        lows = [b["low"] for b in bars]
        volumes = [b["volume"] for b in bars]

        ret_3m = (closes[-1] / closes[-64] - 1.0) * 100.0 if n > 63 and closes[-64] else None
        ret_6m = (closes[-1] / closes[-127] - 1.0) * 100.0 if n > 126 and closes[-127] else None

        # Skip-period ROC: e.g., 3m return ending 10 trading days ago, 6m return ending 21 trading days ago
        roc_3m_skip10 = (
            (closes[-11] / closes[-74] - 1.0) * 100.0
            if n > 73 and closes[-74]
            else None
        )
        roc_6m_skip21 = (
            (closes[-22] / closes[-148] - 1.0) * 100.0
            if n > 147 and closes[-148]
            else None
        )

        lookback = min(252, n)
        high_52w = max(closes[-lookback:])
        dist_52w = (closes[-1] / high_52w - 1.0) * 100.0 if high_52w else None

        def sma(period):
            return sum(closes[-period:]) / period if n >= period else None

        ma50 = sma(50)
        ma200 = sma(200)
        above_50 = 1 if ma50 and closes[-1] > ma50 else 0
        pct_50 = (closes[-1] / ma50 - 1.0) * 100.0 if ma50 else None
        above_200 = 1 if ma200 and closes[-1] > ma200 else 0
        pct_200 = (closes[-1] / ma200 - 1.0) * 100.0 if ma200 else None

        vol_20d = None
        if n >= 21:
            rets = [(closes[i] / closes[i - 1] - 1.0) for i in range(n - 20, n) if closes[i - 1]]
            if rets:
                mean = sum(rets) / len(rets)
                var = sum((r - mean) ** 2 for r in rets) / len(rets)
                vol_20d = math.sqrt(var) * 100.0

        rsi_series = rsi_wilder(closes, period=14)
        rsi_14 = rsi_series[-1]

        macd_line_s, macd_sig_s, macd_hist_s = macd_series(closes, fast=12, slow=26, signal=9)
        macd_line = macd_line_s[-1]
        macd_signal = macd_sig_s[-1]
        macd_hist = macd_hist_s[-1]

        adx_14, atr_pct_14 = adx_and_atr_pct(highs, lows, closes, period=14)
        rvol_20, obv_slope_20 = volume_metrics(closes, volumes, window=20)

        ret_1d = (closes[-1] / closes[-2] - 1.0) * 100.0 if n >= 2 and closes[-2] else None
        ret_5d = (closes[-1] / closes[-6] - 1.0) * 100.0 if n >= 6 and closes[-6] else None

        sector = sectors.get(sym)
        if sector and ret_1d is not None:
            sector_1d[sector].append(ret_1d)
        if sector and ret_5d is not None:
            sector_5d[sector].append(ret_5d)

        updates.append((
            sym, ret_3m, ret_6m, roc_3m_skip10, roc_6m_skip21,
            dist_52w, above_50, pct_50, above_200, pct_200,
            vol_20d, rsi_14, macd_line, macd_signal, macd_hist,
            adx_14, atr_pct_14, rvol_20, obv_slope_20,
            ret_1d, ret_5d, sector
        ))

    avg_1d = {s: sum(v) / len(v) for s, v in sector_1d.items() if v}
    avg_5d = {s: sum(v) / len(v) for s, v in sector_5d.items() if v}

    print(f"Writing {len(updates)} rows to technicals...")
    batch = []
    now_iso = datetime.now(UK).isoformat()

    for (
        sym, ret_3m, ret_6m, roc_3m_skip10, roc_6m_skip21,
        dist_52w, above_50, pct_50, above_200, pct_200,
        vol_20d, rsi_14, macd_line, macd_signal, macd_hist,
        adx_14, atr_pct_14, rvol_20, obv_slope_20,
        ret_1d, ret_5d, sector
    ) in updates:
        rel_1d = (ret_1d - avg_1d[sector]) if sector and ret_1d is not None and sector in avg_1d else None
        rel_5d = (ret_5d - avg_5d[sector]) if sector and ret_5d is not None and sector in avg_5d else None

        batch.append((
            sym, ret_3m, ret_6m, roc_3m_skip10, roc_6m_skip21,
            dist_52w, above_50, pct_50, above_200, pct_200,
            vol_20d, rsi_14, macd_line, macd_signal, macd_hist,
            adx_14, atr_pct_14, rvol_20, obv_slope_20,
            rel_1d, rel_5d, now_iso
        ))

    cur.executemany("""
        INSERT INTO technicals (
            symbol, ret_3m, ret_6m, roc_3m_skip10, roc_6m_skip21,
            dist_52w_high, above_50ma, pct_from_50ma, above_200ma, pct_from_200ma,
            vol_20d, rsi_14, macd_line, macd_signal, macd_hist,
            adx_14, atr_pct_14, rvol_20, obv_slope_20,
            sector_rel_1d, sector_rel_5d, updated
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            ret_3m = excluded.ret_3m,
            ret_6m = excluded.ret_6m,
            roc_3m_skip10 = excluded.roc_3m_skip10,
            roc_6m_skip21 = excluded.roc_6m_skip21,
            dist_52w_high = excluded.dist_52w_high,
            above_50ma = excluded.above_50ma,
            pct_from_50ma = excluded.pct_from_50ma,
            above_200ma = excluded.above_200ma,
            pct_from_200ma = excluded.pct_from_200ma,
            vol_20d = excluded.vol_20d,
            rsi_14 = excluded.rsi_14,
            macd_line = excluded.macd_line,
            macd_signal = excluded.macd_signal,
            macd_hist = excluded.macd_hist,
            adx_14 = excluded.adx_14,
            atr_pct_14 = excluded.atr_pct_14,
            rvol_20 = excluded.rvol_20,
            obv_slope_20 = excluded.obv_slope_20,
            sector_rel_1d = excluded.sector_rel_1d,
            sector_rel_5d = excluded.sector_rel_5d,
            updated = excluded.updated
    """, batch)

    cur.execute("""
        INSERT INTO app_settings (key, value)
        VALUES ('screener_metrics_updated', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (now_iso,))

    conn.commit()
    conn.close()
    print("Done. Expanded technical metrics updated in technicals.")


if __name__ == "__main__":
    main()