# routes_watchlists.py
import os
import uuid
from datetime import datetime, timezone
from urllib.parse import quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import json
from flask import Blueprint, jsonify, request
from db import get_db, db_lock

watchlists_bp = Blueprint("watchlists", __name__)

# ==============================================================================
# BHSAR SIGNAL RULES (02b + 50MA Proximity Guardrails — Subject to Change)
# ==============================================================================
# Core entry & add thresholds
BHSAR_BUY_SCORE_MIN = 70.0           # Min score to trigger BUY when flat - was 70.0
BHSAR_ACC_SCORE_MIN = 75.0           # Min score to trigger ACCUMULATE when in position - was 75.0
BHSAR_ACC_MIN_GAIN_PCT = 5.0         # Min open P&L % required to ACCUMULATE - was 5.0
BHSAR_STOP_LOSS_PCT = -12.0          # Hard stop-loss exit on open position (%) - was -12.0
BHSAR_MAX_ADDS = 5                   # Max pyramid/add-on buys per position - was 1
BHSAR_ADD_COOLDOWN_DAYS = 7          # Min days between buys before another add - was 14

# 50MA proximity & extension rules (avoids chasing over-extended spikes like #1)
BHSAR_50MA_SWEET_SPOT_MAX_PCT = 6.0  # Up to +6% above 50MA: full proximity credit - was 6.0
BHSAR_50MA_MAX_ABOVE_PCT = 10.0     # Hard ceiling: block BUY/ACCUMULATE above +10% - was 10.0
BHSAR_50MA_EXT_PENALTY_MAX = 15.0   # Max score points shaved between sweet spot & ceiling - was 15.0

# Below-50MA dip rules (allows controlled pullbacks down to -2% with strict trend checks)
BHSAR_50MA_MIN_BELOW_PCT = -2.0     # Hard floor: block BUY/ACCUMULATE below -2% of 50MA - was -2.0
BHSAR_DIP_MIN_200MA_PCT = 5.0        # Must sit at least +5% above 200MA when below 50MA - was 5.0
BHSAR_DIP_MIN_DAY_PCT = -2.5         # Block dip entry/add if red day drops worse than -2.5% - was -2.5

# Optional red-candle exit (disabled in 02b baseline)
BHSAR_ENABLE_RED_CANDLE_EXIT = False # - was False
BHSAR_RED_CANDLE_DROP_PCT = -3.0 # - was 3.0


def _compute_bhsar_score(tech: dict, day_change_pct: float | None = None) -> float:
    """
    Compute a 0-100 BHSAR score from momentum, MA position, and 50MA proximity.
    Adjust weights or extension penalties here as strategy rules evolve.
    """
    ret_3m = float(tech["ret_3m"]) if tech.get("ret_3m") is not None else 0.0
    ret_6m = float(tech["ret_6m"]) if tech.get("ret_6m") is not None else 0.0
    d50 = float(tech["pct_from_50ma"]) if tech.get("pct_from_50ma") is not None else 0.0
    d200 = float(tech["pct_from_200ma"]) if tech.get("pct_from_200ma") is not None else 0.0

    # Base trend & momentum components (0..100)
    s_3m = max(0.0, min(35.0, (ret_3m / 60.0) * 35.0))
    s_6m = max(0.0, min(25.0, (ret_6m / 100.0) * 25.0))
    s_50 = max(0.0, min(20.0, ((d50 + 10.0) / 35.0) * 20.0))
    s_200 = max(0.0, min(20.0, ((d200 + 10.0) / 50.0) * 20.0))

    score = s_3m + s_6m + s_50 + s_200

    # Graduated penalty when price stretches above the sweet spot (+6% -> +10%)
    if d50 > BHSAR_50MA_SWEET_SPOT_MAX_PCT:
        span = max(0.1, BHSAR_50MA_MAX_ABOVE_PCT - BHSAR_50MA_SWEET_SPOT_MAX_PCT)
        ratio = max(0.0, min(1.0, (d50 - BHSAR_50MA_SWEET_SPOT_MAX_PCT) / span))
        score -= ratio * BHSAR_50MA_EXT_PENALTY_MAX

    # Sharp down-day penalty
    if day_change_pct is not None and day_change_pct < -5.0:
        score -= 5.0

    return round(max(0.0, min(100.0, score)), 1)


def _check_50ma_proximity_and_trend(
    tech: dict,
    day_change_pct: float | None = None,
) -> tuple[bool, str]:
    """
    Validate 50MA distance & trend guardrails for BUY and ACCUMULATE.
    Returns (allowed, reason_if_blocked).
    """
    d50 = tech.get("pct_from_50ma")
    d200 = tech.get("pct_from_200ma")
    ret_3m = tech.get("ret_3m")
    ret_6m = tech.get("ret_6m")

    if d50 is None:
        return False, "Missing 50MA distance"

    d50_val = float(d50)

    # Hard ceiling: too far above 50MA (avoids chasing over-extended spikes)
    if d50_val > BHSAR_50MA_MAX_ABOVE_PCT:
        return False, f"Extended +{d50_val:.1f}% vs 50MA (max +{BHSAR_50MA_MAX_ABOVE_PCT:.0f}%)"

    # Hard floor: too far below 50MA
    if d50_val < BHSAR_50MA_MIN_BELOW_PCT:
        return False, f"Below 50MA ({d50_val:.1f}% < {BHSAR_50MA_MIN_BELOW_PCT:.1f}%)"

    # Stringent checks when price has dipped below 50MA (between -2% and 0%)
    if d50_val < 0.0:
        d200_val = float(d200) if d200 is not None else -999.0
        r3_val = float(ret_3m) if ret_3m is not None else -999.0
        r6_val = float(ret_6m) if ret_6m is not None else -999.0

        if d200_val < BHSAR_DIP_MIN_200MA_PCT:
            return False, f"Dip {d50_val:.1f}% vs 50MA lacks 200MA cushion ({d200_val:.1f}%)"
        if d200 is not None and d200_val > d50_val:
            # 50MA is below 200MA while price is below 50MA -> weak structure
            return False, "Dip below 50MA while 50MA < 200MA"
        if r3_val <= 0.0 or r6_val <= 0.0:
            return False, "Dip below 50MA lacks positive 3m/6m trend"
        if day_change_pct is not None and float(day_change_pct) <= BHSAR_DIP_MIN_DAY_PCT:
            return False, f"Dip blocked by sharp drop ({float(day_change_pct):.1f}%)"

    return True, ""


def evaluate_bhsar_signal(
    tech: dict,
    in_pos: bool,
    pnl_pct: float | None,
    day_change_pct: float | None = None,
    buy_count: int = 0,
    days_since_last_buy: int | None = None,
) -> tuple[float, str, str]:
    """
    Evaluate BHSAR signal for a watchlist symbol.
    Returns (score, signal, reason) where signal is:
    'BUY', 'ACCUMULATE', 'HOLD', 'SELL', or '—'.
    """
    score = _compute_bhsar_score(tech, day_change_pct)
    prox_ok, prox_reason = _check_50ma_proximity_and_trend(tech, day_change_pct)
    d50 = float(tech["pct_from_50ma"]) if tech.get("pct_from_50ma") is not None else None
    d50_tag = f"50MA {d50:+.1f}%" if d50 is not None else "50MA n/a"

    # --- OPEN POSITION MANAGEMENT ---
    if in_pos:
        if pnl_pct is not None and pnl_pct <= BHSAR_STOP_LOSS_PCT:
            return score, "SELL", f"Stop hit ({pnl_pct:.1f}% <= {BHSAR_STOP_LOSS_PCT:.1f}%)"

        if (
            BHSAR_ENABLE_RED_CANDLE_EXIT
            and day_change_pct is not None
            and day_change_pct <= BHSAR_RED_CANDLE_DROP_PCT
        ):
            return score, "SELL", f"Red-candle exit ({day_change_pct:.2f}%)"

        adds_used = max(0, int(buy_count) - 1)
        cooldown_ok = (days_since_last_buy is None) or (days_since_last_buy >= BHSAR_ADD_COOLDOWN_DAYS)
        gain_ok = (pnl_pct is not None and pnl_pct >= BHSAR_ACC_MIN_GAIN_PCT)

        if (
            prox_ok
            and score >= BHSAR_ACC_SCORE_MIN
            and gain_ok
            and adds_used < BHSAR_MAX_ADDS
            and cooldown_ok
        ):
            cd_txt = f"{days_since_last_buy}d" if days_since_last_buy is not None else "n/a"
            return (
                score,
                "ACCUMULATE",
                f"Score {score:.0f}>={BHSAR_ACC_SCORE_MIN:.0f}, P&L {pnl_pct:+.1f}%, {d50_tag}, cd {cd_txt}",
            )

        reason_parts = ["Open pos"]
        if pnl_pct is not None:
            reason_parts.append(f"P&L {pnl_pct:+.1f}%")
        if not prox_ok and prox_reason:
            reason_parts.append(prox_reason)
        elif d50 is not None:
            reason_parts.append(d50_tag)
        if adds_used >= BHSAR_MAX_ADDS:
            reason_parts.append("max adds reached")
        elif not cooldown_ok and days_since_last_buy is not None:
            reason_parts.append(f"cd {days_since_last_buy}/{BHSAR_ADD_COOLDOWN_DAYS}d")
        return score, "HOLD", ", ".join(reason_parts)

    # --- FLAT / NO OPEN POSITION ---
    if not prox_ok:
        return score, "—", prox_reason or f"Blocked ({d50_tag})"

    if score >= BHSAR_BUY_SCORE_MIN:
        return score, "BUY", f"Entry score {score:.0f} >= {BHSAR_BUY_SCORE_MIN:.0f}, {d50_tag}"

    return score, "—", f"Score {score:.0f} < {BHSAR_BUY_SCORE_MIN:.0f} ({d50_tag})"


def _get_etoro_config() -> tuple[str, str, str]:
    base = (os.getenv("BASE") or os.getenv("ETORO_BASE_URL") or "https://public-api.etoro.com").strip().strip('"').strip("'").rstrip("/")
    api_key = (os.getenv("ETORO_API_KEY") or "").strip().strip('"').strip("'")
    user_key = (os.getenv("ETORO_USER_KEY") or "").strip().strip('"').strip("'")
    return base, api_key, user_key


def _etoro_headers() -> dict:
    _, api_key, user_key = _get_etoro_config()
    return {
        "x-api-key": api_key,
        "x-user-key": user_key,
        "x-request-id": str(uuid.uuid4()),
        "Accept": "application/json",
        "User-Agent": "ape-stock-local/1.0",
    }


def _etoro_get_json(path: str, params: dict | None = None) -> dict | list:
    base, api_key, user_key = _get_etoro_config()
    if not api_key or not user_key:
        raise RuntimeError("ETORO_API_KEY and ETORO_USER_KEY must be set in .env or environment.")
    url = f"{base}{path}"
    if params:
        qs = "&".join(f"{quote(str(k))}={quote(str(v))}" for k, v in params.items() if v is not None)
        if qs:
            url = f"{url}?{qs}"
    req = Request(url, headers=_etoro_headers(), method="GET")
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except HTTPError as http_err:
        body = ""
        try:
            body = http_err.read().decode("utf-8", errors="replace").strip()
        except Exception:
            pass
        raise RuntimeError(f"eToro {http_err.code} on {path}: {body or http_err.reason}") from http_err

def _resolve_symbol_for_item(cur, item: dict) -> tuple[str, str]:
    """Map an eToro watchlist item (itemId / market metadata) to local symbol & display name."""
    item_id = item.get("itemId") or item.get("instrumentId")
    market = item.get("market") or {}
    etoro_sym = (market.get("symbolName") or item.get("symbolName") or "").strip()
    disp_name = (market.get("displayName") or item.get("displayName") or etoro_sym or str(item_id or "")).strip()

    if item_id is not None:
        row = cur.execute(
            "SELECT symbol, display_name FROM etoro_instrument_map WHERE etoro_item_id = ?",
            (int(item_id),),
        ).fetchone()
        if row:
            return row["symbol"], disp_name or (row["display_name"] or row["symbol"])

    # Fallback: match against portfolio_positions or technicals if symbolName is given
    candidates = [etoro_sym.upper(), f"{etoro_sym.upper()}.L"] if etoro_sym else []
    for cand in candidates:
        pos = cur.execute("SELECT symbol, name FROM portfolio_positions WHERE UPPER(symbol) = ?", (cand,)).fetchone()
        if pos:
            return pos["symbol"], disp_name or (pos["name"] or pos["symbol"])
        tech = cur.execute("SELECT symbol FROM technicals WHERE UPPER(symbol) = ?", (cand,)).fetchone()
        if tech:
            return tech["symbol"], disp_name or tech["symbol"]

    fallback_sym = etoro_sym.upper() if etoro_sym else f"ETORO_{item_id}"
    return fallback_sym, disp_name


def _ci_get(d: dict, *keys, default=None):
    """Case-insensitive dictionary lookup across candidate key names."""
    if not isinstance(d, dict):
        return default
    lower_map = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        if k.lower() in lower_map and lower_map[k.lower()] is not None:
            return lower_map[k.lower()]
    return default


@watchlists_bp.route("/watchlists/symbols", methods=["GET"])
def get_watchlist_symbols():
    conn = get_db()
    rows = conn.execute("SELECT DISTINCT symbol FROM watchlist").fetchall()
    conn.close()
    return jsonify({"symbols": [r["symbol"] for r in rows if r["symbol"]]})


@watchlists_bp.route("/watchlists/sync", methods=["POST"])
def sync_watchlist():
    target_name = (request.args.get("name") or (request.get_json(silent=True) or {}).get("name") or "apes").strip()
    try:
        lists_payload = _etoro_get_json("/api/v1/watchlists", {"ensureBuiltinWatchlists": "false"})
        watchlists = (
            _ci_get(lists_payload, "watchlists", "data", "items", default=lists_payload)
            if isinstance(lists_payload, dict)
            else lists_payload
        )
        if not isinstance(watchlists, list):
            watchlists = []

        chosen = None
        for wl in watchlists:
            wl_name = str(_ci_get(wl, "name", "watchlistName", default="")).strip()
            if wl_name.lower() == target_name.lower():
                chosen = wl
                break

        if chosen is None and watchlists:
            chosen = watchlists[0]

        if not chosen:
            return jsonify({
                "ok": False,
                "error": f"No eToro watchlists found matching '{target_name}'.",
                "debug_lists": lists_payload,
            }), 404

        wl_id = str(_ci_get(chosen, "watchlistId", "id", default=target_name))
        wl_name = str(_ci_get(chosen, "name", "watchlistName", default=target_name))

        # Check inline items first, then detail endpoint with pagination params
        raw_items = _ci_get(chosen, "items", "watchlistItems", default=None)
        detail = None
        if not raw_items:
            detail = _etoro_get_json(
                f"/api/v1/watchlists/{quote(wl_id)}",
                {"pageNumber": 1, "itemsPerPage": 100},
            )
            if isinstance(detail, dict):
                raw_items = _ci_get(detail, "items", "watchlistItems", "data", default=[])
            elif isinstance(detail, list):
                raw_items = detail
        if not isinstance(raw_items, list):
            raw_items = []

        now_iso = datetime.now(timezone.utc).isoformat()
        synced_count = 0

        with db_lock:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("DELETE FROM watchlist WHERE watchlist_id = ?", (wl_id,))

            for idx, item in enumerate(raw_items):
                if not isinstance(item, dict):
                    continue
                item_type = str(_ci_get(item, "itemType", "type", default="Instrument")).lower()
                if item_type and item_type not in ("instrument", "0", "market"):
                    continue

                item_id = _ci_get(item, "itemId", "instrumentId", "id")
                market = _ci_get(item, "market", default={}) or {}
                norm_item = {
                    "itemId": item_id,
                    "market": {
                        "symbolName": _ci_get(market, "symbolName", "symbol", default=_ci_get(item, "symbolName", "symbol", default="")),
                        "displayName": _ci_get(market, "displayName", "name", default=_ci_get(item, "displayName", "name", default="")),
                    },
                }
                sym, disp_name = _resolve_symbol_for_item(cur, norm_item)
                rank = int(_ci_get(item, "itemRank", "rank", default=idx + 1))
                added_at = _ci_get(item, "itemAddedDate", "addedDate", "createdAt", default=now_iso)

                closes = cur.execute(
                    "SELECT close FROM daily_closes WHERE symbol = ? ORDER BY date DESC LIMIT 2",
                    (sym,),
                ).fetchall()
                last_px = float(closes[0]["close"]) if closes and closes[0]["close"] is not None else None
                prev_px = float(closes[1]["close"]) if len(closes) > 1 and closes[1]["close"] is not None else None
                day_pct = ((last_px - prev_px) / prev_px * 100.0) if (last_px and prev_px and prev_px > 0) else None

                cur.execute(
                    """
                    INSERT OR REPLACE INTO watchlist (
                        watchlist_id, watchlist_name, symbol, etoro_item_id, name,
                        item_rank, added_at, last_price, day_change_pct, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (wl_id, wl_name, sym, int(item_id) if item_id is not None else None, disp_name, rank, added_at, last_px, day_pct, now_iso),
                )
                if item_id is not None:
                    cur.execute(
                        """
                        INSERT OR REPLACE INTO etoro_instrument_map (
                            symbol, etoro_item_id, etoro_symbol, display_name, updated_at
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            sym,
                            int(item_id),
                            norm_item["market"]["symbolName"] or sym,
                            disp_name,
                            now_iso,
                        ),
                    )
                synced_count += 1

            conn.commit()
            conn.close()

        resp_payload = {
            "ok": True,
            "watchlist_id": wl_id,
            "watchlist_name": wl_name,
            "count": synced_count,
            "synced_at": now_iso,
        }
        if synced_count == 0:
            resp_payload["debug_chosen"] = chosen
            resp_payload["debug_detail"] = detail
        return jsonify(resp_payload)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500

@watchlists_bp.route("/watchlists/refresh-next", methods=["POST"])
def refresh_next_watchlist_item():
    """Refresh exactly ONE watchlist item per call (round-robin by oldest updated_at)."""
    conn = get_db()
    cur = conn.cursor()
    row = cur.execute(
        """
        SELECT watchlist_id, symbol, etoro_item_id, name, item_rank
        FROM watchlist
        WHERE etoro_item_id IS NOT NULL
        ORDER BY COALESCE(updated_at, '') ASC, item_rank ASC, symbol ASC
        LIMIT 1
        """
    ).fetchone()
    conn.close()

    if not row:
        return jsonify({"ok": False, "error": "No synced watchlist items with etoro_item_id."}), 404

    wl_id = row["watchlist_id"]
    sym = row["symbol"]
    item_id = int(row["etoro_item_id"])
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        closes_1m = _fetch_etoro_1m_candles(item_id)
        last_px = closes_1m[-1] if closes_1m else None
        prev_px = closes_1m[-2] if len(closes_1m) >= 2 else None
        day_pct = ((last_px - prev_px) / prev_px * 100.0) if (last_px and prev_px and prev_px > 0) else None
        spark_json = json.dumps(closes_1m) if closes_1m else None

        with db_lock:
            conn = get_db()
            cur = conn.cursor()
            cur.execute(
                """
                UPDATE watchlist
                SET last_price = COALESCE(?, last_price),
                    day_change_pct = COALESCE(?, day_change_pct),
                    sparkline_json = COALESCE(?, sparkline_json),
                    updated_at = ?
                WHERE watchlist_id = ? AND symbol = ?
                """,
                (last_px, day_pct, spark_json, now_iso, wl_id, sym),
            )
            conn.commit()
            conn.close()

        return jsonify({
            "ok": True,
            "symbol": sym,
            "etoro_item_id": item_id,
            "last_price": last_px,
            "day_change_pct": day_pct,
            "sparkline": closes_1m,
            "updated_at": now_iso,
        })
    except Exception as exc:
        # Bump updated_at so a single failing symbol doesn't block the round-robin queue
        with db_lock:
            conn = get_db()
            conn.execute(
                "UPDATE watchlist SET updated_at = ? WHERE watchlist_id = ? AND symbol = ?",
                (now_iso, wl_id, sym),
            )
            conn.commit()
            conn.close()
        return jsonify({"ok": False, "symbol": sym, "error": str(exc)}), 502


@watchlists_bp.route("/watchlists", methods=["GET"])
def get_watchlist():
    wl_filter = (request.args.get("watchlist_id") or "").strip()
    conn = get_db()
    cur = conn.cursor()

    if wl_filter:
        rows = cur.execute(
            "SELECT * FROM watchlist WHERE watchlist_id = ? ORDER BY item_rank ASC, symbol ASC",
            (wl_filter,),
        ).fetchall()
    else:
        rows = cur.execute(
            "SELECT * FROM watchlist ORDER BY item_rank ASC, symbol ASC"
        ).fetchall()

    pos_rows = cur.execute("SELECT symbol, quantity, avg_cost, name FROM portfolio_positions").fetchall()
    pos_map = {r["symbol"]: dict(r) for r in pos_rows}

    tech_rows = cur.execute(
        "SELECT symbol, ret_3m, ret_6m, pct_from_50ma, pct_from_200ma, above_50ma, above_200ma FROM technicals"
    ).fetchall()
    tech_map = {r["symbol"]: dict(r) for r in tech_rows}

    items = []
    for r in rows:
        d = dict(r)
        sym = d["symbol"]

        # 1. Sparkline + latest price/day %
        cached_spark = []
        if d.get("sparkline_json"):
            try:
                cached_spark = [float(x) for x in json.loads(d["sparkline_json"])]
            except Exception:
                cached_spark = []

        if len(cached_spark) >= 2:
            sparkline = cached_spark
        else:
            spark_rows = cur.execute(
                "SELECT close FROM daily_closes WHERE symbol = ? AND close IS NOT NULL ORDER BY date DESC LIMIT 22",
                (sym,),
            ).fetchall()
            sparkline = [float(x["close"]) for x in reversed(spark_rows)]

        if len(sparkline) >= 2 and sparkline[-2] > 0:
            d["last_price"] = sparkline[-1]
            d["day_change_pct"] = ((sparkline[-1] - sparkline[-2]) / sparkline[-2]) * 100.0

        # 2. Technicals & position / Cost / Value / P/L
        t = tech_map.get(sym, {})
        p = pos_map.get(sym)
        d["name"] = d.get("name") or (p["name"] if p and p.get("name") else sym)
        d["ret_3m"] = t.get("ret_3m")
        d["ret_6m"] = t.get("ret_6m")
        d["pct_from_50ma"] = t.get("pct_from_50ma")
        d["pct_from_200ma"] = t.get("pct_from_200ma")
        d["sparkline"] = sparkline

        qty = float(p["quantity"]) if (p and p.get("quantity") is not None) else 0.0
        in_pos = qty > 0
        avg_cost = float(p["avg_cost"]) if (in_pos and p.get("avg_cost") is not None) else None

        # Pull latest buy cost from portfolio_transactions if available, else (avg_cost * qty) + 0.5% stamp
        tx_row = cur.execute(
            """
            SELECT SUM(ABS(cash_impact)) AS buy_cost
            FROM portfolio_transactions
            WHERE symbol = ? AND LOWER(type) = 'buy'
            """,
            (sym,),
        ).fetchone() if in_pos else None

        if in_pos:
            # Current open position cost basis matches Positions column ("Vol @ Avg. Price")
            if avg_cost is not None:
                cost_gbp = (avg_cost * qty) * 1.005
            elif tx_row and tx_row["buy_cost"]:
                cost_gbp = float(tx_row["buy_cost"])
            else:
                cost_gbp = None

            last_px_val = d.get("last_price")
            if last_px_val is not None:
                px_num = float(last_px_val)
                # .L equities / eToro pence quotes are in pence (e.g. 322.20p vs £2.97)
                is_pence = sym.endswith(".L") or (avg_cost is not None and px_num > avg_cost * 20)
                px_gbp = (px_num / 100.0) if is_pence else px_num
                value_gbp = px_gbp * qty
            else:
                value_gbp = None

            pnl_gbp = (value_gbp - cost_gbp) if (value_gbp is not None and cost_gbp is not None) else None
            pnl_pct = ((pnl_gbp / cost_gbp) * 100.0) if (pnl_gbp is not None and cost_gbp and cost_gbp > 0) else None
        else:
            cost_gbp = None
            value_gbp = None
            pnl_gbp = None
            pnl_pct = None

        buy_stats = cur.execute(
            """
            SELECT COUNT(*) AS buy_cnt, MAX(ts) AS last_buy_ts
            FROM portfolio_transactions
            WHERE symbol = ? AND LOWER(type) = 'buy'
            """,
            (sym,),
        ).fetchone()
        buy_count = int(buy_stats["buy_cnt"] or 0) if buy_stats else 0
        days_since_last_buy = None
        if buy_stats and buy_stats["last_buy_ts"]:
            try:
                ts_clean = str(buy_stats["last_buy_ts"]).replace("Z", "+00:00")
                dt_buy = datetime.fromisoformat(ts_clean)
                if dt_buy.tzinfo is None:
                    dt_buy = dt_buy.replace(tzinfo=timezone.utc)
                days_since_last_buy = max(0, (datetime.now(timezone.utc) - dt_buy).days)
            except Exception:
                days_since_last_buy = None

        bhsar_score, bhsar_signal, bhsar_reason = evaluate_bhsar_signal(
            tech=t,
            in_pos=in_pos,
            pnl_pct=pnl_pct,
            day_change_pct=d.get("day_change_pct"),
            buy_count=buy_count,
            days_since_last_buy=days_since_last_buy,
        )

        d["bhsar_score"] = bhsar_score
        d["bhsar_signal"] = bhsar_signal
        d["bhsar_reason"] = bhsar_reason



        d["in_portfolio"] = in_pos
        d["qty"] = qty
        d["avg_cost"] = avg_cost
        d["cost_gbp"] = cost_gbp
        d["value_gbp"] = value_gbp
        d["pnl_gbp"] = pnl_gbp
        d["pnl_pct"] = pnl_pct
        items.append(d)

    conn.close()
    return jsonify({"items": items})


def _fetch_etoro_1m_candles(item_id: int) -> list[float]:
    """Fetch ~1 month (30 trading days) of daily closes from eToro for instrumentId."""
    payload = _etoro_get_json(
        f"/api/v1/market-data/instruments/{int(item_id)}/history/candles/desc/OneDay/30"
    )
    candles = []
    if isinstance(payload, dict):
        # Handle either top-level candles or nested candles[0].candles
        raw_list = _ci_get(payload, "candles", "data", default=[])
        if isinstance(raw_list, list) and raw_list and isinstance(raw_list[0], dict):
            nested = _ci_get(raw_list[0], "candles", default=None)
            candles = nested if isinstance(nested, list) else raw_list
    elif isinstance(payload, list):
        candles = payload

    # Sort chronologically oldest -> newest and extract close prices
    parsed = []
    for c in candles:
        if not isinstance(c, dict):
            continue
        close_v = _ci_get(c, "close", "closePrice", "c")
        dt_v = str(_ci_get(c, "fromDate", "date", "timestamp", "t", default=""))
        if close_v is not None:
            try:
                parsed.append((dt_v, float(close_v)))
            except (TypeError, ValueError):
                pass

    if parsed and any(p[0] for p in parsed):
        parsed.sort(key=lambda x: x[0])
    return [p[1] for p in parsed[-30:]]

