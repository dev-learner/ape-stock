# scripts/update_base_ranks.py
# NAME: Update Base Ranks
# DESC: Assigns a simple 1-N rank by market cap descending (largest = 1).
# DETAIL: No scoring, no weights, no exclusions. Every stock with a market cap receives a base_rank.
#         base_score column is no longer written. Safe to re-run.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: scores

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Pull market caps
    cur.execute("""
        SELECT symbol, market_cap
        FROM technicals
        WHERE symbol IS NOT NULL
          AND market_cap IS NOT NULL
        ORDER BY market_cap DESC
    """)
    rows = cur.fetchall()

    if not rows:
        print("No market cap data.")
        conn.close()
        return

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for rank, row in enumerate(rows, 1):
        cur.execute("""
            INSERT INTO stock_scores (symbol, score_date, base_rank)
            VALUES (?, ?, ?)
            ON CONFLICT(symbol, score_date) DO UPDATE SET
                base_rank = excluded.base_rank
        """, (row["symbol"], today, rank))

    conn.commit()
    conn.close()

    print(f"Base ranks (market cap) written for {len(rows)} symbols on {today}.")
    print("Top 10:")
    for i, row in enumerate(rows[:10], 1):
        print(f"  {i:2}. {row['symbol']:<8} {row['market_cap']:,}")

if __name__ == "__main__":
    main()