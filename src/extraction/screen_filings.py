#!/usr/bin/env python3
"""
Screen 8-K Filings for AI Relevance (FR-LLM-01)

Uses Claude Haiku 4.5 to screen all 8-K filings and identify AI-related announcements.
Only filings marked as AI-related will proceed to detailed extraction.

Usage:
    python -m src.extraction.screen_filings
"""

import sys
import json
import time
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from anthropic import Anthropic

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.database.db_utils import (
    DatabaseManager, 
    get_unprocessed_filings,
    update_filing_screening,
)
from src.utils.config import (
    DB_PATH,
    ANTHROPIC_API_KEY,
    HAIKU_MODEL,
    AI_RELEVANCE_THRESHOLD,
    AI_KEYWORDS_TIER1,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)

# Screening prompt
SCREENING_PROMPT = """You are analyzing SEC 8-K filings to identify AI-related announcements.

Determine if this filing contains a MATERIAL announcement about artificial intelligence, 
machine learning, or related technologies.

INCLUDE (mark as AI-related) if the filing discusses:
- AI/ML product launches or new features
- AI partnerships or vendor relationships (Microsoft, Google, OpenAI, etc.)
- AI company acquisitions
- AI investments, spending, or infrastructure
- AI-driven business transformation initiatives
- AI research or development milestones
- AI-related hiring, reorganization, or workforce changes
- Generative AI, LLM, or chatbot implementations

EXCLUDE (mark as NOT AI-related) if:
- AI is mentioned only in passing, boilerplate, or risk factors
- The filing is purely financial (earnings, dividends) with no AI substance
- "AI" appears only as someone's initials or an abbreviation for something else
- The mention is about general "automation" without specific AI/ML context
- It's a routine 8-K with no material AI content

Company: {company_name} ({ticker})
Filing Date: {filing_date}
Item Numbers: {item_numbers}

Filing Text (first 15,000 characters):
---
{filing_text}
---

Respond with ONLY valid JSON (no markdown, no explanation):
{{"is_ai_related": true or false, "confidence": 0.0 to 1.0, "reason": "brief 1-2 sentence explanation"}}"""


def pre_filter_filing(text: str) -> Tuple[bool, float]:
    """
    Quick keyword-based pre-filter to skip obviously non-AI filings.
    
    Returns:
        Tuple of (should_screen_with_llm, keyword_confidence)
    """
    if not text:
        return False, 0.0
    
    text_lower = text.lower()
    
    # Check for Tier 1 keywords
    keyword_matches = 0
    for keyword in AI_KEYWORDS_TIER1:
        if keyword.lower() in text_lower:
            keyword_matches += 1
    
    # Check for standalone "AI" (not part of other words)
    import re
    ai_standalone = len(re.findall(r'(?<![A-Za-z])AI(?![A-Za-z])', text))
    
    # Decision logic
    if keyword_matches >= 2:
        return True, 0.9  # High confidence, definitely screen
    elif keyword_matches == 1 or ai_standalone >= 3:
        return True, 0.6  # Medium confidence, screen to be sure
    elif ai_standalone >= 1:
        return True, 0.4  # Low confidence, still worth screening
    else:
        return False, 0.0  # No keywords, skip LLM screening


def screen_filing_with_llm(
    client: Anthropic,
    filing: Dict,
    model: str = HAIKU_MODEL
) -> Dict:
    """
    Screen a single filing using Claude Haiku.
    
    Returns:
        Dict with is_ai_related, confidence, reason
    """
    # Prepare the prompt
    filing_text = filing.get('full_text', '')[:15000]  # Limit to 15k chars
    
    prompt = SCREENING_PROMPT.format(
        company_name=filing.get('company_name', 'Unknown'),
        ticker=filing.get('ticker', 'N/A'),
        filing_date=filing.get('filing_date', 'N/A'),
        item_numbers=filing.get('item_numbers', 'N/A'),
        filing_text=filing_text
    )
    
    try:
        response = client.messages.create(
            model=model,
            max_tokens=200,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        
        # Parse response
        response_text = response.content[0].text.strip()
        
        # Try to parse JSON
        try:
            # Handle potential markdown code blocks
            if response_text.startswith('```'):
                response_text = response_text.split('```')[1]
                if response_text.startswith('json'):
                    response_text = response_text[4:]
            
            result = json.loads(response_text)
            return {
                'is_ai_related': result.get('is_ai_related', False),
                'confidence': result.get('confidence', 0.0),
                'reason': result.get('reason', 'No reason provided'),
            }
        except json.JSONDecodeError:
            # Try to extract from malformed response
            is_ai = 'true' in response_text.lower()[:50]
            logger.warning(f"Could not parse JSON response: {response_text[:100]}")
            return {
                'is_ai_related': is_ai,
                'confidence': 0.5,
                'reason': f'Parse error: {response_text[:100]}',
            }
            
    except Exception as e:
        logger.error(f"LLM screening error: {e}")
        return {
            'is_ai_related': False,
            'confidence': 0.0,
            'reason': f'Error: {str(e)}',
        }


def main():
    """Main function to screen all unprocessed filings."""
    print("\n" + "="*60)
    print("STEP 6: SCREEN FILINGS FOR AI RELEVANCE")
    print("="*60)
    print(f"\nModel: {HAIKU_MODEL}")
    print(f"Confidence threshold: {AI_RELEVANCE_THRESHOLD}")
    
    # Check API key
    if not ANTHROPIC_API_KEY:
        logger.error("ANTHROPIC_API_KEY not set. Please configure .env file.")
        sys.exit(1)
    
    # Initialize
    db = DatabaseManager(str(DB_PATH))
    client = Anthropic(api_key=ANTHROPIC_API_KEY)
    
    # Get unprocessed filings
    filings = get_unprocessed_filings(db)
    total = len(filings)
    
    if total == 0:
        print("\nNo unprocessed filings found.")
        
        # Show stats
        query = """
            SELECT 
                COUNT(*) as total,
                SUM(CASE WHEN is_ai_related = 1 THEN 1 ELSE 0 END) as ai_related
            FROM filing_staging
            WHERE is_processed = 1
        """
        stats = db.execute_query(query)[0]
        print(f"Already processed: {stats['total']} filings")
        print(f"AI-related: {stats['ai_related']} filings")
        return
    
    print(f"\nUnprocessed filings: {total}")
    
    # Estimate cost
    # Haiku: ~$0.25/M input tokens, ~$1.25/M output tokens
    # Assume ~3000 tokens per filing, ~50 tokens output
    est_input_tokens = total * 3000
    est_output_tokens = total * 50
    est_cost = (est_input_tokens * 0.25 / 1_000_000) + (est_output_tokens * 1.25 / 1_000_000)
    print(f"Estimated cost: ${est_cost:.2f}")
    
    # Pre-filter stats
    pre_filter_yes = 0
    pre_filter_no = 0
    
    for f in filings:
        should_screen, _ = pre_filter_filing(f.get('full_text', ''))
        if should_screen:
            pre_filter_yes += 1
        else:
            pre_filter_no += 1
    
    print(f"\nPre-filter results:")
    print(f"  Will screen with LLM: {pre_filter_yes}")
    print(f"  Skip (no keywords): {pre_filter_no}")
    
    # Revised cost estimate
    revised_cost = (pre_filter_yes * 3000 * 0.25 / 1_000_000) + (pre_filter_yes * 50 * 1.25 / 1_000_000)
    print(f"  Revised cost estimate: ${revised_cost:.2f}")
    
    print("\nProcessing...\n")
    
    # Process filings
    processed = 0
    ai_related_count = 0
    skipped_count = 0
    error_count = 0
    
    start_time = time.time()
    
    for i, filing in enumerate(filings):
        staging_id = filing['staging_id']
        ticker = filing.get('ticker', 'N/A')
        filing_text = filing.get('full_text', '')
        
        # Pre-filter
        should_screen, keyword_confidence = pre_filter_filing(filing_text)
        
        if not should_screen:
            # Mark as processed, not AI-related
            update_filing_screening(
                db, staging_id, 
                is_ai_related=False, 
                confidence=0.0, 
                reason="No AI keywords found"
            )
            skipped_count += 1
            processed += 1
        else:
            # Screen with LLM
            try:
                result = screen_filing_with_llm(client, filing)
                
                is_ai = result['is_ai_related'] and result['confidence'] >= AI_RELEVANCE_THRESHOLD
                
                update_filing_screening(
                    db, staging_id,
                    is_ai_related=is_ai,
                    confidence=result['confidence'],
                    reason=result['reason']
                )
                
                if is_ai:
                    ai_related_count += 1
                
                processed += 1
                
                # Brief delay to avoid rate limits
                time.sleep(0.1)
                
            except Exception as e:
                logger.error(f"Error processing {ticker} ({staging_id}): {e}")
                error_count += 1
        
        # Progress update
        if (i + 1) % 100 == 0:
            elapsed = time.time() - start_time
            rate = (i + 1) / elapsed * 60 if elapsed > 0 else 0
            print(f"  Progress: {i + 1}/{total} ({rate:.1f}/min) - "
                  f"AI: {ai_related_count}, Skipped: {skipped_count}, Errors: {error_count}")
    
    elapsed = time.time() - start_time
    
    # Summary
    print("\n" + "="*60)
    print("SCREENING COMPLETE")
    print("="*60)
    print(f"\nTime elapsed: {elapsed/60:.1f} minutes")
    print(f"Total processed: {processed}")
    print(f"AI-related: {ai_related_count}")
    print(f"Skipped (no keywords): {skipped_count}")
    print(f"Errors: {error_count}")
    
    # Database stats
    query = """
        SELECT 
            COUNT(*) as total,
            SUM(CASE WHEN is_ai_related = 1 THEN 1 ELSE 0 END) as ai_related,
            SUM(CASE WHEN is_processed = 1 THEN 1 ELSE 0 END) as processed,
            AVG(CASE WHEN is_ai_related = 1 THEN ai_confidence ELSE NULL END) as avg_confidence
        FROM filing_staging
    """
    stats = db.execute_query(query)[0]
    
    print(f"\nDatabase totals:")
    print(f"  Total filings: {stats['total']}")
    print(f"  Processed: {stats['processed']}")
    print(f"  AI-related: {stats['ai_related']}")
    if stats['avg_confidence']:
        print(f"  Avg confidence: {stats['avg_confidence']:.2f}")
    
    # AI-related by company
    query = """
        SELECT c.ticker, c.ai_segment, COUNT(*) as count
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE fs.is_ai_related = 1
        GROUP BY c.ticker
        ORDER BY count DESC
        LIMIT 15
    """
    top = db.execute_query(query)
    
    print(f"\nTop companies with AI announcements:")
    for t in top:
        segment = "(native)" if t['ai_segment'] == 'ai_native' else ""
        print(f"  {t['ticker']:<8} {t['count']:>3} filings {segment}")
    
    # Sample AI-related filings
    query = """
        SELECT c.ticker, fs.filing_date, fs.ai_screening_reason
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE fs.is_ai_related = 1
        ORDER BY fs.ai_confidence DESC
        LIMIT 5
    """
    samples = db.execute_query(query)
    
    print(f"\nSample AI-related filings (highest confidence):")
    for s in samples:
        reason = s['ai_screening_reason'][:60] + "..." if len(s['ai_screening_reason']) > 60 else s['ai_screening_reason']
        print(f"  {s['ticker']} ({s['filing_date']}): {reason}")
    
    print("="*60)
    
    print("\n[OK] Step 6 complete!")
    print("\nNext step:")
    print("  python -m src.extraction.extract_attributes")


if __name__ == "__main__":
    main()
