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

