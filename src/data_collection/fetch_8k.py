#!/usr/bin/env python3
"""
Fetch 8-K Filings from SEC EDGAR (FR-DC-05)

Downloads all 8-K filings for S&P 500 companies from 2023-2025.
Stores filing metadata and content in the filing_staging table.

SEC EDGAR Rate Limit: 10 requests per second
Required: User-Agent header with contact info

Usage:
    python -m src.data_collection.fetch_8k
"""

import sys
import time
import re
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

import requests

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import DatabaseManager, get_all_companies, insert_filing_staging
from src.utils.config import (
    DB_PATH,
    ANALYSIS_START_DATE,
    ANALYSIS_END_DATE,
    SEC_USER_AGENT,
    SEC_REQUESTS_PER_SECOND,
    FILINGS_DIR,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)

# SEC EDGAR URLs
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SEC_FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/{filename}"

# Rate limiting
MIN_REQUEST_INTERVAL = 1.0 / SEC_REQUESTS_PER_SECOND  # 0.1 seconds
last_request_time = 0


def rate_limit():
    """Ensure we don't exceed SEC rate limits."""
    global last_request_time
    elapsed = time.time() - last_request_time
    if elapsed < MIN_REQUEST_INTERVAL:
        time.sleep(MIN_REQUEST_INTERVAL - elapsed)
    last_request_time = time.time()


def make_sec_request(url: str, headers: Dict = None) -> Optional[requests.Response]:
    """Make a rate-limited request to SEC EDGAR."""
    rate_limit()
    
    if headers is None:
        headers = {}
    
    headers['User-Agent'] = SEC_USER_AGENT
    headers['Accept-Encoding'] = 'gzip, deflate'
    
    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        return response
    except requests.exceptions.RequestException as e:
        logger.warning(f"Request failed: {url} - {e}")
        return None


def get_company_filings(cik: str) -> Optional[Dict]:
    """
    Get all filings for a company from SEC EDGAR.
    
    Args:
        cik: Company CIK number (zero-padded to 10 digits)
        
    Returns:
        JSON response with filing data
    """
    url = SEC_SUBMISSIONS_URL.format(cik=cik)
    response = make_sec_request(url)
    
    if response:
        return response.json()
    return None


def filter_8k_filings(filings_data: Dict, start_date: str, end_date: str) -> List[Dict]:
    """
    Filter filings to only 8-K and 8-K/A within date range.
    
    Args:
        filings_data: SEC submissions JSON
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        
    Returns:
        List of 8-K filing info dicts
    """
    results = []
    
    recent = filings_data.get('filings', {}).get('recent', {})
    if not recent:
        return results
    
    forms = recent.get('form', [])
    dates = recent.get('filingDate', [])
    accessions = recent.get('accessionNumber', [])
    primary_docs = recent.get('primaryDocument', [])
    
    for i, form in enumerate(forms):
        if form not in ('8-K', '8-K/A'):
            continue
        
        filing_date = dates[i] if i < len(dates) else None
        if not filing_date:
            continue
        
        # Check date range
        if filing_date < start_date or filing_date > end_date:
            continue
        
        accession = accessions[i] if i < len(accessions) else None
        primary_doc = primary_docs[i] if i < len(primary_docs) else None
        
        results.append({
            'form': form,
            'filing_date': filing_date,
            'accession_number': accession,
            'primary_document': primary_doc,
        })
    
    return results


def get_8k_items(filing_text: str) -> str:
    """Extract 8-K item numbers from filing text."""
    # Common 8-K item patterns
    item_pattern = r'Item\s+(\d+\.\d+)'
    matches = re.findall(item_pattern, filing_text, re.IGNORECASE)
    
    if matches:
        # Deduplicate and sort
        unique_items = sorted(set(matches))
        return ', '.join(f"Item {item}" for item in unique_items)
    
    return ""


def download_filing_content(cik: str, accession: str, primary_doc: str) -> Optional[str]:
    """
    Download the content of an 8-K filing.
    
    Args:
        cik: Company CIK
        accession: Accession number
        primary_doc: Primary document filename
        
    Returns:
        Filing text content
    """
    # Remove dashes from accession number for URL
    accession_nodash = accession.replace('-', '')
    
    # Try primary document first
    url = SEC_FILING_URL.format(
        cik=cik.lstrip('0'),  # Remove leading zeros
        accession_nodash=accession_nodash,
        filename=primary_doc
    )
    
    response = make_sec_request(url)
    
    if response:
        content_type = response.headers.get('content-type', '')
        
        if 'html' in content_type or primary_doc.endswith('.htm'):
            # Parse HTML to extract text
            text = response.text
            # Remove HTML tags (simple approach)
            text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r'<[^>]+>', ' ', text)
            text = re.sub(r'\s+', ' ', text)
            # Decode HTML entities
            text = text.replace('&nbsp;', ' ')
            text = text.replace('&amp;', '&')
            text = text.replace('&lt;', '<')
            text = text.replace('&gt;', '>')
            text = text.replace('&#8217;', "'")
            text = text.replace('&#8220;', '"')
            text = text.replace('&#8221;', '"')
            return text.strip()
        else:
            return response.text
    
    return None


def process_company_filings(
    db: DatabaseManager,
    company: Dict,
    start_date: str,
    end_date: str
) -> Tuple[int, int]:
    """
    Fetch and store all 8-K filings for a company.
    
    Returns:
        Tuple of (filings_found, filings_stored)
    """
    cik = company.get('cik')
    if not cik:
        logger.debug(f"No CIK for {company['ticker']}")
        return 0, 0
    
    # Get company filings
    filings_data = get_company_filings(cik)
    if not filings_data:
        logger.warning(f"Could not fetch filings for {company['ticker']} (CIK: {cik})")
        return 0, 0
    
    # Filter to 8-K filings in date range
    eight_k_filings = filter_8k_filings(filings_data, start_date, end_date)
    
    if not eight_k_filings:
        return 0, 0
    
    stored = 0
    
    for filing in eight_k_filings:
        accession = filing['accession_number']
        
        # Check if already exists
        query = "SELECT staging_id FROM filing_staging WHERE accession_number = ?"
        existing = db.execute_query(query, (accession,))
        if existing:
            continue
        
        # Download content
        content = download_filing_content(
            cik,
            accession,
            filing['primary_document']
        )
        
        if content:
            # Extract item numbers
            items = get_8k_items(content)
            
            # Build URL
            accession_nodash = accession.replace('-', '')
            filing_url = SEC_FILING_URL.format(
                cik=cik.lstrip('0'),
                accession_nodash=accession_nodash,
                filename=filing['primary_document']
            )
            
            # Store in database
            filing_record = {
                'company_id': company['company_id'],
                'filing_date': filing['filing_date'],
                'accession_number': accession,
                'filing_url': filing_url,
                'item_numbers': items,
                'full_text': content[:500000] if content else None,  # Limit size
            }
            
            try:
                insert_filing_staging(db, [filing_record])
                stored += 1
            except Exception as e:
                logger.error(f"Failed to store filing {accession}: {e}")
    
    return len(eight_k_filings), stored


def main():
    """Main function to fetch all 8-K filings."""
    print("\n" + "="*60)
    print("STEP 5: FETCH 8-K FILINGS FROM SEC EDGAR")
    print("="*60)
    print(f"\nDate range: {ANALYSIS_START_DATE} to {ANALYSIS_END_DATE}")
    print(f"Rate limit: {SEC_REQUESTS_PER_SECOND} requests/second")
    
    # Initialize database
    db = DatabaseManager(str(DB_PATH))
    
    # Get all companies with CIK
    companies = get_all_companies(db)
    companies_with_cik = [c for c in companies if c.get('cik')]
    
    if not companies_with_cik:
        logger.error("No companies with CIK found. Check Step 2 data.")
        sys.exit(1)
    
    print(f"\nCompanies with CIK: {len(companies_with_cik)}/{len(companies)}")
    
    # Check existing filings
    existing = db.get_table_count('filing_staging')
    print(f"Existing filings in staging: {existing}")
    
    # Estimate time
    # ~2 requests per company (1 for list, 1+ for content per 8-K)
    # Assume average 5 8-Ks per company over 3 years = 6 requests per company
    est_requests = len(companies_with_cik) * 6
    est_minutes = est_requests * MIN_REQUEST_INTERVAL / 60
    print(f"\nEstimated time: {est_minutes:.0f}-{est_minutes*2:.0f} minutes")
    print("(Depends on number of filings per company)\n")
    
    # Process companies
    total_found = 0
    total_stored = 0
    companies_with_filings = 0
    companies_processed = 0
    errors = 0
    
    start_time = time.time()
    
    for i, company in enumerate(companies_with_cik):
        try:
            found, stored = process_company_filings(
                db, company, ANALYSIS_START_DATE, ANALYSIS_END_DATE
            )
            
            total_found += found
            total_stored += stored
            if found > 0:
                companies_with_filings += 1
            companies_processed += 1
            
        except Exception as e:
            logger.error(f"Error processing {company['ticker']}: {e}")
            errors += 1
        
        # Progress update
        if (i + 1) % 25 == 0:
            elapsed = time.time() - start_time
            rate = (i + 1) / elapsed * 60 if elapsed > 0 else 0
            print(f"  Progress: {i + 1}/{len(companies_with_cik)} companies "
                  f"({rate:.1f}/min) - {total_stored} filings stored")
    
    elapsed = time.time() - start_time
    
    # Summary
    print("\n" + "="*60)
    print("8-K FILINGS DOWNLOADED")
    print("="*60)
    print(f"\nTime elapsed: {elapsed/60:.1f} minutes")
    print(f"Companies processed: {companies_processed}")
    print(f"Companies with 8-K filings: {companies_with_filings}")
    print(f"Total 8-K filings found: {total_found}")
    print(f"New filings stored: {total_stored}")
    print(f"Errors: {errors}")
    
    # Filing statistics
    query = """
        SELECT 
            COUNT(*) as total,
            COUNT(DISTINCT company_id) as companies,
            MIN(filing_date) as earliest,
            MAX(filing_date) as latest
        FROM filing_staging
    """
    stats = db.execute_query(query)[0]
    
    print(f"\nDatabase totals:")
    print(f"  Total filings: {stats['total']}")
    print(f"  Companies: {stats['companies']}")
    print(f"  Date range: {stats['earliest']} to {stats['latest']}")
    
    # Filings by year
    query = """
        SELECT 
            substr(filing_date, 1, 4) as year,
            COUNT(*) as count
        FROM filing_staging
        GROUP BY year
        ORDER BY year
    """
    by_year = db.execute_query(query)
    print("\n  By year:")
    for y in by_year:
        print(f"    {y['year']}: {y['count']} filings")
    
    # Top companies by filing count
    query = """
        SELECT c.ticker, COUNT(*) as filing_count
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        GROUP BY c.ticker
        ORDER BY filing_count DESC
        LIMIT 10
    """
    top = db.execute_query(query)
    print("\n  Most active filers:")
    for t in top:
        print(f"    {t['ticker']}: {t['filing_count']} filings")
    
    # Sample filings
    query = """
        SELECT c.ticker, fs.filing_date, fs.item_numbers,
               substr(fs.full_text, 1, 200) as preview
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        ORDER BY fs.filing_date DESC
        LIMIT 5
    """
    samples = db.execute_query(query)
    print("\n  Recent filings (preview):")
    for s in samples:
        items = s['item_numbers'][:30] if s['item_numbers'] else "N/A"
        preview = s['preview'][:80] + "..." if s['preview'] else "N/A"
        print(f"    {s['ticker']} ({s['filing_date']}): {items}")
        print(f"      {preview}")
    
    print("="*60)
    
    print("\n[OK] Step 5 complete!")
    print("\nNext step:")
    print("  python -m src.extraction.screen_filings")


if __name__ == "__main__":
    main()
