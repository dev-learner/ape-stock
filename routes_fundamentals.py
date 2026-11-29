# routes_fundamentals.py
# Fundamentals endpoint.
# Modes: base, fund, default.
# Style (when mode=fund): growth, balanced, income, quality.
# Gracefully reports when scores are stale.
# v2 schema: market_cap and beta from technicals.

from flask import Blueprint, request, jsonify
from db import get_db

bp = Blueprint("fundamentals", __name__)

STYLE_COLUMNS = {
    "growth":   "fund_rank_growth",
    "balanced": "fund_rank_balanced",
    "income":   "fund_rank_income",
    "quality":  "fund_rank_quality",
}

@bp.route("/fundamentals")
def fundamentals():
    mode = request.args.get("mode", "")
    style = request.args.get("style", "growth").lower()
    if style not in STYLE_COLUMNS:
        style = "growth"

    rank_col = STYLE_COLUMNS[style]

    conn = get_db()
    cur = conn.cursor()

    if mode == "base":
        cur.execute("""
            SELECT
                f.symbol, q.name, f.sector, t.market_cap,
                f.pe_trailing, f.pe_forward, f.price_to_book,
                f.dividend_yield, f.roe, f.profit_margin,
                f.revenue_growth, f.current_ratio,
                s.base_rank, s.base_rank AS rank,
                q.price, q.change_pct
            FROM fundamentals f
            LEFT JOIN index_quotes q ON q.symbol = f.symbol
            LEFT JOIN technicals t ON t.symbol = f.symbol
            LEFT JOIN stock_scores s ON s.symbol = f.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            ORDER BY s.base_rank ASC NULLS LAST
        """)
    elif mode == "fund":
        cur.execute(f"""
            SELECT
                f.symbol, q.name, f.sector, t.market_cap,
                f.pe_trailing, f.pe_forward, f.price_to_book,
                f.dividend_yield, f.roe, f.profit_margin,
                f.revenue_growth, f.current_ratio,
                s.base_rank, s.{rank_col} AS rank,
                q.price, q.change_pct
            FROM fundamentals f
            LEFT JOIN index_quotes q ON q.symbol = f.symbol
            LEFT JOIN technicals t ON t.symbol = f.symbol
            LEFT JOIN stock_scores s ON s.symbol = f.symbol
                AND s.score_date = (SELECT MAX(score_date) FROM stock_scores)
            ORDER BY s.{rank_col} ASC NULLS LAST
        """)
    else:
        cur.execute("""
            SELECT
                f.symbol, q.name, f.sector, t.market_cap,
                f.pe_trailing, f.pe_forward, f.price_to_book,
                f.dividend_yield, f.roe, f.profit_margin,
                f.revenue_growth, f.current_ratio,
                q.price, q.change_pct
            FROM fundamentals f
            LEFT JOIN index_quotes q ON q.symbol = f.symbol
            LEFT JOIN technicals t ON t.symbol = f.symbol
            ORDER BY t.market_cap DESC NULLS LAST
        """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    scores_stale = not any(r.get("base_rank") for r in rows) if mode in ("base", "fund") else False
    return jsonify({
        "rows": rows,
        "mode": mode or "default",
        "style": style if mode == "fund" else None,
        "scores_stale": scores_stale,
        "message": "Scores are being refreshed" if scores_stale else None
    })