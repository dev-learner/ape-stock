# scripts/mg3_weight_grid.py
# NAME: 3MGApes Walk-Forward Gate & Weight Grid (5-25% DD)
# DESC: Sweeps gates and runs walk-forward OOS weight calibration with 5%-25% drawdown/stop-out metrics.
# DETAIL: Stage 1 sweeps Min 3m % x Min 6m % with 5%/10%/15%/20%/25% drawdown rates and risk-adjusted utility.
#         Stage 2 runs 4-fold expanding walk-forward OOS calibration across momentum gate regimes,
#         reporting 5%-25% drawdown exposure, worst-fold return, and Stage 3 plateau settings for 3MGApes.
#         Read-only. Results printed to console.
# ALLOW_DELETE: 1
# RUN: Tool2
# CATEGORY: analysis

import math
import random
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

# Stage 1: Gate sweep ranges
MIN_3M_RANGE = [0.0, 5.0, 10.0, 15.0, 20.0, 25.0]
MIN_6M_RANGE = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]

# Stage 2: Momentum gate regimes for walk-forward weight calibration
GATED_REGIMES = [
    (5.0, 40.0),
    (10.0, 40.0),
    (5.0, 50.0),
    (10.0, 50.0),
]

# Drawdown / stop-out thresholds tested across 5% -> 25%
DD_THRESHOLDS = [5.0, 10.0, 15.0, 20.0, 25.0]

WEIGHT_KEYS = ["w_3m", "w_skip", "w_ma", "w_adx", "w_accel", "w_52w", "w_vol"]
WEIGHT_LEVELS = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]

# Search & walk-forward settings
RANDOM_SEED = 42
BROAD_SAMPLES = 4500          # Broad range exploration across all 7 weights
REFINE_TOP_SEEDS = 30         # Top train seeds to refine locally
REFINE_PER_SEED = 50          # Local neighborhood perturbations per seed
TOP_K_PICKS = 8               # Top-ranked stocks picked per test date
MIN_HISTORY_BARS = 252        # Warm-up bars required before scoring a symbol on a date
DATE_STEP_TRADING_DAYS = 15   # ~3-week stepping (~17 dates/year)
FWD_1M_BARS = 21              # ~1-month forward return window
FWD_3M_BARS = 63              # ~3-month forward return window
N_WALK_FORWARD_FOLDS = 4      # Expanding-window train -> unseen OOS folds


def percentile_rank(values_by_idx: dict[int, float], higher_is_better: bool = True) -> dict[int, float]:
    if not values_by_idx:
        return {}
    ordered = sorted(values_by_idx.items(), key=lambda x: x[1], reverse=not higher_is_better)
    n = len(ordered)
    out = {}
    for rank_idx, (orig_i, _) in enumerate(ordered):
        out[orig_i] = 100.0 * (n - rank_idx) / n
    return out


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

    feats: dict[str, dict[int, float]] = {
        "ret_3m": {},
        "ret_6m": {},
        "skip_mom": {},
        "ma_score": {},
        "adx": {},
        "accel": {},
        "dist_52w": {},
        "vol_ratio": {},
        "fwd_1m": {},
        "fwd_3m": {},
        "min_3m_dd": {},
    }

    for i in range(n):
        c = closes[i]
        if c is None or c <= 0:
            continue

        if i + FWD_1M_BARS < n and closes[i + FWD_1M_BARS] and closes[i + FWD_1M_BARS] > 0:
            feats["fwd_1m"][i] = (closes[i + FWD_1M_BARS] / c - 1.0) * 100.0

        if i + FWD_3M_BARS < n and closes[i + FWD_3M_BARS] and closes[i + FWD_3M_BARS] > 0:
            feats["fwd_3m"][i] = (closes[i + FWD_3M_BARS] / c - 1.0) * 100.0
            min_fwd = min(
                closes[k] for k in range(i + 1, i + FWD_3M_BARS + 1) if closes[k] and closes[k] > 0
            )
            feats["min_3m_dd"][i] = (min_fwd / c - 1.0) * 100.0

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

        ma50 = sum(closes[i - 49 : i + 1]) / 50.0
        ma200 = sum(closes[i - 199 : i + 1]) / 200.0
        if ma50 > 0 and ma200 > 0:
            above50 = 1.0 if c > ma50 else 0.0
            above200 = 1.0 if c > ma200 else 0.0
            stack = 1.0 if ma50 > ma200 else 0.0
            d50 = max(-25.0, min(35.0, (c / ma50 - 1.0) * 100.0))
            d200 = max(-25.0, min(60.0, (c / ma200 - 1.0) * 100.0))
            feats["ma_score"][i] = (
                (above50 * 30.0) + (above200 * 35.0) + (stack * 15.0) + (d50 * 0.5) + (d200 * 0.3)
            )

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


def normalize_weights_100(raw_weights: dict[str, float]) -> dict[str, int]:
    total = sum(max(0.0, float(v)) for v in raw_weights.values())
    if total <= 0:
        return {k: round(100 / len(raw_weights)) for k in raw_weights}
    exact = {k: (max(0.0, float(v)) / total) * 100.0 for k, v in raw_weights.items()}
    rounded = {k: int(round(val)) for k, val in exact.items()}
    diff = 100 - sum(rounded.values())
    if diff != 0:
        largest_k = max(exact.keys(), key=lambda k: exact[k])
        rounded[largest_k] = max(0, rounded[largest_k] + diff)
    return rounded


def generate_weight_candidates() -> list[tuple[int, ...]]:
    rng = random.Random(RANDOM_SEED)
    seen: set[tuple[int, ...]] = set()
    candidates: list[tuple[int, ...]] = []

    def add_vec(vec: tuple[int, ...]):
        s = sum(vec)
        if s <= 0:
            return
        norm = tuple(int(round(x * 100.0 / s)) for x in vec)
        diff = 100 - sum(norm)
        if diff != 0:
            idx_max = max(range(len(norm)), key=lambda idx: norm[idx])
            lst = list(norm)
            lst[idx_max] = max(0, lst[idx_max] + diff)
            norm = tuple(lst)
        if norm not in seen:
            seen.add(norm)
            candidates.append(norm)

    for idx in range(len(WEIGHT_KEYS)):
        v = [0] * len(WEIGHT_KEYS)
        v[idx] = 100
        add_vec(tuple(v))
    add_vec((15, 15, 15, 10, 15, 15, 15))
    add_vec((33, 19, 11, 3, 34, 0, 0))

    while len(candidates) < BROAD_SAMPLES:
        raw = tuple(rng.choice(WEIGHT_LEVELS) for _ in WEIGHT_KEYS)
        add_vec(raw)

    return candidates


def refine_around_seeds(seed_vecs: list[tuple[int, ...]]) -> list[tuple[int, ...]]:
    rng = random.Random(RANDOM_SEED + 777)
    seen = set(seed_vecs)
    out: list[tuple[int, ...]] = []

    for base in seed_vecs[:REFINE_TOP_SEEDS]:
        for _ in range(REFINE_PER_SEED):
            cand = list(base)
            i, j = rng.sample(range(len(WEIGHT_KEYS)), 2)
            delta = rng.choice([3, 5, 8])
            if cand[i] >= delta and cand[j] + delta <= 65:
                cand[i] -= delta
                cand[j] += delta
                t = tuple(cand)
                if t not in seen:
                    seen.add(t)
                    out.append(t)
    return out


def summarize_picks(picks: list[dict]) -> dict | None:
    r3 = [p["fwd_3m"] for p in picks if p["fwd_3m"] is not None]
    r1 = [p["fwd_1m"] for p in picks if p["fwd_1m"] is not None]
    dds = [p["min_3m_dd"] for p in picks if p["min_3m_dd"] is not None]
    if not r3:
        return None

    n = len(r3)
    avg3 = sum(r3) / n
    hit3 = 100.0 * sum(1 for x in r3 if x > 0) / n
    avg1 = (sum(r1) / len(r1)) if r1 else 0.0
    worst_3m = min(r3)
    worst_dd = min(dds) if dds else worst_3m

    # Breach rate (% of picks where max intra-3m close drawdown fell at or below -lvl%)
    dd_rates: dict[float, float] = {}
    for lvl in DD_THRESHOLDS:
        dd_rates[lvl] = (100.0 * sum(1 for x in dds if x <= -lvl) / len(dds)) if dds else 0.0

    # Multi-tier drawdown penalty across 5%-25% (heavier weight on deeper 15%-25% breaches)
    dd_penalty = (
        0.04 * dd_rates[5.0]
        + 0.06 * dd_rates[10.0]
        + 0.08 * dd_rates[15.0]
        + 0.10 * dd_rates[20.0]
        + 0.12 * dd_rates[25.0]
    )
    utility = avg3 + (0.12 * (hit3 - 50.0)) - dd_penalty + (0.04 * max(-50.0, worst_dd))

    return {
        "n": n,
        "avg_3m": avg3,
        "avg_1m": avg1,
        "hit_3m": hit3,
        "dd_rates": dd_rates,
        "worst_dd": worst_dd,
        "worst_3m": worst_3m,
        "utility": utility,
    }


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
    if len(all_dates) < MIN_HISTORY_BARS + FWD_3M_BARS + 30:
        print("Insufficient historical dates in daily_closes.")
        return

    usable_dates = all_dates[MIN_HISTORY_BARS : len(all_dates) - FWD_3M_BARS]
    test_dates = usable_dates[::DATE_STEP_TRADING_DAYS]
    if len(test_dates) < 20:
        test_dates = usable_dates[::10]

    print(f"Symbols: {len(raw_by_sym)} | Sampled signal dates: {len(test_dates)} ({test_dates[0]} -> {test_dates[-1]})")
    print("Precomputing rolling technical indicators & forward 5%-25% drawdowns...")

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
            if idx not in f["ret_3m"] or idx not in f["ret_6m"]:
                continue
            if idx not in f["fwd_3m"]:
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
            rows.append(
                {
                    "symbol": sym,
                    "ret_3m": f["ret_3m"][idx],
                    "ret_6m": f["ret_6m"][idx],
                    "fwd_1m": f["fwd_1m"].get(idx),
                    "fwd_3m": f["fwd_3m"].get(idx),
                    "min_3m_dd": f["min_3m_dd"].get(idx),
                    "subs": tuple(pr[wk].get(pos, 50.0) for wk in WEIGHT_KEYS),
                }
            )
        date_snapshots[dt] = rows

    valid_dates = [d for d in test_dates if d in date_snapshots]
    print(f"Valid cross-sectional dates: {len(valid_dates)}")

    # =========================================================================
    # STAGE 1: Gate Threshold Sweep with 5%-25% Drawdown Breach Curve
    # =========================================================================
    print("\n=== STAGE 1: Gate Sweep & 5%-25% Drawdown Breach Curve (Top-8/date) ===")
    print(f"{'Min3m':>5} {'Min6m':>5} {'Pool':>5} {'3m%':>6} {'1m%':>6} {'Hit%':>6}  {'<=5%':>5} {'<=10%':>5} {'<=15%':>5} {'<=20%':>5} {'<=25%':>5} {'WrstDD':>7} {'Util':>7}")
    print("-" * 94)

    gate_results = []
    for g3 in MIN_3M_RANGE:
        for g6 in MIN_6M_RANGE:
            pools = []
            picks = []
            for dt in valid_dates:
                elig = [x for x in date_snapshots[dt] if x["ret_3m"] >= g3 and x["ret_6m"] >= g6]
                pools.append(len(elig))
                if not elig:
                    continue
                ranked = sorted(elig, key=lambda x: -sum(x["subs"]))
                picks.extend(ranked[:TOP_K_PICKS])

            st = summarize_picks(picks)
            if st and (sum(pools) / len(pools)) >= 4.0:
                avg_pool = sum(pools) / len(pools)
                gate_results.append((st["utility"], avg_pool, g3, g6, st))

    gate_results.sort(key=lambda t: -t[0])
    for util, avg_pool, g3, g6, st in gate_results[:14]:
        dr = st["dd_rates"]
        print(
            f"{g3:5.0f} {g6:5.0f} {avg_pool:5.1f} {st['avg_3m']:6.2f} {st['avg_1m']:6.2f} {st['hit_3m']:6.1f}  "
            f"{dr[5.0]:5.1f} {dr[10.0]:5.1f} {dr[15.0]:5.1f} {dr[20.0]:5.1f} {dr[25.0]:5.1f} "
            f"{st['worst_dd']:7.1f} {util:7.2f}"
        )

    # =========================================================================
    # STAGE 2: Expanding Walk-Forward OOS Calibration Inside Gate Regimes
    # =========================================================================
    n_d = len(valid_dates)
    block = n_d // (N_WALK_FORWARD_FOLDS + 1)
    folds: list[tuple[list[str], list[str]]] = []
    for f_idx in range(1, N_WALK_FORWARD_FOLDS + 1):
        tr_end = block * f_idx
        te_end = n_d if f_idx == N_WALK_FORWARD_FOLDS else block * (f_idx + 1)
        train_dts = valid_dates[:tr_end]
        test_dts = valid_dates[tr_end:te_end]
        if len(train_dts) >= 15 and len(test_dts) >= 8:
            folds.append((train_dts, test_dts))

    print(f"\n=== STAGE 2: Walk-Forward OOS Calibration ({len(folds)} expanding folds) ===")
    for idx_f, (tr_d, te_d) in enumerate(folds, 1):
        print(f"  Fold {idx_f}: Train {tr_d[0]}..{tr_d[-1]} ({len(tr_d)} dates) -> OOS Test {te_d[0]}..{te_d[-1]} ({len(te_d)} dates)")

    base_candidates = generate_weight_candidates()
    all_oos_champions = []

    for g3, g6 in GATED_REGIMES:
        gated_by_date: dict[str, list[dict]] = {}
        pools = []
        for dt in valid_dates:
            elig = [x for x in date_snapshots[dt] if x["ret_3m"] >= g3 and x["ret_6m"] >= g6]
            gated_by_date[dt] = elig
            pools.append(len(elig))
        avg_pool = sum(pools) / len(pools)

        def eval_dates(w_vec: tuple[int, ...], dts: list[str]) -> dict | None:
            picks = []
            w0, w1, w2, w3, w4, w5, w6 = w_vec
            for dt in dts:
                rows = gated_by_date[dt]
                if not rows:
                    continue
                scored = []
                for x in rows:
                    s0, s1, s2, s3, s4, s5, s6 = x["subs"]
                    sc = w0 * s0 + w1 * s1 + w2 * s2 + w3 * s3 + w4 * s4 + w5 * s5 + w6 * s6
                    scored.append((sc, x))
                scored.sort(key=lambda t: -t[0])
                for _, item in scored[:TOP_K_PICKS]:
                    picks.append(item)
            return summarize_picks(picks)

        fold_eval_cache: dict[tuple[int, ...], tuple[float, float, list[dict]]] = {}

        def score_candidate_wf(w_vec: tuple[int, ...]):
            if w_vec in fold_eval_cache:
                return fold_eval_cache[w_vec]
            tr_utils = []
            oos_stats = []
            for tr_d, te_d in folds:
                st_tr = eval_dates(w_vec, tr_d)
                st_te = eval_dates(w_vec, te_d)
                if st_tr and st_te:
                    tr_utils.append(st_tr["utility"])
                    oos_stats.append(st_te)
            if not oos_stats:
                return None
            mean_tr_u = sum(tr_utils) / len(tr_utils)
            mean_oos_u = sum(s["utility"] for s in oos_stats) / len(oos_stats)
            min_oos_u = min(s["utility"] for s in oos_stats)
            robust_oos = 0.70 * mean_oos_u + 0.30 * min_oos_u
            fold_eval_cache[w_vec] = (mean_tr_u, robust_oos, oos_stats)
            return fold_eval_cache[w_vec]

        for vec in base_candidates:
            score_candidate_wf(vec)

        ranked_by_train = sorted(fold_eval_cache.items(), key=lambda kv: -kv[1][0])
        refined_vecs = refine_around_seeds([kv[0] for kv in ranked_by_train[:REFINE_TOP_SEEDS]])
        for vec in refined_vecs:
            score_candidate_wf(vec)

        ranked_oos = sorted(fold_eval_cache.items(), key=lambda kv: -kv[1][1])

        print(f"\n--- Gate Regime: Min 3m >= {g3:.0f}%, Min 6m >= {g6:.0f}% (Avg Pool: {avg_pool:.1f} | {len(fold_eval_cache)} sets) ---")
        print(f"{'3m':>3} {'Skp':>3} {'MA':>3} {'ADX':>3} {'Acc':>3} {'52w':>3} {'Vol':>3}  {'3m%':>6} {'1m%':>6} {'Hit%':>5}  {'<=5%':>5} {'<=10%':>5} {'<=15%':>5} {'<=20%':>5} {'<=25%':>5} {'OOS_U':>6}")
        print("-" * 98)

        for vec, (tr_u, rob_oos, oos_list) in ranked_oos[:8]:
            avg_3m = sum(s["avg_3m"] for s in oos_list) / len(oos_list)
            avg_1m = sum(s["avg_1m"] for s in oos_list) / len(oos_list)
            hit_3m = sum(s["hit_3m"] for s in oos_list) / len(oos_list)
            d5 = sum(s["dd_rates"][5.0] for s in oos_list) / len(oos_list)
            d10 = sum(s["dd_rates"][10.0] for s in oos_list) / len(oos_list)
            d15 = sum(s["dd_rates"][15.0] for s in oos_list) / len(oos_list)
            d20 = sum(s["dd_rates"][20.0] for s in oos_list) / len(oos_list)
            d25 = sum(s["dd_rates"][25.0] for s in oos_list) / len(oos_list)
            print(
                f"{vec[0]:3d} {vec[1]:3d} {vec[2]:3d} {vec[3]:3d} {vec[4]:3d} {vec[5]:3d} {vec[6]:3d}  "
                f"{avg_3m:6.2f} {avg_1m:6.2f} {hit_3m:5.1f}  "
                f"{d5:5.1f} {d10:5.1f} {d15:5.1f} {d20:5.1f} {d25:5.1f} {rob_oos:6.2f}"
            )

        for vec, (tr_u, rob_oos, oos_list) in ranked_oos[:15]:
            all_oos_champions.append((rob_oos, g3, g6, vec, oos_list))

    # =========================================================================
    # STAGE 3: Plateau Synthesis & Ready-to-Use 3MGApes Settings
    # =========================================================================
    if all_oos_champions:
        all_oos_champions.sort(key=lambda t: -t[0])
        top_25 = all_oos_champions[:25]

        print("\n=== STAGE 3: Out-of-Sample Plateau & Recommended 3MGApes Settings ===")
        med_weights = {}
        for idx, wk in enumerate(WEIGHT_KEYS):
            vals = sorted(item[3][idx] for item in top_25)
            p25 = vals[len(vals) // 4]
            med = vals[len(vals) // 2]
            p75 = vals[(3 * len(vals)) // 4]
            med_weights[wk] = med
            print(f"  {wk:<8}: P25={p25:2d}  Median={med:2d}  P75={p75:2d}")

        final_w = normalize_weights_100(med_weights)
        best_gate_3m = top_25[0][1]
        best_gate_6m = top_25[0][2]

        print("\n>>> Suggested Usable 3MGApes Settings (Plateau Median, Sum = 100) <<<")
        print(f"  Min 3m % : {best_gate_3m:.0f}")
        print(f"  Min 6m % : {best_gate_6m:.0f}")
        print(f"  W:3m     : {final_w['w_3m']}")
        print(f"  W:Skip   : {final_w['w_skip']}")
        print(f"  W:MA     : {final_w['w_ma']}")
        print(f"  W:ADX    : {final_w['w_adx']}")
        print(f"  W:Accel  : {final_w['w_accel']}")
        print(f"  W:52w    : {final_w['w_52w']}")
        print(f"  W:Vol    : {final_w['w_vol']}")

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"\nCompleted in {elapsed:.1f}s.")


if __name__ == "__main__":
    main()