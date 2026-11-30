# scripts/growth_weight_grid.py
# NAME: Growth Weight Grid Test
# DESC: Grid-tests Growth screener weight combinations using fundamentals_history and forward returns.
# DETAIL: Evaluates top-20 forward 6-month and 12-month returns for different weight sets.
#         Read-only. Results printed to console.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: analysis

import sqlite3
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict
import itertools

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def percentile_rank(values, higher_is_better=True):
    clean = [(i, v) for i, v in enumerate(values) if v is not None]
    if not clean:
        return {}
    sorted_clean = sorted(clean, key=lambda x: x[1], reverse=not higher_is_better)
    n = len(sorted_clean)
    ranks = {}
    for idx, (orig_i, _) in enumerate(sorted_clean):
        ranks[orig_i] = 100.0 * (n - idx) / n
    return ranks

def get_forward_return(by_sym, symbol, as_of, months):
    series = by_sym.get(symbol, [])
    if not series:
        return None
    # Find price on or just after as_of
    start_price = None
    start_idx = None
    for i, (d, c) in enumerate(series):
        if d >= as_of:
            start_price = c
            start_idx = i
            break
    if start_price is None or start_idx is None:
        return None
    target = (datetime.fromisoformat(as_of) + timedelta(days=months * 30)).strftime("%Y-%m-%d")
    end_price = None
    for d, c in series[start_idx:]:
        if d >= target:
            end_price = c
            break
    if end_price is None and series:
        end_price = series[-1][1]
    if end_price is None or start_price == 0:
        return None
    return (end_price / start_price - 1) * 100

def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    print("Loading price history...")
    cur.execute("SELECT symbol, date, close FROM daily_closes WHERE close IS NOT NULL ORDER BY symbol, date")
    by_sym = defaultdict(list)
    for r in cur.fetchall():
        by_sym[r["symbol"]].append((r["date"], r["close"]))

    print("Loading fundamentals history...")
    cur.execute("""
        SELECT date, symbol, revenue_growth, profit_margin, roe,
               pe_trailing, price_to_book, dividend_yield
        FROM fundamentals_history
        WHERE revenue_growth IS NOT NULL
          AND profit_margin IS NOT NULL
          AND roe IS NOT NULL
        ORDER BY date
    """)
    hist = defaultdict(list)
    dates = set()
    for r in cur.fetchall():
        hist[r["date"]].append(dict(r))
        dates.add(r["date"])

    dates = sorted(dates)
    if len(dates) < 2:
        print("Not enough fundamentals history.")
        return

    # Use dates that have at least 6 months of forward prices
    test_dates = [d for d in dates if d <= (datetime.now() - timedelta(days=200)).strftime("%Y-%m-%d")]
    if not test_dates:
        test_dates = dates[-3:]  # fallback

    print(f"Testing on {len(test_dates)} historical dates...")

    # Weight grid (sums to 100, step 10)
    steps = [0, 10, 20, 30, 40, 50]
    keys = ["rev", "margin", "roe", "pe", "pb", "div"]
    grid = []
    for combo in itertools.product(steps, repeat=6):
        if sum(combo) == 100:
            grid.append(dict(zip(keys, combo)))

    print(f"Grid size: {len(grid)} weight combinations")

    results = []
    for weights in grid:
        total_6m = []
        total_12m = []
        for dt in test_dates[-5:]:  # limit to recent dates for speed
            rows = hist.get(dt, [])
            if len(rows) < 30:
                continue

            rev = [r["revenue_growth"] for r in rows]
            margin = [r["profit_margin"] for r in rows]
            roe = [r["roe"] for r in rows]
            pe = [r["pe_trailing"] for r in rows]
            pb = [r["price_to_book"] for r in rows]
            div = [r["dividend_yield"] for r in rows]

            pr_rev = percentile_rank(rev, True)
            pr_margin = percentile_rank(margin, True)
            pr_roe = percentile_rank(roe, True)
            pr_pe = percentile_rank(pe, False)
            pr_pb = percentile_rank(pb, False)
            pr_div = percentile_rank(div, True)

            scored = []
            for i, r in enumerate(rows):
                score = (
                    pr_rev.get(i, 50) * weights["rev"] +
                    pr_margin.get(i, 50) * weights["margin"] +
                    pr_roe.get(i, 50) * weights["roe"] +
                    pr_pe.get(i, 50) * weights["pe"] +
                    pr_pb.get(i, 50) * weights["pb"] +
                    pr_div.get(i, 50) * weights["div"]
                ) / 100.0
                scored.append((r["symbol"], score))

            scored.sort(key=lambda x: -x[1])
            top = [s for s, _ in scored[:20]]

            for sym in top:
                ret6 = get_forward_return(by_sym, sym, dt, 6)
                ret12 = get_forward_return(by_sym, sym, dt, 12)
                if ret6 is not None:
                    total_6m.append(ret6)
                if ret12 is not None:
                    total_12m.append(ret12)

        if total_6m:
            avg6 = sum(total_6m) / len(total_6m)
            avg12 = sum(total_12m) / len(total_12m) if total_12m else None
            results.append((weights, avg6, avg12, len(total_6m)))

    results.sort(key=lambda x: -(x[1] or -999))

    print("\nTop 15 weight sets by average 6-month forward return (top 20 names):")
    print(f"{'Rev':>4} {'Mgn':>4} {'ROE':>4} {'PE':>4} {'P/B':>4} {'Div':>4}  {'6m Avg':>8} {'12m Avg':>8} {'N':>5}")
    print("-" * 60)
    for w, a6, a12, n in results[:15]:
        print(f"{w['rev']:4.0f} {w['margin']:4.0f} {w['roe']:4.0f} {w['pe']:4.0f} {w['pb']:4.0f} {w['div']:4.0f}  "
              f"{a6:8.1f} {a12 or 0:8.1f} {n:5d}")

    conn.close()
    print("\nDone.")

if __name__ == "__main__":
    main()