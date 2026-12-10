# scripts/mg3_data_audit.py
# NAME: 3MGApes Historical Data Audit
# DESC: Checks SQLite history coverage and missing fields needed for 3MGApes criteria and grid backtesting.
# DETAIL: Inspects price history depth, volume/OHLC availability, and supporting tables/columns for
#         3m %, 6m %, Skip, MA, ADX, Accel, 52w, and Vol across symbols. Read-only.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: analysis

import sqlite3
from pathlib import Path
from collections import defaultdict

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"


def get_tables_and_cols(cur: sqlite3.Cursor) -> dict[str, list[str]]:
    tables = [
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    ]
    schema = {}
    for t in tables:
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        schema[t] = cols
    return schema


def pick_price_source(schema: dict[str, list[str]]):
    preferred = ["daily_closes", "price_history", "prices", "ohlcv", "bars"]
    ordered_tables = [t for t in preferred if t in schema] + [
        t for t in schema if t not in preferred
    ]

    for tbl in ordered_tables:
        cols_lower = {c.lower(): c for c in schema[tbl]}
        sym_col = next((cols_lower[k] for k in ("symbol", "ticker") if k in cols_lower), None)
        date_col = next(
            (cols_lower[k] for k in ("date", "bar_date", "dt", "timestamp", "ts") if k in cols_lower),
            None,
        )
        close_col = next(
            (cols_lower[k] for k in ("close", "adj_close", "price") if k in cols_lower),
            None,
        )
        if sym_col and date_col and close_col:
            return {
                "table": tbl,
                "symbol": sym_col,
                "date": date_col,
                "close": close_col,
                "open": next((cols_lower[k] for k in ("open",) if k in cols_lower), None),
                "high": next((cols_lower[k] for k in ("high",) if k in cols_lower), None),
                "low": next((cols_lower[k] for k in ("low",) if k in cols_lower), None),
                "volume": next((cols_lower[k] for k in ("volume", "vol") if k in cols_lower), None),
            }
    return None


def main():
    if not DB_PATH.exists():
        print(f"Database not found at: {DB_PATH}")
        return

    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()

    schema = get_tables_and_cols(cur)
    print("=== 3MGApes Historical Data Audit ===")
    print(f"DB: {DB_PATH}")
    print(f"Tables found ({len(schema)}): {', '.join(schema.keys()) if schema else 'none'}\n")

    src = pick_price_source(schema)
    if not src:
        print("MISSING: No price history table found with symbol/date/close columns.")
        conn.close()
        return

    tbl = src["table"]
    sym = src["symbol"]
    dt = src["date"]
    close = src["close"]
    vol = src["volume"]
    high = src["high"]
    low = src["low"]

    print(
        f"Price source: {tbl} "
        f"(sym={sym}, date={dt}, close={close}, "
        f"high={high or 'MISSING'}, low={low or 'MISSING'}, vol={vol or 'MISSING'})"
    )

    vol_expr = (
        f"SUM(CASE WHEN {vol} IS NOT NULL AND {vol} > 0 THEN 1 ELSE 0 END)"
        if vol
        else "0"
    )
    hl_expr = (
        f"SUM(CASE WHEN {high} IS NOT NULL AND {low} IS NOT NULL THEN 1 ELSE 0 END)"
        if (high and low)
        else "0"
    )

    rows = cur.execute(
        f"""
        SELECT
            {sym},
            COUNT(*) AS total_bars,
            SUM(CASE WHEN {close} IS NOT NULL AND {close} > 0 THEN 1 ELSE 0 END) AS close_bars,
            {hl_expr} AS hl_bars,
            {vol_expr} AS vol_bars,
            MIN({dt}) AS min_date,
            MAX({dt}) AS max_date
        FROM {tbl}
        WHERE {sym} IS NOT NULL AND TRIM({sym}) != ''
        GROUP BY {sym}
        ORDER BY total_bars DESC
        """
    ).fetchall()

    if not rows:
        print("No rows found in price table.")
        conn.close()
        return

    n_syms = len(rows)
    global_min = min(r[5] for r in rows if r[5])
    global_max = max(r[6] for r in rows if r[6])

    # Bar thresholds (~252 trading days/year; ~2772 = 10y + 1y warmup for ADX/200MA/52w)
    buckets = defaultdict(int)
    syms_with_vol = 0
    syms_with_hl = 0
    total_bar_sum = 0
    total_vol_bar_sum = 0
    total_hl_bar_sum = 0

    for _, total_bars, close_bars, hl_bars, vol_bars, _, _ in rows:
        b = close_bars or 0
        total_bar_sum += b
        total_vol_bar_sum += vol_bars or 0
        total_hl_bar_sum += hl_bars or 0
        if (vol_bars or 0) > 0:
            syms_with_vol += 1
        if (hl_bars or 0) > 0:
            syms_with_hl += 1

        if b >= 2772:
            buckets["10y+ (2772+ bars, w/ warmup)"] += 1
        elif b >= 2520:
            buckets["~10y raw (2520-2771 bars)"] += 1
        elif b >= 1260:
            buckets["5y-10y (1260-2519 bars)"] += 1
        elif b >= 504:
            buckets["2y-5y (504-1259 bars)"] += 1
        elif b >= 252:
            buckets["1y-2y (252-503 bars)"] += 1
        else:
            buckets["<1y (<252 bars)"] += 1

    vol_pct = (total_vol_bar_sum / total_bar_sum * 100.0) if total_bar_sum else 0.0
    hl_pct = (total_hl_bar_sum / total_bar_sum * 100.0) if total_bar_sum else 0.0

    print(f"Symbols: {n_syms} | Span: {global_min} -> {global_max}")
    print(f"Close bars: {total_bar_sum:,} | Volume bars: {total_vol_bar_sum:,} ({vol_pct:.1f}%) | High/Low bars: {total_hl_bar_sum:,} ({hl_pct:.1f}%)")
    print("\n--- History Depth Breakdown ---")
    for label in [
        "10y+ (2772+ bars, w/ warmup)",
        "~10y raw (2520-2771 bars)",
        "5y-10y (1260-2519 bars)",
        "2y-5y (504-1259 bars)",
        "1y-2y (252-503 bars)",
        "<1y (<252 bars)",
    ]:
        cnt = buckets[label]
        pct = (cnt / n_syms * 100.0) if n_syms else 0.0
        print(f"  {label:<32}: {cnt:4d} ({pct:5.1f}%)")

    print("\n--- Criteria Readiness ---")
    criteria_status = [
        ("3m % / Skip / Accel", "close" is not None, "Needs ~63-126+ close bars (plus prior window for Skip/Accel)"),
        ("6m %", "close" is not None, "Needs ~126+ close bars"),
        ("MA (50/200)", "close" is not None, "Needs ~200+ close bars"),
        ("52w High", "close" is not None, "Needs ~252 close bars (high/close series)"),
        ("ADX", (high is not None and low is not None and hl_pct > 50.0) or close is not None,
         "Best with High/Low/Close; can approximate from Close if High/Low missing"),
        ("Vol (W:Vol)", vol is not None and vol_pct > 50.0,
         f"Volume coverage is {vol_pct:.1f}% across {syms_with_vol}/{n_syms} symbols"),
    ]
    for name, ok, note in criteria_status:
        status = "OK / PARTIAL" if ok else "MISSING/LOW"
        print(f"  [{status:<12}] {name:<20} — {note}")

    # Check optional supporting tables
    extra_tables = [t for t in schema if t != tbl]
    if extra_tables:
        print("\n--- Other Tables ---")
        for t in extra_tables:
            cnt = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t:<24}: {cnt:,} rows | cols: {', '.join(schema[t][:8])}")

    print("\n--- Shortest 10 Histories ---")
    for r in sorted(rows, key=lambda x: x[2] or 0)[:10]:
        print(f"  {r[0]:<10} close={r[2] or 0:4d}  vol={r[4] or 0:4d}  {r[5]}..{r[6]}")

    print("\n--- Longest 10 Histories ---")
    for r in rows[:10]:
        print(f"  {r[0]:<10} close={r[2] or 0:4d}  vol={r[4] or 0:4d}  {r[5]}..{r[6]}")

    conn.close()
    print("\nAudit complete.")


if __name__ == "__main__":
    main()