"""
Configuration settings for AI Stock Analysis.

All configurable parameters are centralized here.
Environment variables are used for sensitive data (API keys).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


# =============================================================================
# Path Configuration
# =============================================================================

# Project root directory
PROJECT_ROOT = Path(__file__).parent.parent.parent

# Data directories
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
FILINGS_DIR = RAW_DATA_DIR / "filings"
PRICES_DIR = RAW_DATA_DIR / "prices"

# Output directories
OUTPUT_DIR = PROJECT_ROOT / "output"
FIGURES_DIR = OUTPUT_DIR / "figures"
REPORTS_DIR = OUTPUT_DIR / "reports"

# Database
DB_PATH = DATA_DIR / "database.db"
SCHEMA_PATH = PROJECT_ROOT / "src" / "database" / "schema.sql"


# =============================================================================
# Date Configuration
# =============================================================================

# Analysis period
ANALYSIS_START_DATE = "2023-01-01"
ANALYSIS_END_DATE = "2025-12-31"

# Extended period for beta calculation (need prior year data)
PRICE_START_DATE = "2022-01-01"
PRICE_END_DATE = "2025-12-31"


# =============================================================================
# API Keys (from environment variables)
# =============================================================================

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
FRED_API_KEY = os.getenv("FRED_API_KEY")


# =============================================================================
# LLM Configuration
# =============================================================================

# Model names (Verified January 2026 - Claude 4.5 series)
# Tested and working with current API key
HAIKU_MODEL = "claude-haiku-4-5-20251001"    # Fast, cost-effective - for screening
OPUS_MODEL = "claude-opus-4-5-20251101"      # Most powerful - available if needed

# For extraction, use Haiku (Sonnet 4.5 not available with current key)
# Haiku 4.5 is quite capable for structured extraction tasks
EXTRACTION_MODEL = HAIKU_MODEL  # Change to OPUS_MODEL if higher quality needed

# Thresholds
AI_RELEVANCE_THRESHOLD = 0.7  # Minimum confidence to consider AI-related

# Rate limiting
LLM_REQUESTS_PER_MINUTE = 50
LLM_RETRY_ATTEMPTS = 3
LLM_RETRY_DELAY_SECONDS = 5


# =============================================================================
# Data Source Configuration
# =============================================================================

# SEC EDGAR
SEC_BASE_URL = "https://www.sec.gov"
SEC_EDGAR_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
SEC_REQUESTS_PER_SECOND = 10
SEC_USER_AGENT = "AI Stock Analysis Research (contact@example.com)"

# Yahoo Finance
YAHOO_REQUESTS_PER_HOUR = 2000

# FRED
FRED_TBILL_SERIES = "DTB3"  # 3-Month Treasury Bill


# =============================================================================
# Event Study Configuration
# =============================================================================

# Event windows for CAR calculation (days relative to announcement)
CAR_WINDOWS = [
    (-1, 1),   # 3-day window
    (-1, 3),   # 5-day window  
    (-1, 5),   # 7-day window
]

# Contamination detection
EARNINGS_BUFFER_DAYS = 5      # Flag if earnings within ±5 days
OTHER_8K_BUFFER_DAYS = 2      # Flag if another 8-K within ±2 days

# Beta estimation
BETA_LOOKBACK_DAYS = 252      # Trading days for rolling beta


# =============================================================================
# AI-Native Company List
# =============================================================================

AI_NATIVE_TICKERS = [
    "NVDA",   # NVIDIA Corporation
    "AMD",    # Advanced Micro Devices
    "AVGO",   # Broadcom Inc
    "GOOGL",  # Alphabet Inc Class A
    "GOOG",   # Alphabet Inc Class C
    "MSFT",   # Microsoft Corporation
    "META",   # Meta Platforms Inc
    "AMZN",   # Amazon.com Inc
    "CRM",    # Salesforce Inc
    "ADBE",   # Adobe Inc
    "INTC",   # Intel Corporation
    "AAPL",   # Apple Inc
    "ORCL",   # Oracle Corporation
    "IBM",    # International Business Machines
    "QCOM",   # Qualcomm Inc
    "MU",     # Micron Technology
    "NOW",    # ServiceNow Inc
    "PLTR",   # Palantir Technologies
    "SNOW",   # Snowflake Inc
]


# =============================================================================
# AI Keyword Configuration (Tier 1 Only)
# =============================================================================

AI_KEYWORDS_TIER1 = [
    # Core terms
    "artificial intelligence",
    "machine learning",
    "generative AI",
    "generative artificial intelligence",
    "GenAI",
    "large language model",
    "LLM",
    "neural network",
    "deep learning",
    "natural language processing",
    "NLP",
    "computer vision",
    
    # Specific technologies/products
    "GPT",
    "ChatGPT",
    "GPT-4",
    "GPT-3",
    "Copilot",
    "DALL-E",
    "Midjourney",
    "Stable Diffusion",
    "Claude",
    "Gemini",
    "LLaMA",
    "Bedrock",
    "Azure AI",
    "Vertex AI",
]

# Regex pattern for standalone "AI" (avoid false positives like "FAIR", "AID")
AI_STANDALONE_PATTERN = r'(?<![A-Za-z])AI(?![A-Za-z])'


# =============================================================================
# Sector ETF Mapping
# =============================================================================

SECTOR_ETF_MAP = {
    "Information Technology": "XLK",
    "Health Care": "XLV",
    "Financials": "XLF",
    "Consumer Discretionary": "XLY",
    "Consumer Staples": "XLP",
    "Energy": "XLE",
    "Industrials": "XLI",
    "Materials": "XLB",
    "Utilities": "XLU",
    "Real Estate": "XLRE",
    "Communication Services": "XLC",
}

# All sector ETF tickers for data collection
SECTOR_ETF_TICKERS = list(SECTOR_ETF_MAP.values())

# Market index
MARKET_INDEX_TICKER = "SPY"


# =============================================================================
# Logging Configuration
# =============================================================================

LOG_LEVEL = "INFO"
LOG_FORMAT = "[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


# =============================================================================
# Validation
# =============================================================================

def validate_config():
    """Validate that required configuration is present."""
    errors = []
    
    # Check API keys
    if not ANTHROPIC_API_KEY:
        errors.append("ANTHROPIC_API_KEY environment variable not set")
    
    # FRED API key is optional but recommended
    if not FRED_API_KEY:
        print("WARNING: FRED_API_KEY not set. Will use alternative risk-free rate source.")
    
    # Check directories exist
    for dir_path in [DATA_DIR, RAW_DATA_DIR, PROCESSED_DATA_DIR, OUTPUT_DIR]:
        if not dir_path.exists():
            dir_path.mkdir(parents=True, exist_ok=True)
    
    if errors:
        for error in errors:
            print(f"CONFIG ERROR: {error}")
        return False
    
    return True


def print_config():
    """Print current configuration (excluding sensitive data)."""
    print("\n" + "="*50)
    print("CONFIGURATION")
    print("="*50)
    print(f"  Project Root:      {PROJECT_ROOT}")
    print(f"  Database Path:     {DB_PATH}")
    print(f"  Analysis Period:   {ANALYSIS_START_DATE} to {ANALYSIS_END_DATE}")
    print(f"  Price Data From:   {PRICE_START_DATE}")
    print(f"  AI-Native Count:   {len(AI_NATIVE_TICKERS)} companies")
    print(f"  AI Keywords:       {len(AI_KEYWORDS_TIER1)} terms")
    print(f"  Haiku Model:       {HAIKU_MODEL}")
    print(f"  Extraction Model:  {EXTRACTION_MODEL}")
    print(f"  CAR Windows:       {CAR_WINDOWS}")
    print(f"  Anthropic Key:     {'SET' if ANTHROPIC_API_KEY else 'NOT SET'}")
    print(f"  FRED Key:          {'SET' if FRED_API_KEY else 'NOT SET'}")
    print("="*50 + "\n")
