# scripts/update_composite_score.py
# NAME: Update Composite Score
# DESC: Calculates weighted composite score and rank from Base, TA, Fundamentals, Persistence and Recovery.
# DETAIL: Uses fund_score_growth as the fundamentals component (can be changed later).
#         Reads weights from app_settings. Missing scores treated as 50. Safe to re-run.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: scores

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"

def get_weight(cur, key, default):
    cur.execute("SELECT value FROM app_settings WHERE key = ?", (key,))
    row = cur.fetchone()
    if row and row[0] is not None:
        try:
            return float(row[0])
        except (TypeError, ValueError):
            pass
    return float(default)

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Ensure composite_rank exists (added if missing)
    try:
        cur.execute("ALTER TABLE stock_scores ADD COLUMN composite_rank INTEGER")
    except sqlite3.OperationalError:
        pass

    w_base = get_weight(cur, "weight_base", 30)
    w_ta = get_weight(cur, "weight_ta", 25)
    w_fund = get_weight(cur, "weight_fund", 25)
    w_pers = get_weight(cur, "weight_persistence", 10)
    w_rec = get_weight(cur, "weight_recovery", 10)

    total = w_base + w_ta + w_fund + w_pers + w_rec
    if total <= 0:
        w_base, w_ta, w_fund, w_pers, w_rec = 30, 25, 25, 10, 10
        total = 100
    w_base /= total
    w_ta /= total
    w_fund /= total
    w_pers /= total
    w_rec /= total

    print(f"Weights: Base {w_base*100:.1f}%  TA {w_ta*100:.1f}%  Fund {w_fund*100:.1f}%  "
          f"Pers {w_pers*100:.1f}%  Rec {w_rec*100:.1f}%")

    # Use fund_score_growth as the fundamentals component
    cur.execute("""
        SELECT symbol, base_score, ta_score, fund_score_growth,
               persistence_score, recovery_score
        FROM stock_scores
        WHERE score_date = (SELECT MAX(score_date) FROM stock_scores)
          AND symbol IS NOT NULL
    """)
    rows = cur.fetchall()
    if not rows:
        print("No scores available.")
        conn.close()
        return

    scored = []
    for r in rows:
        base = r["base_score"] if r["base_score"] is not None else 50.0
        ta = r["ta_score"] if r["ta_score"] is not None else 50.0
        fund = r["fund_score_growth"] if r["fund_score_growth"] is not None else 50.0
        pers = r["persistence_score"] if r["persistence_score"] is not None else 50.0
        rec = r["recovery_score"] if r["recovery_score"] is not None else 0.0
        composite = (base * w_base + ta * w_ta + fund * w_fund +
                     pers * w_pers + rec * w_rec)
        scored.append((r["symbol"], round(composite, 2)))

    scored.sort(key=lambda x: -x[1])
    rank_map = {sym: i for i, (sym, _) in enumerate(scored, 1)}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for sym, comp in scored:
        cur.execute("""
            INSERT INTO stock_scores (symbol, score_date, composite_score, composite_rank)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(symbol, score_date) DO UPDATE SET
                composite_score = excluded.composite_score,
                composite_rank = excluded.composite_rank
        """, (sym, today, comp, rank_map[sym]))

    conn.commit()
    conn.close()
    print(f"Composite scores written for {len(scored)} symbols on {today}.")
    print("Top 10:")
    for i, (sym, sc) in enumerate(scored[:10], 1):
        print(f"  {i:2}. {sym:<8} {sc}")

def run_composite_update():
    """Callable entry point for use from routes or background tasks."""
    main()

if __name__ == "__main__":
    main()