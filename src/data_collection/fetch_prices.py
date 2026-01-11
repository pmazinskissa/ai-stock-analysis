#!/usr/bin/env python3
"""
Fetch Stock Prices (FR-DC-02, FR-DC-03)

Retrieves daily OHLCV data for all S&P 500 companies and market indices.
Uses Yahoo Finance as the data source.

Usage:
    python -m src.data_collection.fetch_prices
"""

import sys
import time
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Optional

import pandas as pd
import yfinance as yf

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import (
    DatabaseManager, 
    get_all_companies,
    insert_stock_prices,
    insert_market_data,
)
from src.utils.config import (
    DB_PATH,
    PRICE_START_DATE,
    PRICE_END_DATE,
    MARKET_INDEX_TICKER,
    SECTOR_ETF_TICKERS,
    SECTOR_ETF_MAP,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)

# Batch size for downloading
BATCH_SIZE = 50

# Map sector names to ETF column names
SECTOR_TO_COLUMN = {
    'XLK': 'sector_xlk_return',
    'XLV': 'sector_xlv_return',
    'XLF': 'sector_xlf_return',
    'XLY': 'sector_xly_return',
    'XLP': 'sector_xlp_return',
    'XLE': 'sector_xle_return',
    'XLI': 'sector_xli_return',
    'XLB': 'sector_xlb_return',
    'XLU': 'sector_xlu_return',
    'XLRE': 'sector_xlre_return',
    'XLC': 'sector_xlc_return',
}


def fetch_stock_data(
    tickers: List[str], 
    start_date: str, 
    end_date: str,
    progress_callback=None
) -> Dict[str, pd.DataFrame]:
    """
    Fetch stock price data for multiple tickers.
    
    Args:
        tickers: List of ticker symbols
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        progress_callback: Optional callback function(current, total)
        
    Returns:
        Dictionary mapping ticker to DataFrame with OHLCV data
    """
    results = {}
    total = len(tickers)
    
    # Process in batches
    for i in range(0, total, BATCH_SIZE):
        batch = tickers[i:i + BATCH_SIZE]
        batch_str = ' '.join(batch)
        
        try:
            logger.info(f"Downloading batch {i//BATCH_SIZE + 1}/{(total + BATCH_SIZE - 1)//BATCH_SIZE}: {len(batch)} tickers")
            
            # Download batch
            data = yf.download(
                batch_str,
                start=start_date,
                end=end_date,
                group_by='ticker',
                auto_adjust=False,
                progress=False,
                threads=True
            )
            
            # Parse results
            if len(batch) == 1:
                # Single ticker returns different format
                ticker = batch[0]
                if not data.empty:
                    results[ticker] = data
            else:
                # Multiple tickers
                for ticker in batch:
                    try:
                        if ticker in data.columns.get_level_values(0):
                            ticker_data = data[ticker].dropna(how='all')
                            if not ticker_data.empty:
                                results[ticker] = ticker_data
                    except Exception as e:
                        logger.warning(f"Could not extract data for {ticker}: {e}")
            
            if progress_callback:
                progress_callback(min(i + BATCH_SIZE, total), total)
                
            # Rate limiting
            time.sleep(1)
            
        except Exception as e:
            logger.error(f"Error downloading batch: {e}")
            # Try individual downloads for failed batch
            for ticker in batch:
                try:
                    data = yf.download(ticker, start=start_date, end=end_date, progress=False)
                    if not data.empty:
                        results[ticker] = data
                    time.sleep(0.5)
                except Exception as e2:
                    logger.warning(f"Failed to download {ticker}: {e2}")
    
    return results


def calculate_returns(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate daily returns from adjusted close prices."""
    df = df.copy()
    
    # Get the adjusted close column (handle both formats)
    if 'Adj Close' in df.columns:
        adj_close = df['Adj Close']
    elif 'adj_close' in df.columns:
        adj_close = df['adj_close']
    else:
        # Try to find it
        for col in df.columns:
            if 'adj' in col.lower():
                adj_close = df[col]
                break
        else:
            adj_close = df['Close'] if 'Close' in df.columns else df.iloc[:, 3]
    
    df['daily_return'] = adj_close.pct_change()
    return df


def store_company_prices(db: DatabaseManager, company_id: int, ticker: str, price_df: pd.DataFrame) -> int:
    """
    Store price data for a company in the database.
    
    Returns:
        Number of records inserted
    """
    if price_df.empty:
        return 0
    
    # Calculate returns
    price_df = calculate_returns(price_df)
    
    # Prepare records
    records = []
    for date, row in price_df.iterrows():
        # Handle date format
        if hasattr(date, 'strftime'):
            date_str = date.strftime('%Y-%m-%d')
        else:
            date_str = str(date)[:10]
        
        # Get values (handle both column name formats)
        def get_val(names):
            for name in names:
                if name in row.index:
                    val = row[name]
                    if pd.notna(val):
                        return float(val)
            return None
        
        record = {
            'company_id': company_id,
            'date': date_str,
            'open': get_val(['Open', 'open']),
            'high': get_val(['High', 'high']),
            'low': get_val(['Low', 'low']),
            'close': get_val(['Close', 'close']),
            'adj_close': get_val(['Adj Close', 'adj_close', 'Close', 'close']),
            'volume': get_val(['Volume', 'volume']),
            'daily_return': get_val(['daily_return']),
        }
        
        if record['adj_close'] is not None:
            records.append(record)
    
    if records:
        return insert_stock_prices(db, records)
    return 0


def fetch_and_store_market_data(db: DatabaseManager, start_date: str, end_date: str) -> int:
    """
    Fetch and store market index and sector ETF data.
    
    Returns:
        Number of records inserted
    """
    logger.info("Fetching market and sector ETF data...")
    
    # Tickers to fetch
    tickers = [MARKET_INDEX_TICKER] + SECTOR_ETF_TICKERS
    
    # Fetch data
    price_data = fetch_stock_data(tickers, start_date, end_date)
    
    if MARKET_INDEX_TICKER not in price_data:
        logger.error(f"Failed to fetch market index data ({MARKET_INDEX_TICKER})")
        return 0
    
    # Get market data and calculate returns
    market_df = price_data[MARKET_INDEX_TICKER].copy()
    market_df = calculate_returns(market_df)
    
    # Prepare market data records
    records = []
    
    for date, row in market_df.iterrows():
        if hasattr(date, 'strftime'):
            date_str = date.strftime('%Y-%m-%d')
        else:
            date_str = str(date)[:10]
        
        # Get market values
        sp500_close = row.get('Adj Close') or row.get('Close')
        sp500_return = row.get('daily_return')
        
        if pd.isna(sp500_close):
            continue
        
        record = {
            'date': date_str,
            'sp500_close': float(sp500_close) if pd.notna(sp500_close) else None,
            'sp500_return': float(sp500_return) if pd.notna(sp500_return) else None,
            'risk_free_rate_annual': None,  # Will be filled by FRED data later
        }
        
        # Add sector ETF returns
        for etf_ticker, column_name in SECTOR_TO_COLUMN.items():
            if etf_ticker in price_data:
                etf_df = price_data[etf_ticker]
                if date in etf_df.index:
                    etf_row = etf_df.loc[date]
                    adj_close = etf_row.get('Adj Close') or etf_row.get('Close')
                    
                    # Calculate return if we have previous day
                    if date in market_df.index:
                        idx = market_df.index.get_loc(date)
                        if idx > 0:
                            prev_date = market_df.index[idx - 1]
                            if prev_date in etf_df.index:
                                prev_close = etf_df.loc[prev_date].get('Adj Close') or etf_df.loc[prev_date].get('Close')
                                if pd.notna(adj_close) and pd.notna(prev_close) and prev_close != 0:
                                    etf_return = (adj_close / prev_close) - 1
                                    record[column_name] = float(etf_return)
            
            # Set to None if not calculated
            if column_name not in record:
                record[column_name] = None
        
        records.append(record)
    
    if records:
        return insert_market_data(db, records)
    return 0


def get_existing_price_dates(db: DatabaseManager, company_id: int) -> set:
    """Get set of dates that already have price data for a company."""
    query = "SELECT date FROM stock_prices WHERE company_id = ?"
    results = db.execute_query(query, (company_id,))
    return {r['date'] for r in results}


def main():
    """Main function to fetch all stock prices."""
    print("\n" + "="*60)
    print("STEP 3: FETCH STOCK PRICES")
    print("="*60)
    print(f"\nDate range: {PRICE_START_DATE} to {PRICE_END_DATE}")
    print("(Includes 2022 for beta calculation lookback)")
    
    # Initialize database
    db = DatabaseManager(str(DB_PATH))
    
    # Get all companies
    companies = get_all_companies(db)
    if not companies:
        logger.error("No companies found in database. Run Step 2 first.")
        sys.exit(1)
    
    logger.info(f"Found {len(companies)} companies to fetch prices for")
    
    # Check existing data
    existing_prices = db.get_table_count('stock_prices')
    existing_market = db.get_table_count('market_data')
    
    print(f"\nExisting data:")
    print(f"  Stock prices: {existing_prices:,} records")
    print(f"  Market data: {existing_market:,} records")
    
    # Fetch market data first
    if existing_market == 0:
        print("\n[1/2] Fetching market and sector ETF data...")
        market_records = fetch_and_store_market_data(db, PRICE_START_DATE, PRICE_END_DATE)
        logger.info(f"Stored {market_records:,} market data records")
    else:
        print("\n[1/2] Market data already exists, skipping...")
        market_records = existing_market
    
    # Fetch company prices
    print("\n[2/2] Fetching company stock prices...")
    
    # Get list of tickers
    ticker_to_id = {c['ticker']: c['company_id'] for c in companies}
    tickers = list(ticker_to_id.keys())
    
    # Fetch all price data
    print(f"\nDownloading prices for {len(tickers)} tickers...")
    print("This may take a few minutes...\n")
    
    def progress_callback(current, total):
        pct = (current / total) * 100
        print(f"  Progress: {current}/{total} ({pct:.1f}%)", end='\r')
    
    price_data = fetch_stock_data(tickers, PRICE_START_DATE, PRICE_END_DATE, progress_callback)
    
    print(f"\n\nDownloaded data for {len(price_data)} tickers")
    
    # Store prices
    total_records = 0
    failed_tickers = []
    
    print("\nStoring prices in database...")
    for i, ticker in enumerate(tickers):
        if ticker in price_data:
            company_id = ticker_to_id[ticker]
            records = store_company_prices(db, company_id, ticker, price_data[ticker])
            total_records += records
        else:
            failed_tickers.append(ticker)
        
        if (i + 1) % 100 == 0:
            print(f"  Processed {i + 1}/{len(tickers)} companies ({total_records:,} records)")
    
    # Summary
    print("\n" + "="*60)
    print("STOCK PRICES LOADED")
    print("="*60)
    print(f"\nTotal stock price records: {total_records:,}")
    print(f"Market data records: {market_records:,}")
    print(f"Companies with data: {len(price_data)}/{len(tickers)}")
    
    if failed_tickers:
        print(f"\nFailed tickers ({len(failed_tickers)}):")
        for t in failed_tickers[:20]:
            print(f"  - {t}")
        if len(failed_tickers) > 20:
            print(f"  ... and {len(failed_tickers) - 20} more")
    
    # Verify data
    print("\nData verification:")
    
    # Check date range
    query = "SELECT MIN(date) as min_date, MAX(date) as max_date FROM stock_prices"
    date_range = db.execute_query(query)
    if date_range:
        print(f"  Price date range: {date_range[0]['min_date']} to {date_range[0]['max_date']}")
    
    query = "SELECT MIN(date) as min_date, MAX(date) as max_date FROM market_data"
    date_range = db.execute_query(query)
    if date_range:
        print(f"  Market date range: {date_range[0]['min_date']} to {date_range[0]['max_date']}")
    
    # Sample company check
    query = """
        SELECT c.ticker, COUNT(*) as price_count 
        FROM companies c
        JOIN stock_prices sp ON c.company_id = sp.company_id
        GROUP BY c.ticker
        ORDER BY price_count DESC
        LIMIT 5
    """
    samples = db.execute_query(query)
    print("\n  Sample companies (most data):")
    for s in samples:
        print(f"    {s['ticker']}: {s['price_count']} days")
    
    print("="*60)
    
    print("\n[OK] Step 3 complete!")
    print("\nNext step:")
    print("  python -m src.data_collection.fetch_fundamentals")


if __name__ == "__main__":
    main()
