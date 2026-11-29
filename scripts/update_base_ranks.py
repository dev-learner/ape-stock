# scripts/update_base_ranks.py
# NAME: Update Base Ranks
# DESC: Calculates the balanced base score and global rank (1 = best).
# DETAIL: Momentum/Trend 40%, Quality 30%, Valuation 20%, Liquidity & Risk 10%.
#         Reads TA fields from technicals, price from index_quotes, fundamentals from fundamentals.
#         Writes base_score and base_rank. Safe to re-run.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: scores

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def percentile_rank(values, higher_is_better=True):
    clean = [v for v in values if v is not None]
    if not clean:
        return {}
    sorted_vals = sorted(clean, reverse=not higher_is_better)
    n = len(sorted_vals)
    ranks = {}
    for i, v in enumerate(sorted_vals):
        ranks[v] = ranks.get(v, 100.0 * (n - i) / n)
    return ranks

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT
            q.symbol,
            t.ret_3m,
            t.ret_6m,
            t.pct_from_50ma,
            t.pct_from_200ma,
            t.dist_52w_high,
            t.market_cap,
            t.avg_volume,
            q.price,
            f.roe,
            f.operating_margin,
            f.revenue_growth,
            f.pe_trailing,
            f.price_to_book
        FROM index_quotes q
        LEFT JOIN technicals t ON t.symbol = q.symbol
        LEFT JOIN fundamentals f ON f.symbol = q.symbol
        WHERE q.symbol IS NOT NULL
    """)
    rows = cur.fetchall()
    if not rows:
        print("No data.")
        conn.close()
        return

    metrics = {
        "ret_3m": [], "ret_6m": [], "pct_50": [], "pct_200": [],
        "roe": [], "op_margin": [], "rev_growth": [],
        "pe": [], "pb": [], "adv": [], "dist_high": []
    }

    data = []
    for r in rows:
        adv = None
        if r["price"] and r["avg_volume"]:
            adv = (r["price"] / 100.0) * r["avg_volume"]

        item = {
            "symbol": r["symbol"],
            "ret_3m": r["ret_3m"],
            "ret_6m": r["ret_6m"],
            "pct_50": r["pct_from_50ma"],
            "pct_200": r["pct_from_200ma"],
            "roe": r["roe"],
            "op_margin": r["operating_margin"],
            "rev_growth": r["revenue_growth"],
            "pe": r["pe_trailing"],
            "pb": r["price_to_book"],
            "adv": adv,
            "dist_high": r["dist_52w_high"]
        }
        data.append(item)
        for k in metrics:
            if item[k] is not None:
                metrics[k].append(item[k])

    pr = {
        "ret_3m": percentile_rank(metrics["ret_3m"], True),
        "ret_6m": percentile_rank(metrics["ret_6m"], True),
        "pct_50": percentile_rank(metrics["pct_50"], True),
        "pct_200": percentile_rank(metrics["pct_200"], True),
        "roe": percentile_rank(metrics["roe"], True),
        "op_margin": percentile_rank(metrics["op_margin"], True),
        "rev_growth": percentile_rank(metrics["rev_growth"], True),
        "pe": percentile_rank(metrics["pe"], False),
        "pb": percentile_rank(metrics["pb"], False),
        "adv": percentile_rank(metrics["adv"], True),
        "dist_high": percentile_rank(metrics["dist_high"], False)
    }

    def score_of(item, key):
        v = item[key]
        return pr[key].get(v, 50.0) if v is not None else 50.0

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    scored = []

    for item in data:
        mom = (score_of(item, "ret_3m") + score_of(item, "ret_6m") +
               score_of(item, "pct_50") + score_of(item, "pct_200")) / 4.0
        qual = (score_of(item, "roe") + score_of(item, "op_margin") +
                score_of(item, "rev_growth")) / 3.0
        val = (score_of(item, "pe") + score_of(item, "pb")) / 2.0
        liq = (score_of(item, "adv") + score_of(item, "dist_high")) / 2.0

        base = (mom * 0.40) + (qual * 0.30) + (val * 0.20) + (liq * 0.10)
        scored.append((item["symbol"], round(base, 2)))

    scored.sort(key=lambda x: -x[1])
    rank_map = {sym: i for i, (sym, _) in enumerate(scored, 1)}

    for sym, base in scored:
        cur.execute("""
            INSERT INTO stock_scores (symbol, score_date, base_score, base_rank)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(symbol, score_date) DO UPDATE SET
                base_score = excluded.base_score,
                base_rank = excluded.base_rank
        """, (sym, today, base, rank_map[sym]))

    conn.commit()
    conn.close()
    print(f"Base ranks written for {len(scored)} symbols on {today}.")
    print("Top 10:")
    for i, (sym, sc) in enumerate(scored[:10], 1):
        print(f"  {i:2}. {sym:<8} {sc}")

if __name__ == "__main__":
    main()