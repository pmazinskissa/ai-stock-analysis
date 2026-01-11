#!/usr/bin/env python3
"""
Fetch Company Fundamentals - Automated Version (FR-DC-06)

Non-interactive version that fetches all missing fundamental data.

Usage:
    python -m src.data_collection.fetch_fundamentals_auto
"""

import sys
import time
import logging
from pathlib import Path
from typing import Dict, Optional

import yfinance as yf

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import DatabaseManager, get_all_companies
from src.utils.config import DB_PATH

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)

DELAY_BETWEEN_REQUESTS = 0.25


def fetch_company_fundamentals(ticker: str) -> Optional[Dict]:
    """Fetch fundamental data from Yahoo Finance."""
    try:
        stock = yf.Ticker(ticker)
        info = stock.info
        
        return {
            'market_cap': info.get('marketCap'),
            'revenue': info.get('totalRevenue'),
            'employees': info.get('fullTimeEmployees'),
        }
    except Exception as e:
        logger.warning(f"Failed to fetch {ticker}: {e}")
        return None


def calculate_historical_market_cap(db: DatabaseManager, company_id: int) -> Optional[tuple]:
    """Get prices for market cap adjustment."""
    query = """
        SELECT adj_close FROM stock_prices
        WHERE company_id = ? AND date = '2023-01-03'
    """
    hist = db.execute_query(query, (company_id,))
    
    query = """
        SELECT adj_close FROM stock_prices
        WHERE company_id = ? ORDER BY date DESC LIMIT 1
    """
    curr = db.execute_query(query, (company_id,))
    
    if hist and curr:
        return hist[0]['adj_close'], curr[0]['adj_close']
    return None


def update_fundamentals(db: DatabaseManager, company_id: int, data: Dict) -> bool:
    """Update company with fundamental data."""
    query = """
        UPDATE companies
        SET market_cap_jan_2023 = ?,
            revenue_2022 = ?,
            employee_count_2022 = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE company_id = ?
    """
    try:
        db.execute_write(query, (
            data.get('market_cap_jan_2023'),
            data.get('revenue'),
            data.get('employees'),
            company_id
        ))
        return True
    except Exception as e:
        logger.error(f"Update failed for {company_id}: {e}")
        return False


def main():
    print("\n" + "="*60)
    print("STEP 4: FETCH COMPANY FUNDAMENTALS")
    print("="*60)
    
    db = DatabaseManager(str(DB_PATH))
    companies = get_all_companies(db)
    
    if not companies:
        logger.error("No companies found. Run Step 2 first.")
        sys.exit(1)
    
    # Filter to companies missing data
    companies_to_fetch = [c for c in companies if c['market_cap_jan_2023'] is None]
    
    total = len(companies)
    to_fetch = len(companies_to_fetch)
    
    print(f"\nTotal companies: {total}")
    print(f"Already have data: {total - to_fetch}")
    print(f"Need to fetch: {to_fetch}")
    
    if to_fetch == 0:
        print("\nAll companies already have fundamental data.")
        return
    
    est_time = to_fetch * DELAY_BETWEEN_REQUESTS / 60
    print(f"\nEstimated time: {est_time:.1f} minutes")
    print("\nFetching...\n")
    
    success = 0
    failed = 0
    failed_tickers = []
    
    for i, company in enumerate(companies_to_fetch):
        ticker = company['ticker']
        company_id = company['company_id']
        
        if (i + 1) % 50 == 0:
            print(f"  Progress: {i + 1}/{to_fetch} ({(i+1)/to_fetch*100:.1f}%) - {success} success, {failed} failed")
        
        yf_data = fetch_company_fundamentals(ticker)
        
        if yf_data and (yf_data.get('market_cap') or yf_data.get('revenue')):
            # Estimate Jan 2023 market cap
            market_cap = yf_data.get('market_cap')
            if market_cap:
                prices = calculate_historical_market_cap(db, company_id)
                if prices and prices[1] and prices[1] > 0:
                    yf_data['market_cap_jan_2023'] = market_cap * (prices[0] / prices[1])
                else:
                    yf_data['market_cap_jan_2023'] = market_cap
            else:
                yf_data['market_cap_jan_2023'] = None
            
            if update_fundamentals(db, company_id, yf_data):
                success += 1
            else:
                failed += 1
                failed_tickers.append(ticker)
        else:
            failed += 1
            failed_tickers.append(ticker)
        
        time.sleep(DELAY_BETWEEN_REQUESTS)
    
    # Summary
    print("\n" + "="*60)
    print("FUNDAMENTALS LOADED")
    print("="*60)
    print(f"\nSuccessfully updated: {success}")
    print(f"Failed: {failed}")
    
    if failed_tickers and len(failed_tickers) <= 30:
        print(f"\nFailed tickers: {', '.join(failed_tickers)}")
    
    # Show top companies
    query = """
        SELECT ticker, market_cap_jan_2023, revenue_2022, employee_count_2022
        FROM companies
        WHERE market_cap_jan_2023 IS NOT NULL
        ORDER BY market_cap_jan_2023 DESC
        LIMIT 10
    """
    top = db.execute_query(query)
    
    print("\nTop 10 by Market Cap (Est. Jan 2023):")
    print(f"  {'Ticker':<8} {'Market Cap':>14} {'Revenue':>14} {'Employees':>10}")
    print("  " + "-"*50)
    for c in top:
        mc = f"${c['market_cap_jan_2023']/1e9:.1f}B" if c['market_cap_jan_2023'] else "N/A"
        rev = f"${c['revenue_2022']/1e9:.1f}B" if c['revenue_2022'] else "N/A"
        emp = f"{c['employee_count_2022']:,}" if c['employee_count_2022'] else "N/A"
        print(f"  {c['ticker']:<8} {mc:>14} {rev:>14} {emp:>10}")
    
    # Coverage
    query = """
        SELECT 
            COUNT(*) as total,
            SUM(CASE WHEN market_cap_jan_2023 IS NOT NULL THEN 1 ELSE 0 END) as has_mc,
            SUM(CASE WHEN revenue_2022 IS NOT NULL THEN 1 ELSE 0 END) as has_rev,
            SUM(CASE WHEN employee_count_2022 IS NOT NULL THEN 1 ELSE 0 END) as has_emp
        FROM companies
    """
    cov = db.execute_query(query)[0]
    
    print(f"\nCoverage:")
    print(f"  Market Cap:  {cov['has_mc']}/{cov['total']} ({cov['has_mc']/cov['total']*100:.1f}%)")
    print(f"  Revenue:     {cov['has_rev']}/{cov['total']} ({cov['has_rev']/cov['total']*100:.1f}%)")
    print(f"  Employees:   {cov['has_emp']}/{cov['total']} ({cov['has_emp']/cov['total']*100:.1f}%)")
    
    print("="*60)
    print("\n[OK] Step 4 complete!")
    print("\nNext step:")
    print("  python -m src.data_collection.fetch_8k")


if __name__ == "__main__":
    main()
