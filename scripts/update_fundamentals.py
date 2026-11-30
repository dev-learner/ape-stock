# scripts/update_fundamentals.py
# NAME: Update Fundamentals
# DESC: Refreshes pure fundamental data and appends a daily history snapshot.
# DETAIL: Pulls sector, industry, PE, yields, margins, ROE etc. from Yahoo Finance.
#         Writes pure fundamentals to fundamentals + fundamentals_history.
#         Market cap, avg volume and beta are written to the technicals table.
#         Safe to re-run.
# ALLOW_DELETE: 0
# RUN: Tool2
# CATEGORY: scores

import sqlite3
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import yfinance as yf
import warnings

warnings.filterwarnings("ignore")

DB_PATH = Path(__file__).parent.parent / "ape_stock.db"
UK = ZoneInfo("Europe/London")

def main():
    conn = sqlite3.connect(DB_PATH, timeout=60)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT symbol FROM index_constituents")
    symbols = [r[0] for r in cur.fetchall()]
    print(f"Updating fundamentals for {len(symbols)} symbols...")

    today = datetime.now(UK).date().isoformat()
    updated = 0

    for i, symbol in enumerate(symbols, 1):
        try:
            info = yf.Ticker(symbol).info or {}

            def g(key, default=None):
                v = info.get(key)
                return v if v is not None else default

            # Pure fundamentals
            fund_data = {
                "sector": g("sector"),
                "industry": g("industry"),
                "pe_trailing": g("trailingPE"),
                "pe_forward": g("forwardPE"),
                "dividend_yield": g("dividendYield"),
                "shares_outstanding": g("sharesOutstanding"),
                "book_value": g("bookValue"),
                "price_to_book": g("priceToBook"),
                "roe": g("returnOnEquity"),
                "profit_margin": g("profitMargins"),
                "operating_margin": g("operatingMargins"),
                "revenue_growth": g("revenueGrowth"),
                "free_cashflow": g("freeCashflow"),
                "current_ratio": g("currentRatio"),
                "ex_dividend_date": g("exDividendDate"),
                "earnings_date": None,
            }

            # Market-derived fields (go to technicals)
            mcap = g("marketCap")
            avg_vol = g("averageVolume")
            beta = g("beta")

            # Upsert pure fundamentals
            cur.execute("""
                INSERT INTO fundamentals (
                    symbol, sector, industry,
                    pe_trailing, pe_forward, dividend_yield, shares_outstanding,
                    book_value, price_to_book, roe, profit_margin, operating_margin,
                    revenue_growth, free_cashflow, current_ratio,
                    ex_dividend_date, earnings_date, updated
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(symbol) DO UPDATE SET
                    sector=excluded.sector,
                    industry=excluded.industry,
                    pe_trailing=excluded.pe_trailing,
                    pe_forward=excluded.pe_forward,
                    dividend_yield=excluded.dividend_yield,
                    shares_outstanding=excluded.shares_outstanding,
                    book_value=excluded.book_value,
                    price_to_book=excluded.price_to_book,
                    roe=excluded.roe,
                    profit_margin=excluded.profit_margin,
                    operating_margin=excluded.operating_margin,
                    revenue_growth=excluded.revenue_growth,
                    free_cashflow=excluded.free_cashflow,
                    current_ratio=excluded.current_ratio,
                    ex_dividend_date=excluded.ex_dividend_date,
                    earnings_date=excluded.earnings_date,
                    updated=excluded.updated
            """, (
                symbol,
                fund_data["sector"], fund_data["industry"],
                fund_data["pe_trailing"], fund_data["pe_forward"], fund_data["dividend_yield"],
                fund_data["shares_outstanding"], fund_data["book_value"], fund_data["price_to_book"],
                fund_data["roe"], fund_data["profit_margin"], fund_data["operating_margin"],
                fund_data["revenue_growth"], fund_data["free_cashflow"], fund_data["current_ratio"],
                fund_data["ex_dividend_date"], fund_data["earnings_date"],
                datetime.now(UK).isoformat()
            ))

            # Append pure fundamentals to history
            cur.execute("""
                INSERT OR REPLACE INTO fundamentals_history (
                    symbol, date, sector, industry,
                    pe_trailing, pe_forward, dividend_yield, shares_outstanding,
                    book_value, price_to_book, roe, profit_margin, operating_margin,
                    revenue_growth, free_cashflow, current_ratio,
                    ex_dividend_date, earnings_date
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                symbol, today,
                fund_data["sector"], fund_data["industry"],
                fund_data["pe_trailing"], fund_data["pe_forward"], fund_data["dividend_yield"],
                fund_data["shares_outstanding"], fund_data["book_value"], fund_data["price_to_book"],
                fund_data["roe"], fund_data["profit_margin"], fund_data["operating_margin"],
                fund_data["revenue_growth"], fund_data["free_cashflow"], fund_data["current_ratio"],
                fund_data["ex_dividend_date"], fund_data["earnings_date"]
            ))

            # Write market-derived fields to technicals
            if mcap is not None or avg_vol is not None or beta is not None:
                cur.execute("""
                    INSERT INTO technicals (symbol, market_cap, avg_volume, beta, updated)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        market_cap = COALESCE(excluded.market_cap, technicals.market_cap),
                        avg_volume = COALESCE(excluded.avg_volume, technicals.avg_volume),
                        beta = COALESCE(excluded.beta, technicals.beta),
                        updated = excluded.updated
                """, (symbol, mcap, avg_vol, beta, datetime.now(UK).isoformat()))

            updated += 1
            if i % 25 == 0:
                print(f"  …{i}/{len(symbols)}", flush=True)
                conn.commit()
            time.sleep(0.25)

        except Exception as e:
            print(f"  {symbol}: {e}")

    cur.execute("""
        INSERT INTO app_settings (key, value) VALUES ('fundamentals_updated', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (datetime.now(UK).isoformat(),))

    conn.commit()
    conn.close()
    print(f"Done. Updated {updated} symbols. History written for {today}.")

if __name__ == "__main__":
    main()