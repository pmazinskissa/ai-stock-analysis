#!/usr/bin/env python3
"""
Fetch S&P 500 Company List (FR-DC-01)

Retrieves the current S&P 500 constituents and populates the companies table.
Uses Wikipedia as the primary source and Yahoo Finance for additional details.

Usage:
    python -m src.data_collection.fetch_sp500
"""

import sys
import time
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd
import requests

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import DatabaseManager, insert_company, get_company_by_ticker
from src.utils.config import (
    DB_PATH, 
    AI_NATIVE_TICKERS,
    SECTOR_ETF_MAP,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)


# Wikipedia URL for S&P 500 list
WIKIPEDIA_SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def fetch_sp500_from_wikipedia() -> pd.DataFrame:
    """
    Fetch S&P 500 constituent list from Wikipedia.
    
    Returns:
        DataFrame with columns: Symbol, Security, GICS Sector, GICS Sub-Industry,
                               Headquarters Location, Date added, CIK, Founded
    """
    logger.info("Fetching S&P 500 list from Wikipedia...")
    
    try:
        # Read the first table from the Wikipedia page
        tables = pd.read_html(WIKIPEDIA_SP500_URL)
        df = tables[0]
        
        logger.info(f"Retrieved {len(df)} companies from Wikipedia")
        
        # Clean up column names
        df.columns = df.columns.str.strip()
        
        # Standardize column names
        column_mapping = {
            'Symbol': 'ticker',
            'Security': 'company_name',
            'GICS Sector': 'sector',
            'GICS Sub-Industry': 'industry',
            'Headquarters Location': 'headquarters',
            'Date added': 'date_added',
            'CIK': 'cik',
            'Founded': 'founded'
        }
        
        # Only rename columns that exist
        existing_columns = {k: v for k, v in column_mapping.items() if k in df.columns}
        df = df.rename(columns=existing_columns)
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch from Wikipedia: {e}")
        raise


def get_company_info_yfinance(ticker: str) -> Optional[Dict]:
    """
    Get additional company information from Yahoo Finance.
    
    Args:
        ticker: Stock ticker symbol
        
    Returns:
        Dictionary with company info or None if failed
    """
    try:
        import yfinance as yf
        stock = yf.Ticker(ticker)
        info = stock.info
        
        return {
            'market_cap': info.get('marketCap'),
            'revenue': info.get('totalRevenue'),
            'employees': info.get('fullTimeEmployees'),
            'sector_yf': info.get('sector'),
            'industry_yf': info.get('industry'),
        }
    except Exception as e:
        logger.warning(f"Could not fetch Yahoo Finance data for {ticker}: {e}")
        return None


def clean_cik(cik_value) -> Optional[str]:
    """Clean and format CIK number."""
    if pd.isna(cik_value):
        return None
    
    # Convert to string and remove any non-numeric characters
    cik_str = str(cik_value)
    cik_clean = ''.join(c for c in cik_str if c.isdigit())
    
    if cik_clean:
        # CIK should be 10 digits, zero-padded
        return cik_clean.zfill(10)
    return None


def determine_ai_segment(ticker: str, has_ai_announcements: bool = False) -> str:
    """
    Determine the AI segment classification for a company.
    
    Args:
        ticker: Stock ticker symbol
        has_ai_announcements: Whether company has made AI announcements
        
    Returns:
        'ai_native', 'ai_adopter', or 'ai_minimal'
    """
    if ticker in AI_NATIVE_TICKERS:
        return 'ai_native'
    elif has_ai_announcements:
        return 'ai_adopter'
    else:
        return 'ai_minimal'


def populate_companies(db: DatabaseManager, companies_df: pd.DataFrame, fetch_yfinance: bool = False) -> int:
    """
    Populate the companies table with S&P 500 data.
    
    Args:
        db: DatabaseManager instance
        companies_df: DataFrame with company data from Wikipedia
        fetch_yfinance: Whether to fetch additional data from Yahoo Finance
        
    Returns:
        Number of companies inserted
    """
    inserted = 0
    skipped = 0
    errors = 0
    
    total = len(companies_df)
    logger.info(f"Populating companies table with {total} companies...")
    
    for idx, row in companies_df.iterrows():
        ticker = row.get('ticker', '').strip()
        
        if not ticker:
            logger.warning(f"Skipping row {idx}: no ticker")
            continue
        
        # Handle tickers with dots (e.g., BRK.B -> BRK-B for some systems)
        ticker_clean = ticker.replace('.', '-')
        
        # Check if company already exists
        existing = get_company_by_ticker(db, ticker_clean)
        if existing:
            logger.debug(f"Company {ticker_clean} already exists, skipping")
            skipped += 1
            continue
        
        try:
            # Build company data
            company_data = {
                'ticker': ticker_clean,
                'company_name': row.get('company_name', ticker_clean),
                'sector': row.get('sector', 'Unknown'),
                'industry': row.get('industry'),
                'cik': clean_cik(row.get('cik')),
                'ai_segment': determine_ai_segment(ticker_clean),
                'sp500_member_start': None,  # Could parse date_added
                'sp500_member_end': None,
            }
            
            # Optionally fetch additional data from Yahoo Finance
            if fetch_yfinance:
                yf_data = get_company_info_yfinance(ticker_clean)
                if yf_data:
                    company_data['market_cap_jan_2023'] = yf_data.get('market_cap')
                    company_data['revenue_2022'] = yf_data.get('revenue')
                    company_data['employee_count_2022'] = yf_data.get('employees')
                
                # Rate limiting for Yahoo Finance
                time.sleep(0.5)
            
            # Insert company
            company_id = insert_company(db, company_data)
            inserted += 1
            
            if inserted % 50 == 0:
                logger.info(f"Progress: {inserted}/{total} companies inserted")
                
        except Exception as e:
            logger.error(f"Error inserting {ticker_clean}: {e}")
            errors += 1
    
    logger.info(f"Completed: {inserted} inserted, {skipped} skipped, {errors} errors")
    return inserted


def print_summary(db: DatabaseManager):
    """Print summary of companies table."""
    
    # Count by segment
    query_segments = """
        SELECT ai_segment, COUNT(*) as count 
        FROM companies 
        GROUP BY ai_segment
        ORDER BY count DESC
    """
    segments = db.execute_query(query_segments)
    
    # Count by sector
    query_sectors = """
        SELECT sector, COUNT(*) as count 
        FROM companies 
        GROUP BY sector
        ORDER BY count DESC
    """
    sectors = db.execute_query(query_sectors)
    
    # Total count
    total = db.get_table_count('companies')
    
    print("\n" + "="*60)
    print("S&P 500 COMPANIES LOADED")
    print("="*60)
    print(f"\nTotal Companies: {total}")
    
    print("\nBy AI Segment:")
    for seg in segments:
        print(f"  {seg['ai_segment']:15} {seg['count']:>5} companies")
    
    print("\nBy Sector:")
    for sec in sectors:
        print(f"  {sec['sector']:30} {sec['count']:>3} companies")
    
    # List AI-native companies
    query_native = """
        SELECT ticker, company_name 
        FROM companies 
        WHERE ai_segment = 'ai_native'
        ORDER BY ticker
    """
    natives = db.execute_query(query_native)
    
    print(f"\nAI-Native Companies ({len(natives)}):")
    for n in natives:
        print(f"  {n['ticker']:6} - {n['company_name']}")
    
    print("="*60 + "\n")


def main():
    """Main function to fetch and populate S&P 500 companies."""
    print("\n" + "="*60)
    print("STEP 2: FETCH S&P 500 COMPANY LIST")
    print("="*60)
    
    # Initialize database connection
    db = DatabaseManager(str(DB_PATH))
    
    # Check current count
    current_count = db.get_table_count('companies')
    if current_count > 0:
        print(f"\nCompanies table already has {current_count} records.")
        response = input("Do you want to add any missing companies? (Y/n): ")
        if response.lower() == 'n':
            print("Aborted.")
            return
    
    # Fetch from Wikipedia
    try:
        companies_df = fetch_sp500_from_wikipedia()
    except Exception as e:
        logger.error(f"Failed to fetch S&P 500 list: {e}")
        sys.exit(1)
    
    # Ask about Yahoo Finance data
    print("\nFetching additional data from Yahoo Finance will provide:")
    print("  - Market cap (as of today)")
    print("  - Revenue")
    print("  - Employee count")
    print("This takes about 5 minutes due to rate limiting.")
    
    fetch_yf = input("\nFetch Yahoo Finance data? (y/N): ")
    fetch_yfinance = fetch_yf.lower() == 'y'
    
    # Populate database
    inserted = populate_companies(db, companies_df, fetch_yfinance=fetch_yfinance)
    
    # Print summary
    print_summary(db)
    
    print("[OK] Step 2 complete!")
    print("\nNext step:")
    print("  python -m src.data_collection.fetch_prices")


if __name__ == "__main__":
    main()
