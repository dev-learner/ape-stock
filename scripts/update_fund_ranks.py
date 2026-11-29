# scripts/update_fund_ranks.py
# NAME: Update Fund Ranks
# DESC: Pure fundamentals ranks for all four styles (Growth, Balanced, Income, Quality).
# DETAIL: Calculates percentile scores using the style weight sets, then ranks each style
#         (1 = best). Nulls are treated as median. Writes fund_score_* and fund_rank_* columns.
#         Safe to re-run. Uses the same weight sets defined in tool9.js FUND_DEFAULTS.
# ALLOW_DELETE: 0
# RUN: Tool2

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

# Weight sets (must stay in sync with static/js/tool9.js FUND_DEFAULTS)
STYLES = {
    "growth":   {"rev": 30, "margin": 25, "roe": 20, "pe": 15, "pb": 5,  "div": 5},
    "balanced": {"rev": 15, "margin": 20, "roe": 25, "pe": 15, "pb": 15, "div": 10},
    "income":   {"rev": 10, "margin": 15, "roe": 20, "pe": 15, "pb": 10, "div": 30},
    "quality":  {"rev": 15, "margin": 25, "roe": 30, "pe": 15, "pb": 10, "div": 5},
}

def percentile_rank(values, higher_is_better=True):
    """Percentile rank 0-100. Ties get the average rank. Nulls are ignored."""
    clean = [(i, v) for i, v in enumerate(values) if v is not None]
    if not clean:
        return {}
    sorted_clean = sorted(clean, key=lambda x: x[1], reverse=not higher_is_better)
    n = len(sorted_clean)
    ranks = {}
    i = 0
    while i < n:
        j = i
        while j < n and sorted_clean[j][1] == sorted_clean[i][1]:
            j += 1
        avg_pct = 100.0 * (n - (i + j - 1) / 2.0) / n
        for k in range(i, j):
            ranks[sorted_clean[k][0]] = avg_pct
        i = j
    return ranks

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Load fundamentals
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

    # Pre-compute percentiles once (re-used for every style)
    pr_roe    = percentile_rank(roe_vals, True)
    pr_margin = percentile_rank(margin_vals, True)
    pr_growth = percentile_rank(growth_vals, True)
    pr_pe     = percentile_rank(pe_vals, False)      # lower is better
    pr_pb     = percentile_rank(pb_vals, False)      # lower is better
    pr_div    = percentile_rank(div_vals, True)

    def score_at(idx, pr_dict, is_income_yield=False, raw_value=None):
        """Return percentile score. For Income style, a null/zero yield scores 0."""
        if is_income_yield and (raw_value is None or raw_value <= 0):
            return 0.0
        return pr_dict.get(idx, 50.0)
    
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Calculate and store each style
    for style_name, weights in STYLES.items():
        scored = []
        for i, sym in enumerate(symbols):
            is_income = (style_name == "income")
            fund = (
                score_at(i, pr_growth) * (weights["rev"]    / 100.0) +
                score_at(i, pr_margin) * (weights["margin"] / 100.0) +
                score_at(i, pr_roe)    * (weights["roe"]    / 100.0) +
                score_at(i, pr_pe)     * (weights["pe"]     / 100.0) +
                score_at(i, pr_pb)     * (weights["pb"]     / 100.0) +
                score_at(i, pr_div, is_income_yield=is_income, raw_value=div_vals[i]) * (weights["div"] / 100.0)
            )
            scored.append((sym, round(fund, 2)))

        # Rank 1 = highest score
        scored.sort(key=lambda x: -x[1])
        rank_map = {sym: rank for rank, (sym, _) in enumerate(scored, 1)}

        # Write this style’s columns
        score_col = f"fund_score_{style_name}"
        rank_col  = f"fund_rank_{style_name}"

        for sym, fund in scored:
            cur.execute(f"""
                INSERT INTO stock_scores (symbol, score_date, {score_col}, {rank_col})
                VALUES (?, ?, ?, ?)
                ON CONFLICT(symbol, score_date) DO UPDATE SET
                    {score_col} = excluded.{score_col},
                    {rank_col}  = excluded.{rank_col}
            """, (sym, today, fund, rank_map[sym]))

        print(f"{style_name.capitalize():8} ranks written. Top 5:")
        for i, (sym, sc) in enumerate(scored[:5], 1):
            print(f"  {i}. {sym:<8} {sc}")

    conn.commit()
    conn.close()
    print(f"\nAll four style ranks written for {len(symbols)} symbols on {today}.")

if __name__ == "__main__":
    main()