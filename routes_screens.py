# routes_screens.py
# Tool 12 — Screeners
# - /screens/composite
# - /screens/growth
# - /screens/recovery
# - /screens/apestocks   ← new pure threshold screener
# v2 schema.

import sqlite3
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from flask import Blueprint, jsonify, request
from db import get_db, get_setting, DB_PATH
import json

bp = Blueprint("screens", __name__)

_DATE_FMTS = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S%z",
    "%d/%m/%Y",
)

@bp.route("/screens/composite")
def composite_screen():
    """Return symbols ordered by latest composite_score (best first).
    Respects Limit Lists. Includes component scores, TA metrics (from technicals),
    fundamentals and 1-year prices.
    """
    conn = get_db()
    cur = conn.cursor()

    limit_raw = get_setting("listLimit", "25")
    limit = None
    if limit_raw and str(limit_raw).lower() != "all":
        try:
            limit = int(limit_raw)
            if limit <= 0:
                limit = None
        except (TypeError, ValueError):
            limit = None

    cur.execute("""
        SELECT
            s.symbol,
            q.name,
            f.sector,
            q.price,
            q.change_pct,
            s.base_score,
            s.ta_score,
            s.fund_score_growth AS fund_score,
            s.persistence_score,
            s.recovery_score,
            s.composite_score,
            s.composite_rank,
            t.ret_3m,
            t.ret_6m,
            t.pct_from_50ma,
            t.pct_from_200ma,
            t.dist_52w_high,
            t.vol_20d,
            f.pe_trailing,
            f.pe_forward,
            f.price_to_book,
            f.dividend_yield,
            f.roe,
            f.profit_margin,
            f.revenue_growth,
            cd.description
        FROM stock_scores s
        LEFT JOIN index_quotes q ON q.symbol = s.symbol
        LEFT JOIN fundamentals f ON f.symbol = s.symbol
        LEFT JOIN technicals t ON t.symbol = s.symbol
        LEFT JOIN company_descriptions cd ON cd.symbol = s.symbol
        WHERE s.score_date = (SELECT MAX(score_date) FROM stock_scores)
        AND s.composite_rank IS NOT NULL
        ORDER BY s.composite_rank ASC
    """)
    rows = [dict(r) for r in cur.fetchall()]

    if limit is not None:
        rows = rows[:limit]

    if rows:
        symbols = [r["symbol"] for r in rows]
        placeholders = ",".join("?" * len(symbols))
        cur.execute(f"""
            SELECT symbol, date, close
            FROM daily_closes
            WHERE close IS NOT NULL
              AND symbol IN ({placeholders})
            ORDER BY symbol, date
        """, symbols)
        by_sym = defaultdict(list)
        for r in cur.fetchall():
            by_sym[r["symbol"]].append(float(r["close"]))

        for row in rows:
            series = by_sym.get(row["symbol"], [])
            row["prices"] = series[-2520:] if series else []   # ~10 years

    conn.close()
    return jsonify({
        "screen": "composite",
        "count": len(rows),
        "limited": limit is not None,
        "limit": limit,
        "rows": rows
    })

@bp.route("/screens/growth")
def growth_screen():
    """Pure Growth screener.
    Ranks only stocks that have the required fundamental fields.
    Includes TA metrics and company description for the Expand view.
    """
    from db import get_setting
    from collections import defaultdict

    def w(key, default):
        try:
            return float(get_setting(key, default))
        except (TypeError, ValueError):
            return float(default)

    weights = {
        "rev": w("fund_rev", 30),
        "margin": w("fund_margin", 25),
        "roe": w("fund_roe", 20),
        "pe": w("fund_pe", 15),
        "pb": w("fund_pb", 5),
        "div": w("fund_div", 5),
    }
    total = sum(weights.values()) or 100
    for k in weights:
        weights[k] /= total

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            f.symbol,
            q.name,
            f.sector,
            f.revenue_growth,
            f.profit_margin,
            f.roe,
            f.pe_trailing,
            f.pe_forward,
            f.price_to_book,
            f.dividend_yield,
            q.price,
            q.change_pct,
            t.ret_3m,
            t.ret_6m,
            t.pct_from_50ma,
            t.pct_from_200ma,
            t.dist_52w_high,
            t.vol_20d,
            cd.description
        FROM fundamentals f
        LEFT JOIN index_quotes q ON q.symbol = f.symbol
        LEFT JOIN technicals t ON t.symbol = f.symbol
        LEFT JOIN company_descriptions cd ON cd.symbol = f.symbol
        WHERE f.revenue_growth IS NOT NULL
          AND f.profit_margin IS NOT NULL
          AND f.roe IS NOT NULL
    """)
    rows = [dict(r) for r in cur.fetchall()]

    def percentile(values, higher_is_better=True):
        clean = [(i, v) for i, v in enumerate(values) if v is not None]
        if not clean:
            return {}
        sorted_clean = sorted(clean, key=lambda x: x[1], reverse=not higher_is_better)
        n = len(sorted_clean)
        ranks = {}
        for idx, (orig_i, _) in enumerate(sorted_clean):
            ranks[orig_i] = 100.0 * (n - idx) / n
        return ranks

    rev_vals = [r["revenue_growth"] for r in rows]
    margin_vals = [r["profit_margin"] for r in rows]
    roe_vals = [r["roe"] for r in rows]
    pe_vals = [r["pe_trailing"] for r in rows]
    pb_vals = [r["price_to_book"] for r in rows]
    div_vals = [r["dividend_yield"] for r in rows]

    pr_rev = percentile(rev_vals, True)
    pr_margin = percentile(margin_vals, True)
    pr_roe = percentile(roe_vals, True)
    pr_pe = percentile(pe_vals, False)
    pr_pb = percentile(pb_vals, False)
    pr_div = percentile(div_vals, True)

    scored = []
    for i, r in enumerate(rows):
        score = (
            pr_rev.get(i, 50) * weights["rev"] +
            pr_margin.get(i, 50) * weights["margin"] +
            pr_roe.get(i, 50) * weights["roe"] +
            pr_pe.get(i, 50) * weights["pe"] +
            pr_pb.get(i, 50) * weights["pb"] +
            pr_div.get(i, 50) * weights["div"]
        )
        r["score"] = round(score, 2)
        scored.append(r)

    scored.sort(key=lambda x: -x["score"])
    for rank, r in enumerate(scored, 1):
        r["rank"] = rank

    # Apply Limit Lists
    limit_raw = get_setting("listLimit", "25")
    limit = None
    if limit_raw and str(limit_raw).lower() != "all":
        try:
            limit = int(limit_raw)
            if limit <= 0:
                limit = None
        except (TypeError, ValueError):
            limit = None

    if limit is not None:
        scored = scored[:limit]

    # Attach price history for sparklines
    if scored:
        symbols = [r["symbol"] for r in scored]
        placeholders = ",".join("?" * len(symbols))
        cur.execute(f"""
            SELECT symbol, date, close
            FROM daily_closes
            WHERE close IS NOT NULL AND symbol IN ({placeholders})
            ORDER BY symbol, date
        """, symbols)
        by_sym = defaultdict(list)
        for row in cur.fetchall():
            by_sym[row["symbol"]].append(float(row["close"]))
        for r in scored:
            series = by_sym.get(r["symbol"], [])
            r["prices"] = series[-2520:] if series else []

    conn.close()
    return jsonify({
        "screen": "growth",
        "count": len(scored),
        "rows": scored
    })

@bp.route("/screens/recovery")
def recovery_screen():
    """Return Recovery Screen candidates using Settings values.
    Applies min-price guard and returns 1-year price series + key indices.
    Used by Tool 4 and Tool 6.
    """
    try:
        lookback_months = int(get_setting("rec_lookback_months", "12"))
    except (TypeError, ValueError):
        lookback_months = 12

    try:
        min_drawdown = float(get_setting("rec_min_drawdown", "35"))
    except (TypeError, ValueError):
        min_drawdown = 35.0

    try:
        min_bounce = float(get_setting("rec_min_bounce", "15"))
    except (TypeError, ValueError):
        min_bounce = 15.0

    require_50ma = get_setting("rec_require_50ma", "1") == "1"

    try:
        min_mcap_m = float(get_setting("rec_min_mcap", "500"))
        min_mcap = min_mcap_m * 1_000_000
    except (TypeError, ValueError):
        min_mcap = 500_000_000

    try:
        min_price_pence = float(get_setting("rec_min_price", "50"))
        min_price = min_price_pence / 100.0
    except (TypeError, ValueError):
        min_price = 0.50

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT symbol, date, close
        FROM daily_closes
        WHERE close IS NOT NULL
        ORDER BY symbol, date
    """)
    by_sym = defaultdict(list)
    for r in cur.fetchall():
        by_sym[r["symbol"]].append((r["date"], float(r["close"])))

    cur.execute("""
        SELECT q.symbol, t.market_cap, q.name
        FROM index_quotes q
        LEFT JOIN technicals t ON t.symbol = q.symbol
    """)
    meta = {r["symbol"]: {"mcap": r["market_cap"], "name": r["name"]} for r in cur.fetchall()}

    cur.execute("SELECT MAX(date) FROM daily_ranks")
    rank_date = cur.fetchone()[0]
    ranks = {}
    if rank_date:
        cur.execute("SELECT symbol, rank FROM daily_ranks WHERE date = ?", (rank_date,))
        ranks = {r["symbol"]: r["rank"] for r in cur.fetchall()}

    cutoff = (datetime.now() - timedelta(days=lookback_months * 30)).strftime("%Y-%m-%d")
    candidates = []

    for sym, series in by_sym.items():
        if len(series) < 100:
            continue
        info = meta.get(sym, {})
        if min_mcap and (info.get("mcap") or 0) < min_mcap:
            continue

        dates = [d for d, c in series]
        closes = [c for d, c in series]

        window = [(d, c) for d, c in series if d >= cutoff]
        if not window:
            continue
        high_date, high_price = max(window, key=lambda x: x[1])
        high_idx = dates.index(high_date)

        post_high = closes[high_idx:]
        if not post_high:
            continue
        low_price = min(post_high)
        low_idx = high_idx + post_high.index(low_price)
        low_date = dates[low_idx]
        drawdown_pct = (low_price / high_price - 1) * 100
        if drawdown_pct > -min_drawdown:
            continue

        current = closes[-1]
        if current < min_price:
            continue

        bounce_pct = (current / low_price - 1) * 100
        if bounce_pct < min_bounce:
            continue

        if require_50ma and len(closes) >= 50:
            ma50 = sum(closes[-50:]) / 50
            if current <= ma50:
                continue

        series_start = max(0, len(series) - 252)
        price_series = closes[series_start:]
        series_dates = dates[series_start:]

        def find_idx(target_date):
            try:
                return series_dates.index(target_date)
            except ValueError:
                return None

        high_series_idx = find_idx(high_date)
        low_series_idx = find_idx(low_date)
        current_series_idx = len(price_series) - 1 if price_series else None

        candidates.append({
            "symbol": sym,
            "name": (info.get("name") or "")[:28],
            "high_date": high_date,
            "high_price": round(high_price, 2),
            "low_date": low_date,
            "low_price": round(low_price, 2),
            "drawdown_pct": round(drawdown_pct, 1),
            "bounce_pct": round(bounce_pct, 1),
            "current": round(current, 2),
            "rank": ranks.get(sym),
            "prices": price_series,
            "high_idx": high_series_idx,
            "low_idx": low_series_idx,
            "current_idx": current_series_idx
        })

    candidates.sort(key=lambda x: x["bounce_pct"], reverse=True)
    conn.close()

    return jsonify({
        "screen": "recovery",
        "count": len(candidates),
        "rows": candidates
    })

@bp.route("/screens/apestocks")
def apestocks_screen():
    """ApeStocks screener.
    Excludes:
      - price > ape_price (if ape_price > 0)
      - ret_3m < ape_3m
      - ret_6m < ape_6m
    Default sort: ret_3m DESC.
    Respects listLimit.
    """
    conn = get_db()
    cur = conn.cursor()

    def get_float(key, default=0.0):
        try:
            return float(get_setting(key, default))
        except (TypeError, ValueError):
            return float(default)

    max_price = get_float("ape_price", 0)
    min_3m    = get_float("ape_3m", 20)
    min_6m    = get_float("ape_6m", 20)

    limit_raw = get_setting("listLimit", "25")
    limit = None
    if limit_raw and str(limit_raw).lower() != "all":
        try:
            limit = int(limit_raw)
            if limit <= 0:
                limit = None
        except (TypeError, ValueError):
            limit = None

    filters = ["q.symbol IS NOT NULL"]
    params = []

    if max_price > 0:
        filters.append("(q.price IS NULL OR q.price <= ?)")
        params.append(max_price)

    filters.append("(t.ret_3m IS NULL OR t.ret_3m >= ?)")
    params.append(min_3m)

    filters.append("(t.ret_6m IS NULL OR t.ret_6m >= ?)")
    params.append(min_6m)

    where_sql = " AND ".join(filters)

    cur.execute(f"""
        SELECT
            q.symbol,
            q.name,
            f.sector,
            q.price,
            q.change_pct,
            t.ret_3m,
            t.ret_6m,
            t.pct_from_50ma,
            t.pct_from_200ma,
            t.dist_52w_high,
            t.market_cap,
            t.vol_20d,
            f.pe_trailing,
            f.pe_forward,
            f.price_to_book,
            f.dividend_yield,
            f.roe,
            f.profit_margin,
            f.revenue_growth,
            cd.description
        FROM index_quotes q
        LEFT JOIN fundamentals f ON f.symbol = q.symbol
        LEFT JOIN technicals t ON t.symbol = q.symbol
        LEFT JOIN company_descriptions cd ON cd.symbol = q.symbol
        WHERE {where_sql}
        ORDER BY t.ret_3m DESC NULLS LAST
    """, params)

    rows = [dict(r) for r in cur.fetchall()]

    if limit is not None:
        rows = rows[:limit]

    # Attach price history for sparklines
    if rows:
        symbols = [r["symbol"] for r in rows]
        placeholders = ",".join("?" * len(symbols))
        cur.execute(f"""
            SELECT symbol, date, close
            FROM daily_closes
            WHERE close IS NOT NULL AND symbol IN ({placeholders})
            ORDER BY symbol, date
        """, symbols)
        by_sym = defaultdict(list)
        for row in cur.fetchall():
            by_sym[row["symbol"]].append(float(row["close"]))
        for r in rows:
            series = by_sym.get(r["symbol"], [])
            r["prices"] = series[-2520:] if series else []

    conn.close()
    return jsonify({
        "screen": "apestocks",
        "count": len(rows),
        "rows": rows
    })


def _to_float(val, default=0.0):
    try:
        if val is None or str(val).strip() == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _percentile_map(items_by_sym, higher_is_better=True):
    """Returns {symbol: score_0_to_100} using average rank percentiles."""
    valid = [(sym, float(v)) for sym, v in items_by_sym.items() if v is not None]
    if not valid:
        return {}
    if len(valid) == 1:
        return {valid[0][0]: 50.0}

    valid.sort(key=lambda x: x[1], reverse=higher_is_better)
    n = len(valid)
    scores = {}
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

def _rsi_continuation_score(rsi_val):
    """Scores RSI(14) for 3-month momentum continuation (sweet spot ~60)."""
    if rsi_val is None:
        return None
    r = float(rsi_val)
    # Peaks at 100 around RSI=60, drops smoothly toward 0 at RSI=20 or RSI=95
    score = 100.0 - abs(r - 60.0) * 2.5
    return max(0.0, min(100.0, score))

def _safe_float(val, default=None):
    if val is None or val == "":
        return default
    try:
        num = float(val)
        return num if num == num else default
    except (TypeError, ValueError):
        return default


def _load_open_holdings_map(cur):
    """Return {symbol: {"avg_entry_price": float, "total_notional": float, "lot_count": int, "days_since_last_action": int | None}} for open lots."""
    cols = {row[1] for row in cur.execute("PRAGMA table_info(holdings)").fetchall()}
    if not cols or "symbol" not in cols:
        return {}

    shares_expr = "shares" if "shares" in cols else "0"
    for cand in ("avg_entry_price", "entry_price", "buy_price", "price"):
        if cand in cols:
            entry_expr = cand
            break
    else:
        entry_expr = "0"

    notional_expr = "notional" if "notional" in cols else "0"
    date_cols = [c for c in ("updated_at", "entry_date", "buy_date", "created_at", "date") if c in cols]
    date_select = f", {', '.join(date_cols)}" if date_cols else ""
    where_sql = "WHERE lower(COALESCE(status, 'open')) = 'open'" if "status" in cols else ""

    rows = cur.execute(f"""
        SELECT symbol, {shares_expr}, {entry_expr}, {notional_expr}{date_select}
        FROM holdings
        {where_sql}
    """).fetchall()

    now_naive = datetime.now()
    grouped = {}
    for row in rows:
        sym = row[0]
        shares, avg_entry, notional = row[1], row[2], row[3]
        extra_dates = row[4:] if date_cols else ()

        if not sym:
            continue
        key = str(sym).strip().upper()
        s = _safe_float(shares, 0.0) or 0.0
        entry = _safe_float(avg_entry, 0.0) or 0.0
        notl = _safe_float(notional, 0.0) or 0.0

        rec = grouped.setdefault(
            key,
            {
                "weighted_entry": 0.0,
                "shares_sum": 0.0,
                "entries": [],
                "total_notional": 0.0,
                "lot_count": 0,
                "latest_dt": None,
            },
        )
        rec["lot_count"] += 1
        if entry > 0:
            rec["entries"].append(entry)
            if s > 0:
                rec["weighted_entry"] += entry * s
                rec["shares_sum"] += s
        rec["total_notional"] += max(0.0, notl)

        for raw_d in extra_dates:
            parsed = _parse_dt(raw_d)
            if parsed is not None and (rec["latest_dt"] is None or parsed > rec["latest_dt"]):
                rec["latest_dt"] = parsed

    out = {}
    for key, rec in grouped.items():
        if rec["shares_sum"] > 0:
            avg_price = rec["weighted_entry"] / rec["shares_sum"]
        elif rec["entries"]:
            avg_price = sum(rec["entries"]) / len(rec["entries"])
        else:
            avg_price = 0.0

        days_since = None
        if rec["latest_dt"] is not None:
            days_since = max(0, (now_naive - rec["latest_dt"]).days)

        out[key] = {
            "avg_entry_price": avg_price,
            "total_notional": rec["total_notional"],
            "lot_count": rec["lot_count"],
            "days_since_last_action": days_since,
        }
    return out

def _parse_dt(val):
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    # Handle trailing Z for ISO timestamps
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    for fmt in _DATE_FMTS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=None) if dt.tzinfo else dt
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def _compute_mg3_action(
    row,
    holdings_map,
    base_notional=500.0,
    stop_loss_pct=-12.0,
    acc_cooldown_days=14,
    max_lots=2,
):
    sym = (row.get("symbol") or "").strip().upper()
    price = row.get("price")
    score = row.get("mg3_score")
    above_50ma = row.get("above_50ma")
    above_200ma = row.get("above_200ma")
    pos = holdings_map.get(sym)

    # Unowned position -> only BUY can trigger
    if not pos:
        if (
            price is not None
            and score is not None
            and float(score) >= 70.0
            and bool(above_50ma) is True
        ):
            return "BUY"
        return ""

    avg_entry = float(pos.get("avg_entry_price") or 0.0)
    total_notional = float(pos.get("total_notional") or 0.0)
    lot_count = int(pos.get("lot_count") or 1)
    days_since = pos.get("days_since_last_action")
    gain_pct = ((float(price) - avg_entry) / avg_entry * 100.0) if (price is not None and avg_entry > 0) else 0.0

    # 1. SELL (calibrated -12.0% stop-loss, score breakdown, or 200MA loss)
    if (
        (score is not None and float(score) < 30.0)
        or (price is not None and bool(above_200ma) is False)
        or (gain_pct <= float(stop_loss_pct))
    ):
        return "SELL"

    # 2. REDUCE disabled (backtests showed trimming on score/50MA dips cut winners short)

    # 3. ACCUMULATE (requires strong score, +5% gain, above 50MA, notional/lot cap, and cooldown)
    base_n = max(float(base_notional or 500.0), 1.0)
    cap_notional = base_n * 2.0
    cooldown_ok = (days_since is None) or (days_since >= int(acc_cooldown_days))
    size_ok = (total_notional < cap_notional) and (lot_count < int(max_lots))

    if (
        score is not None
        and float(score) >= 75.0
        and gain_pct >= 5.0
        and bool(above_50ma) is True
        and cooldown_ok
        and size_ok
    ):
        return "ACCUMULATE"

    # 4. HOLD
    return "HOLD"


@bp.route("/screens/3mgapes")
def screen_3mgapes():
    """3MGApes 3-month technical screener using technicals snapshot and mg3_* settings."""
    exch_param = (request.args.get("exch") or "ALL").strip().upper()
    if exch_param not in ("ALL", "100", "250"):
        exch_param = "ALL"

    max_price = _to_float(get_setting("mg3_price", "0"), 0.0)
    min_3m = _to_float(get_setting("mg3_3m", "10"), 10.0)
    min_6m = _to_float(get_setting("mg3_6m", "50"), 50.0)

    weights = {
        "roc3m": max(0.0, _to_float(get_setting("mg3_w_roc3m", "35"), 35.0)),
        "skip":  max(0.0, _to_float(get_setting("mg3_w_skip", "22"), 22.0)),
        "ma":    max(0.0, _to_float(get_setting("mg3_w_ma", "11"), 11.0)),
        "adx":   max(0.0, _to_float(get_setting("mg3_w_adx", "3"), 3.0)),
        "accel": max(0.0, _to_float(get_setting("mg3_w_accel", "29"), 29.0)),
        "w52":   max(0.0, _to_float(get_setting("mg3_w_52w", "0"), 0.0)),
        "vol":   max(0.0, _to_float(get_setting("mg3_w_vol", "0"), 0.0)),
    }
    total_w = sum(weights.values())
    if total_w <= 0:
        weights = {"roc3m": 35.0, "skip": 22.0, "ma": 11.0, "adx": 3.0, "accel": 29.0, "w52": 0.0, "vol": 0.0}
        total_w = 100.0

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
                SELECT
                    t.symbol,
                    t.ret_3m,
                    t.ret_6m,
                    t.roc_3m_skip10,
                    t.roc_6m_skip21,
                    t.dist_52w_high,
                    t.above_50ma,
                    t.pct_from_50ma,
                    t.above_200ma,
                    t.pct_from_200ma,
                    t.vol_20d,
                    t.rsi_14,
                    t.macd_hist,
                    t.adx_14,
                    t.atr_pct_14,
                    t.rvol_20,
                    t.obv_slope_20,
                    iq.name,
                    f.sector,
                    f.pe_trailing,
                    f.pe_forward,
                    f.price_to_book,
                    f.dividend_yield,
                    f.roe,
                    f.profit_margin,
                    f.revenue_growth,
                    t.market_cap,
                    ic.exch,
                    cd.description
                FROM technicals t
                LEFT JOIN fundamentals f ON f.symbol = t.symbol
                LEFT JOIN index_quotes iq ON iq.symbol = t.symbol
                LEFT JOIN company_descriptions cd ON cd.symbol = t.symbol
                LEFT JOIN (
                    SELECT symbol, GROUP_CONCAT(DISTINCT index_key) AS exch
                    FROM index_constituents
                    GROUP BY symbol
                ) ic ON ic.symbol = t.symbol
            """)
    
    tech_rows = [dict(r) for r in cur.fetchall()]

    # Latest close, prior close (for day %), and sparkline series from daily_closes
    cur.execute("""
        SELECT symbol, date, close
        FROM daily_closes
        WHERE close IS NOT NULL
        ORDER BY symbol, date
    """)
    prices_by_sym = defaultdict(list)
    for r in cur.fetchall():
        prices_by_sym[r["symbol"]].append(float(r["close"]))

    conn.close()

    candidates = []
    for row in tech_rows:
        sym = row["symbol"]
        series = prices_by_sym.get(sym, [])
        price = series[-1] if series else None
        prev_price = series[-2] if len(series) >= 2 else None
        change_pct = ((price / prev_price - 1.0) * 100.0) if (price is not None and prev_price) else None

        exch_val = str(row.get("exch") or "").strip()
        if exch_param != "ALL" and exch_val != exch_param:
            continue

        if max_price > 0 and (price is None or price > max_price):
            continue
        if min_3m != 0 and (row["ret_3m"] is None or row["ret_3m"] < min_3m):
            continue
        if min_6m != 0 and (row["ret_6m"] is None or row["ret_6m"] < min_6m):
            continue

        row["price"] = price
        row["change_pct"] = change_pct
        row["exch"] = exch_val
        row["prices"] = series
        candidates.append(row)

    if not candidates:
        return jsonify({"rows": []})

    # Build percentile maps across filtered candidates
    p_roc3m = _percentile_map({r["symbol"]: r["ret_3m"] for r in candidates}, True)
    p_skip10 = _percentile_map({r["symbol"]: r["roc_3m_skip10"] for r in candidates}, True)
    p_skip21 = _percentile_map({r["symbol"]: r["roc_6m_skip21"] for r in candidates}, True)
    p_ma50 = _percentile_map({r["symbol"]: r["pct_from_50ma"] for r in candidates}, True)
    p_ma200 = _percentile_map({r["symbol"]: r["pct_from_200ma"] for r in candidates}, True)
    p_adx = _percentile_map({r["symbol"]: r["adx_14"] for r in candidates}, True)
    p_macd = _percentile_map({r["symbol"]: r["macd_hist"] for r in candidates}, True)
    p_rsi = _percentile_map({r["symbol"]: _rsi_continuation_score(r["rsi_14"]) for r in candidates}, True)
    p_52w = _percentile_map({r["symbol"]: r["dist_52w_high"] for r in candidates}, True)
    p_rvol = _percentile_map({r["symbol"]: r["rvol_20"] for r in candidates}, True)
    p_obv = _percentile_map({r["symbol"]: r["obv_slope_20"] for r in candidates}, True)
    p_atr_low = _percentile_map({r["symbol"]: r["atr_pct_14"] for r in candidates}, False)
    p_vol20_low = _percentile_map({r["symbol"]: r["vol_20d"] for r in candidates}, False)

    def blend(sym, keys_and_maps):
        parts = []
        for mp in keys_and_maps:
            v = mp.get(sym)
            if v is not None:
                parts.append(v)
        return (sum(parts) / len(parts)) if parts else None

    results = []
    for r in candidates:
        sym = r["symbol"]

        s_roc3m = p_roc3m.get(sym)
        s_skip = blend(sym, [p_skip10, p_skip21])

        ma_parts = [v for v in (p_ma50.get(sym), p_ma200.get(sym)) if v is not None]
        s_ma = (sum(ma_parts) / len(ma_parts)) if ma_parts else None
        if s_ma is not None:
            ma_bonus = (2.5 if r.get("above_50ma") else 0.0) + (2.5 if r.get("above_200ma") else 0.0)
            s_ma = min(100.0, s_ma + ma_bonus)

        s_adx = p_adx.get(sym)
        s_accel = blend(sym, [p_macd, p_rsi])
        s_52w = p_52w.get(sym)
        s_vol = blend(sym, [p_rvol, p_obv, p_atr_low, p_vol20_low])

        component_scores = {
            "roc3m": s_roc3m,
            "skip": s_skip,
            "ma": s_ma,
            "adx": s_adx,
            "accel": s_accel,
            "w52": s_52w,
            "vol": s_vol,
        }

        weighted_sum = 0.0
        used_weight = 0.0
        for k, w in weights.items():
            sc = component_scores.get(k)
            if sc is not None and w > 0:
                weighted_sum += sc * w
                used_weight += w

        mg3_score = (weighted_sum / used_weight) if used_weight > 0 else 0.0
        r["mg3_score"] = round(mg3_score, 2)
        results.append(r)

    conn = sqlite3.connect(DB_PATH, timeout=30)
    cur = conn.cursor()
    holdings_map = _load_open_holdings_map(cur)
    # Optional: read 'notional' setting if you store one, else default to 500.0
    base_notional = 500.0
    conn.close()

    by_sym = {((r.get("symbol") or "").strip().upper()): r for r in results}

    # Ensure open holdings are evaluated even if outside screener filters
    for sym, pos in holdings_map.items():
        if sym not in by_sym:
            # Build a minimal row from latest price/snapshot if available, or skip if no price exists
            pass

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    holdings_map = _load_open_holdings_map(cur)
    base_notional = max(_to_float(get_setting("notional", "500.0"), 500.0), 1.0)
    conn.close()

    for r in results:
        if "above_50ma" in r and r["above_50ma"] is not None:
            r["above_50ma"] = bool(r["above_50ma"])
        if "above_200ma" in r and r["above_200ma"] is not None:
            r["above_200ma"] = bool(r["above_200ma"])
        r["action"] = _compute_mg3_action(r, holdings_map, base_notional=base_notional)

    results.sort(key=lambda x: x["mg3_score"], reverse=True)
    return jsonify({"rows": results})