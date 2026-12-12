# scripts/mg3_bhsar_grid.py
# NAME: 3MGApes BHSAR Action Rule & Parameter Grid (with MA Proximity Buy Check)
# DESC: Simulates day-by-day BHSAR rules and candidate 3MGApes parameters with an MA proximity buy check.
# DETAIL: Applies configurable 50MA proximity bounds on new BUY entries, compares candidate weight/gate
#         sets and BHSAR rules with 0.5% stamp duty, runs 4-subperiod checks, and replays portfolio_transactions.
#         Read-only. Results printed to console.
# ALLOW_DELETE: 1
# RUN: Tool2
# CATEGORY: analysis

import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

# Default calibrated 3MGApes baseline: (roc3m, skip, ma, adx, accel, w52, vol)
DEFAULT_MIN_3M_PCT = 10.0
DEFAULT_MIN_6M_PCT = 50.0
DEFAULT_WEIGHTS = (35.0, 22.0, 11.0, 3.0, 29.0, 0.0, 0.0)

# New MA proximity buy check bounds on pct_from_50ma (set min to None for no floor, max to None for no cap)
MA_BUY_MIN_PCT: float | None = 0.0
MA_BUY_MAX_PCT: float | None = 15.0

# Portfolio simulation assumptions (matching Tool 12 / holdings defaults)
BASE_NOTIONAL = 500.0
STAMP_PCT = 0.005          # 0.5% UK stamp duty on purchases
MAX_OPEN_POSITIONS = 8     # Max concurrent holdings
MIN_HISTORY_BARS = 252
REBALANCE_STEP_BARS = 5    # Scan for new BUY entries weekly (every 5 trading days)

_DATE_FMTS = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S%z",
    "%d/%m/%Y",
)


def parse_date_str(val: str | None) -> str | None:
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    for fmt in _DATE_FMTS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def percentile_map(items_by_sym: dict[str, float], higher_is_better: bool = True) -> dict[str, float]:
    valid = [(sym, float(v)) for sym, v in items_by_sym.items() if v is not None]
    if not valid:
        return {}
    if len(valid) == 1:
        return {valid[0][0]: 50.0}

    valid.sort(key=lambda x: x[1], reverse=higher_is_better)
    n = len(valid)
    scores: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and valid[j + 1][1] == valid[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0
        pct = 100.0 * (1.0 - (avg_rank / (n - 1)))
        for k in range(i, j + 1):
            scores[valid[k][0]] = pct
        i = j + 1
    return scores


def rsi_continuation_score(rsi_val: float | None) -> float | None:
    if rsi_val is None:
        return None
    score = 100.0 - abs(float(rsi_val) - 60.0) * 2.5
    return max(0.0, min(100.0, score))


def compute_rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        if diff > 0:
            gains[i] = diff
        else:
            losses[i] = -diff

    avg_g = sum(gains[1 : period + 1]) / period
    avg_l = sum(losses[1 : period + 1]) / period
    out[period] = 100.0 if avg_l == 0 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    for i in range(period + 1, n):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        out[i] = 100.0 if avg_l == 0 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    return out


def compute_ema(values: list[float], period: int) -> list[float]:
    n = len(values)
    ema = [0.0] * n
    if n == 0:
        return ema
    k = 2.0 / (period + 1)
    ema[0] = values[0]
    for i in range(1, n):
        ema[i] = values[i] * k + ema[i - 1] * (1.0 - k)
    return ema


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
        h, l, pc = highs[i], lows[i], closes[i - 1]
        tr[i] = max(h - l, abs(h - pc), abs(l - pc))
        up = h - highs[i - 1]
        dn = lows[i - 1] - l
        plus_dm[i] = up if (up > dn and up > 0) else 0.0
        minus_dm[i] = dn if (dn > up and dn > 0) else 0.0

    atr = sum(tr[1 : period + 1])
    pdm = sum(plus_dm[1 : period + 1])
    mdm = sum(minus_dm[1 : period + 1])
    dx_vals: list[float] = []

    for i in range(period, n):
        if i > period:
            atr = atr - (atr / period) + tr[i]
            pdm = pdm - (pdm / period) + plus_dm[i]
            mdm = mdm - (mdm / period) + minus_dm[i]
        if atr <= 0:
            dx_vals.append(0.0)
            continue
        pdi = 100.0 * pdm / atr
        mdi = 100.0 * mdm / atr
        denom = pdi + mdi
        dx = (100.0 * abs(pdi - mdi) / denom) if denom > 0 else 0.0
        dx_vals.append(dx)
        if len(dx_vals) == period:
            adx_out[i] = sum(dx_vals) / period
        elif len(dx_vals) > period and adx_out[i - 1] is not None:
            adx_out[i] = ((adx_out[i - 1] * (period - 1)) + dx) / period
    return adx_out


def build_symbol_history(bars: list[tuple[str, float, float, float]]) -> dict[str, dict[int, float | bool]]:
    closes = [b[1] for b in bars]
    highs = [b[2] for b in bars]
    lows = [b[3] for b in bars]
    n = len(closes)

    rsi_arr = compute_rsi_series(closes, 14)
    adx_arr = compute_adx_series(highs, lows, closes, 14)
    ema12 = compute_ema(closes, 12)
    ema26 = compute_ema(closes, 26)
    macd_line = [ema12[i] - ema26[i] for i in range(n)]
    signal_line = compute_ema(macd_line, 9)
    macd_hist = [macd_line[i] - signal_line[i] for i in range(n)]

    out: dict[str, dict[int, float | bool]] = {
        "close": {},
        "ret_3m": {},
        "ret_6m": {},
        "roc_3m_skip10": {},
        "roc_6m_skip21": {},
        "pct_from_50ma": {},
        "pct_from_200ma": {},
        "above_50ma": {},
        "above_200ma": {},
        "adx_14": {},
        "macd_hist": {},
        "rsi_14": {},
    }

    for i in range(n):
        c = closes[i]
        out["close"][i] = c
        if i < MIN_HISTORY_BARS:
            continue

        c63 = closes[i - 63]
        c126 = closes[i - 126]
        c10 = closes[i - 10]
        c21 = closes[i - 21]

        out["ret_3m"][i] = (c / c63 - 1.0) * 100.0
        out["ret_6m"][i] = (c / c126 - 1.0) * 100.0
        out["roc_3m_skip10"][i] = (c10 / c63 - 1.0) * 100.0
        out["roc_6m_skip21"][i] = (c21 / c126 - 1.0) * 100.0

        ma50 = sum(closes[i - 49 : i + 1]) / 50.0
        ma200 = sum(closes[i - 199 : i + 1]) / 200.0
        out["pct_from_50ma"][i] = (c / ma50 - 1.0) * 100.0
        out["pct_from_200ma"][i] = (c / ma200 - 1.0) * 100.0
        out["above_50ma"][i] = c > ma50
        out["above_200ma"][i] = c > ma200

        if adx_arr[i] is not None:
            out["adx_14"][i] = adx_arr[i]
        out["macd_hist"][i] = macd_hist[i]
        if rsi_arr[i] is not None:
            out["rsi_14"][i] = rsi_arr[i]

    return out


def compute_daily_scores(
    all_dates: list[str],
    sym_date_idx: dict[str, dict[str, int]],
    sym_hist: dict[str, dict[str, dict[int, float | bool]]],
    weights: tuple[float, float, float, float, float, float, float] = DEFAULT_WEIGHTS,
    min_3m_pct: float = DEFAULT_MIN_3M_PCT,
    min_6m_pct: float = DEFAULT_MIN_6M_PCT,
) -> dict[str, dict[str, dict]]:
    daily_state: dict[str, dict[str, dict]] = {}
    w_roc3m, w_skip, w_ma, w_adx, w_accel, _, _ = weights
    used_w = w_roc3m + w_skip + w_ma + w_adx + w_accel
    if used_w <= 0:
        used_w = 1.0

    for dt in all_dates[MIN_HISTORY_BARS:]:
        elig = []
        for sym, dmap in sym_date_idx.items():
            idx = dmap.get(dt)
            if idx is None or idx < MIN_HISTORY_BARS:
                continue
            h = sym_hist[sym]
            r3 = h["ret_3m"].get(idx)
            r6 = h["ret_6m"].get(idx)
            if r3 is not None and r6 is not None and r3 >= min_3m_pct and r6 >= min_6m_pct:
                elig.append((sym, idx, h))

        scores_today: dict[str, float] = {}
        if elig:
            p_roc3m = percentile_map({s: h["ret_3m"][i] for s, i, h in elig}, True)
            p_skip10 = percentile_map({s: h["roc_3m_skip10"].get(i) for s, i, h in elig}, True)
            p_skip21 = percentile_map({s: h["roc_6m_skip21"].get(i) for s, i, h in elig}, True)
            p_ma50 = percentile_map({s: h["pct_from_50ma"].get(i) for s, i, h in elig}, True)
            p_ma200 = percentile_map({s: h["pct_from_200ma"].get(i) for s, i, h in elig}, True)
            p_adx = percentile_map({s: h["adx_14"].get(i) for s, i, h in elig}, True)
            p_macd = percentile_map({s: h["macd_hist"].get(i) for s, i, h in elig}, True)
            p_rsi = percentile_map({s: rsi_continuation_score(h["rsi_14"].get(i)) for s, i, h in elig}, True)

            for sym, idx, h in elig:
                s_roc3m = p_roc3m.get(sym, 50.0)
                sk_parts = [v for v in (p_skip10.get(sym), p_skip21.get(sym)) if v is not None]
                s_skip = (sum(sk_parts) / len(sk_parts)) if sk_parts else 50.0

                ma_parts = [v for v in (p_ma50.get(sym), p_ma200.get(sym)) if v is not None]
                s_ma = (sum(ma_parts) / len(ma_parts)) if ma_parts else 50.0
                s_ma = min(
                    100.0,
                    s_ma + (2.5 if h["above_50ma"].get(idx) else 0.0) + (2.5 if h["above_200ma"].get(idx) else 0.0),
                )

                s_adx = p_adx.get(sym, 50.0)
                ac_parts = [v for v in (p_macd.get(sym), p_rsi.get(sym)) if v is not None]
                s_accel = (sum(ac_parts) / len(ac_parts)) if ac_parts else 50.0

                sc = (
                    s_roc3m * w_roc3m
                    + s_skip * w_skip
                    + s_ma * w_ma
                    + s_adx * w_adx
                    + s_accel * w_accel
                ) / used_w
                scores_today[sym] = round(sc, 2)

        snap: dict[str, dict] = {}
        for sym, dmap in sym_date_idx.items():
            idx = dmap.get(dt)
            if idx is None or idx < MIN_HISTORY_BARS:
                continue
            h = sym_hist[sym]
            snap[sym] = {
                "close": h["close"][idx],
                "mg3_score": scores_today.get(sym, 0.0),
                "in_gate": sym in scores_today,
                "above_50ma": bool(h["above_50ma"].get(idx)),
                "above_200ma": bool(h["above_200ma"].get(idx)),
                "pct_from_50ma": float(h["pct_from_50ma"].get(idx, 0.0)),
                "pct_from_200ma": float(h["pct_from_200ma"].get(idx, 0.0)),
            }
        daily_state[dt] = snap

    return daily_state


def passes_ma_buy_proximity(st: dict, rule: dict) -> bool:
    """Check whether a candidate satisfies the 50MA proximity buy rule."""
    if not st["above_50ma"]:
        return False
    pct_50 = st["pct_from_50ma"]
    min_pct = rule.get("ma_buy_min_pct", MA_BUY_MIN_PCT)
    max_pct = rule.get("ma_buy_max_pct", rule.get("max_50ma_stretch", MA_BUY_MAX_PCT))
    if min_pct is not None and pct_50 < min_pct:
        return False
    if max_pct is not None and pct_50 > max_pct:
        return False
    return True


def simulate_rule_set(
    dates: list[str],
    daily_state: dict[str, dict[str, dict]],
    rule: dict,
) -> dict:
    buy_min_score = rule["buy_min_score"]
    stop_pct = rule["stop_pct"]
    trailing_stop = rule["trailing_stop"]
    sell_score = rule["sell_score"]
    ma200_buf_pct = rule["ma200_buf_pct"]
    use_reduce = rule["use_reduce"]
    reduce_score = rule["reduce_score"]
    acc_score = rule["acc_score"]
    acc_min_gain = rule["acc_min_gain"]
    acc_cooldown_days = rule.get("acc_cooldown_days", 0)
    max_adds = rule.get("max_adds", None)

    holdings: dict[str, dict] = {}
    closed_trades: list[dict] = []
    acc_events = 0

    for day_i, dt in enumerate(dates):
        snap = daily_state.get(dt, {})

        to_close = []
        for sym, pos in holdings.items():
            st = snap.get(sym)
            if not st:
                continue
            price = st["close"]
            if price <= 0:
                continue
            if price > pos["peak_price"]:
                pos["peak_price"] = price

            avg_entry = pos["avg_entry"]
            gain_from_entry = (price - avg_entry) / avg_entry * 100.0
            dd_from_peak = (price - pos["peak_price"]) / pos["peak_price"] * 100.0
            stop_metric = dd_from_peak if trailing_stop else gain_from_entry

            score = st["mg3_score"]
            breached_200ma = st["pct_from_200ma"] < ma200_buf_pct

            # 1. SELL check
            if (score < sell_score) or breached_200ma or (stop_metric <= stop_pct):
                proceeds = pos["shares"] * price
                net_pnl = proceeds - pos["cost_basis"]
                ret_pct = (net_pnl / pos["cost_basis"]) * 100.0
                reason = "STOP" if stop_metric <= stop_pct else ("200MA" if breached_200ma else "SCORE")
                closed_trades.append(
                    {
                        "symbol": sym,
                        "entry_date": pos["entry_date"],
                        "exit_date": dt,
                        "ret_pct": ret_pct,
                        "net_pnl": net_pnl,
                        "reason": reason,
                        "hold_days": day_i - pos["entry_idx"],
                    }
                )
                to_close.append(sym)
                continue

            # 2. REDUCE check (optional)
            if use_reduce and not pos["reduced"]:
                if (score < reduce_score) or (not st["above_50ma"] and gain_from_entry > 0.0):
                    sell_sh = pos["shares"] * 0.5
                    sold_cost = pos["cost_basis"] * 0.5
                    proceeds = sell_sh * price
                    net_pnl = proceeds - sold_cost
                    closed_trades.append(
                        {
                            "symbol": sym,
                            "entry_date": pos["entry_date"],
                            "exit_date": dt,
                            "ret_pct": (net_pnl / sold_cost) * 100.0,
                            "net_pnl": net_pnl,
                            "reason": "REDUCE",
                            "hold_days": day_i - pos["entry_idx"],
                        }
                    )
                    pos["shares"] -= sell_sh
                    pos["cost_basis"] -= sold_cost
                    pos["reduced"] = True
                    continue

            # 3. ACCUMULATE check with cooldown & max_adds guards
            cooldown_ok = (day_i - pos["last_action_idx"]) >= acc_cooldown_days
            adds_ok = (max_adds is None) or (pos["adds"] < max_adds)
            if (
                acc_score is not None
                and cooldown_ok
                and adds_ok
                and pos["cost_basis"] < BASE_NOTIONAL * 1.8
                and score >= acc_score
                and gain_from_entry >= acc_min_gain
                and st["above_50ma"]
            ):
                add_cost = BASE_NOTIONAL * (1.0 + STAMP_PCT)
                add_sh = BASE_NOTIONAL / price
                total_sh = pos["shares"] + add_sh
                pos["avg_entry"] = ((pos["avg_entry"] * pos["shares"]) + (price * add_sh)) / total_sh
                pos["shares"] = total_sh
                pos["cost_basis"] += add_cost
                pos["adds"] += 1
                pos["last_action_idx"] = day_i
                acc_events += 1

        for sym in to_close:
            del holdings[sym]

        # 4. Weekly scan for new BUY entries (applying MA proximity buy check)
        if day_i % REBALANCE_STEP_BARS == 0 and len(holdings) < MAX_OPEN_POSITIONS:
            buy_cands = []
            for sym, st in snap.items():
                if sym in holdings or not st["in_gate"]:
                    continue
                if st["mg3_score"] < buy_min_score:
                    continue
                if not passes_ma_buy_proximity(st, rule):
                    continue
                buy_cands.append((st["mg3_score"], sym, st))

            buy_cands.sort(key=lambda t: -t[0])
            for _, sym, st in buy_cands:
                if len(holdings) >= MAX_OPEN_POSITIONS:
                    break
                price = st["close"]
                if price <= 0:
                    continue
                holdings[sym] = {
                    "shares": BASE_NOTIONAL / price,
                    "cost_basis": BASE_NOTIONAL * (1.0 + STAMP_PCT),
                    "avg_entry": price,
                    "peak_price": price,
                    "reduced": False,
                    "adds": 0,
                    "last_action_idx": day_i,
                    "entry_date": dt,
                    "entry_idx": day_i,
                }

    last_snap = daily_state.get(dates[-1], {}) if dates else {}
    for sym, pos in holdings.items():
        st = last_snap.get(sym)
        if st and st["close"] > 0:
            proceeds = pos["shares"] * st["close"]
            net_pnl = proceeds - pos["cost_basis"]
            closed_trades.append(
                {
                    "symbol": sym,
                    "entry_date": pos["entry_date"],
                    "exit_date": dates[-1],
                    "ret_pct": (net_pnl / pos["cost_basis"]) * 100.0,
                    "net_pnl": net_pnl,
                    "reason": "OPEN_MTM",
                    "hold_days": len(dates) - 1 - pos["entry_idx"],
                }
            )

    if not closed_trades:
        return {
            "n": 0,
            "acc_n": 0,
            "avg_ret": 0.0,
            "win_rate": 0.0,
            "total_pnl": 0.0,
            "avg_hold": 0.0,
            "stop_pct_share": 0.0,
        }

    n = len(closed_trades)
    rets = [t["ret_pct"] for t in closed_trades]
    return {
        "n": n,
        "acc_n": acc_events,
        "avg_ret": sum(rets) / n,
        "win_rate": 100.0 * sum(1 for r in rets if r > 0) / n,
        "total_pnl": sum(t["net_pnl"] for t in closed_trades),
        "avg_hold": sum(t["hold_days"] for t in closed_trades) / n,
        "stop_pct_share": 100.0 * sum(1 for t in closed_trades if t["reason"] == "STOP") / n,
    }


def _to_pence(val: float, ref_pence: float | None) -> float:
    """Normalize a transaction/cost price to pence when compared against daily_closes (pence)."""
    if val <= 0:
        return val
    if ref_pence is not None and ref_pence > 0:
        ratio = ref_pence / val
        if 40.0 <= ratio <= 250.0:
            return val * 100.0
    return val


def replay_actual_transactions(
    conn: sqlite3.Connection,
    sim_dates: list[str],
    daily_state: dict[str, dict[str, dict]],
    stop_pct: float = -12.0,
    sell_score: float = 30.0,
    acc_score: float = 75.0,
    acc_min_gain: float = 5.0,
    acc_cooldown_days: int = 14,
    max_adds: int = 1,
) -> dict:
    cur = conn.cursor()
    tbl = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='portfolio_transactions'"
    ).fetchone()
    if not tbl:
        return {"has_data": False, "reason": "portfolio_transactions table not found"}

    tx_rows = cur.execute(
        """
        SELECT id, ts, type, symbol, name, quantity, price, stamp_pct, costs, cash_impact
        FROM portfolio_transactions
        ORDER BY ts ASC, id ASC
        """
    ).fetchall()

    share_txs = []
    for r in tx_rows:
        ttype = (r["type"] or "").strip().upper()
        sym = (r["symbol"] or "").strip().upper()
        qty = float(r["quantity"] or 0.0)
        price = float(r["price"] or 0.0)
        costs = float(r["costs"] or 0.0)
        dt_str = parse_date_str(r["ts"])
        if ttype in ("BUY", "SELL") and sym and qty > 0 and dt_str:
            share_txs.append(
                {
                    "id": r["id"],
                    "date": dt_str,
                    "type": ttype,
                    "symbol": sym,
                    "qty": qty,
                    "price": price,
                    "costs": costs,
                }
            )

    if not share_txs:
        return {"has_data": False, "reason": "No BUY/SELL share transactions in portfolio_transactions"}

    tx_by_date: dict[str, list[dict]] = defaultdict(list)
    for tx in share_txs:
        tx_by_date[tx["date"]].append(tx)

    def ref_close_pence(sym: str, dt_str: str) -> float | None:
        st = daily_state.get(dt_str, {}).get(sym)
        if st and st.get("close", 0.0) > 0:
            return float(st["close"])
        for d in reversed(sim_dates):
            if d <= dt_str:
                s2 = daily_state.get(d, {}).get(sym)
                if s2 and s2.get("close", 0.0) > 0:
                    return float(s2["close"])
        for d in sim_dates:
            if d > dt_str:
                s3 = daily_state.get(d, {}).get(sym)
                if s3 and s3.get("close", 0.0) > 0:
                    return float(s3["close"])
        return None

    real_pos: dict[str, dict] = {}
    realized_trades: list[dict] = []
    sig_events: list[dict] = []
    acc_triggered_keys: set[tuple[str, str]] = set()
    sell_triggered_keys: set[tuple[str, str]] = set()

    all_event_dates = sorted(set(sim_dates) | set(tx_by_date.keys()))
    start_dt = sim_dates[0] if sim_dates else ""

    for dt in all_event_dates:
        for tx in tx_by_date.get(dt, []):
            sym = tx["symbol"]
            qty = tx["qty"]
            ref_p = ref_close_pence(sym, dt)
            px_p = _to_pence(tx["price"], ref_p)
            costs_p = _to_pence(max(0.0, tx["costs"]), ref_p * qty if ref_p else None)

            if tx["type"] == "BUY":
                gross_p = qty * px_p + costs_p
                eff_px_p = (gross_p / qty) if qty > 0 else px_p
                if sym not in real_pos or real_pos[sym]["shares"] <= 1e-9:
                    real_pos[sym] = {
                        "shares": qty,
                        "cost_basis_p": gross_p,
                        "avg_entry_p": eff_px_p,
                        "entry_date": dt,
                        "last_buy_date": dt,
                        "buys_in_cycle": 1,
                    }
                else:
                    p = real_pos[sym]
                    new_shares = p["shares"] + qty
                    new_cost_p = p["cost_basis_p"] + gross_p
                    p["shares"] = new_shares
                    p["cost_basis_p"] = new_cost_p
                    p["avg_entry_p"] = new_cost_p / new_shares if new_shares > 0 else p["avg_entry_p"]
                    p["last_buy_date"] = dt
                    p["buys_in_cycle"] += 1

            elif tx["type"] == "SELL" and sym in real_pos and real_pos[sym]["shares"] > 1e-9:
                p = real_pos[sym]
                sell_qty = min(qty, p["shares"])
                sold_cost_p = p["avg_entry_p"] * sell_qty
                proceeds_p = sell_qty * px_p - costs_p
                net_pnl_gbp = (proceeds_p - sold_cost_p) / 100.0
                ret_pct = ((proceeds_p - sold_cost_p) / sold_cost_p * 100.0) if sold_cost_p > 0 else 0.0
                realized_trades.append(
                    {
                        "symbol": sym,
                        "entry_date": p["entry_date"],
                        "exit_date": dt,
                        "ret_pct": ret_pct,
                        "net_pnl": net_pnl_gbp,
                        "source": "ACTUAL_SELL",
                    }
                )
                rem_shares = p["shares"] - sell_qty
                if rem_shares <= 1e-9:
                    del real_pos[sym]
                else:
                    p["shares"] = rem_shares
                    p["cost_basis_p"] = p["avg_entry_p"] * rem_shares

        if dt < start_dt or dt not in daily_state:
            continue
        snap = daily_state[dt]
        dt_obj = datetime.strptime(dt, "%Y-%m-%d")

        for sym, p in real_pos.items():
            if p["shares"] <= 1e-9:
                continue
            st = snap.get(sym)
            if not st or st["close"] <= 0:
                continue
            price_p = float(st["close"])
            score = st["mg3_score"]
            avg_entry_p = p["avg_entry_p"]
            gain_pct = ((price_p - avg_entry_p) / avg_entry_p * 100.0) if avg_entry_p > 0 else 0.0

            last_buy_dt = datetime.strptime(p["last_buy_date"], "%Y-%m-%d")
            days_since_buy = max(0, (dt_obj - last_buy_dt).days)
            adds_done = max(0, p["buys_in_cycle"] - 1)

            sell_reason = None
            if gain_pct <= stop_pct:
                sell_reason = f"STOP ({gain_pct:.1f}%)"
            elif not st["above_200ma"]:
                sell_reason = "200MA"
            elif score < sell_score:
                sell_reason = f"SCORE ({score:.1f})"

            if sell_reason and (sym, p["entry_date"]) not in sell_triggered_keys:
                sell_triggered_keys.add((sym, p["entry_date"]))
                sig_events.append(
                    {
                        "date": dt,
                        "symbol": sym,
                        "signal": "SELL",
                        "detail": sell_reason,
                        "gain_pct": gain_pct,
                        "score": score,
                    }
                )
            elif (
                score >= acc_score
                and gain_pct >= acc_min_gain
                and st["above_50ma"]
                and days_since_buy >= acc_cooldown_days
                and adds_done < max_adds
                and (sym, p["last_buy_date"]) not in acc_triggered_keys
            ):
                acc_triggered_keys.add((sym, p["last_buy_date"]))
                sig_events.append(
                    {
                        "date": dt,
                        "symbol": sym,
                        "signal": "ACCUMULATE",
                        "detail": f"Score {score:.1f}, +{gain_pct:.1f}%, {days_since_buy}d since buy",
                        "gain_pct": gain_pct,
                        "score": score,
                    }
                )

    last_snap = daily_state.get(sim_dates[-1], {}) if sim_dates else {}
    open_summary = []
    unrealized_pnl_gbp = 0.0
    for sym, p in sorted(real_pos.items()):
        if p["shares"] <= 1e-9:
            continue
        st = last_snap.get(sym)
        last_px_p = float(st["close"]) if st and st["close"] > 0 else p["avg_entry_p"]
        mkt_val_p = p["shares"] * last_px_p
        u_pnl_p = mkt_val_p - p["cost_basis_p"]
        u_pnl_gbp = u_pnl_p / 100.0
        u_pct = (u_pnl_p / p["cost_basis_p"] * 100.0) if p["cost_basis_p"] > 0 else 0.0
        unrealized_pnl_gbp += u_pnl_gbp
        open_summary.append(
            {
                "symbol": sym,
                "shares": p["shares"],
                "avg_entry_gbp": p["avg_entry_p"] / 100.0,
                "last_price_p": last_px_p,
                "gain_pct": u_pct,
                "pnl_gbp": u_pnl_gbp,
                "entry_date": p["entry_date"],
                "buys": p["buys_in_cycle"],
                "score": st["mg3_score"] if st else None,
            }
        )

    realized_pnl_gbp = sum(t["net_pnl"] for t in realized_trades)
    return {
        "has_data": True,
        "tx_count": len(share_txs),
        "realized_trades": realized_trades,
        "realized_pnl": realized_pnl_gbp,
        "unrealized_pnl": unrealized_pnl_gbp,
        "open_positions": open_summary,
        "sig_events": sig_events,
    }


def build_rule_grid() -> list[dict]:
    base_combined = {
        "buy_min_score": 70.0,
        "ma_buy_min_pct": MA_BUY_MIN_PCT,
        "ma_buy_max_pct": MA_BUY_MAX_PCT,
        "stop_pct": -12.0,
        "trailing_stop": False,
        "sell_score": 30.0,
        "ma200_buf_pct": 0.0,
        "use_reduce": False,
        "reduce_score": 45.0,
        "acc_score": 75.0,
        "acc_min_gain": 5.0,
        "acc_cooldown_days": 14,
        "max_adds": 1,
    }

    return [
        {
            **base_combined,
            "name": "01. Prox(0..15%) + Stop -12%, CD 14d, MaxAdds=1",
        },
        {
            **base_combined,
            "name": "02. Prox(0..22%) + Stop -12%, CD 14d, MaxAdds=1",
            "ma_buy_min_pct": 0.0,
            "ma_buy_max_pct": 22.0,
        },
        {
            **base_combined,
            "name": "03. Prox(<=15%, any >50MA) + Stop -12%, CD 14d",
            "ma_buy_min_pct": None,
            "ma_buy_max_pct": 15.0,
        },
        {
            **base_combined,
            "name": "04. No Prox Cap + Stop -12%, CD 14d, MaxAdds=1",
            "ma_buy_min_pct": None,
            "ma_buy_max_pct": None,
        },
        {
            **base_combined,
            "name": "05. Prox(0..15%) + Buy>=75, Stop -12%, CD 14d",
            "buy_min_score": 75.0,
        },
        {
            **base_combined,
            "name": "06. Prox(0..15%) + Stop -10%, CD 14d, MaxAdds=1",
            "stop_pct": -10.0,
        },
    ]


def build_param_candidates() -> list[tuple[str, float, float, tuple[float, float, float, float, float, float, float]]]:
    return [
        ("Base 35/22/11/3/29 (10/50)", 10.0, 50.0, (35.0, 22.0, 11.0, 3.0, 29.0, 0.0, 0.0)),
        ("MA-Heavy 20/10/30/10/10/0/20 (10/50)", 10.0, 50.0, (20.0, 10.0, 30.0, 10.0, 10.0, 0.0, 20.0)),
        ("OOS-3m 6/15/21/15/12/0/31 (10/50)", 10.0, 50.0, (6.0, 15.0, 21.0, 15.0, 12.0, 0.0, 31.0)),
        ("OOS-1m 21/0/22/18/8/8/23 (10/40)", 10.0, 40.0, (21.0, 0.0, 22.0, 18.0, 8.0, 8.0, 23.0)),
        ("Accel/MA 25/15/25/10/25/0/0 (10/50)", 10.0, 50.0, (25.0, 15.0, 25.0, 10.0, 25.0, 0.0, 0.0)),
    ]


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
        SELECT symbol, date, close, high, low
        FROM daily_closes
        WHERE close IS NOT NULL AND close > 0
        ORDER BY symbol, date
        """
    )

    raw_by_sym: dict[str, list[tuple[str, float, float, float]]] = defaultdict(list)
    all_dates_set = set()
    for r in cur.fetchall():
        c = float(r["close"])
        h = float(r["high"]) if r["high"] is not None and r["high"] > 0 else c
        l = float(r["low"]) if r["low"] is not None and r["low"] > 0 else c
        raw_by_sym[r["symbol"]].append((r["date"], c, h, l))
        all_dates_set.add(r["date"])

    all_dates = sorted(all_dates_set)
    sim_dates = all_dates[MIN_HISTORY_BARS:]
    print(f"Symbols: {len(raw_by_sym)} | Simulation trading days: {len(sim_dates)} ({sim_dates[0]} -> {sim_dates[-1]})")
    print(f"MA proximity buy check default: pct_from_50ma in [{MA_BUY_MIN_PCT}, {MA_BUY_MAX_PCT}]")

    sym_date_idx: dict[str, dict[str, int]] = {}
    sym_hist: dict[str, dict[str, dict[int, float | bool]]] = {}
    for sym, bars in raw_by_sym.items():
        if len(bars) <= MIN_HISTORY_BARS:
            continue
        sym_date_idx[sym] = {b[0]: idx for idx, b in enumerate(bars)}
        sym_hist[sym] = build_symbol_history(bars)

    base_state = compute_daily_scores(all_dates, sym_date_idx, sym_hist)

    rules = build_rule_grid()
    print("\n=== STAGE 1: BHSAR Rule & MA Proximity Buy Check Comparison (Net of 0.5% Stamp Duty) ===")
    print(f"{'Rule Variant':<46} {'Trades':>6} {'AccN':>5} {'Win%':>6} {'AvgRet%':>8} {'NetPnL£':>9} {'HoldD':>6} {'Stop%':>6}")
    print("-" * 100)

    full_results = []
    for r in rules:
        res = simulate_rule_set(sim_dates, base_state, r)
        full_results.append((res["total_pnl"], r, res))
        print(
            f"{r['name']:<46} {res['n']:6d} {res['acc_n']:5d} {res['win_rate']:6.1f} {res['avg_ret']:8.2f} "
            f"{res['total_pnl']:9.1f} {res['avg_hold']:6.1f} {res['stop_pct_share']:6.1f}"
        )

    n_s = len(sim_dates)
    q = n_s // 4
    periods = [
        sim_dates[:q],
        sim_dates[q : 2 * q],
        sim_dates[2 * q : 3 * q],
        sim_dates[3 * q :],
    ]

    print("\n=== STAGE 2: 4-Subperiod Consistency Check (Net PnL £ per Period) ===")
    print(f"{'Rule Variant':<46} {'P1 £':>8} {'P2 £':>8} {'P3 £':>8} {'P4 £':>8} {'MinP £':>8} {'Total £':>9}")
    print("-" * 102)

    for _, r, full_res in sorted(full_results, key=lambda t: -t[0]):
        p_pnls = [simulate_rule_set(p_dts, base_state, r)["total_pnl"] for p_dts in periods]
        print(
            f"{r['name']:<46} {p_pnls[0]:8.1f} {p_pnls[1]:8.1f} {p_pnls[2]:8.1f} {p_pnls[3]:8.1f} "
            f"{min(p_pnls):8.1f} {full_res['total_pnl']:9.1f}"
        )

    print(f"\n=== STAGE 3: Parameter Recheck Under Proximity Buy Check ({MA_BUY_MIN_PCT}..{MA_BUY_MAX_PCT}% 50MA) ===")
    print(f"{'Parameter Set':<36} {'Trades':>6} {'Win%':>6} {'AvgRet%':>8} {'NetPnL£':>9} {'MinP £':>8} {'Stop%':>6}")
    print("-" * 88)

    recheck_rule = {
        "buy_min_score": 70.0,
        "ma_buy_min_pct": MA_BUY_MIN_PCT,
        "ma_buy_max_pct": MA_BUY_MAX_PCT,
        "stop_pct": -12.0,
        "trailing_stop": False,
        "sell_score": 30.0,
        "ma200_buf_pct": 0.0,
        "use_reduce": False,
        "reduce_score": 45.0,
        "acc_score": 75.0,
        "acc_min_gain": 5.0,
        "acc_cooldown_days": 14,
        "max_adds": 1,
    }
    for label, g3, g6, w_vec in build_param_candidates():
        st_map = compute_daily_scores(all_dates, sym_date_idx, sym_hist, weights=w_vec, min_3m_pct=g3, min_6m_pct=g6)
        res = simulate_rule_set(sim_dates, st_map, recheck_rule)
        p_pnls = [simulate_rule_set(p_dts, st_map, recheck_rule)["total_pnl"] for p_dts in periods]
        print(
            f"{label:<36} {res['n']:6d} {res['win_rate']:6.1f} {res['avg_ret']:8.2f} "
            f"{res['total_pnl']:9.1f} {min(p_pnls):8.1f} {res['stop_pct_share']:6.1f}"
        )

    print("\n=== STAGE 4: Actual portfolio_transactions Replay ===")
    rep = replay_actual_transactions(
        conn=conn,
        sim_dates=sim_dates,
        daily_state=base_state,
        stop_pct=-12.0,
        sell_score=30.0,
        acc_score=75.0,
        acc_min_gain=5.0,
        acc_cooldown_days=14,
        max_adds=1,
    )
    conn.close()

    if not rep["has_data"]:
        print(f"Replay skipped: {rep['reason']}")
    else:
        print(
            f"Share Txs: {rep['tx_count']} | Realized Trades: {len(rep['realized_trades'])} | "
            f"Realized PnL: £{rep['realized_pnl']:.2f} | Open MTM PnL: £{rep['unrealized_pnl']:.2f}"
        )
        if rep["open_positions"]:
            print("\nOpen Positions (from portfolio_transactions):")
            print(f"{'Symbol':<10} {'Entry':>10} {'Buys':>4} {'AvgCost£':>9} {'LastPx(p)':>9} {'Gain%':>7} {'PnL£':>8} {'3MScore':>8}")
            print("-" * 82)
            for op in rep["open_positions"]:
                sc_str = f"{op['score']:.1f}" if op["score"] is not None else "n/a"
                print(
                    f"{op['symbol']:<10} {op['entry_date']:>10} {op['buys']:4d} {op['avg_entry_gbp']:9.4f} "
                    f"{op['last_price_p']:9.2f} {op['gain_pct']:7.1f} {op['pnl_gbp']:8.2f} {sc_str:>8}"
                )
        if rep["sig_events"]:
            print("\nBHSAR Signals Triggered on Actual Positions:")
            for ev in rep["sig_events"]:
                print(f"  {ev['date']} | {ev['symbol']:<10} | {ev['signal']:<10} | {ev['detail']}")
        else:
            print("\nNo BHSAR SELL or ACCUMULATE signals triggered on actual open positions.")

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"\nCompleted in {elapsed:.1f}s.")


if __name__ == "__main__":
    main()