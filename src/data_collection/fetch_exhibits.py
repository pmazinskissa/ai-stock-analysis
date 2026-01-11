#!/usr/bin/env python3
"""
Fetch 8-K Exhibit Content (Press Releases)

Many 8-K filings include press releases as exhibits (EX-99.1, EX-99.2, etc.).
This script downloads exhibit content and appends it to the filing text.

Usage:
    python -m src.data_collection.fetch_exhibits
"""

import sys
import time
import re
import logging
from pathlib import Path
from typing import Dict, List, Optional

import requests

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import DatabaseManager
from src.utils.config import DB_PATH, SEC_USER_AGENT, SEC_REQUESTS_PER_SECOND

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)

# Rate limiting
MIN_REQUEST_INTERVAL = 1.0 / SEC_REQUESTS_PER_SECOND
last_request_time = 0


def rate_limit():
    """Ensure we don't exceed SEC rate limits."""
    global last_request_time
    elapsed = time.time() - last_request_time
    if elapsed < MIN_REQUEST_INTERVAL:
        time.sleep(MIN_REQUEST_INTERVAL - elapsed)
    last_request_time = time.time()


def make_sec_request(url: str) -> Optional[requests.Response]:
    """Make a rate-limited request to SEC EDGAR."""
    rate_limit()
    
    headers = {
        'User-Agent': SEC_USER_AGENT,
        'Accept-Encoding': 'gzip, deflate',
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        return response
    except Exception as e:
        logger.debug(f"Request failed: {url} - {e}")
        return None


def get_filing_index(cik: str, accession: str) -> Optional[Dict]:
    """
    Get the filing index to find all documents including exhibits.
    
    Returns:
        Dict with document list
    """
    accession_nodash = accession.replace('-', '')
    
    # Try JSON index first (newer filings)
    url = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accession_nodash}/index.json"
    response = make_sec_request(url)
    
    if response:
        try:
            return response.json()
        except:
            pass
    
    # Fall back to HTML index
    url = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accession_nodash}/"
    response = make_sec_request(url)
    
    if response:
        # Parse HTML to find document links
        html = response.text
        # Find all .htm and .txt files
        docs = re.findall(r'href="([^"]+\.(htm|txt))"', html, re.IGNORECASE)
        return {'documents': [{'name': d[0]} for d in docs]}
    
    return None


def download_document(cik: str, accession: str, filename: str) -> Optional[str]:
    """Download a document from a filing."""
    accession_nodash = accession.replace('-', '')
    url = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accession_nodash}/{filename}"
    
    response = make_sec_request(url)
    
    if response:
        # Clean HTML
        text = response.text
        if '<html' in text.lower() or '<body' in text.lower():
            # Remove HTML tags
            text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r'<[^>]+>', ' ', text)
            text = re.sub(r'\s+', ' ', text)
            # Decode common HTML entities
            text = text.replace('&nbsp;', ' ')
            text = text.replace('&amp;', '&')
            text = text.replace('&lt;', '<')
            text = text.replace('&gt;', '>')
            text = text.replace('&#8217;', "'")
            text = text.replace('&#8220;', '"')
            text = text.replace('&#8221;', '"')
        return text.strip()
    
    return None


def is_exhibit_99(filename: str) -> bool:
    """Check if file is an EX-99 exhibit (usually press releases)."""
    filename_lower = filename.lower()
    patterns = [
        'ex99', 'ex-99', 'ex_99',
        'exhibit99', 'exhibit-99', 'exhibit_99',
        'pressrelease', 'press-release', 'press_release',
        'newsrelease', 'news-release',
    ]
    return any(p in filename_lower for p in patterns)


def fetch_exhibits_for_filing(cik: str, accession: str) -> List[str]:
    """
    Fetch all EX-99 exhibits for a filing.
    
    Returns:
        List of exhibit text content
    """
    exhibits = []
    
    index = get_filing_index(cik, accession)
    if not index:
        return exhibits
    
    # Find exhibit documents
    if 'directory' in index:
        # JSON format
        docs = index.get('directory', {}).get('item', [])
        if isinstance(docs, dict):
            docs = [docs]
        doc_names = [d.get('name', '') for d in docs]
    else:
        # Parsed HTML format
        docs = index.get('documents', [])
        doc_names = [d.get('name', '') for d in docs]
    
    for doc_name in doc_names:
        if is_exhibit_99(doc_name):
            content = download_document(cik, accession, doc_name)
            if content and len(content) > 100:  # Skip tiny files
                exhibits.append(content)
                logger.debug(f"Found exhibit: {doc_name} ({len(content)} chars)")
    
    return exhibits


def main():
    print("\n" + "="*60)
    print("FETCH 8-K EXHIBITS (PRESS RELEASES)")
    print("="*60)
    
    db = DatabaseManager(str(DB_PATH))
    
    # Get all filings with CIK info
    query = """
        SELECT fs.staging_id, fs.accession_number, fs.full_text, 
               c.cik, c.ticker,
               LENGTH(fs.full_text) as current_length
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE c.cik IS NOT NULL
        ORDER BY fs.filing_date DESC
    """
    filings = db.execute_query(query)
    
    print(f"\nTotal filings to check: {len(filings)}")
    
    # Stats
    filings_with_exhibits = 0
    total_exhibits_found = 0
    filings_updated = 0
    
    start_time = time.time()
    
    for i, filing in enumerate(filings):
        cik = filing['cik']
        accession = filing['accession_number']
        staging_id = filing['staging_id']
        current_text = filing['full_text'] or ''
        
        # Fetch exhibits
        exhibits = fetch_exhibits_for_filing(cik, accession)
        
        if exhibits:
            filings_with_exhibits += 1
            total_exhibits_found += len(exhibits)
            
            # Combine current text with exhibits
            combined_text = current_text
            for j, exhibit in enumerate(exhibits):
                combined_text += f"\n\n=== EXHIBIT {j+1} (PRESS RELEASE) ===\n\n"
                combined_text += exhibit[:100000]  # Limit size
            
            # Update database
            update_query = """
                UPDATE filing_staging 
                SET full_text = ?, 
                    is_processed = 0,
                    is_ai_related = NULL,
                    ai_confidence = NULL,
                    ai_screening_reason = NULL
                WHERE staging_id = ?
            """
            db.execute_write(update_query, (combined_text[:500000], staging_id))
            filings_updated += 1
        
        # Progress
        if (i + 1) % 100 == 0:
            elapsed = time.time() - start_time
            rate = (i + 1) / elapsed * 60 if elapsed > 0 else 0
            print(f"  Progress: {i + 1}/{len(filings)} ({rate:.1f}/min) - "
                  f"Exhibits found: {total_exhibits_found}")
    
    elapsed = time.time() - start_time
    
    # Summary
    print("\n" + "="*60)
    print("EXHIBITS FETCHED")
    print("="*60)
    print(f"\nTime elapsed: {elapsed/60:.1f} minutes")
    print(f"Filings checked: {len(filings)}")
    print(f"Filings with exhibits: {filings_with_exhibits}")
    print(f"Total exhibits found: {total_exhibits_found}")
    print(f"Filings updated: {filings_updated}")
    
    # Show sample
    query = """
        SELECT c.ticker, fs.filing_date, LENGTH(fs.full_text) as text_length
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE fs.full_text LIKE '%EXHIBIT%PRESS RELEASE%'
        ORDER BY fs.filing_date DESC
        LIMIT 10
    """
    samples = db.execute_query(query)
    
    if samples:
        print("\nSample filings with exhibits:")
        for s in samples:
            print(f"  {s['ticker']} ({s['filing_date']}): {s['text_length']:,} chars")
    
    # Count filings needing re-screening
    query = "SELECT COUNT(*) as count FROM filing_staging WHERE is_processed = 0"
    need_screening = db.execute_query(query)[0]['count']
    
    print(f"\nFilings needing re-screening: {need_screening}")
    print("="*60)
    
    print("\n[OK] Exhibits fetched!")
    print("\nNext step: Re-run screening:")
    print("  python -m src.extraction.screen_filings")


if __name__ == "__main__":
    main()
