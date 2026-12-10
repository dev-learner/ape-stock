# scripts/dump_portfolio_transactions.py
# NAME: Dump Portfolio Transactions
# DESC: Prints all rows from portfolio_transactions ordered chronologically.
# DETAIL: Read-only inspection script for portfolio_transactions in ape_stock.db.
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
        "SELECT name FROM sqlite_master WHERE type='table' AND name='portfolio_transactions'"
    ).fetchone()
    if not tbl:
        print("Table 'portfolio_transactions' not found.")
        conn.close()
        return

    rows = cur.execute(
        """
        SELECT id, ts, type, symbol, name, quantity, price, stamp_pct, costs, cash_impact, rank_at_date, notes, created
        FROM portfolio_transactions
        ORDER BY ts ASC, id ASC
        """
    ).fetchall()
    conn.close()

    print(f"Total rows in portfolio_transactions: {len(rows)}")
    if not rows:
        return

    print(
        f"{'ID':>4} {'Date/TS':<19} {'Type':<8} {'Symbol':<10} {'Qty':>10} {'Price':>10} "
        f"{'Stamp%':>7} {'Costs':>8} {'CashImp':>10} {'Rank':>5} {'Notes / Name'}"
    )
    print("-" * 124)
    for r in rows:
        qty_s = f"{r['quantity']:.4f}" if r["quantity"] is not None else ""
        px_s = f"{r['price']:.4f}" if r["price"] is not None else ""
        st_s = f"{r['stamp_pct']:.2f}" if r["stamp_pct"] is not None else ""
        co_s = f"{r['costs']:.2f}" if r["costs"] is not None else "0.00"
        ci_s = f"{r['cash_impact']:.2f}" if r["cash_impact"] is not None else ""
        rk_s = str(r["rank_at_date"]) if r["rank_at_date"] is not None else ""
        extra = r["notes"] or r["name"] or ""
        print(
            f"{r['id']:>4} {str(r['ts'] or '')[:19]:<19} {str(r['type'] or ''):<8} "
            f"{str(r['symbol'] or ''):<10} {qty_s:>10} {px_s:>10} {st_s:>7} {co_s:>8} "
            f"{ci_s:>10} {rk_s:>5} {extra}"
        )


if __name__ == "__main__":
    main()