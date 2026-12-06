# scripts/dump_index_constituents.py
# NAME: Dump Index Constituents
# DESC: Prints every row from the index_constituents table.
# DETAIL: Diagnostic dump of all FTSE symbols that have been loaded. Read-only.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: dumps

"""
Dump Index Constituents
--------------------------
Prints the contents of the index_constituents table (100, 250, etc.).
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT * FROM index_constituents ORDER BY index_key, symbol")
    rows = cur.fetchall()

    if not rows:
        print("No rows in index_constituents.")
    else:
        print(f"{'Symbol':<12} {'Market':<10}")
        print("-" * 80)
        for r in rows:
            print(f"{r['symbol']:<12} {r['index_key']:<10}")

    print(f"\nTotal: {len(rows)}")
    conn.close()

if __name__ == "__main__":
    main()