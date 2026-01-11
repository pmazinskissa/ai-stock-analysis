#!/usr/bin/env python3
"""
Fetch 8-K Exhibits in Batches

Processes filings in batches to avoid timeouts and respects SEC rate limits.
Saves progress after each batch so it can be resumed.

Usage:
    python -m src.data_collection.fetch_exhibits_batch
    python -m src.data_collection.fetch_exhibits_batch --batch-size 500
"""

import sys
import time
import re
import logging
import argparse
from pathlib import Path
from typing import Optional, List

import requests

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import DatabaseManager
from src.utils.config import DB_PATH, SEC_USER_AGENT, SEC_REQUESTS_PER_SECOND

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# Rate limiting
MIN_REQUEST_INTERVAL = 1.0 / SEC_REQUESTS_PER_SECOND
last_request_time = 0


def rate_limit():
    global last_request_time
    elapsed = time.time() - last_request_time
    if elapsed < MIN_REQUEST_INTERVAL:
        time.sleep(MIN_REQUEST_INTERVAL - elapsed)
    last_request_time = time.time()


def make_sec_request(url: str) -> Optional[requests.Response]:
    rate_limit()
    headers = {'User-Agent': SEC_USER_AGENT, 'Accept-Encoding': 'gzip, deflate'}
    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        return response
    except:
        return None


def get_filing_documents(cik: str, accession: str) -> List[str]:
    """Get list of document names in a filing."""
    accession_nodash = accession.replace('-', '')
    cik_clean = cik.lstrip('0')
    
    # Try JSON index
    url = f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{accession_nodash}/index.json"
    response = make_sec_request(url)
    
    if response:
        try:
            data = response.json()
            items = data.get('directory', {}).get('item', [])
            if isinstance(items, dict):
                items = [items]
            return [item.get('name', '') for item in items if item.get('name')]
        except:
            pass
    
    # Fall back to HTML
    url = f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{accession_nodash}/"
    response = make_sec_request(url)
    if response:
        return re.findall(r'href="([^"]+\.(?:htm|txt))"', response.text, re.IGNORECASE)
    
    return []


def is_exhibit_99(filename: str) -> bool:
    patterns = ['ex99', 'ex-99', 'ex_99', 'exhibit99', 'exhibit-99', 
                'pressrelease', 'press-release', 'newsrelease']
    return any(p in filename.lower() for p in patterns)


def download_document(cik: str, accession: str, filename: str) -> Optional[str]:
    accession_nodash = accession.replace('-', '')
    url = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accession_nodash}/{filename}"
    
    response = make_sec_request(url)
    if not response:
        return None
    
    text = response.text
    if '<html' in text.lower() or '<body' in text.lower():
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = re.sub(r'\s+', ' ', text)
        for old, new in [('&nbsp;', ' '), ('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'),
                         ('&#8217;', "'"), ('&#8220;', '"'), ('&#8221;', '"')]:
            text = text.replace(old, new)
    return text.strip()


def process_filing(db: DatabaseManager, filing: dict) -> bool:
    """Process a single filing. Returns True if exhibits were added."""
    cik = filing['cik']
    accession = filing['accession_number']
    staging_id = filing['staging_id']
    current_text = filing['full_text'] or ''
    
    # Skip if already has exhibits
    if '=== EXHIBIT' in current_text:
        return False
    
    # Get document list
    docs = get_filing_documents(cik, accession)
    
    # Find and download exhibits
    exhibits = []
    for doc in docs:
        if is_exhibit_99(doc):
            content = download_document(cik, accession, doc)
            if content and len(content) > 100:
                exhibits.append(content)
    
    if not exhibits:
        return False
    
    # Combine with existing text
    combined = current_text
    for i, exhibit in enumerate(exhibits):
        combined += f"\n\n=== EXHIBIT {i+1} (PRESS RELEASE) ===\n\n"
        combined += exhibit[:100000]
    
    # Update database and reset screening status
    query = """
        UPDATE filing_staging 
        SET full_text = ?, 
            is_processed = 0,
            is_ai_related = NULL,
            ai_confidence = NULL,
            ai_screening_reason = NULL
        WHERE staging_id = ?
    """
    db.execute_write(query, (combined[:500000], staging_id))
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch-size', type=int, default=500, help='Filings per batch')
    parser.add_argument('--max-batches', type=int, default=None, help='Max batches to run')
    args = parser.parse_args()
    
    print("\n" + "="*60)
    print("FETCH 8-K EXHIBITS (BATCHED)")
    print("="*60)
    
    db = DatabaseManager(str(DB_PATH))
    
    # Count filings needing exhibits
    query = """
        SELECT COUNT(*) as count 
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE c.cik IS NOT NULL
        AND fs.full_text NOT LIKE '%=== EXHIBIT%'
    """
    remaining = db.execute_query(query)[0]['count']
    
    print(f"\nFilings without exhibits: {remaining}")
    print(f"Batch size: {args.batch_size}")
    print(f"Estimated batches: {(remaining + args.batch_size - 1) // args.batch_size}")
    
    batch_num = 0
    total_updated = 0
    
    while True:
        # Get next batch
        query = """
            SELECT fs.staging_id, fs.accession_number, fs.full_text, c.cik, c.ticker
            FROM filing_staging fs
            JOIN companies c ON fs.company_id = c.company_id
            WHERE c.cik IS NOT NULL
            AND fs.full_text NOT LIKE '%=== EXHIBIT%'
            LIMIT ?
        """
        filings = db.execute_query(query, (args.batch_size,))
        
        if not filings:
            print("\nNo more filings to process.")
            break
        
        batch_num += 1
        print(f"\n--- Batch {batch_num}: Processing {len(filings)} filings ---")
        
        batch_updated = 0
        start_time = time.time()
        
        for i, filing in enumerate(filings):
            if process_filing(db, filing):
                batch_updated += 1
            
            if (i + 1) % 50 == 0:
                elapsed = time.time() - start_time
                rate = (i + 1) / elapsed * 60 if elapsed > 0 else 0
                print(f"  Progress: {i+1}/{len(filings)} ({rate:.0f}/min) - Added exhibits: {batch_updated}")
        
        total_updated += batch_updated
        elapsed = time.time() - start_time
        
        print(f"  Batch complete: {batch_updated} filings updated in {elapsed:.1f}s")
        
        if args.max_batches and batch_num >= args.max_batches:
            print(f"\nReached max batches ({args.max_batches}). Stopping.")
            break
    
    # Final summary
    query = """
        SELECT 
            SUM(CASE WHEN full_text LIKE '%=== EXHIBIT%' THEN 1 ELSE 0 END) as with_exhibits,
            SUM(CASE WHEN is_processed = 0 THEN 1 ELSE 0 END) as need_screening,
            COUNT(*) as total
        FROM filing_staging
    """
    stats = db.execute_query(query)[0]
    
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    print(f"Total filings: {stats['total']}")
    print(f"With exhibits: {stats['with_exhibits']}")
    print(f"Need re-screening: {stats['need_screening']}")
    print(f"This run added: {total_updated}")
    print("="*60)
    
    if stats['need_screening'] > 0:
        print("\nNext step: Re-run screening:")
        print("  python -m src.extraction.screen_filings")


if __name__ == "__main__":
    main()
