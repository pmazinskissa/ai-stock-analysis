"""Utilities module for AI Stock Analysis."""

from .config import (
    # Paths
    PROJECT_ROOT,
    DATA_DIR,
    RAW_DATA_DIR,
    PROCESSED_DATA_DIR,
    FILINGS_DIR,
    PRICES_DIR,
    OUTPUT_DIR,
    FIGURES_DIR,
    REPORTS_DIR,
    DB_PATH,
    SCHEMA_PATH,
    
    # Dates
    ANALYSIS_START_DATE,
    ANALYSIS_END_DATE,
    PRICE_START_DATE,
    PRICE_END_DATE,
    
    # API Keys
    ANTHROPIC_API_KEY,
    FRED_API_KEY,
    
    # LLM Config
    HAIKU_MODEL,
    OPUS_MODEL,
    EXTRACTION_MODEL,
    AI_RELEVANCE_THRESHOLD,
    
    # Data Source Config
    SEC_BASE_URL,
    SEC_REQUESTS_PER_SECOND,
    SEC_USER_AGENT,
    
    # Event Study Config
    CAR_WINDOWS,
    EARNINGS_BUFFER_DAYS,
    OTHER_8K_BUFFER_DAYS,
    BETA_LOOKBACK_DAYS,
    
    # Company Lists
    AI_NATIVE_TICKERS,
    
    # Keywords
    AI_KEYWORDS_TIER1,
    AI_STANDALONE_PATTERN,
    
    # Sector Mapping
    SECTOR_ETF_MAP,
    SECTOR_ETF_TICKERS,
    MARKET_INDEX_TICKER,
    
    # Functions
    validate_config,
    print_config,
)

__all__ = [
    'PROJECT_ROOT',
    'DATA_DIR',
    'RAW_DATA_DIR',
    'PROCESSED_DATA_DIR',
    'FILINGS_DIR',
    'PRICES_DIR',
    'OUTPUT_DIR',
    'FIGURES_DIR',
    'REPORTS_DIR',
    'DB_PATH',
    'SCHEMA_PATH',
    'ANALYSIS_START_DATE',
    'ANALYSIS_END_DATE',
    'PRICE_START_DATE',
    'PRICE_END_DATE',
    'ANTHROPIC_API_KEY',
    'FRED_API_KEY',
    'HAIKU_MODEL',
    'OPUS_MODEL',
    'EXTRACTION_MODEL',
    'AI_RELEVANCE_THRESHOLD',
    'SEC_BASE_URL',
    'SEC_REQUESTS_PER_SECOND',
    'SEC_USER_AGENT',
    'CAR_WINDOWS',
    'EARNINGS_BUFFER_DAYS',
    'OTHER_8K_BUFFER_DAYS',
    'BETA_LOOKBACK_DAYS',
    'AI_NATIVE_TICKERS',
    'AI_KEYWORDS_TIER1',
    'AI_STANDALONE_PATTERN',
    'SECTOR_ETF_MAP',
    'SECTOR_ETF_TICKERS',
    'MARKET_INDEX_TICKER',
    'validate_config',
    'print_config',
]
