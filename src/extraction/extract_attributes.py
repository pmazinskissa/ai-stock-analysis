#!/usr/bin/env python3
"""
Extract AI Announcement Attributes

Uses LLM to extract detailed characteristics from AI-related filings
and populate ai_announcements and announcement_attributes tables.

Usage:
    python -m src.extraction.extract_attributes
"""

import sys
import json
import time
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from anthropic import Anthropic

from src.database.db_utils import DatabaseManager
from src.utils.config import (
    DB_PATH, ANTHROPIC_API_KEY, EXTRACTION_MODEL
)

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# Extraction prompt template
EXTRACTION_PROMPT = """Analyze this SEC 8-K filing or press release for AI-related announcements. Extract structured information about the AI initiative.

<filing>
{filing_text}
</filing>

Return a JSON object with these fields. Use null for unknown/not mentioned values.

{{
    "headline": "One-line summary of the AI announcement (max 200 chars)",
    "medium": "8k_with_exhibit" if press release attached, "8k" if just 8-K text, "press_release" if standalone press release,
    
    "spokesperson": {{
        "role": "ceo" | "cfo" | "cto" | "cio" | "coo" | "division_head" | "pr_only" | "board" | "unknown",
        "name": "Name if mentioned, else null"
    }},
    
    "announcement_types": {{
        "product_launch": true/false - new AI product/service launched,
        "feature_release": true/false - AI feature added to existing product,
        "partnership": true/false - partnership with AI vendor/company,
        "acquisition": true/false - acquiring AI company/technology,
        "investment": true/false - investment in AI capabilities,
        "transformation": true/false - company-wide AI transformation initiative,
        "research": true/false - AI research/innovation announcement,
        "hiring": true/false - AI talent hiring initiative,
        "reorganization": true/false - restructuring for AI,
        "customer_win": true/false - major customer adopting company's AI,
        "primary_type": "The single most important type from above"
    }},
    
    "targets": {{
        "cost_reduction": true/false,
        "revenue_growth": true/false,
        "efficiency": true/false,
        "workforce_impact": true/false,
        "customer_experience": true/false,
        "new_market": true/false,
        "competitive_response": true/false,
        "primary_target": "The single most important target from above, or null"
    }},
    
    "budget": {{
        "disclosed": true/false,
        "amount_usd": number or null - total budget in USD,
        "pct_of_revenue": number or null - if mentioned as % of revenue
    }},
    
    "timeline": {{
        "has_timeline": true/false,
        "horizon_months": number or null - implementation horizon in months
    }},
    
    "fiscal_targets": {{
        "has_targets": true/false,
        "savings_usd": number or null - expected cost savings in USD,
        "savings_pct_revenue": number or null - savings as % of revenue,
        "revenue_usd": number or null - expected new revenue in USD,
        "revenue_pct_revenue": number or null - new revenue as % of existing
    }},
    
    "headcount": {{
        "has_impact": true/false,
        "number": number or null - number of jobs affected,
        "pct": number or null - % of workforce affected,
        "direction": "increase" | "decrease" | "reallocation" | null
    }},
    
    "ai_details": {{
        "domain": "llm" | "computer_vision" | "predictive_analytics" | "robotics" | "speech" | "recommendation" | "general" | "multiple",
        "build_vs_buy": "internal_build" | "vendor" | "acquisition" | "hybrid" | null,
        "named_vendor": "Specific vendor name if mentioned (e.g., OpenAI, Microsoft, AWS)",
        "named_technology": "Specific technology if mentioned (e.g., GPT-4, Copilot)"
    }},
    
    "framing": {{
        "leadership": true/false - positions company as AI leader,
        "competitive": true/false - mentions competition,
        "defensive": true/false - catching up to competitors,
        "customer_demand": true/false - responding to customer needs,
        "responsible_ai": true/false - mentions AI ethics/safety
    }},
    
    "context": {{
        "is_followup": true/false - references prior AI announcements,
        "references_prior": true/false - explicitly mentions previous initiative,
        "reports_results": true/false - reports outcomes of prior AI work
    }},
    
    "specificity_score": 1-5 score where:
        1 = Very vague (mentions AI with no specifics)
        2 = General (broad category of AI use)
        3 = Moderate (specific application area)
        4 = Detailed (timeline, targets, or budget)
        5 = Very specific (multiple concrete metrics),
    
    "extraction_notes": "Any important context or caveats about this extraction"
}}

Return ONLY valid JSON, no markdown formatting or extra text."""


def get_unextracted_filings(db: DatabaseManager, limit: int = None) -> list:
    """Get AI-related filings that haven't been extracted yet."""
    query = """
        SELECT 
            fs.staging_id,
            fs.company_id,
            fs.filing_date,
            fs.accession_number,
            fs.filing_url,
            fs.item_numbers,
            fs.full_text,
            fs.ai_confidence,
            c.ticker,
            c.company_name
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE fs.is_ai_related = 1
        AND NOT EXISTS (
            SELECT 1 FROM ai_announcements aa 
            WHERE aa.sec_accession_number = fs.accession_number
        )
        ORDER BY fs.ai_confidence DESC, fs.filing_date DESC
    """
    if limit:
        query += f" LIMIT {limit}"
    
    return db.execute_query(query)


def extract_attributes(client: Anthropic, filing_text: str) -> Optional[Dict[str, Any]]:
    """Use LLM to extract structured attributes from filing text."""
    # Truncate very long texts
    max_chars = 80000
    if len(filing_text) > max_chars:
        # Keep beginning and end
        filing_text = filing_text[:max_chars//2] + "\n\n[... middle section truncated ...]\n\n" + filing_text[-max_chars//2:]
    
    try:
        response = client.messages.create(
            model=EXTRACTION_MODEL,
            max_tokens=4000,
            messages=[{
                "role": "user",
                "content": EXTRACTION_PROMPT.format(filing_text=filing_text)
            }]
        )
        
        content = response.content[0].text.strip()
        
        # Clean up JSON if needed
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()
        
        return json.loads(content)
        
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}")
        return None
    except Exception as e:
        logger.error(f"Extraction error: {e}")
        return None


def insert_announcement(db: DatabaseManager, filing: dict, attrs: dict) -> Optional[int]:
    """Insert into ai_announcements table and return announcement_id."""
    medium = attrs.get('medium', '8k')
    if medium not in ('press_release', '8k', '8k_with_exhibit'):
        medium = '8k_with_exhibit' if 'EXHIBIT' in (filing.get('full_text') or '') else '8k'
    
    query = """
        INSERT INTO ai_announcements (
            company_id, announcement_date, medium, sec_accession_number,
            sec_filing_url, item_numbers, headline, full_text,
            extraction_confidence, extraction_model, extracted_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    
    params = (
        filing['company_id'],
        filing['filing_date'],
        medium,
        filing['accession_number'],
        filing.get('filing_url'),
        filing.get('item_numbers'),
        attrs.get('headline', '')[:500] if attrs.get('headline') else None,
        filing.get('full_text'),
        filing.get('ai_confidence'),
        EXTRACTION_MODEL,
        datetime.now().isoformat()
    )
    
    try:
        db.execute_write(query, params)
        # Get the inserted ID
        result = db.execute_query(
            "SELECT announcement_id FROM ai_announcements WHERE sec_accession_number = ?",
            (filing['accession_number'],)
        )
        return result[0]['announcement_id'] if result else None
    except Exception as e:
        logger.error(f"Insert announcement error: {e}")
        return None


def insert_attributes(db: DatabaseManager, announcement_id: int, attrs: dict) -> bool:
    """Insert into announcement_attributes table."""
    types = attrs.get('announcement_types', {})
    targets = attrs.get('targets', {})
    budget = attrs.get('budget', {})
    timeline = attrs.get('timeline', {})
    fiscal = attrs.get('fiscal_targets', {})
    headcount = attrs.get('headcount', {})
    ai_details = attrs.get('ai_details', {})
    framing = attrs.get('framing', {})
    context = attrs.get('context', {})
    spokesperson = attrs.get('spokesperson', {})
    
    query = """
        INSERT INTO announcement_attributes (
            announcement_id,
            spokesperson_role, spokesperson_name,
            type_product_launch, type_feature_release, type_partnership,
            type_acquisition, type_investment, type_transformation,
            type_research, type_hiring, type_reorganization, type_customer_win,
            primary_type,
            target_cost_reduction, target_revenue_growth, target_efficiency,
            target_workforce_impact, target_customer_experience, target_new_market,
            target_competitive_response, primary_target,
            has_budget_disclosed, budget_amount_usd, budget_pct_of_revenue,
            has_timeline, timeline_horizon_months,
            has_fiscal_target, fiscal_target_savings_usd, fiscal_target_savings_pct_rev,
            fiscal_target_revenue_usd, fiscal_target_revenue_pct_rev,
            has_headcount_impact, headcount_impact_number, headcount_impact_pct,
            headcount_direction,
            specificity_score, ai_domain, build_vs_buy,
            named_vendor, named_technology,
            framing_leadership, framing_competitive, framing_defensive,
            framing_customer_demand, framing_responsible_ai,
            is_followup, references_prior_announcement, reports_results,
            extraction_notes
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?
        )
    """
    
    params = (
        announcement_id,
        spokesperson.get('role'),
        spokesperson.get('name'),
        types.get('product_launch', False),
        types.get('feature_release', False),
        types.get('partnership', False),
        types.get('acquisition', False),
        types.get('investment', False),
        types.get('transformation', False),
        types.get('research', False),
        types.get('hiring', False),
        types.get('reorganization', False),
        types.get('customer_win', False),
        types.get('primary_type'),
        targets.get('cost_reduction', False),
        targets.get('revenue_growth', False),
        targets.get('efficiency', False),
        targets.get('workforce_impact', False),
        targets.get('customer_experience', False),
        targets.get('new_market', False),
        targets.get('competitive_response', False),
        targets.get('primary_target'),
        budget.get('disclosed', False),
        budget.get('amount_usd'),
        budget.get('pct_of_revenue'),
        timeline.get('has_timeline', False),
        timeline.get('horizon_months'),
        fiscal.get('has_targets', False),
        fiscal.get('savings_usd'),
        fiscal.get('savings_pct_revenue'),
        fiscal.get('revenue_usd'),
        fiscal.get('revenue_pct_revenue'),
        headcount.get('has_impact', False),
        headcount.get('number'),
        headcount.get('pct'),
        headcount.get('direction'),
        attrs.get('specificity_score'),
        ai_details.get('domain'),
        ai_details.get('build_vs_buy'),
        ai_details.get('named_vendor'),
        ai_details.get('named_technology'),
        framing.get('leadership', False),
        framing.get('competitive', False),
        framing.get('defensive', False),
        framing.get('customer_demand', False),
        framing.get('responsible_ai', False),
        context.get('is_followup', False),
        context.get('references_prior', False),
        context.get('reports_results', False),
        attrs.get('extraction_notes')
    )
    
    try:
        db.execute_write(query, params)
        return True
    except Exception as e:
        logger.error(f"Insert attributes error: {e}")
        return False


def main():
    print("\n" + "="*60)
    print("STEP 7: EXTRACT AI ANNOUNCEMENT ATTRIBUTES")
    print("="*60)
    
    if not ANTHROPIC_API_KEY or ANTHROPIC_API_KEY == 'your_anthropic_api_key_here':
        print("\nError: ANTHROPIC_API_KEY not set in .env file")
        return
    
    db = DatabaseManager(str(DB_PATH))
    client = Anthropic(api_key=ANTHROPIC_API_KEY)
    
    # Get unextracted filings
    filings = get_unextracted_filings(db)
    
    print(f"\nModel: {EXTRACTION_MODEL}")
    print(f"Filings to extract: {len(filings)}")
    
    if not filings:
        print("\nNo filings to extract.")
        return
    
    # Estimate cost (roughly $0.003 per extraction with Haiku)
    est_cost = len(filings) * 0.003
    print(f"Estimated cost: ${est_cost:.2f}")
    
    print("\nProcessing...\n")
    
    extracted = 0
    errors = 0
    start_time = time.time()
    
    for i, filing in enumerate(filings):
        ticker = filing['ticker']
        date = filing['filing_date']
        
        # Extract attributes using LLM
        attrs = extract_attributes(client, filing['full_text'] or '')
        
        if attrs:
            # Insert announcement
            announcement_id = insert_announcement(db, filing, attrs)
            
            if announcement_id:
                # Insert attributes
                if insert_attributes(db, announcement_id, attrs):
                    extracted += 1
                else:
                    errors += 1
            else:
                errors += 1
        else:
            errors += 1
        
        # Progress update
        if (i + 1) % 25 == 0 or (i + 1) == len(filings):
            elapsed = time.time() - start_time
            rate = (i + 1) / elapsed * 60 if elapsed > 0 else 0
            print(f"  Progress: {i+1}/{len(filings)} ({rate:.1f}/min) - Extracted: {extracted}, Errors: {errors}")
        
        # Small delay to avoid rate limits
        time.sleep(0.1)
    
    # Summary
    elapsed = time.time() - start_time
    
    print("\n" + "="*60)
    print("EXTRACTION COMPLETE")
    print("="*60)
    print(f"\nTime elapsed: {elapsed/60:.1f} minutes")
    print(f"Total processed: {len(filings)}")
    print(f"Successfully extracted: {extracted}")
    print(f"Errors: {errors}")
    
    # Show sample results
    sample = db.execute_query("""
        SELECT 
            c.ticker,
            aa.announcement_date,
            aa.headline,
            attr.primary_type,
            attr.specificity_score,
            attr.ai_domain
        FROM ai_announcements aa
        JOIN companies c ON aa.company_id = c.company_id
        JOIN announcement_attributes attr ON aa.announcement_id = attr.announcement_id
        ORDER BY aa.extracted_at DESC
        LIMIT 10
    """)
    
    if sample:
        print("\nSample extracted announcements:")
        for row in sample:
            headline = (row['headline'][:60] + '...') if row['headline'] and len(row['headline']) > 60 else row['headline']
            print(f"  {row['ticker']} ({row['announcement_date']}): {headline}")
            print(f"    Type: {row['primary_type']}, Domain: {row['ai_domain']}, Specificity: {row['specificity_score']}")
    
    print("="*60)
    print("\n[OK] Step 7 complete!")
    print("\nNext step:")
    print("  python -m src.analysis.calculate_cars")


if __name__ == "__main__":
    main()
