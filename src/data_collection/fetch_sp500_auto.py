#!/usr/bin/env python3
"""
Fetch S&P 500 Company List - Automated Version (FR-DC-01)

Non-interactive version that skips Yahoo Finance to avoid rate limiting.
Run the full version (fetch_sp500.py) interactively to include Yahoo Finance data.

Usage:
    python -m src.data_collection.fetch_sp500_auto
"""

import sys
import logging
from pathlib import Path
from io import StringIO

import pandas as pd
import requests

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import DatabaseManager, insert_company, get_company_by_ticker
from src.utils.config import DB_PATH, AI_NATIVE_TICKERS

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)

WIKIPEDIA_SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def fetch_sp500_from_wikipedia() -> pd.DataFrame:
    """Fetch S&P 500 constituent list from Wikipedia."""
    logger.info("Fetching S&P 500 list from Wikipedia...")
    
    # Use requests with proper headers to avoid 403
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    response = requests.get(WIKIPEDIA_SP500_URL, headers=headers)
    response.raise_for_status()
    
    # Parse HTML tables
    tables = pd.read_html(StringIO(response.text))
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
        'CIK': 'cik',
    }
    
    existing_columns = {k: v for k, v in column_mapping.items() if k in df.columns}
    df = df.rename(columns=existing_columns)
    
    return df


def clean_cik(cik_value) -> str:
    """Clean and format CIK number."""
    if pd.isna(cik_value):
        return None
    cik_str = str(cik_value)
    cik_clean = ''.join(c for c in cik_str if c.isdigit())
    if cik_clean:
        return cik_clean.zfill(10)
    return None


def determine_ai_segment(ticker: str) -> str:
    """Determine AI segment classification."""
    if ticker in AI_NATIVE_TICKERS:
        return 'ai_native'
    return 'ai_minimal'  # Will update to ai_adopter after extraction


def populate_companies(db: DatabaseManager, companies_df: pd.DataFrame) -> int:
    """Populate the companies table."""
    inserted = 0
    skipped = 0
    errors = 0
    
    total = len(companies_df)
    logger.info(f"Populating companies table with {total} companies...")
    
    for idx, row in companies_df.iterrows():
        ticker = str(row.get('ticker', '')).strip()
        
        if not ticker:
            continue
        
        # Handle tickers with dots (e.g., BRK.B -> BRK-B)
        ticker_clean = ticker.replace('.', '-')
        
        # Check if company already exists
        existing = get_company_by_ticker(db, ticker_clean)
        if existing:
            skipped += 1
            continue
        
        try:
            company_data = {
                'ticker': ticker_clean,
                'company_name': str(row.get('company_name', ticker_clean)),
                'sector': str(row.get('sector', 'Unknown')),
                'industry': str(row.get('industry', '')) if pd.notna(row.get('industry')) else None,
                'cik': clean_cik(row.get('cik')),
                'ai_segment': determine_ai_segment(ticker_clean),
                'sp500_member_start': None,
                'sp500_member_end': None,
            }
            
            insert_company(db, company_data)
            inserted += 1
            
            if inserted % 100 == 0:
                logger.info(f"Progress: {inserted}/{total} companies inserted")
                
        except Exception as e:
            logger.error(f"Error inserting {ticker_clean}: {e}")
            errors += 1
    
    logger.info(f"Completed: {inserted} inserted, {skipped} skipped, {errors} errors")
    return inserted


def print_summary(db: DatabaseManager):
    """Print summary of companies table."""
    
    query_segments = """
        SELECT ai_segment, COUNT(*) as count 
        FROM companies 
        GROUP BY ai_segment
        ORDER BY count DESC
    """
    segments = db.execute_query(query_segments)
    
    query_sectors = """
        SELECT sector, COUNT(*) as count 
        FROM companies 
        GROUP BY sector
        ORDER BY count DESC
        LIMIT 11
    """
    sectors = db.execute_query(query_sectors)
    
    total = db.get_table_count('companies')
    
    print("\n" + "="*60)
    print("S&P 500 COMPANIES LOADED")
    print("="*60)
    print(f"\nTotal Companies: {total}")
    
    print("\nBy AI Segment:")
    for seg in segments:
        print(f"  {seg['ai_segment']:15} {seg['count']:>5} companies")
    
    print("\nBy Sector (GICS):")
    for sec in sectors:
        print(f"  {sec['sector']:35} {sec['count']:>3}")
    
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
    """Main function."""
    print("\n" + "="*60)
    print("STEP 2: FETCH S&P 500 COMPANY LIST")
    print("="*60)
    
    db = DatabaseManager(str(DB_PATH))
    
    current_count = db.get_table_count('companies')
    if current_count > 0:
        print(f"\nCompanies table already has {current_count} records.")
        print("Adding any missing companies...")
    
    try:
        companies_df = fetch_sp500_from_wikipedia()
    except Exception as e:
        logger.error(f"Failed to fetch S&P 500 list: {e}")
        sys.exit(1)
    
    inserted = populate_companies(db, companies_df)
    
    print_summary(db)
    
    print("[OK] Step 2 complete!")
    print("\nNext step:")
    print("  python -m src.data_collection.fetch_prices")


if __name__ == "__main__":
    main()
