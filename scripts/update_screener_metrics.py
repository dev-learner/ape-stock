# scripts/update_screener_metrics.py
# NAME: Update Screener Metrics
# DESC: Computes and stores technical metrics used by the Screener (Tool 4).
# DETAIL: Calculates 3m/6m returns, distance from 52w high, 50/200 MA position,
#         20-day volatility and sector-relative performance.
#         Writes results to the technicals table. Safe to re-run.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: scores

import sqlite3
from pathlib import Path
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
import math

UK = ZoneInfo("Europe/London")
DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    print("Loading daily closes...")
    cur.execute("""
        SELECT symbol, date, close
        FROM daily_closes
        WHERE close IS NOT NULL
        ORDER BY symbol, date
    """)
    by_sym = defaultdict(list)
    for r in cur.fetchall():
        by_sym[r["symbol"]].append(r["close"])

    print("Loading sectors...")
    cur.execute("SELECT symbol, sector FROM fundamentals WHERE sector IS NOT NULL")
    sectors = {r["symbol"]: r["sector"] for r in cur.fetchall()}

    print("Computing metrics...")
    updates = []
    sector_1d = defaultdict(list)
    sector_5d = defaultdict(list)

    for sym, closes in by_sym.items():
        n = len(closes)
        if n < 30:
            continue

        ret_3m = (closes[-1] / closes[-63] - 1) * 100 if n > 63 and closes[-63] else None
        ret_6m = (closes[-1] / closes[-126] - 1) * 100 if n > 126 and closes[-126] else None

        lookback = min(252, n)
        high_52w = max(closes[-lookback:])
        dist_52w = (closes[-1] / high_52w - 1) * 100 if high_52w else None

        def sma(period):
            return sum(closes[-period:]) / period if n >= period else None

        ma50 = sma(50)
        ma200 = sma(200)
        above_50 = 1 if ma50 and closes[-1] > ma50 else 0
        pct_50 = (closes[-1] / ma50 - 1) * 100 if ma50 else None
        above_200 = 1 if ma200 and closes[-1] > ma200 else 0
        pct_200 = (closes[-1] / ma200 - 1) * 100 if ma200 else None

        vol_20d = None
        if n >= 21:
            rets = [(closes[i] / closes[i-1] - 1) for i in range(n-20, n) if closes[i-1]]
            if rets:
                mean = sum(rets) / len(rets)
                var = sum((r - mean)**2 for r in rets) / len(rets)
                vol_20d = math.sqrt(var) * 100

        ret_1d = (closes[-1] / closes[-2] - 1) * 100 if n >= 2 and closes[-2] else None
        ret_5d = (closes[-1] / closes[-6] - 1) * 100 if n >= 6 and closes[-6] else None

        sector = sectors.get(sym)
        if sector and ret_1d is not None:
            sector_1d[sector].append(ret_1d)
        if sector and ret_5d is not None:
            sector_5d[sector].append(ret_5d)

        updates.append((
            ret_3m, ret_6m, dist_52w,
            above_50, pct_50, above_200, pct_200,
            vol_20d, None, None,
            sym, ret_1d, ret_5d, sector
        ))

    avg_1d = {s: sum(v)/len(v) for s, v in sector_1d.items() if v}
    avg_5d = {s: sum(v)/len(v) for s, v in sector_5d.items() if v}

    print(f"Writing {len(updates)} rows to technicals...")
    batch = []
    for u in updates:
        (ret_3m, ret_6m, dist_52w,
         above_50, pct_50, above_200, pct_200,
         vol_20d, _, _, sym, ret_1d, ret_5d, sector) = u

        rel_1d = (ret_1d - avg_1d[sector]) if sector and ret_1d is not None and sector in avg_1d else None
        rel_5d = (ret_5d - avg_5d[sector]) if sector and ret_5d is not None and sector in avg_5d else None

        batch.append((
            ret_3m, ret_6m, dist_52w,
            above_50, pct_50, above_200, pct_200,
            vol_20d, rel_1d, rel_5d,
            datetime.now(UK).isoformat(),
            sym
        ))

    cur.executemany("""
        INSERT INTO technicals (
            symbol, ret_3m, ret_6m, dist_52w_high,
            above_50ma, pct_from_50ma, above_200ma, pct_from_200ma,
            vol_20d, sector_rel_1d, sector_rel_5d, updated
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            ret_3m = excluded.ret_3m,
            ret_6m = excluded.ret_6m,
            dist_52w_high = excluded.dist_52w_high,
            above_50ma = excluded.above_50ma,
            pct_from_50ma = excluded.pct_from_50ma,
            above_200ma = excluded.above_200ma,
            pct_from_200ma = excluded.pct_from_200ma,
            vol_20d = excluded.vol_20d,
            sector_rel_1d = excluded.sector_rel_1d,
            sector_rel_5d = excluded.sector_rel_5d,
            updated = excluded.updated
    """, [(b[-1], *b[:-1]) for b in batch])

    now = datetime.now(UK).isoformat()
    cur.execute("""
        INSERT INTO app_settings (key, value)
        VALUES ('screener_metrics_updated', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (now,))

    conn.commit()
    conn.close()
    print("Done. Screener metrics updated in technicals.")

if __name__ == "__main__":
    main()