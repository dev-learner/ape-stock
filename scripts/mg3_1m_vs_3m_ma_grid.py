# scripts/mg3_1m_vs_3m_ma_grid.py
# NAME: 3MGApes 1m vs 3m Goal & MA Proximity Analysis
# DESC: Compares 1m (21d) vs 3m (63d) forward performance across MA proximity bands, MA spread dynamics, and walk-forward weights.
# DETAIL: Part 1 compares baseline vs earlier-entry & MA-proximity regimes on 1m and 3m horizons.
#         Part 2 breaks down 1m vs 3m returns and 5%-25% drawdowns by distance from 50MA.
#         Part 3 analyzes 50MA-200MA lag spread and expanding vs converging MA gap dynamics.
#         Part 4 runs expanding walk-forward OOS weight calibration for a 1m goal vs a 3m goal.
#         Read-only. Results printed to console.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: analysis

import random
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

# Calibrated 3MGApes baseline weights: (3m, skip, ma, adx, accel, 52w, vol)
BASELINE_WEIGHTS = (35, 22, 11, 3, 29, 0, 0)
WEIGHT_KEYS = ["w_3m", "w_skip", "w_ma", "w_adx", "w_accel", "w_52w", "w_vol"]
WEIGHT_LEVELS = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]

DD_THRESHOLDS = [5.0, 10.0, 15.0, 20.0, 25.0]

TOP_K_PICKS = 8
MIN_HISTORY_BARS = 252
DATE_STEP_TRADING_DAYS = 15
FWD_1M_BARS = 21
FWD_3M_BARS = 63
N_WALK_FORWARD_FOLDS = 4
RANDOM_SEED = 42
WF_SAMPLES = 2500


def percentile_rank(values_by_idx: dict[int, float], higher_is_better: bool = True) -> dict[int, float]:
    if not values_by_idx:
        return {}
    ordered = sorted(values_by_idx.items(), key=lambda x: x[1], reverse=not higher_is_better)
    n = len(ordered)
    return {orig_i: 100.0 * (n - rank_idx) / n for rank_idx, (orig_i, _) in enumerate(ordered)}


def compute_adx_series(
    highs: list[float], lows: list[float], closes: list[float], period: int = 14
) -> list[float | None]:
    n = len(closes)
    adx_out: list[float | None] = [None] * n
    if n < period * 2 + 1:
        return adx_out

    tr = [0.0] * n
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n

    for i in range(1, n):
        h = highs[i] if highs[i] is not None else closes[i]
        l = lows[i] if lows[i] is not None else closes[i]
        prev_h = highs[i - 1] if highs[i - 1] is not None else closes[i - 1]
        prev_l = lows[i - 1] if lows[i - 1] is not None else closes[i - 1]
        prev_c = closes[i - 1]

        tr[i] = max(h - l, abs(h - prev_c), abs(l - prev_c))
        up_move = h - prev_h
        down_move = prev_l - l
        plus_dm[i] = up_move if (up_move > down_move and up_move > 0) else 0.0
        minus_dm[i] = down_move if (down_move > up_move and down_move > 0) else 0.0

    atr = sum(tr[1 : period + 1])
    pdm_smooth = sum(plus_dm[1 : period + 1])
    mdm_smooth = sum(minus_dm[1 : period + 1])

    dx_vals: list[float] = []
    for i in range(period, n):
        if i > period:
            atr = atr - (atr / period) + tr[i]
            pdm_smooth = pdm_smooth - (pdm_smooth / period) + plus_dm[i]
            mdm_smooth = mdm_smooth - (mdm_smooth / period) + minus_dm[i]

        if atr <= 0:
            dx_vals.append(0.0)
            continue

        plus_di = 100.0 * (pdm_smooth / atr)
        minus_di = 100.0 * (mdm_smooth / atr)
        denom = plus_di + minus_di
        dx = (100.0 * abs(plus_di - minus_di) / denom) if denom > 0 else 0.0
        dx_vals.append(dx)

        if len(dx_vals) == period:
            adx_out[i] = sum(dx_vals) / period
        elif len(dx_vals) > period:
            prev_adx = adx_out[i - 1]
            if prev_adx is not None:
                adx_out[i] = ((prev_adx * (period - 1)) + dx) / period

    return adx_out


def build_symbol_features(bars: list[tuple[str, float, float, float, float]]) -> dict[str, dict[int, float]]:
    closes = [b[1] for b in bars]
    highs = [b[2] for b in bars]
    lows = [b[3] for b in bars]
    vols = [b[4] for b in bars]
    n = len(closes)

    adx_series = compute_adx_series(highs, lows, closes, period=14)

    # Precompute rolling 50MA and 200MA series so we can inspect slope, lag spread, and recent crossovers
    ma50_arr: list[float | None] = [None] * n
    ma200_arr: list[float | None] = [None] * n
    for i in range(49, n):
        ma50_arr[i] = sum(closes[i - 49 : i + 1]) / 50.0
    for i in range(199, n):
        ma200_arr[i] = sum(closes[i - 199 : i + 1]) / 200.0

    feats: dict[str, dict[int, float]] = {
        "ret_3m": {},
        "ret_6m": {},
        "skip_mom": {},
        "ma_score": {},
        "adx": {},
        "accel": {},
        "dist_52w": {},
        "vol_ratio": {},
        "pct_50ma": {},
        "pct_200ma": {},
        "ma_spread": {},          # (ma50 / ma200 - 1) * 100
        "ma_spread_chg10": {},    # change in ma_spread over last 10 bars (+ = widening, - = converging)
        "ma50_slope10": {},       # % change in 50MA over last 10 bars
        "reclaimed_50ma_10": {},  # 1.0 if close > ma50 now AND close <= ma50 at some point in prior 10 bars
        "golden_cross_20": {},    # 1.0 if ma50 > ma200 now AND ma50 <= ma200 within prior 20 bars
        "fwd_1m": {},
        "fwd_3m": {},
        "dd_1m": {},
        "dd_3m": {},
    }

    for i in range(n):
        c = closes[i]
        if c is None or c <= 0:
            continue

        if i + FWD_1M_BARS < n and closes[i + FWD_1M_BARS] and closes[i + FWD_1M_BARS] > 0:
            feats["fwd_1m"][i] = (closes[i + FWD_1M_BARS] / c - 1.0) * 100.0
            min_1m = min(closes[k] for k in range(i + 1, i + FWD_1M_BARS + 1) if closes[k] and closes[k] > 0)
            feats["dd_1m"][i] = (min_1m / c - 1.0) * 100.0

        if i + FWD_3M_BARS < n and closes[i + FWD_3M_BARS] and closes[i + FWD_3M_BARS] > 0:
            feats["fwd_3m"][i] = (closes[i + FWD_3M_BARS] / c - 1.0) * 100.0
            min_3m = min(closes[k] for k in range(i + 1, i + FWD_3M_BARS + 1) if closes[k] and closes[k] > 0)
            feats["dd_3m"][i] = (min_3m / c - 1.0) * 100.0

        if i < MIN_HISTORY_BARS:
            continue

        c_63 = closes[i - 63]
        c_126 = closes[i - 126]
        r3 = (c / c_63 - 1.0) * 100.0 if (c_63 and c_63 > 0) else None
        r6 = (c / c_126 - 1.0) * 100.0 if (c_126 and c_126 > 0) else None

        if r3 is not None:
            feats["ret_3m"][i] = r3
        if r6 is not None:
            feats["ret_6m"][i] = r6

        c_21 = closes[i - 21]
        if c_21 and c_21 > 0 and c_126 and c_126 > 0:
            feats["skip_mom"][i] = (c_21 / c_126 - 1.0) * 100.0

        ma50 = ma50_arr[i]
        ma200 = ma200_arr[i]
        if ma50 and ma200 and ma50 > 0 and ma200 > 0:
            p50 = (c / ma50 - 1.0) * 100.0
            p200 = (c / ma200 - 1.0) * 100.0
            spread = (ma50 / ma200 - 1.0) * 100.0

            feats["pct_50ma"][i] = p50
            feats["pct_200ma"][i] = p200
            feats["ma_spread"][i] = spread

            above50 = 1.0 if c > ma50 else 0.0
            above200 = 1.0 if c > ma200 else 0.0
            stack = 1.0 if ma50 > ma200 else 0.0
            d50_c = max(-25.0, min(35.0, p50))
            d200_c = max(-25.0, min(60.0, p200))
            feats["ma_score"][i] = (
                (above50 * 30.0) + (above200 * 35.0) + (stack * 15.0) + (d50_c * 0.5) + (d200_c * 0.3)
            )

            # 10-bar MA slope & spread change
            if ma50_arr[i - 10] and ma200_arr[i - 10]:
                prev_spread = (ma50_arr[i - 10] / ma200_arr[i - 10] - 1.0) * 100.0
                feats["ma_spread_chg10"][i] = spread - prev_spread
                feats["ma50_slope10"][i] = (ma50 / ma50_arr[i - 10] - 1.0) * 100.0

            # Fresh 50MA reclaim in last 10 bars
            was_below_50 = any(
                ma50_arr[k] is not None and closes[k] <= ma50_arr[k] for k in range(i - 10, i)
            )
            feats["reclaimed_50ma_10"][i] = 1.0 if (c > ma50 and was_below_50) else 0.0

            # Recent 50/200 golden cross in last 20 bars
            was_below_200_cross = any(
                ma50_arr[k] is not None and ma200_arr[k] is not None and ma50_arr[k] <= ma200_arr[k]
                for k in range(i - 20, i)
            )
            feats["golden_cross_20"][i] = 1.0 if (ma50 > ma200 and was_below_200_cross) else 0.0

        if adx_series[i] is not None:
            feats["adx"][i] = adx_series[i]

        if r3 is not None and c_63 and c_63 > 0 and c_126 and c_126 > 0:
            prior_3m = (c_63 / c_126 - 1.0) * 100.0
            feats["accel"][i] = r3 - prior_3m

        win_start = max(0, i - 251)
        high_52w = max(
            (highs[k] if highs[k] is not None and highs[k] > 0 else closes[k])
            for k in range(win_start, i + 1)
            if closes[k] is not None
        )
        if high_52w and high_52w > 0:
            feats["dist_52w"][i] = (c / high_52w - 1.0) * 100.0

        v20 = [vols[k] for k in range(i - 19, i + 1) if vols[k] is not None and vols[k] > 0]
        v60 = [vols[k] for k in range(i - 59, i + 1) if vols[k] is not None and vols[k] > 0]
        if len(v20) >= 10 and len(v60) >= 20:
            avg20 = sum(v20) / len(v20)
            avg60 = sum(v60) / len(v60)
            if avg60 > 0:
                feats["vol_ratio"][i] = avg20 / avg60

    return feats


def summarize_dual(picks: list[dict]) -> dict | None:
    r1 = [p["fwd_1m"] for p in picks if p["fwd_1m"] is not None]
    r3 = [p["fwd_3m"] for p in picks if p["fwd_3m"] is not None]
    dd1 = [p["dd_1m"] for p in picks if p["dd_1m"] is not None]
    dd3 = [p["dd_3m"] for p in picks if p["dd_3m"] is not None]
    if not r1 or not r3:
        return None

    n = len(r3)
    avg1 = sum(r1) / len(r1)
    hit1 = 100.0 * sum(1 for x in r1 if x > 0) / len(r1)
    avg3 = sum(r3) / n
    hit3 = 100.0 * sum(1 for x in r3 if x > 0) / n

    d1_10 = 100.0 * sum(1 for x in dd1 if x <= -10.0) / len(dd1)
    d3_10 = 100.0 * sum(1 for x in dd3 if x <= -10.0) / len(dd3)
    d3_15 = 100.0 * sum(1 for x in dd3 if x <= -15.0) / len(dd3)
    d3_20 = 100.0 * sum(1 for x in dd3 if x <= -20.0) / len(dd3)

    # Monthly-equivalent return pace (3m divided by 3 vs 1m direct)
    pace_3m_per_mo = avg3 / 3.0

    # Risk-adjusted utilities for 1m goal vs 3m goal
    u_1m = avg1 + 0.08 * (hit1 - 50.0) - 0.08 * d1_10
    u_3m = avg3 + 0.12 * (hit3 - 50.0) - (0.06 * d3_10 + 0.08 * d3_15 + 0.10 * d3_20)

    return {
        "n": n,
        "avg1": avg1,
        "hit1": hit1,
        "d1_10": d1_10,
        "avg3": avg3,
        "pace3": pace_3m_per_mo,
        "hit3": hit3,
        "d3_10": d3_10,
        "d3_15": d3_15,
        "d3_20": d3_20,
        "u_1m": u_1m,
        "u_3m": u_3m,
    }


def generate_wf_candidates() -> list[tuple[int, ...]]:
    rng = random.Random(RANDOM_SEED)
    seen = {BASELINE_WEIGHTS}
    out = [BASELINE_WEIGHTS]
    while len(out) < WF_SAMPLES:
        raw = tuple(rng.choice(WEIGHT_LEVELS) for _ in WEIGHT_KEYS)
        s = sum(raw)
        if s <= 0:
            continue
        norm = tuple(int(round(x * 100.0 / s)) for x in raw)
        diff = 100 - sum(norm)
        if diff != 0:
            idx_max = max(range(len(norm)), key=lambda i: norm[i])
            lst = list(norm)
            lst[idx_max] = max(0, lst[idx_max] + diff)
            norm = tuple(lst)
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def main():
    t0 = datetime.now()
    if not DB_PATH.exists():
        print(f"Database not found: {DB_PATH}")
        return

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    print("Loading daily_closes...")
    cur.execute(
        """
        SELECT symbol, date, close, high, low, volume
        FROM daily_closes
        WHERE close IS NOT NULL AND close > 0
        ORDER BY symbol, date
        """
    )

    raw_by_sym: dict[str, list[tuple[str, float, float, float, float]]] = defaultdict(list)
    all_dates_set = set()
    for r in cur.fetchall():
        c = float(r["close"])
        h = float(r["high"]) if r["high"] is not None and r["high"] > 0 else c
        l = float(r["low"]) if r["low"] is not None and r["low"] > 0 else c
        v = float(r["volume"]) if r["volume"] is not None and r["volume"] > 0 else 0.0
        raw_by_sym[r["symbol"]].append((r["date"], c, h, l, v))
        all_dates_set.add(r["date"])
    conn.close()

    all_dates = sorted(all_dates_set)
    usable_dates = all_dates[MIN_HISTORY_BARS : len(all_dates) - FWD_3M_BARS]
    test_dates = usable_dates[::DATE_STEP_TRADING_DAYS]

    print(f"Symbols: {len(raw_by_sym)} | Sampled dates: {len(test_dates)} ({test_dates[0]} -> {test_dates[-1]})")
    print("Precomputing technicals, MA proximities, crossovers & 1m/3m forward windows...")

    sym_date_to_idx: dict[str, dict[str, int]] = {}
    sym_feats: dict[str, dict[str, dict[int, float]]] = {}
    for sym, bars in raw_by_sym.items():
        if len(bars) <= MIN_HISTORY_BARS:
            continue
        sym_date_to_idx[sym] = {b[0]: idx for idx, b in enumerate(bars)}
        sym_feats[sym] = build_symbol_features(bars)

    date_snapshots: dict[str, list[dict]] = {}
    for dt in test_dates:
        active = []
        raw_lists = defaultdict(dict)
        for sym, dmap in sym_date_to_idx.items():
            idx = dmap.get(dt)
            if idx is None:
                continue
            f = sym_feats[sym]
            if idx not in f["ret_3m"] or idx not in f["ret_6m"] or idx not in f["fwd_3m"]:
                continue
            pos = len(active)
            active.append((sym, idx, f))
            raw_lists["w_3m"][pos] = f["ret_3m"][idx]
            for wk, fk in (
                ("w_skip", "skip_mom"),
                ("w_ma", "ma_score"),
                ("w_adx", "adx"),
                ("w_accel", "accel"),
                ("w_52w", "dist_52w"),
                ("w_vol", "vol_ratio"),
            ):
                if idx in f[fk]:
                    raw_lists[wk][pos] = f[fk][idx]

        if len(active) < 20:
            continue

        pr = {wk: percentile_rank(raw_lists[wk], True) for wk in WEIGHT_KEYS}
        rows = []
        for pos, (sym, idx, f) in enumerate(active):
            subs = tuple(pr[wk].get(pos, 50.0) for wk in WEIGHT_KEYS)
            base_score = sum(w * s for w, s in zip(BASELINE_WEIGHTS, subs)) / 100.0
            rows.append(
                {
                    "symbol": sym,
                    "ret_3m": f["ret_3m"][idx],
                    "ret_6m": f["ret_6m"][idx],
                    "pct_50ma": f["pct_50ma"].get(idx),
                    "pct_200ma": f["pct_200ma"].get(idx),
                    "ma_spread": f["ma_spread"].get(idx),
                    "ma_spread_chg10": f["ma_spread_chg10"].get(idx),
                    "ma50_slope10": f["ma50_slope10"].get(idx),
                    "reclaimed_50ma_10": f["reclaimed_50ma_10"].get(idx, 0.0),
                    "golden_cross_20": f["golden_cross_20"].get(idx, 0.0),
                    "fwd_1m": f["fwd_1m"].get(idx),
                    "fwd_3m": f["fwd_3m"].get(idx),
                    "dd_1m": f["dd_1m"].get(idx),
                    "dd_3m": f["dd_3m"].get(idx),
                    "subs": subs,
                    "base_score": base_score,
                }
            )
        date_snapshots[dt] = rows

    valid_dates = [d for d in test_dates if d in date_snapshots]

    # =========================================================================
    # PART 1: 1m Goal vs 3m Goal Across Baseline & Earlier MA-Proximity Regimes
    # =========================================================================
    regimes = [
        ("1. Baseline (3m>=10, 6m>=50)", lambda x: x["ret_3m"] >= 10 and x["ret_6m"] >= 50),
        (
            "2. Baseline + Tight 50MA (0..10%)",
            lambda x: x["ret_3m"] >= 10
            and x["ret_6m"] >= 50
            and x["pct_50ma"] is not None
            and 0.0 <= x["pct_50ma"] <= 10.0,
        ),
        (
            "3. Baseline + Avoid Extended (<=15% 50MA)",
            lambda x: x["ret_3m"] >= 10
            and x["ret_6m"] >= 50
            and x["pct_50ma"] is not None
            and 0.0 <= x["pct_50ma"] <= 15.0,
        ),
        (
            "4. Earlier Gate (3m>=10, 6m>=25) + 0..10% 50MA",
            lambda x: x["ret_3m"] >= 10
            and x["ret_6m"] >= 25
            and x["pct_50ma"] is not None
            and 0.0 <= x["pct_50ma"] <= 10.0,
        ),
        (
            "5. Earlier Gate (3m>=5, 6m>=20) + Rising 50MA",
            lambda x: x["ret_3m"] >= 5
            and x["ret_6m"] >= 20
            and x["pct_50ma"] is not None
            and 0.0 <= x["pct_50ma"] <= 10.0
            and (x["ma50_slope10"] or 0.0) > 1.0,
        ),
        (
            "6. Fresh 50MA Reclaim (<=10d) + 6m>=20",
            lambda x: x["ret_6m"] >= 20 and x["reclaimed_50ma_10"] == 1.0,
        ),
        (
            "7. Recent 50/200 Golden Cross (<=20d) + 3m>=5",
            lambda x: x["ret_3m"] >= 5 and x["golden_cross_20"] == 1.0,
        ),
        (
            "8. Pre-Cross Coiling (50MA<200MA, 50MA Rising)",
            lambda x: x["ret_3m"] >= 5
            and x["pct_50ma"] is not None
            and x["pct_50ma"] > 0.0
            and x["ma_spread"] is not None
            and -8.0 <= x["ma_spread"] <= 0.0
            and (x["ma50_slope10"] or 0.0) > 0.5,
        ),
    ]

    print("\n=== PART 1: 1m Goal vs 3m Goal Across Baseline & MA-Proximity Regimes (Top-8/date) ===")
    print(
        f"{'Regime':<46} {'Pool':>5} | {'1m%':>6} {'1mHit':>5} {'1mDD10':>6} | {'3m%':>6} {'3m/Mo':>6} {'3mHit':>5} {'3mDD15':>6} {'3mDD20':>6}"
    )
    print("-" * 112)

    for label, pred in regimes:
        pools = []
        picks = []
        for dt in valid_dates:
            elig = [x for x in date_snapshots[dt] if pred(x)]
            pools.append(len(elig))
            if not elig:
                continue
            elig.sort(key=lambda x: -x["base_score"])
            picks.extend(elig[:TOP_K_PICKS])
        st = summarize_dual(picks)
        avg_pool = sum(pools) / len(pools)
        if st:
            print(
                f"{label:<46} {avg_pool:5.1f} | "
                f"{st['avg1']:6.2f} {st['hit1']:5.1f} {st['d1_10']:6.1f} | "
                f"{st['avg3']:6.2f} {st['pace3']:6.2f} {st['hit3']:5.1f} {st['d3_15']:6.1f} {st['d3_20']:6.1f}"
            )

    # =========================================================================
    # PART 2: Distance from 50MA Proximity Buckets (Inside Momentum Pool 3m>=10, 6m>=30)
    # =========================================================================
    print("\n=== PART 2: Distance from 50MA Proximity Buckets (3m>=10%, 6m>=30%, Top-8/date) ===")
    print(f"{'50MA Distance Band':<26} {'N':>5} | {'1m%':>6} {'1mHit':>5} {'1mDD10':>6} | {'3m%':>6} {'3mHit':>5} {'3mDD10':>6} {'3mDD15':>6} {'3mDD20':>6}")
    print("-" * 96)

    bands_50 = [
        ("Below 50MA (< 0%)", lambda p: p < 0.0),
        ("Tight Hug (0% to +5%)", lambda p: 0.0 <= p < 5.0),
        ("Healthy Lift (+5% to +12%)", lambda p: 5.0 <= p < 12.0),
        ("Extended (+12% to +22%)", lambda p: 12.0 <= p < 22.0),
        ("Stretched (>= +22%)", lambda p: p >= 22.0),
    ]
    for b_name, b_fn in bands_50:
        bucket_picks = []
        for dt in valid_dates:
            elig = [
                x
                for x in date_snapshots[dt]
                if x["ret_3m"] >= 10 and x["ret_6m"] >= 30 and x["pct_50ma"] is not None and b_fn(x["pct_50ma"])
            ]
            elig.sort(key=lambda x: -x["base_score"])
            bucket_picks.extend(elig[:TOP_K_PICKS])
        st = summarize_dual(bucket_picks)
        if st:
            print(
                f"{b_name:<26} {st['n']:5d} | "
                f"{st['avg1']:6.2f} {st['hit1']:5.1f} {st['d1_10']:6.1f} | "
                f"{st['avg3']:6.2f} {st['hit3']:5.1f} {st['d3_10']:6.1f} {st['d3_15']:6.1f} {st['d3_20']:6.1f}"
            )

    # =========================================================================
    # PART 3: 50MA-200MA Lag Spread & Convergence vs Divergence (3m>=10%, 6m>=30%)
    # =========================================================================
    print("\n=== PART 3: 50MA vs 200MA Lag Spread & Convergence/Divergence (3m>=10%, 6m>=30%) ===")
    print(f"{'MA Spread / Dynamics':<34} {'N':>5} | {'1m%':>6} {'1mHit':>5} | {'3m%':>6} {'3mHit':>5} {'3mDD15':>6} {'3mDD20':>6}")
    print("-" * 88)

    spread_groups = [
        ("50MA < 200MA (Catching up)", lambda x: x["ma_spread"] is not None and x["ma_spread"] < 0.0),
        ("Narrow Lead (0..10%) + Widening", lambda x: x["ma_spread"] is not None and 0.0 <= x["ma_spread"] < 10.0 and (x["ma_spread_chg10"] or 0.0) > 0),
        ("Narrow Lead (0..10%) + Narrowing", lambda x: x["ma_spread"] is not None and 0.0 <= x["ma_spread"] < 10.0 and (x["ma_spread_chg10"] or 0.0) <= 0),
        ("Wide Lead (>=10%) + Widening", lambda x: x["ma_spread"] is not None and x["ma_spread"] >= 10.0 and (x["ma_spread_chg10"] or 0.0) > 0),
        ("Wide Lead (>=10%) + Narrowing", lambda x: x["ma_spread"] is not None and x["ma_spread"] >= 10.0 and (x["ma_spread_chg10"] or 0.0) <= 0),
    ]
    for g_name, g_fn in spread_groups:
        g_picks = []
        for dt in valid_dates:
            elig = [x for x in date_snapshots[dt] if x["ret_3m"] >= 10 and x["ret_6m"] >= 30 and g_fn(x)]
            elig.sort(key=lambda x: -x["base_score"])
            g_picks.extend(elig[:TOP_K_PICKS])
        st = summarize_dual(g_picks)
        if st:
            print(
                f"{g_name:<34} {st['n']:5d} | "
                f"{st['avg1']:6.2f} {st['hit1']:5.1f} | "
                f"{st['avg3']:6.2f} {st['hit3']:5.1f} {st['d3_15']:6.1f} {st['d3_20']:6.1f}"
            )

    # =========================================================================
    # PART 4: Walk-Forward OOS Weights: 1m Objective vs 3m Objective (3m>=10, 6m>=40)
    # =========================================================================
    n_d = len(valid_dates)
    block = n_d // (N_WALK_FORWARD_FOLDS + 1)
    folds = []
    for f_idx in range(1, N_WALK_FORWARD_FOLDS + 1):
        tr_end = block * f_idx
        te_end = n_d if f_idx == N_WALK_FORWARD_FOLDS else block * (f_idx + 1)
        folds.append((valid_dates[:tr_end], valid_dates[tr_end:te_end]))

    gated = {
        dt: [x for x in date_snapshots[dt] if x["ret_3m"] >= 10 and x["ret_6m"] >= 40]
        for dt in valid_dates
    }

    def eval_w(w_vec: tuple[int, ...], dts: list[str]) -> dict | None:
        w0, w1, w2, w3, w4, w5, w6 = w_vec
        picks = []
        for dt in dts:
            rows = gated[dt]
            if not rows:
                continue
            scored = sorted(
                rows,
                key=lambda x: -(
                    w0 * x["subs"][0]
                    + w1 * x["subs"][1]
                    + w2 * x["subs"][2]
                    + w3 * x["subs"][3]
                    + w4 * x["subs"][4]
                    + w5 * x["subs"][5]
                    + w6 * x["subs"][6]
                ),
            )
            picks.extend(scored[:TOP_K_PICKS])
        return summarize_dual(picks)

    candidates = generate_wf_candidates()
    results_1m = []
    results_3m = []

    for vec in candidates:
        oos_list = []
        for _, te_d in folds:
            st = eval_w(vec, te_d)
            if st:
                oos_list.append(st)
        if not oos_list:
            continue
        mean_u1 = sum(s["u_1m"] for s in oos_list) / len(oos_list)
        min_u1 = min(s["u_1m"] for s in oos_list)
        rob_1m = 0.70 * mean_u1 + 0.30 * min_u1

        mean_u3 = sum(s["u_3m"] for s in oos_list) / len(oos_list)
        min_u3 = min(s["u_3m"] for s in oos_list)
        rob_3m = 0.70 * mean_u3 + 0.30 * min_u3

        results_1m.append((rob_1m, vec, oos_list))
        results_3m.append((rob_3m, vec, oos_list))

    results_1m.sort(key=lambda t: -t[0])
    results_3m.sort(key=lambda t: -t[0])

    print("\n=== PART 4A: Top-5 Walk-Forward OOS Weight Sets for 1-MONTH Goal (3m>=10, 6m>=40) ===")
    print(f"{'3m':>3} {'Skp':>3} {'MA':>3} {'ADX':>3} {'Acc':>3} {'52w':>3} {'Vol':>3} | {'OOS1m%':>7} {'1mHit':>6} {'1mDD10':>6} | {'OOS3m%':>7} {'3mHit':>6}")
    print("-" * 74)
    for _, vec, oos_list in results_1m[:5]:
        a1 = sum(s["avg1"] for s in oos_list) / len(oos_list)
        h1 = sum(s["hit1"] for s in oos_list) / len(oos_list)
        d1 = sum(s["d1_10"] for s in oos_list) / len(oos_list)
        a3 = sum(s["avg3"] for s in oos_list) / len(oos_list)
        h3 = sum(s["hit3"] for s in oos_list) / len(oos_list)
        print(f"{vec[0]:3d} {vec[1]:3d} {vec[2]:3d} {vec[3]:3d} {vec[4]:3d} {vec[5]:3d} {vec[6]:3d} | {a1:7.2f} {h1:6.1f} {d1:6.1f} | {a3:7.2f} {h3:6.1f}")

    print("\n=== PART 4B: Top-5 Walk-Forward OOS Weight Sets for 3-MONTH Goal (3m>=10, 6m>=40) ===")
    print(f"{'3m':>3} {'Skp':>3} {'MA':>3} {'ADX':>3} {'Acc':>3} {'52w':>3} {'Vol':>3} | {'OOS1m%':>7} {'1mHit':>6} {'1mDD10':>6} | {'OOS3m%':>7} {'3mHit':>6}")
    print("-" * 74)
    for _, vec, oos_list in results_3m[:5]:
        a1 = sum(s["avg1"] for s in oos_list) / len(oos_list)
        h1 = sum(s["hit1"] for s in oos_list) / len(oos_list)
        d1 = sum(s["d1_10"] for s in oos_list) / len(oos_list)
        a3 = sum(s["avg3"] for s in oos_list) / len(oos_list)
        h3 = sum(s["hit3"] for s in oos_list) / len(oos_list)
        print(f"{vec[0]:3d} {vec[1]:3d} {vec[2]:3d} {vec[3]:3d} {vec[4]:3d} {vec[5]:3d} {vec[6]:3d} | {a1:7.2f} {h1:6.1f} {d1:6.1f} | {a3:7.2f} {h3:6.1f}")

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"\nCompleted in {elapsed:.1f}s.")


if __name__ == "__main__":
    main()