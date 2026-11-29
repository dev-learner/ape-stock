# routes_screener.py
# Screener endpoint.
# Modes: base, ta, full, optimal (default).
# Always returns base_rank; "rank" field holds the active screener rank.
# Gracefully reports when scores are stale.
# v2 schema: sector from fundamentals, TA fields from technicals.

from flask import Blueprint, request, jsonify
from db import get_db, get_setting

bp = Blueprint("screener", __name__)

@bp.route("/screener")
def screener():
    mode = request.args.get("mode", "optimal")
    conn = get_db()
    cur = conn.cursor()

    if mode == "base":
        cur.execute("""
            SELECT q.symbol, q.name, f.sector, q.price, q.change_pct,
                   t.ret_3m, t.ret_6m, t.dist_52w_high,
                   t.above_50ma, t.pct_from_50ma,
                   t.above_200ma, t.pct_from_200ma,
                   t.vol_20d, t.sector_rel_1d, t.sector_rel_5d,
                   t.market_cap, t.avg_volume,
                   s.base_rank, s.base_rank AS rank
            FROM index_quotes q
            LEFT JOIN fundamentals f ON f.symbol = q.symbol
            LEFT JOIN technicals t ON t.symbol = q.symbol
            LEFT JOIN stock_scores s ON s.symbol = q.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            WHERE q.symbol IS NOT NULL
            ORDER BY s.base_rank ASC NULLS LAST
        """)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        scores_stale = not any(r.get("base_rank") for r in rows)
        return jsonify({
            "rows": rows,
            "mode": "base",
            "scores_stale": scores_stale,
            "message": "Scores are being refreshed" if scores_stale else None
        })

    if mode == "ta":
        cur.execute("""
            SELECT q.symbol, q.name, f.sector, q.price, q.change_pct,
                   t.ret_3m, t.ret_6m, t.dist_52w_high,
                   t.above_50ma, t.pct_from_50ma,
                   t.above_200ma, t.pct_from_200ma,
                   t.vol_20d, t.sector_rel_1d, t.sector_rel_5d,
                   t.market_cap, t.avg_volume,
                   s.base_rank, s.ta_rank AS rank
            FROM index_quotes q
            LEFT JOIN fundamentals f ON f.symbol = q.symbol
            LEFT JOIN technicals t ON t.symbol = q.symbol
            LEFT JOIN stock_scores s ON s.symbol = q.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            WHERE q.symbol IS NOT NULL
            ORDER BY s.ta_rank ASC NULLS LAST
        """)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        scores_stale = not any(r.get("base_rank") for r in rows)
        return jsonify({
            "rows": rows,
            "mode": "ta",
            "scores_stale": scores_stale,
            "message": "Scores are being refreshed" if scores_stale else None
        })

    # --- full / optimal logic ---
    use_valuation = get_setting("use_valuation", "0") == "1"
    try:
        pe_min = float(get_setting("pe_min", "5"))
    except (TypeError, ValueError):
        pe_min = 5.0
    try:
        pe_max = float(get_setting("pe_max", "40"))
    except (TypeError, ValueError):
        pe_max = 40.0
    try:
        pb_max = float(get_setting("pb_max", "4"))
    except (TypeError, ValueError):
        pb_max = 4.0
    require_div = get_setting("require_dividend", "1") == "1"

    cur.execute("SELECT MAX(date) FROM daily_ranks")
    row = cur.fetchone()
    rank_date = row[0] if row and row[0] else None

    valuation_sql = ""
    valuation_params = []
    if use_valuation:
        valuation_sql = """
            AND (f.pe_trailing IS NULL OR f.pe_trailing BETWEEN ? AND ?)
            AND (f.price_to_book IS NULL OR f.price_to_book < ?)
        """
        valuation_params = [pe_min, pe_max, pb_max]
        if require_div:
            valuation_sql += " AND (f.dividend_yield IS NULL OR f.dividend_yield > 0)"

    if mode == "full" and rank_date:
        cur.execute("""
            SELECT q.symbol, q.name, f.sector, q.price, q.change_pct,
                   t.ret_3m, t.ret_6m, t.dist_52w_high,
                   t.above_50ma, t.pct_from_50ma,
                   t.above_200ma, t.pct_from_200ma,
                   t.vol_20d, t.sector_rel_1d, t.sector_rel_5d,
                   t.market_cap, t.avg_volume,
                   s.base_rank, r.rank
            FROM daily_ranks r
            LEFT JOIN index_quotes q ON q.symbol = r.symbol
            LEFT JOIN fundamentals f ON f.symbol = r.symbol
            LEFT JOIN technicals t ON t.symbol = r.symbol
            LEFT JOIN stock_scores s ON s.symbol = r.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            WHERE r.date = ?
            ORDER BY r.rank ASC
        """, (rank_date,))
    elif rank_date:
        sql = f"""
            SELECT q.symbol, q.name, f.sector, q.price, q.change_pct,
                   t.ret_3m, t.ret_6m, t.dist_52w_high,
                   t.above_50ma, t.pct_from_50ma,
                   t.above_200ma, t.pct_from_200ma,
                   t.vol_20d, t.sector_rel_1d, t.sector_rel_5d,
                   t.market_cap, t.avg_volume,
                   s.base_rank, r.rank
            FROM index_quotes q
            LEFT JOIN fundamentals f ON f.symbol = q.symbol
            LEFT JOIN technicals t ON t.symbol = q.symbol
            LEFT JOIN daily_ranks r ON r.symbol = q.symbol AND r.date = ?
            LEFT JOIN stock_scores s ON s.symbol = q.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            WHERE t.above_50ma = 1
              AND t.above_200ma = 1
              AND (t.ret_3m IS NULL OR t.ret_3m > -15)
              AND (t.market_cap IS NULL OR t.market_cap > 2000000000)
              AND q.price IS NOT NULL
              {valuation_sql}
            ORDER BY r.rank ASC NULLS LAST, t.ret_3m DESC
            LIMIT 100
        """
        cur.execute(sql, [rank_date] + valuation_params)
    else:
        sql = f"""
            SELECT q.symbol, q.name, f.sector, q.price, q.change_pct,
                   t.ret_3m, t.ret_6m, t.dist_52w_high,
                   t.above_50ma, t.pct_from_50ma,
                   t.above_200ma, t.pct_from_200ma,
                   t.vol_20d, t.sector_rel_1d, t.sector_rel_5d,
                   t.market_cap, t.avg_volume,
                   s.base_rank, NULL AS rank
            FROM index_quotes q
            LEFT JOIN fundamentals f ON f.symbol = q.symbol
            LEFT JOIN technicals t ON t.symbol = q.symbol
            LEFT JOIN stock_scores s ON s.symbol = q.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            WHERE t.above_50ma = 1
              AND t.above_200ma = 1
              AND (t.ret_3m IS NULL OR t.ret_3m > -15)
              AND (t.market_cap IS NULL OR t.market_cap > 2000000000)
              AND q.price IS NOT NULL
              {valuation_sql}
            ORDER BY t.ret_3m DESC
            LIMIT 100
        """
        cur.execute(sql, valuation_params)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    scores_stale = not any(r.get("base_rank") for r in rows)
    return jsonify({
        "rows": rows,
        "rank_date": rank_date,
        "mode": mode,
        "scores_stale": scores_stale,
        "message": "Scores are being refreshed" if scores_stale else None
    })