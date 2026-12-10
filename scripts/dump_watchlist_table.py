# scripts/dump_watchlist_table.py
# NAME: Dump Watchlist Table
# DESC: Prints all rows from the watchlist table ordered by symbol.
# DETAIL: Read-only inspection script for watchlist table in ape_stock.db.
# ALLOW_DELETE: 1
# RUN: Tool2
# CATEGORY: dumps

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"


def main() -> None:
    if not DB_PATH.exists():
        print(f"Database not found: {DB_PATH}")
        return

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    tbl = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='watchlist'"
    ).fetchone()
    if not tbl:
        print("Table 'watchlist' not found.")
        conn.close()
        return

    rows = cur.execute(
        """
        SELECT symbol, added, added_price, news_count, news_snippets, news_checked_at
        FROM watchlist
        ORDER BY symbol ASC
        """
    ).fetchall()
    conn.close()

    print(f"Total rows in watchlist: {len(rows)}")
    if not rows:
        return

    print(f"{'Symbol':<12} {'Added':>12} {'Added Price':>12} {'News Count':>12} {'News Snippets':<19} {'News Checked at':<12}")
    print("-" * 79)
    for r in rows:
        print(
            f"{str(r['symbol'] or ''):<12} {qty:>12.4f} {avg:>12.4f} {tot:>12.2f} "
            f"{str(r['updated'] or '')[:19]:<19} {str(r['name'] or '')}"
        )


if __name__ == "__main__":
    main()