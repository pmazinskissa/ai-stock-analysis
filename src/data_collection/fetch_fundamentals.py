#!/usr/bin/env python3
"""
Fetch Company Fundamentals (FR-DC-06)

Retrieves market cap, revenue, and employee count for normalization.
Uses Yahoo Finance as the data source.

Note: Yahoo Finance provides current data, not historical point-in-time.
Market cap will be current, but we'll also calculate Jan 2023 market cap
from price data when possible.

Usage:
    python -m src.data_collection.fetch_fundamentals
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

# Rate limiting
DELAY_BETWEEN_REQUESTS = 0.3  # seconds


def fetch_company_fundamentals(ticker: str) -> Optional[Dict]:
    """
    Fetch fundamental data for a company from Yahoo Finance.
    
    Args:
        ticker: Stock ticker symbol
        
    Returns:
        Dictionary with fundamental data or None if failed
    """
    try:
        stock = yf.Ticker(ticker)
        info = stock.info
        
        # Get key metrics
        fundamentals = {
            'market_cap': info.get('marketCap'),
            'revenue': info.get('totalRevenue'),
            'employees': info.get('fullTimeEmployees'),
            'sector_yf': info.get('sector'),
            'industry_yf': info.get('industry'),
            'currency': info.get('currency'),
            'country': info.get('country'),
        }
        
        return fundamentals
        
    except Exception as e:
        logger.warning(f"Failed to fetch fundamentals for {ticker}: {e}")
        return None


def calculate_historical_market_cap(db: DatabaseManager, company_id: int, date: str) -> Optional[float]:
    """
    Calculate market cap at a historical date using price and shares outstanding.
    
    For simplicity, we estimate using:
    market_cap_historical = market_cap_current * (price_historical / price_current)
    
    This assumes shares outstanding hasn't changed significantly.
    """
    query = """
        SELECT adj_close
        FROM stock_prices
        WHERE company_id = ? AND date = ?
    """
    
    # Get historical price
    hist_result = db.execute_query(query, (company_id, date))
    if not hist_result:
        return None
    hist_price = hist_result[0]['adj_close']
    
    # Get latest price
    query = """
        SELECT adj_close
        FROM stock_prices
        WHERE company_id = ?
        ORDER BY date DESC
        LIMIT 1
    """
    latest_result = db.execute_query(query, (company_id,))
    if not latest_result:
        return None
    latest_price = latest_result[0]['adj_close']
    
    return hist_price, latest_price


def update_company_fundamentals(db: DatabaseManager, company_id: int, fundamentals: Dict) -> bool:
    """
    Update company record with fundamental data.
    
    Returns:
        True if successful
    """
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
            fundamentals.get('market_cap_jan_2023'),
            fundamentals.get('revenue'),
            fundamentals.get('employees'),
            company_id
        ))
        return True
    except Exception as e:
        logger.error(f"Failed to update company {company_id}: {e}")
        return False


def main():
    """Main function to fetch fundamentals for all companies."""
    print("\n" + "="*60)
    print("STEP 4: FETCH COMPANY FUNDAMENTALS")
    print("="*60)
    
    # Initialize database
    db = DatabaseManager(str(DB_PATH))
    
    # Get all companies
    companies = get_all_companies(db)
    if not companies:
        logger.error("No companies found in database. Run Step 2 first.")
        sys.exit(1)
    
    total = len(companies)
    logger.info(f"Fetching fundamentals for {total} companies...")
    
    # Check existing data
    query = """
        SELECT COUNT(*) as count FROM companies 
        WHERE market_cap_jan_2023 IS NOT NULL
    """
    existing = db.execute_query(query)[0]['count']
    print(f"\nCompanies with existing fundamental data: {existing}/{total}")
    
    if existing > 0:
        response = input("Refetch all data? (y/N): ")
        if response.lower() != 'y':
            print("Fetching only missing data...")
            companies = [c for c in companies if c['market_cap_jan_2023'] is None]
            print(f"Companies to fetch: {len(companies)}")
    
    if not companies:
        print("No companies need updating.")
        return
    
    print(f"\nFetching from Yahoo Finance...")
    print("This will take approximately {:.1f} minutes.".format(len(companies) * DELAY_BETWEEN_REQUESTS / 60))
    print("")
    
    # Fetch fundamentals
    success = 0
    failed = 0
    failed_tickers = []
    
    for i, company in enumerate(companies):
        ticker = company['ticker']
        company_id = company['company_id']
        
        # Progress update
        if (i + 1) % 50 == 0 or i == 0:
            print(f"  Progress: {i + 1}/{len(companies)} ({(i+1)/len(companies)*100:.1f}%)")
        
        # Fetch from Yahoo Finance
        yf_data = fetch_company_fundamentals(ticker)
        
        if yf_data and (yf_data.get('market_cap') or yf_data.get('revenue')):
            # Calculate estimated Jan 2023 market cap
            market_cap_current = yf_data.get('market_cap')
            
            if market_cap_current:
                prices = calculate_historical_market_cap(db, company_id, '2023-01-03')
                if prices:
                    hist_price, curr_price = prices
                    if curr_price and curr_price > 0:
                        # Estimate historical market cap
                        market_cap_jan_2023 = market_cap_current * (hist_price / curr_price)
                        yf_data['market_cap_jan_2023'] = market_cap_jan_2023
                    else:
                        yf_data['market_cap_jan_2023'] = market_cap_current
                else:
                    yf_data['market_cap_jan_2023'] = market_cap_current
            else:
                yf_data['market_cap_jan_2023'] = None
            
            # Update database
            if update_company_fundamentals(db, company_id, yf_data):
                success += 1
            else:
                failed += 1
                failed_tickers.append(ticker)
        else:
            failed += 1
            failed_tickers.append(ticker)
        
        # Rate limiting
        time.sleep(DELAY_BETWEEN_REQUESTS)
    
    # Summary
    print("\n" + "="*60)
    print("FUNDAMENTALS LOADED")
    print("="*60)
    print(f"\nSuccessfully updated: {success}")
    print(f"Failed: {failed}")
    
    if failed_tickers:
        print(f"\nFailed tickers ({len(failed_tickers)}):")
        for t in failed_tickers[:20]:
            print(f"  - {t}")
        if len(failed_tickers) > 20:
            print(f"  ... and {len(failed_tickers) - 20} more")
    
    # Show sample data
    query = """
        SELECT ticker, company_name, sector, 
               market_cap_jan_2023, revenue_2022, employee_count_2022
        FROM companies
        WHERE market_cap_jan_2023 IS NOT NULL
        ORDER BY market_cap_jan_2023 DESC
        LIMIT 15
    """
    top = db.execute_query(query)
    
    print("\nTop 15 Companies by Market Cap (Est. Jan 2023):")
    print(f"  {'Ticker':<8} {'Market Cap':>15} {'Revenue':>15} {'Employees':>10}")
    print("  " + "-"*55)
    for c in top:
        mc = f"${c['market_cap_jan_2023']/1e9:.1f}B" if c['market_cap_jan_2023'] else "N/A"
        rev = f"${c['revenue_2022']/1e9:.1f}B" if c['revenue_2022'] else "N/A"
        emp = f"{c['employee_count_2022']:,}" if c['employee_count_2022'] else "N/A"
        print(f"  {c['ticker']:<8} {mc:>15} {rev:>15} {emp:>10}")
    
    # Coverage stats
    query = """
        SELECT 
            COUNT(*) as total,
            SUM(CASE WHEN market_cap_jan_2023 IS NOT NULL THEN 1 ELSE 0 END) as has_mc,
            SUM(CASE WHEN revenue_2022 IS NOT NULL THEN 1 ELSE 0 END) as has_rev,
            SUM(CASE WHEN employee_count_2022 IS NOT NULL THEN 1 ELSE 0 END) as has_emp
        FROM companies
    """
    coverage = db.execute_query(query)[0]
    
    print(f"\nData Coverage:")
    print(f"  Market Cap:  {coverage['has_mc']}/{coverage['total']} ({coverage['has_mc']/coverage['total']*100:.1f}%)")
    print(f"  Revenue:     {coverage['has_rev']}/{coverage['total']} ({coverage['has_rev']/coverage['total']*100:.1f}%)")
    print(f"  Employees:   {coverage['has_emp']}/{coverage['total']} ({coverage['has_emp']/coverage['total']*100:.1f}%)")
    
    print("="*60)
    
    print("\n[OK] Step 4 complete!")
    print("\nNext step:")
    print("  python -m src.data_collection.fetch_8k")


if __name__ == "__main__":
    main()
