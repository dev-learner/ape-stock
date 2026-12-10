# db.py
import sqlite3
from pathlib import Path
import datetime
from datetime import datetime, timezone
import threading

DB_PATH = "ape_stock.db"
db_lock = threading.Lock()

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db_lock:
        conn = get_db()
        cur = conn.cursor()

    # --- Unchanged supporting tables ---
    cur.execute("""
        CREATE TABLE IF NOT EXISTS index_constituents (
            index_key TEXT,
            symbol TEXT,
            PRIMARY KEY (index_key, symbol)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS watchlist (
            watchlist_id TEXT NOT NULL DEFAULT 'apes',
            watchlist_name TEXT NOT NULL DEFAULT 'apes',
            symbol TEXT NOT NULL,
            etoro_item_id INTEGER,
            name TEXT,
            item_rank INTEGER DEFAULT 0,
            added_at TEXT,
            last_price REAL,
            day_change_pct REAL,
            sparkline_json TEXT,
            updated_at TEXT,
            PRIMARY KEY (watchlist_id, symbol)
        )
    """)
    try:
        cur.execute("ALTER TABLE watchlist ADD COLUMN sparkline_json TEXT")
    except sqlite3.OperationalError:
        pass

    cur.execute("""
        CREATE TABLE IF NOT EXISTS etoro_instrument_map (
            symbol TEXT PRIMARY KEY,
            etoro_item_id INTEGER NOT NULL,
            etoro_symbol TEXT,
            display_name TEXT,
            updated_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS snapshots_5min (
            symbol TEXT,
            ts TEXT,
            price REAL,
            change_pct REAL,
            volume INTEGER,
            avg_volume INTEGER,
            PRIMARY KEY (symbol, ts)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS ftse_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            previous_close REAL,
            previous_was_up INTEGER
        )
    """)
    cur.execute("INSERT OR IGNORE INTO ftse_state (id) VALUES (1)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS constituents_meta (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            fingerprint TEXT,
            updated TEXT
        )
    """)
    cur.execute("INSERT OR IGNORE INTO constituents_meta (id) VALUES (1)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS holdings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            entry_date TEXT NOT NULL,
            entry_price REAL NOT NULL,
            notional REAL NOT NULL,
            stamp_pct REAL NOT NULL,
            shares REAL NOT NULL,
            status TEXT DEFAULT 'open',
            created TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS holdings_marks (
            holding_id INTEGER,
            day_offset INTEGER,
            mark_date TEXT,
            price REAL,
            pnl_net REAL,
            PRIMARY KEY (holding_id, day_offset)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS holdings_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT,
            entry_date TEXT,
            entry_price REAL,
            exit_date TEXT,
            exit_price REAL,
            notional REAL,
            stamp_pct REAL,
            shares REAL,
            exit_reason TEXT,
            final_pnl_net REAL,
            day_path TEXT,
            closed_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    cur.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('tracker_close_target', '3')")
    cur.execute("""
        INSERT INTO app_settings (key, value) VALUES ('background_paused', '0')
        ON CONFLICT(key) DO UPDATE SET value = '0'
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_ranks (
            symbol TEXT,
            date TEXT,
            rank INTEGER,
            score REAL,
            persistence_days INTEGER,
            PRIMARY KEY (symbol, date)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            type TEXT NOT NULL,
            symbol TEXT,
            name TEXT,
            quantity REAL,
            price REAL,
            stamp_pct REAL,
            costs REAL DEFAULT 0,
            cash_impact REAL NOT NULL,
            rank_at_date INTEGER,
            notes TEXT,
            created TEXT DEFAULT (datetime('now'))
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_positions (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            quantity REAL NOT NULL,
            avg_cost REAL NOT NULL,
            updated TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS bugettes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT NOT NULL,
            expected TEXT,
            tool TEXT,
            status TEXT DEFAULT 'open',
            created TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS external_constituents (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            market TEXT,
            price REAL,
            updated TEXT
        )
    """)

    # --- New v2 core tables ---
    cur.execute("""
        CREATE TABLE IF NOT EXISTS index_quotes (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            price REAL,
            change REAL,
            change_pct REAL,
            volume INTEGER,
            last_update TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_closes (
            symbol TEXT,
            date TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume INTEGER,
            PRIMARY KEY (symbol, date)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS fundamentals (
            symbol TEXT PRIMARY KEY,
            sector TEXT,
            industry TEXT,
            pe_trailing REAL,
            pe_forward REAL,
            dividend_yield REAL,
            shares_outstanding INTEGER,
            book_value REAL,
            price_to_book REAL,
            roe REAL,
            profit_margin REAL,
            operating_margin REAL,
            revenue_growth REAL,
            free_cashflow REAL,
            current_ratio REAL,
            ex_dividend_date TEXT,
            earnings_date TEXT,
            updated TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS fundamentals_history (
            symbol TEXT NOT NULL,
            date TEXT NOT NULL,
            sector TEXT,
            industry TEXT,
            pe_trailing REAL,
            pe_forward REAL,
            dividend_yield REAL,
            shares_outstanding INTEGER,
            book_value REAL,
            price_to_book REAL,
            roe REAL,
            profit_margin REAL,
            operating_margin REAL,
            revenue_growth REAL,
            free_cashflow REAL,
            current_ratio REAL,
            ex_dividend_date TEXT,
            earnings_date TEXT,
            PRIMARY KEY (symbol, date)
        )
    """)

# Add inside init_db() inside `with db_lock:`:
    cur.execute("""
        CREATE TABLE IF NOT EXISTS technicals (
            symbol TEXT PRIMARY KEY,
            ret_3m REAL,
            ret_6m REAL,
            roc_3m_skip10 REAL,
            roc_6m_skip21 REAL,
            dist_52w_high REAL,
            above_50ma INTEGER,
            pct_from_50ma REAL,
            above_200ma INTEGER,
            pct_from_200ma REAL,
            vol_20d REAL,
            rsi_14 REAL,
            macd_line REAL,
            macd_signal REAL,
            macd_hist REAL,
            adx_14 REAL,
            atr_pct_14 REAL,
            rvol_20 REAL,
            obv_slope_20 REAL,
            sector_rel_1d REAL,
            sector_rel_5d REAL,
            market_cap INTEGER,
            avg_volume INTEGER,
            beta REAL,
            updated TEXT
        )
    """)

    technical_extra_cols = [
        ("roc_3m_skip10", "REAL"),
        ("roc_6m_skip21", "REAL"),
        ("rsi_14", "REAL"),
        ("macd_line", "REAL"),
        ("macd_signal", "REAL"),
        ("macd_hist", "REAL"),
        ("adx_14", "REAL"),
        ("atr_pct_14", "REAL"),
        ("rvol_20", "REAL"),
        ("obv_slope_20", "REAL"),
    ]
    for col_name, col_type in technical_extra_cols:
        try:
            cur.execute(f"ALTER TABLE technicals ADD COLUMN {col_name} {col_type}")
        except sqlite3.OperationalError:
            pass

    cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_scores (
            symbol TEXT,
            score_date TEXT,
            base_score REAL,
            base_rank INTEGER,
            ta_score REAL,
            ta_rank INTEGER,
            fund_score_growth REAL,
            fund_rank_growth INTEGER,
            fund_score_balanced REAL,
            fund_rank_balanced INTEGER,
            fund_score_income REAL,
            fund_rank_income INTEGER,
            fund_score_quality REAL,
            fund_rank_quality INTEGER,
            persistence_score REAL,
            recovery_score REAL,
            composite_score REAL,
            PRIMARY KEY (symbol, score_date)
        )
    """)

    conn.commit()
    conn.close()

def get_ftse_state():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT previous_close, previous_was_up FROM ftse_state WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else {"previous_close": None, "previous_was_up": None}

def save_ftse_state(previous_close, previous_was_up):
    with db_lock:
        conn = get_db()
        cur = conn.cursor()
        flag = None if previous_was_up is None else (1 if previous_was_up else 0)
        cur.execute("""
            UPDATE ftse_state SET previous_close = ?, previous_was_up = ? WHERE id = 1
        """, (previous_close, flag))
        conn.commit()
        conn.close()

def get_constituents_fingerprint():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT fingerprint FROM constituents_meta WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    return row["fingerprint"] if row else None

def save_constituents_fingerprint(fp):
    with db_lock:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            UPDATE constituents_meta
            SET fingerprint = ?, updated = ?
            WHERE id = 1
        """, (fp, datetime.now(timezone.utc).isoformat()))
        conn.commit()
        conn.close()

def get_setting(key, default=None):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT value FROM app_settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row["value"] if row else default

def set_setting(key, value):
    with db_lock:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO app_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, str(value)))
        conn.commit()
        conn.close()