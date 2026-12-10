# scripts/dump_portfolio_positions.py
# NAME: Dump Portfolio Positions
# DESC: Prints all rows from portfolio_positions ordered by symbol.
# DETAIL: Read-only inspection script for portfolio_positions in ape_stock.db.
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
        "SELECT name FROM sqlite_master WHERE type='table' AND name='portfolio_positions'"
    ).fetchone()
    if not tbl:
        print("Table 'portfolio_positions' not found.")
        conn.close()
        return

    rows = cur.execute(
        """
        SELECT symbol, name, quantity, avg_cost, updated
        FROM portfolio_positions
        ORDER BY symbol ASC
        """
    ).fetchall()
    conn.close()

    print(f"Total rows in portfolio_positions: {len(rows)}")
    if not rows:
        return

    print(f"{'Symbol':<12} {'Quantity':>12} {'AvgCost':>12} {'TotalCost':>12} {'Updated':<19} {'Name'}")
    print("-" * 96)
    for r in rows:
        qty = float(r["quantity"] or 0.0)
        avg = float(r["avg_cost"] or 0.0)
        tot = qty * avg
        print(
            f"{str(r['symbol'] or ''):<12} {qty:>12.4f} {avg:>12.4f} {tot:>12.2f} "
            f"{str(r['updated'] or '')[:19]:<19} {str(r['name'] or '')}"
        )


if __name__ == "__main__":
    main()