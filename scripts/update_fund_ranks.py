# scripts/update_fund_ranks.py
# NAME: Update Fund Ranks
# DESC: Pure fundamentals rank (1 = best). ROE 25%, Op Margin 20%, Rev Growth 15%, PE 15%, P/B 15%, Div Yield 10%.
# DETAIL: Higher better for ROE/margin/growth/yield; lower better for PE and P/B. Nulls scored as median. Safe to re-run.
# ALLOW_DELETE: 0
# RUN: Tool2

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def percentile_rank(values, higher_is_better=True):
    """Percentile rank 0-100. Ties get average rank."""
    clean = [(i, v) for i, v in enumerate(values) if v is not None]
    if not clean:
        return {}
    # Sort for ranking
    sorted_clean = sorted(clean, key=lambda x: x[1], reverse=not higher_is_better)
    n = len(sorted_clean)
    ranks = {}
    i = 0
    while i < n:
        j = i
        while j < n and sorted_clean[j][1] == sorted_clean[i][1]:
            j += 1
        # average percentile for ties
        avg_pct = 100.0 * (n - (i + j - 1) / 2.0) / n
        for k in range(i, j):
            ranks[sorted_clean[k][0]] = avg_pct
        i = j
    return ranks

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Ensure columns
    for col, typ in [("fund_score", "REAL"), ("fund_rank", "INTEGER")]:
        try:
            cur.execute(f"ALTER TABLE stock_scores ADD COLUMN {col} {typ}")
        except sqlite3.OperationalError:
            pass

    cur.execute("""
        SELECT symbol, roe, profit_margin, revenue_growth,
               pe_trailing, price_to_book, dividend_yield
        FROM fundamentals
        WHERE symbol IS NOT NULL
    """)
    rows = list(cur.fetchall())
    if not rows:
        print("No fundamentals data.")
        conn.close()
        return

    # Collect values (use operating margin if available, else profit_margin)
    symbols = []
    roe_vals, margin_vals, growth_vals = [], [], []
    pe_vals, pb_vals, div_vals = [], [], []

    for r in rows:
        symbols.append(r["symbol"])
        roe_vals.append(r["roe"])
        margin_vals.append(r["profit_margin"])
        growth_vals.append(r["revenue_growth"])
        pe_vals.append(r["pe_trailing"])
        pb_vals.append(r["price_to_book"])
        div_vals.append(r["dividend_yield"])

    # Percentiles (index-based)
    pr_roe = percentile_rank(roe_vals, True)
    pr_margin = percentile_rank(margin_vals, True)
    pr_growth = percentile_rank(growth_vals, True)
    pr_pe = percentile_rank(pe_vals, False)      # lower PE better
    pr_pb = percentile_rank(pb_vals, False)      # lower P/B better
    pr_div = percentile_rank(div_vals, True)

    def score_at(idx, pr_dict):
        return pr_dict.get(idx, 50.0)

    scored = []
    for i, sym in enumerate(symbols):
        fund = (
            score_at(i, pr_roe) * 0.25 +
            score_at(i, pr_margin) * 0.20 +
            score_at(i, pr_growth) * 0.15 +
            score_at(i, pr_pe) * 0.15 +
            score_at(i, pr_pb) * 0.15 +
            score_at(i, pr_div) * 0.10
        )
        scored.append((sym, round(fund, 2)))

    # Rank 1 = highest score
    scored.sort(key=lambda x: -x[1])
    rank_map = {sym: rank for rank, (sym, _) in enumerate(scored, 1)}

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for sym, fund in scored:
        cur.execute("""
            INSERT INTO stock_scores (symbol, score_date, fund_score, fund_rank)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(symbol, score_date) DO UPDATE SET
                fund_score = excluded.fund_score,
                fund_rank = excluded.fund_rank
        """, (sym, today, fund, rank_map[sym]))

    conn.commit()
    conn.close()

    print(f"Fund ranks written for {len(scored)} symbols on {today}.")
    print("Top 10:")
    for i, (sym, sc) in enumerate(scored[:10], 1):
        print(f"  {i:2}. {sym:<8} {sc}")
    print("Bottom 5:")
    for sym, sc in scored[-5:]:
        print(f"  {rank_map[sym]:3}. {sym:<8} {sc}")

if __name__ == "__main__":
    main()