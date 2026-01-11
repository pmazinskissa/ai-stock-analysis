"""
Database utility functions for AI Stock Analysis.

Provides connection management, schema initialization, and common queries.
"""

import sqlite3
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from contextlib import contextmanager
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [%(module)s] %(message)s'
)
logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages SQLite database connections and operations."""
    
    def __init__(self, db_path: str):
        """
        Initialize database manager.
        
        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
    @contextmanager
    def get_connection(self):
        """
        Context manager for database connections.
        
        Yields:
            sqlite3.Connection: Database connection
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row  # Enable dict-like access
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            conn.close()
    
    def initialize_schema(self, schema_path: str) -> bool:
        """
        Initialize database with schema from SQL file.
        
        Args:
            schema_path: Path to schema.sql file
            
        Returns:
            bool: True if successful
        """
        schema_file = Path(schema_path)
        if not schema_file.exists():
            logger.error(f"Schema file not found: {schema_path}")
            return False
            
        with open(schema_file, 'r') as f:
            schema_sql = f.read()
        
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executescript(schema_sql)
            logger.info(f"Database schema initialized: {self.db_path}")
        
        return True
    
    def execute_query(self, query: str, params: tuple = ()) -> List[Dict]:
        """
        Execute a SELECT query and return results as list of dicts.
        
        Args:
            query: SQL query string
            params: Query parameters
            
        Returns:
            List of dictionaries with query results
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            columns = [desc[0] for desc in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return results
    
    def execute_write(self, query: str, params: tuple = ()) -> int:
        """
        Execute an INSERT/UPDATE/DELETE query.
        
        Args:
            query: SQL query string
            params: Query parameters
            
        Returns:
            Number of rows affected or last row id for INSERT
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            if query.strip().upper().startswith('INSERT'):
                return cursor.lastrowid
            return cursor.rowcount
    
    def execute_many(self, query: str, params_list: List[tuple]) -> int:
        """
        Execute a query with multiple parameter sets (bulk insert).
        
        Args:
            query: SQL query string
            params_list: List of parameter tuples
            
        Returns:
            Number of rows affected
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(query, params_list)
            return cursor.rowcount
    
    def table_exists(self, table_name: str) -> bool:
        """Check if a table exists in the database."""
        query = """
            SELECT name FROM sqlite_master 
            WHERE type='table' AND name=?
        """
        results = self.execute_query(query, (table_name,))
        return len(results) > 0
    
    def get_table_count(self, table_name: str) -> int:
        """Get the number of rows in a table."""
        query = f"SELECT COUNT(*) as count FROM {table_name}"
        results = self.execute_query(query)
        return results[0]['count'] if results else 0
    
    def get_schema_info(self) -> Dict[str, List[Dict]]:
        """
        Get information about all tables and their columns.
        
        Returns:
            Dictionary mapping table names to column info
        """
        tables_query = """
            SELECT name FROM sqlite_master 
            WHERE type='table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """
        tables = self.execute_query(tables_query)
        
        schema_info = {}
        for table in tables:
            table_name = table['name']
            columns_query = f"PRAGMA table_info({table_name})"
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(columns_query)
                columns = [
                    {
                        'name': row[1],
                        'type': row[2],
                        'notnull': bool(row[3]),
                        'default': row[4],
                        'pk': bool(row[5])
                    }
                    for row in cursor.fetchall()
                ]
            schema_info[table_name] = columns
        
        return schema_info


# =============================================================================
# Company Operations
# =============================================================================

def insert_company(db: DatabaseManager, company_data: Dict) -> int:
    """
    Insert a new company into the database.
    
    Args:
        db: DatabaseManager instance
        company_data: Dictionary with company fields
        
    Returns:
        company_id of inserted record
    """
    query = """
        INSERT INTO companies (
            ticker, company_name, sector, industry,
            market_cap_jan_2023, revenue_2022, employee_count_2022,
            ai_segment, cik, sp500_member_start, sp500_member_end
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    params = (
        company_data.get('ticker'),
        company_data.get('company_name'),
        company_data.get('sector'),
        company_data.get('industry'),
        company_data.get('market_cap_jan_2023'),
        company_data.get('revenue_2022'),
        company_data.get('employee_count_2022'),
        company_data.get('ai_segment', 'ai_minimal'),
        company_data.get('cik'),
        company_data.get('sp500_member_start'),
        company_data.get('sp500_member_end')
    )
    return db.execute_write(query, params)


def get_company_by_ticker(db: DatabaseManager, ticker: str) -> Optional[Dict]:
    """Get company record by ticker symbol."""
    query = "SELECT * FROM companies WHERE ticker = ?"
    results = db.execute_query(query, (ticker,))
    return results[0] if results else None


def get_all_companies(db: DatabaseManager) -> List[Dict]:
    """Get all companies in the database."""
    query = "SELECT * FROM companies ORDER BY ticker"
    return db.execute_query(query)


def get_companies_by_segment(db: DatabaseManager, segment: str) -> List[Dict]:
    """Get companies by AI segment."""
    query = "SELECT * FROM companies WHERE ai_segment = ? ORDER BY ticker"
    return db.execute_query(query, (segment,))


def update_company_ai_segment(db: DatabaseManager, company_id: int, segment: str) -> int:
    """Update a company's AI segment classification."""
    query = "UPDATE companies SET ai_segment = ?, updated_at = ? WHERE company_id = ?"
    return db.execute_write(query, (segment, datetime.now(), company_id))


# =============================================================================
# Stock Price Operations
# =============================================================================

def insert_stock_prices(db: DatabaseManager, prices: List[Dict]) -> int:
    """
    Bulk insert stock prices.
    
    Args:
        db: DatabaseManager instance
        prices: List of price dictionaries
        
    Returns:
        Number of rows inserted
    """
    query = """
        INSERT OR REPLACE INTO stock_prices (
            company_id, date, open, high, low, close, adj_close, volume, daily_return
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    params_list = [
        (
            p['company_id'], p['date'], p.get('open'), p.get('high'),
            p.get('low'), p.get('close'), p['adj_close'], p.get('volume'),
            p.get('daily_return')
        )
        for p in prices
    ]
    return db.execute_many(query, params_list)


def get_stock_prices(
    db: DatabaseManager, 
    company_id: int, 
    start_date: str = None, 
    end_date: str = None
) -> List[Dict]:
    """Get stock prices for a company within date range."""
    query = "SELECT * FROM stock_prices WHERE company_id = ?"
    params = [company_id]
    
    if start_date:
        query += " AND date >= ?"
        params.append(start_date)
    if end_date:
        query += " AND date <= ?"
        params.append(end_date)
    
    query += " ORDER BY date"
    return db.execute_query(query, tuple(params))


# =============================================================================
# Market Data Operations
# =============================================================================

def insert_market_data(db: DatabaseManager, market_data: List[Dict]) -> int:
    """Bulk insert market data."""
    query = """
        INSERT OR REPLACE INTO market_data (
            date, sp500_close, sp500_return, risk_free_rate_annual,
            sector_xlk_return, sector_xlv_return, sector_xlf_return,
            sector_xly_return, sector_xlp_return, sector_xle_return,
            sector_xli_return, sector_xlb_return, sector_xlu_return,
            sector_xlre_return, sector_xlc_return
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    params_list = [
        (
            m['date'], m.get('sp500_close'), m.get('sp500_return'),
            m.get('risk_free_rate_annual'),
            m.get('sector_xlk_return'), m.get('sector_xlv_return'),
            m.get('sector_xlf_return'), m.get('sector_xly_return'),
            m.get('sector_xlp_return'), m.get('sector_xle_return'),
            m.get('sector_xli_return'), m.get('sector_xlb_return'),
            m.get('sector_xlu_return'), m.get('sector_xlre_return'),
            m.get('sector_xlc_return')
        )
        for m in market_data
    ]
    return db.execute_many(query, params_list)


def get_market_data(db: DatabaseManager, start_date: str = None, end_date: str = None) -> List[Dict]:
    """Get market data within date range."""
    query = "SELECT * FROM market_data"
    params = []
    
    conditions = []
    if start_date:
        conditions.append("date >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("date <= ?")
        params.append(end_date)
    
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    
    query += " ORDER BY date"
    return db.execute_query(query, tuple(params))


# =============================================================================
# Filing Staging Operations
# =============================================================================

def insert_filing_staging(db: DatabaseManager, filings: List[Dict]) -> int:
    """Bulk insert filing staging records."""
    query = """
        INSERT OR IGNORE INTO filing_staging (
            company_id, filing_date, accession_number, filing_url,
            item_numbers, file_path, full_text
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """
    params_list = [
        (
            f['company_id'], f['filing_date'], f['accession_number'],
            f.get('filing_url'), f.get('item_numbers'), f.get('file_path'),
            f.get('full_text')
        )
        for f in filings
    ]
    return db.execute_many(query, params_list)


def get_unprocessed_filings(db: DatabaseManager, limit: int = None) -> List[Dict]:
    """Get filings that haven't been screened for AI relevance."""
    query = """
        SELECT fs.*, c.ticker, c.company_name, c.revenue_2022
        FROM filing_staging fs
        JOIN companies c ON fs.company_id = c.company_id
        WHERE fs.is_processed = FALSE
        ORDER BY fs.filing_date
    """
    if limit:
        query += f" LIMIT {limit}"
    return db.execute_query(query)


def update_filing_screening(
    db: DatabaseManager, 
    staging_id: int, 
    is_ai_related: bool, 
    confidence: float, 
    reason: str
) -> int:
    """Update filing with AI screening results."""
    query = """
        UPDATE filing_staging 
        SET is_processed = TRUE, is_ai_related = ?, ai_confidence = ?,
            ai_screening_reason = ?, screened_at = ?
        WHERE staging_id = ?
    """
    return db.execute_write(query, (is_ai_related, confidence, reason, datetime.now(), staging_id))


# =============================================================================
# AI Announcement Operations
# =============================================================================

def insert_ai_announcement(db: DatabaseManager, announcement: Dict) -> int:
    """Insert an AI announcement record."""
    query = """
        INSERT INTO ai_announcements (
            company_id, announcement_date, medium, sec_accession_number,
            sec_filing_url, item_numbers, headline, full_text,
            extraction_confidence, extraction_model, extracted_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    params = (
        announcement['company_id'],
        announcement['announcement_date'],
        announcement['medium'],
        announcement.get('sec_accession_number'),
        announcement.get('sec_filing_url'),
        announcement.get('item_numbers'),
        announcement.get('headline'),
        announcement.get('full_text'),
        announcement.get('extraction_confidence'),
        announcement.get('extraction_model'),
        datetime.now()
    )
    return db.execute_write(query, params)


def insert_announcement_attributes(db: DatabaseManager, attrs: Dict) -> int:
    """Insert announcement attributes."""
    columns = [
        'announcement_id', 'spokesperson_role', 'spokesperson_name',
        'type_product_launch', 'type_feature_release', 'type_partnership',
        'type_acquisition', 'type_investment', 'type_transformation',
        'type_research', 'type_hiring', 'type_reorganization', 'type_customer_win',
        'primary_type', 'target_cost_reduction', 'target_revenue_growth',
        'target_efficiency', 'target_workforce_impact', 'target_customer_experience',
        'target_new_market', 'target_competitive_response', 'primary_target',
        'has_budget_disclosed', 'budget_amount_usd', 'budget_pct_of_revenue',
        'has_timeline', 'timeline_horizon_months', 'has_fiscal_target',
        'fiscal_target_savings_usd', 'fiscal_target_savings_pct_rev',
        'fiscal_target_revenue_usd', 'fiscal_target_revenue_pct_rev',
        'has_headcount_impact', 'headcount_impact_number', 'headcount_impact_pct',
        'headcount_direction', 'specificity_score', 'ai_domain', 'build_vs_buy',
        'named_vendor', 'named_technology', 'framing_leadership', 'framing_competitive',
        'framing_defensive', 'framing_customer_demand', 'framing_responsible_ai',
        'is_followup', 'references_prior_announcement', 'reports_results',
        'extraction_notes'
    ]
    
    placeholders = ', '.join(['?' for _ in columns])
    column_names = ', '.join(columns)
    
    query = f"INSERT INTO announcement_attributes ({column_names}) VALUES ({placeholders})"
    params = tuple(attrs.get(col) for col in columns)
    
    return db.execute_write(query, params)


def get_ai_announcements(
    db: DatabaseManager, 
    company_id: int = None,
    clean_only: bool = False
) -> List[Dict]:
    """Get AI announcements with attributes."""
    query = """
        SELECT a.*, attr.*
        FROM ai_announcements a
        LEFT JOIN announcement_attributes attr ON a.announcement_id = attr.announcement_id
        WHERE 1=1
    """
    params = []
    
    if company_id:
        query += " AND a.company_id = ?"
        params.append(company_id)
    
    if clean_only:
        query += " AND a.is_clean = TRUE"
    
    query += " ORDER BY a.announcement_date"
    return db.execute_query(query, tuple(params))


# =============================================================================
# Utility Functions
# =============================================================================

def get_database_summary(db: DatabaseManager) -> Dict:
    """Get summary statistics for all tables."""
    tables = [
        'companies', 'stock_prices', 'market_data', 'filing_staging',
        'ai_announcements', 'announcement_attributes', 'confounding_events',
        'company_betas', 'company_performance', 'company_ai_summary',
        'earnings_calendar'
    ]
    
    summary = {}
    for table in tables:
        if db.table_exists(table):
            summary[table] = db.get_table_count(table)
        else:
            summary[table] = None
    
    return summary


def print_database_summary(db: DatabaseManager):
    """Print formatted database summary."""
    summary = get_database_summary(db)
    
    print("\n" + "="*50)
    print("DATABASE SUMMARY")
    print("="*50)
    
    for table, count in summary.items():
        if count is not None:
            print(f"  {table:30} {count:>10,} rows")
        else:
            print(f"  {table:30} {'NOT CREATED':>10}")
    
    print("="*50 + "\n")
