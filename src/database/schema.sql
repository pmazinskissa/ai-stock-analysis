-- ============================================
-- AI STOCK ANALYSIS DATABASE SCHEMA
-- Version: 1.0
-- Date: 2026-01-08
-- ============================================

-- --------------------------------------------
-- TABLE: companies
-- Master data for S&P 500 companies
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS companies (
    company_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker VARCHAR(10) NOT NULL UNIQUE,
    company_name VARCHAR(255) NOT NULL,
    sector VARCHAR(100) NOT NULL,
    industry VARCHAR(100),
    market_cap_jan_2023 DECIMAL(15,2),
    revenue_2022 DECIMAL(15,2),
    employee_count_2022 INTEGER,
    ai_segment VARCHAR(20) NOT NULL DEFAULT 'ai_minimal'
        CHECK (ai_segment IN ('ai_native', 'ai_adopter', 'ai_minimal')),
    cik VARCHAR(10),
    sp500_member_start DATE,
    sp500_member_end DATE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_companies_ticker ON companies(ticker);
CREATE INDEX IF NOT EXISTS idx_companies_sector ON companies(sector);
CREATE INDEX IF NOT EXISTS idx_companies_ai_segment ON companies(ai_segment);
CREATE INDEX IF NOT EXISTS idx_companies_cik ON companies(cik);

-- --------------------------------------------
-- TABLE: stock_prices
-- Daily OHLCV data
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS stock_prices (
    price_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    date DATE NOT NULL,
    open DECIMAL(12,4),
    high DECIMAL(12,4),
    low DECIMAL(12,4),
    close DECIMAL(12,4),
    adj_close DECIMAL(12,4) NOT NULL,
    volume BIGINT,
    daily_return DECIMAL(10,6),
    FOREIGN KEY (company_id) REFERENCES companies(company_id),
    UNIQUE(company_id, date)
);

CREATE INDEX IF NOT EXISTS idx_stock_prices_date ON stock_prices(date);
CREATE INDEX IF NOT EXISTS idx_stock_prices_company_date ON stock_prices(company_id, date);

-- --------------------------------------------
-- TABLE: market_data
-- Daily market and sector benchmark data
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS market_data (
    date DATE PRIMARY KEY,
    sp500_close DECIMAL(12,4),
    sp500_return DECIMAL(10,6),
    risk_free_rate_annual DECIMAL(8,6),
    sector_xlk_return DECIMAL(10,6),
    sector_xlv_return DECIMAL(10,6),
    sector_xlf_return DECIMAL(10,6),
    sector_xly_return DECIMAL(10,6),
    sector_xlp_return DECIMAL(10,6),
    sector_xle_return DECIMAL(10,6),
    sector_xli_return DECIMAL(10,6),
    sector_xlb_return DECIMAL(10,6),
    sector_xlu_return DECIMAL(10,6),
    sector_xlre_return DECIMAL(10,6),
    sector_xlc_return DECIMAL(10,6)
);

-- --------------------------------------------
-- TABLE: ai_announcements
-- Individual AI-related 8-K filings and press releases
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS ai_announcements (
    announcement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    announcement_date DATE NOT NULL,
    medium VARCHAR(20) NOT NULL
        CHECK (medium IN ('press_release', '8k', '8k_with_exhibit')),
    sec_accession_number VARCHAR(25),
    sec_filing_url VARCHAR(500),
    item_numbers VARCHAR(50),
    headline VARCHAR(500),
    full_text TEXT,
    extraction_confidence DECIMAL(4,3),
    extraction_model VARCHAR(50),
    extracted_at TIMESTAMP,
    car_1day DECIMAL(10,6),
    car_3day DECIMAL(10,6),
    car_5day DECIMAL(10,6),
    market_return_1day DECIMAL(10,6),
    market_return_3day DECIMAL(10,6),
    market_return_5day DECIMAL(10,6),
    sector_return_1day DECIMAL(10,6),
    sector_return_3day DECIMAL(10,6),
    sector_return_5day DECIMAL(10,6),
    near_earnings BOOLEAN DEFAULT FALSE,
    near_other_8k BOOLEAN DEFAULT FALSE,
    is_clean BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(company_id)
);

CREATE INDEX IF NOT EXISTS idx_announcements_company ON ai_announcements(company_id);
CREATE INDEX IF NOT EXISTS idx_announcements_date ON ai_announcements(announcement_date);
CREATE INDEX IF NOT EXISTS idx_announcements_clean ON ai_announcements(is_clean);

-- --------------------------------------------
-- TABLE: announcement_attributes
-- Detailed characteristics extracted by LLM
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS announcement_attributes (
    attribute_id INTEGER PRIMARY KEY AUTOINCREMENT,
    announcement_id INTEGER NOT NULL UNIQUE,
    spokesperson_role VARCHAR(30)
        CHECK (spokesperson_role IN (
            'ceo', 'cfo', 'cto', 'cio', 'coo',
            'division_head', 'pr_only', 'board', 'unknown', NULL
        )),
    spokesperson_name VARCHAR(100),
    type_product_launch BOOLEAN DEFAULT FALSE,
    type_feature_release BOOLEAN DEFAULT FALSE,
    type_partnership BOOLEAN DEFAULT FALSE,
    type_acquisition BOOLEAN DEFAULT FALSE,
    type_investment BOOLEAN DEFAULT FALSE,
    type_transformation BOOLEAN DEFAULT FALSE,
    type_research BOOLEAN DEFAULT FALSE,
    type_hiring BOOLEAN DEFAULT FALSE,
    type_reorganization BOOLEAN DEFAULT FALSE,
    type_customer_win BOOLEAN DEFAULT FALSE,
    primary_type VARCHAR(30),
    target_cost_reduction BOOLEAN DEFAULT FALSE,
    target_revenue_growth BOOLEAN DEFAULT FALSE,
    target_efficiency BOOLEAN DEFAULT FALSE,
    target_workforce_impact BOOLEAN DEFAULT FALSE,
    target_customer_experience BOOLEAN DEFAULT FALSE,
    target_new_market BOOLEAN DEFAULT FALSE,
    target_competitive_response BOOLEAN DEFAULT FALSE,
    primary_target VARCHAR(30),
    has_budget_disclosed BOOLEAN DEFAULT FALSE,
    budget_amount_usd DECIMAL(15,2),
    budget_pct_of_revenue DECIMAL(8,4),
    has_timeline BOOLEAN DEFAULT FALSE,
    timeline_horizon_months INTEGER,
    has_fiscal_target BOOLEAN DEFAULT FALSE,
    fiscal_target_savings_usd DECIMAL(15,2),
    fiscal_target_savings_pct_rev DECIMAL(8,4),
    fiscal_target_revenue_usd DECIMAL(15,2),
    fiscal_target_revenue_pct_rev DECIMAL(8,4),
    has_headcount_impact BOOLEAN DEFAULT FALSE,
    headcount_impact_number INTEGER,
    headcount_impact_pct DECIMAL(6,3),
    headcount_direction VARCHAR(10)
        CHECK (headcount_direction IN ('increase', 'decrease', 'reallocation', NULL)),
    specificity_score INTEGER
        CHECK (specificity_score BETWEEN 1 AND 5 OR specificity_score IS NULL),
    ai_domain VARCHAR(30)
        CHECK (ai_domain IN (
            'llm', 'computer_vision', 'predictive_analytics',
            'robotics', 'speech', 'recommendation', 'general', 'multiple', NULL
        )),
    build_vs_buy VARCHAR(20)
        CHECK (build_vs_buy IN ('internal_build', 'vendor', 'acquisition', 'hybrid', NULL)),
    named_vendor VARCHAR(100),
    named_technology VARCHAR(100),
    framing_leadership BOOLEAN DEFAULT FALSE,
    framing_competitive BOOLEAN DEFAULT FALSE,
    framing_defensive BOOLEAN DEFAULT FALSE,
    framing_customer_demand BOOLEAN DEFAULT FALSE,
    framing_responsible_ai BOOLEAN DEFAULT FALSE,
    is_followup BOOLEAN DEFAULT FALSE,
    references_prior_announcement BOOLEAN DEFAULT FALSE,
    reports_results BOOLEAN DEFAULT FALSE,
    extraction_notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (announcement_id) REFERENCES ai_announcements(announcement_id)
);

CREATE INDEX IF NOT EXISTS idx_attributes_announcement ON announcement_attributes(announcement_id);
CREATE INDEX IF NOT EXISTS idx_attributes_primary_type ON announcement_attributes(primary_type);
CREATE INDEX IF NOT EXISTS idx_attributes_specificity ON announcement_attributes(specificity_score);

-- --------------------------------------------
-- TABLE: confounding_events
-- Non-AI events that could affect stock price
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS confounding_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    event_date DATE NOT NULL,
    event_type VARCHAR(30) NOT NULL
        CHECK (event_type IN (
            'earnings_beat', 'earnings_miss', 'earnings_inline',
            'guidance_raise', 'guidance_lower', 'guidance_withdrawn',
            'ceo_change', 'cfo_change', 'other_executive_change',
            'acquisition_announced', 'acquisition_completed', 'acquisition_target',
            'dividend_increase', 'dividend_cut', 'dividend_initiated',
            'stock_split', 'buyback_announced',
            'lawsuit_filed', 'lawsuit_settled', 'regulatory_action',
            'product_recall', 'major_contract', 'analyst_upgrade', 'analyst_downgrade'
        )),
    description VARCHAR(500),
    magnitude VARCHAR(10)
        CHECK (magnitude IN ('minor', 'moderate', 'major', NULL)),
    expected_direction VARCHAR(10)
        CHECK (expected_direction IN ('positive', 'negative', 'neutral', NULL)),
    source_url VARCHAR(500),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(company_id)
);

CREATE INDEX IF NOT EXISTS idx_confounding_company_date ON confounding_events(company_id, event_date);

-- --------------------------------------------
-- TABLE: company_betas
-- Rolling beta estimates for expected return calculation
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS company_betas (
    beta_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    as_of_date DATE NOT NULL,
    lookback_days INTEGER NOT NULL,
    beta DECIMAL(6,4) NOT NULL,
    r_squared DECIMAL(6,4),
    FOREIGN KEY (company_id) REFERENCES companies(company_id),
    UNIQUE(company_id, as_of_date, lookback_days)
);

CREATE INDEX IF NOT EXISTS idx_betas_company_date ON company_betas(company_id, as_of_date);

-- --------------------------------------------
-- TABLE: company_performance
-- Aggregate performance metrics per company
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS company_performance (
    company_id INTEGER PRIMARY KEY,
    total_return_2023_2025 DECIMAL(10,6),
    total_return_annualized DECIMAL(10,6),
    return_2023 DECIMAL(10,6),
    return_2024 DECIMAL(10,6),
    return_2025_ytd DECIMAL(10,6),
    excess_return_vs_sp500 DECIMAL(10,6),
    excess_return_vs_sector DECIMAL(10,6),
    volatility_annualized DECIMAL(10,6),
    beta_avg DECIMAL(6,4),
    sharpe_ratio DECIMAL(8,4),
    capm_alpha DECIMAL(10,6),
    capm_alpha_tstat DECIMAL(8,4),
    start_date DATE,
    end_date DATE,
    trading_days INTEGER,
    calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(company_id)
);

-- --------------------------------------------
-- TABLE: company_ai_summary
-- Aggregated AI announcement metrics per company
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS company_ai_summary (
    company_id INTEGER PRIMARY KEY,
    total_ai_announcements INTEGER DEFAULT 0,
    clean_announcements INTEGER DEFAULT 0,
    announcements_2023 INTEGER DEFAULT 0,
    announcements_2024 INTEGER DEFAULT 0,
    announcements_2025 INTEGER DEFAULT 0,
    first_announcement_date DATE,
    last_announcement_date DATE,
    days_to_first_announcement INTEGER,
    pct_product_launches DECIMAL(5,4),
    pct_partnerships DECIMAL(5,4),
    pct_acquisitions DECIMAL(5,4),
    pct_transformations DECIMAL(5,4),
    pct_investments DECIMAL(5,4),
    pct_cost_reduction DECIMAL(5,4),
    pct_revenue_growth DECIMAL(5,4),
    pct_efficiency DECIMAL(5,4),
    pct_workforce_impact DECIMAL(5,4),
    avg_specificity_score DECIMAL(4,2),
    pct_with_budget DECIMAL(5,4),
    total_budget_pct_rev DECIMAL(10,4),
    pct_with_fiscal_targets DECIMAL(5,4),
    pct_with_timeline DECIMAL(5,4),
    pct_ceo_announced DECIMAL(5,4),
    pct_cxo_announced DECIMAL(5,4),
    primary_ai_domain VARCHAR(30),
    primary_build_vs_buy VARCHAR(20),
    uses_major_vendor BOOLEAN,
    avg_car_1day DECIMAL(10,6),
    avg_car_3day DECIMAL(10,6),
    avg_car_5day DECIMAL(10,6),
    total_car DECIMAL(10,6),
    pct_positive_reactions DECIMAL(5,4),
    avg_car_3day_clean DECIMAL(10,6),
    pct_positive_clean DECIMAL(5,4),
    calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(company_id)
);

-- --------------------------------------------
-- TABLE: filing_staging
-- Staging table for raw 8-K filings before AI screening
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS filing_staging (
    staging_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    filing_date DATE NOT NULL,
    accession_number VARCHAR(25) NOT NULL UNIQUE,
    filing_url VARCHAR(500),
    item_numbers VARCHAR(50),
    file_path VARCHAR(500),
    full_text TEXT,
    is_processed BOOLEAN DEFAULT FALSE,
    is_ai_related BOOLEAN,
    ai_confidence DECIMAL(4,3),
    ai_screening_reason TEXT,
    screened_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(company_id)
);

CREATE INDEX IF NOT EXISTS idx_staging_company ON filing_staging(company_id);
CREATE INDEX IF NOT EXISTS idx_staging_processed ON filing_staging(is_processed);
CREATE INDEX IF NOT EXISTS idx_staging_ai_related ON filing_staging(is_ai_related);

-- --------------------------------------------
-- TABLE: earnings_calendar
-- Earnings announcement dates for contamination detection
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS earnings_calendar (
    earnings_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    earnings_date DATE NOT NULL,
    fiscal_quarter VARCHAR(10),
    eps_estimate DECIMAL(10,4),
    eps_actual DECIMAL(10,4),
    surprise_pct DECIMAL(8,4),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(company_id),
    UNIQUE(company_id, earnings_date)
);

CREATE INDEX IF NOT EXISTS idx_earnings_company_date ON earnings_calendar(company_id, earnings_date);

-- --------------------------------------------
-- VIEW: analysis_dataset
-- Denormalized view for regression analysis
-- --------------------------------------------
CREATE VIEW IF NOT EXISTS analysis_dataset AS
SELECT 
    c.company_id,
    c.ticker,
    c.company_name,
    c.sector,
    c.industry,
    c.ai_segment,
    c.market_cap_jan_2023,
    c.revenue_2022,
    
    -- Performance metrics
    p.total_return_2023_2025,
    p.total_return_annualized,
    p.excess_return_vs_sp500,
    p.excess_return_vs_sector,
    p.volatility_annualized,
    p.sharpe_ratio,
    p.capm_alpha,
    p.capm_alpha_tstat,
    
    -- AI summary metrics
    COALESCE(a.total_ai_announcements, 0) as total_ai_announcements,
    COALESCE(a.clean_announcements, 0) as clean_announcements,
    a.first_announcement_date,
    a.days_to_first_announcement,
    a.avg_specificity_score,
    a.pct_product_launches,
    a.pct_partnerships,
    a.pct_transformations,
    a.pct_cost_reduction,
    a.pct_revenue_growth,
    a.pct_ceo_announced,
    a.total_budget_pct_rev,
    a.primary_ai_domain,
    a.primary_build_vs_buy,
    a.uses_major_vendor,
    a.avg_car_3day,
    a.avg_car_3day_clean,
    a.pct_positive_reactions,
    
    -- Confounding controls
    (SELECT COUNT(*) FROM confounding_events ce 
     WHERE ce.company_id = c.company_id 
     AND ce.magnitude = 'major' 
     AND ce.expected_direction = 'positive') as major_positive_events,
    (SELECT COUNT(*) FROM confounding_events ce 
     WHERE ce.company_id = c.company_id 
     AND ce.magnitude = 'major' 
     AND ce.expected_direction = 'negative') as major_negative_events,
    (SELECT COUNT(*) FROM confounding_events ce 
     WHERE ce.company_id = c.company_id 
     AND ce.event_type IN ('ceo_change', 'cfo_change')) as executive_changes

FROM companies c
LEFT JOIN company_performance p ON c.company_id = p.company_id
LEFT JOIN company_ai_summary a ON c.company_id = a.company_id
WHERE c.sp500_member_end IS NULL 
   OR c.sp500_member_end > '2025-01-01';
