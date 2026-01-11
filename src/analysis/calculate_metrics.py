"""
Calculate company betas, performance metrics, and CAR for announcements.
"""

import sys
import logging
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.database.db_utils import DatabaseManager
from src.utils.config import DB_PATH, ANALYSIS_START_DATE, ANALYSIS_END_DATE, SECTOR_ETF_MAP

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def get_sector_column(sector: str) -> str:
    """Map sector name to market_data column name."""
    etf = SECTOR_ETF_MAP.get(sector, 'SPY')
    if etf == 'SPY':
        return 'sp500_return'
    return f'sector_{etf.lower()}_return'


def calculate_beta(stock_returns: pd.Series, market_returns: pd.Series, min_obs: int = 60) -> tuple:
    """Calculate beta using OLS regression."""
    # Align the series
    aligned = pd.concat([stock_returns, market_returns], axis=1).dropna()
    if len(aligned) < min_obs:
        return None, None
    
    stock = aligned.iloc[:, 0].values
    market = aligned.iloc[:, 1].values
    
    # OLS: beta = cov(stock, market) / var(market)
    cov = np.cov(stock, market)
    beta = cov[0, 1] / cov[1, 1]
    
    # R-squared
    ss_res = np.sum((stock - (np.mean(stock) + beta * (market - np.mean(market)))) ** 2)
    ss_tot = np.sum((stock - np.mean(stock)) ** 2)
    r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
    
    return beta, r_squared


def calculate_company_betas(db: DatabaseManager):
    """Calculate betas for all companies using 2022 data (pre-period)."""
    logger.info("Calculating company betas...")
    
    # Get all companies
    companies = db.execute_query("SELECT company_id, ticker FROM companies")
    
    # Get market returns for 2022
    market_data = db.execute_query("""
        SELECT date, sp500_return FROM market_data 
        WHERE date >= '2022-01-01' AND date < '2023-01-01'
        ORDER BY date
    """)
    market_df = pd.DataFrame(market_data)
    market_df['date'] = pd.to_datetime(market_df['date'])
    market_df = market_df.set_index('date')['sp500_return']
    
    betas_inserted = 0
    for company in companies:
        company_id = company['company_id']
        ticker = company['ticker']
        
        # Get stock returns for 2022
        stock_data = db.execute_query("""
            SELECT date, daily_return FROM stock_prices 
            WHERE company_id = ? AND date >= '2022-01-01' AND date < '2023-01-01'
            ORDER BY date
        """, (company_id,))
        
        if len(stock_data) < 60:
            continue
            
        stock_df = pd.DataFrame(stock_data)
        stock_df['date'] = pd.to_datetime(stock_df['date'])
        stock_df = stock_df.set_index('date')['daily_return']
        
        beta, r_squared = calculate_beta(stock_df, market_df)
        
        if beta is not None:
            db.execute_write("""
                INSERT OR REPLACE INTO company_betas 
                (company_id, as_of_date, lookback_days, beta, r_squared)
                VALUES (?, '2022-12-31', 252, ?, ?)
            """, (company_id, float(beta), float(r_squared) if r_squared else None))
            betas_inserted += 1
    logger.info(f"Calculated betas for {betas_inserted} companies")
    return betas_inserted


def calculate_company_performance(db: DatabaseManager):
    """Calculate performance metrics for all companies."""
    logger.info("Calculating company performance metrics...")
    
    # Get all companies with their sectors
    companies = db.execute_query("""
        SELECT company_id, ticker, sector FROM companies
    """)
    
    # Get market returns
    market_data = db.execute_query("""
        SELECT date, sp500_return, 
               sector_xlk_return, sector_xlv_return, sector_xlf_return,
               sector_xly_return, sector_xlp_return, sector_xle_return,
               sector_xli_return, sector_xlb_return, sector_xlu_return,
               sector_xlre_return, sector_xlc_return
        FROM market_data 
        WHERE date >= '2023-01-01'
        ORDER BY date
    """)
    market_df = pd.DataFrame(market_data)
    market_df['date'] = pd.to_datetime(market_df['date'])
    market_df = market_df.set_index('date')
    
    # Calculate SPY total return
    spy_total = (1 + market_df['sp500_return']).prod() - 1
    
    performance_inserted = 0
    for company in companies:
        company_id = company['company_id']
        ticker = company['ticker']
        sector = company['sector']
        
        # Get stock prices
        stock_data = db.execute_query("""
            SELECT date, adj_close, daily_return FROM stock_prices 
            WHERE company_id = ? AND date >= '2023-01-01'
            ORDER BY date
        """, (company_id,))
        
        if len(stock_data) < 100:
            continue
            
        stock_df = pd.DataFrame(stock_data)
        stock_df['date'] = pd.to_datetime(stock_df['date'])
        stock_df = stock_df.set_index('date')
        
        # Total return 2023-2025
        start_price = stock_df['adj_close'].iloc[0]
        end_price = stock_df['adj_close'].iloc[-1]
        total_return = (end_price / start_price) - 1
        
        # Annualized return
        trading_days = len(stock_df)
        years = trading_days / 252
        annualized_return = (1 + total_return) ** (1 / years) - 1 if years > 0 else None
        
        # Yearly returns
        stock_df['year'] = stock_df.index.year
        returns_by_year = {}
        for year in [2023, 2024, 2025]:
            year_data = stock_df[stock_df['year'] == year]
            if len(year_data) > 0:
                year_return = (year_data['adj_close'].iloc[-1] / year_data['adj_close'].iloc[0]) - 1
                returns_by_year[year] = year_return
        
        # Excess return vs S&P 500
        excess_vs_spy = total_return - spy_total
        
        # Excess return vs sector
        sector_col = get_sector_column(sector)
        if sector_col in market_df.columns:
            sector_total = (1 + market_df[sector_col]).prod() - 1
            excess_vs_sector = total_return - sector_total
        else:
            excess_vs_sector = excess_vs_spy
        
        # Volatility (annualized)
        daily_returns = stock_df['daily_return'].dropna()
        volatility = daily_returns.std() * np.sqrt(252)
        
        # Get beta
        beta_row = db.execute_query("""
            SELECT beta FROM company_betas 
            WHERE company_id = ? ORDER BY as_of_date DESC LIMIT 1
        """, (company_id,))
        beta = beta_row[0]['beta'] if beta_row else 1.0
        
        # Sharpe ratio (assuming 5% risk-free rate)
        risk_free = 0.05
        sharpe = (annualized_return - risk_free) / volatility if volatility > 0 else None
        
        # CAPM Alpha
        market_return_annual = (1 + spy_total) ** (1 / years) - 1
        expected_return = risk_free + beta * (market_return_annual - risk_free)
        capm_alpha = annualized_return - expected_return if annualized_return else None
        
        # Insert performance
        db.execute_write("""
            INSERT OR REPLACE INTO company_performance (
                company_id, total_return_2023_2025, total_return_annualized,
                return_2023, return_2024, return_2025_ytd,
                excess_return_vs_sp500, excess_return_vs_sector,
                volatility_annualized, beta_avg, sharpe_ratio,
                capm_alpha, start_date, end_date, trading_days
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            company_id,
            float(total_return),
            float(annualized_return) if annualized_return else None,
            float(returns_by_year.get(2023)) if 2023 in returns_by_year else None,
            float(returns_by_year.get(2024)) if 2024 in returns_by_year else None,
            float(returns_by_year.get(2025)) if 2025 in returns_by_year else None,
            float(excess_vs_spy),
            float(excess_vs_sector),
            float(volatility),
            float(beta),
            float(sharpe) if sharpe else None,
            float(capm_alpha) if capm_alpha else None,
            stock_df.index[0].strftime('%Y-%m-%d'),
            stock_df.index[-1].strftime('%Y-%m-%d'),
            trading_days
        ))
        performance_inserted += 1
    logger.info(f"Calculated performance for {performance_inserted} companies")
    return performance_inserted


def calculate_announcement_car(db: DatabaseManager):
    """Calculate Cumulative Abnormal Returns for each announcement."""
    logger.info("Calculating CAR for announcements...")
    
    # Get all announcements with company info
    announcements = db.execute_query("""
        SELECT a.announcement_id, a.company_id, a.announcement_date, c.sector
        FROM ai_announcements a
        JOIN companies c ON a.company_id = c.company_id
    """)
    
    # Get all stock prices as DataFrame for efficient lookup
    prices_df = pd.DataFrame(db.execute_query("""
        SELECT company_id, date, daily_return FROM stock_prices ORDER BY date
    """))
    prices_df['date'] = pd.to_datetime(prices_df['date'])
    
    # Get market data
    market_df = pd.DataFrame(db.execute_query("""
        SELECT date, sp500_return,
               sector_xlk_return, sector_xlv_return, sector_xlf_return,
               sector_xly_return, sector_xlp_return, sector_xle_return,
               sector_xli_return, sector_xlb_return, sector_xlu_return,
               sector_xlre_return, sector_xlc_return
        FROM market_data ORDER BY date
    """))
    market_df['date'] = pd.to_datetime(market_df['date'])
    
    # Get all trading dates
    trading_dates = sorted(market_df['date'].unique())
    date_to_idx = {d: i for i, d in enumerate(trading_dates)}
    
    def get_trading_day_offset(base_date, offset):
        """Get trading day with offset from base_date."""
        base_date = pd.Timestamp(base_date)
        if base_date not in date_to_idx:
            # Find nearest trading day
            for d in trading_dates:
                if d >= base_date:
                    base_date = d
                    break
            if base_date not in date_to_idx:
                return None
        
        idx = date_to_idx[base_date] + offset
        if 0 <= idx < len(trading_dates):
            return trading_dates[idx]
        return None
    
    car_updated = 0
    for ann in announcements:
        ann_id = ann['announcement_id']
        company_id = ann['company_id']
        ann_date = pd.Timestamp(ann['announcement_date'])
        sector = ann['sector']
        
        # Get company beta
        beta_row = db.execute_query("""
            SELECT beta FROM company_betas 
            WHERE company_id = ? ORDER BY as_of_date DESC LIMIT 1
        """, (company_id,))
        beta = beta_row[0]['beta'] if beta_row else 1.0
        
        sector_col = get_sector_column(sector)
        
        # Calculate CAR for each window
        car_values = {}
        market_values = {}
        sector_values = {}
        
        for window_name, (start_offset, end_offset) in [('1day', (-1, 1)), ('3day', (-1, 3)), ('5day', (-1, 5))]:
            start_date = get_trading_day_offset(ann_date, start_offset)
            end_date = get_trading_day_offset(ann_date, end_offset)
            
            if start_date is None or end_date is None:
                continue
            
            # Get stock returns in window
            stock_returns = prices_df[
                (prices_df['company_id'] == company_id) & 
                (prices_df['date'] >= start_date) & 
                (prices_df['date'] <= end_date)
            ]['daily_return'].dropna()
            
            # Get market returns in window
            market_window = market_df[
                (market_df['date'] >= start_date) & 
                (market_df['date'] <= end_date)
            ]
            
            if len(stock_returns) == 0 or len(market_window) == 0:
                continue
            
            # Cumulative returns
            stock_cum = (1 + stock_returns).prod() - 1
            market_cum = (1 + market_window['sp500_return']).prod() - 1
            
            # Expected return (CAPM)
            expected = beta * market_cum
            
            # Abnormal return
            car = stock_cum - expected
            
            car_values[window_name] = float(car)
            market_values[window_name] = float(market_cum)
            
            # Sector return
            if sector_col in market_window.columns:
                sector_cum = (1 + market_window[sector_col]).prod() - 1
                sector_values[window_name] = float(sector_cum)
        
        # Update announcement
        if car_values:
            db.execute_write("""
                UPDATE ai_announcements SET
                    car_1day = ?, car_3day = ?, car_5day = ?,
                    market_return_1day = ?, market_return_3day = ?, market_return_5day = ?,
                    sector_return_1day = ?, sector_return_3day = ?, sector_return_5day = ?
                WHERE announcement_id = ?
            """, (
                car_values.get('1day'), car_values.get('3day'), car_values.get('5day'),
                market_values.get('1day'), market_values.get('3day'), market_values.get('5day'),
                sector_values.get('1day'), sector_values.get('3day'), sector_values.get('5day'),
                ann_id
            ))
            car_updated += 1
    logger.info(f"Calculated CAR for {car_updated} announcements")
    return car_updated


def flag_confounding_events(db: DatabaseManager):
    """Flag announcements that are near earnings or other 8-Ks."""
    logger.info("Flagging confounding events...")
    
    # Get all announcements
    announcements = db.execute_query("""
        SELECT announcement_id, company_id, announcement_date, sec_accession_number
        FROM ai_announcements
    """)
    
    flagged = 0
    for ann in announcements:
        ann_id = ann['announcement_id']
        company_id = ann['company_id']
        ann_date = ann['announcement_date']
        accession = ann['sec_accession_number']
        
        # Check for other 8-Ks within 2 days (excluding this one)
        other_8k = db.execute_query("""
            SELECT COUNT(*) as cnt FROM filing_staging
            WHERE company_id = ? 
            AND ABS(julianday(filing_date) - julianday(?)) <= 2
            AND accession_number != ?
        """, (company_id, ann_date, accession))
        
        near_other_8k = other_8k[0]['cnt'] > 0 if other_8k else False
        
        # For now, we don't have earnings data, so just flag other 8-K proximity
        is_clean = not near_other_8k
        
        db.execute_write("""
            UPDATE ai_announcements SET
                near_other_8k = ?,
                is_clean = ?
            WHERE announcement_id = ?
        """, (near_other_8k, is_clean, ann_id))
        
        if not is_clean:
            flagged += 1
    logger.info(f"Flagged {flagged} announcements as potentially contaminated")
    return flagged


def aggregate_company_ai_summary(db: DatabaseManager):
    """Aggregate AI announcement metrics per company."""
    logger.info("Aggregating company AI summaries...")
    
    # Get all companies
    companies = db.execute_query("SELECT company_id FROM companies")
    
    summaries_created = 0
    for company in companies:
        company_id = company['company_id']
        
        # Get announcement counts
        counts = db.execute_query("""
            SELECT 
                COUNT(*) as total,
                SUM(CASE WHEN is_clean = 1 THEN 1 ELSE 0 END) as clean,
                SUM(CASE WHEN strftime('%Y', announcement_date) = '2023' THEN 1 ELSE 0 END) as y2023,
                SUM(CASE WHEN strftime('%Y', announcement_date) = '2024' THEN 1 ELSE 0 END) as y2024,
                SUM(CASE WHEN strftime('%Y', announcement_date) = '2025' THEN 1 ELSE 0 END) as y2025,
                MIN(announcement_date) as first_date,
                MAX(announcement_date) as last_date,
                AVG(car_1day) as avg_car_1day,
                AVG(car_3day) as avg_car_3day,
                AVG(car_5day) as avg_car_5day,
                SUM(car_3day) as total_car,
                AVG(CASE WHEN is_clean = 1 THEN car_3day ELSE NULL END) as avg_car_3day_clean
            FROM ai_announcements
            WHERE company_id = ?
        """, (company_id,))
        
        row = counts[0] if counts else {}
        total = row.get('total', 0) or 0
        
        if total == 0:
            # No announcements - still create summary with zeros
            db.execute_write("""
                INSERT OR REPLACE INTO company_ai_summary (company_id, total_ai_announcements)
                VALUES (?, 0)
            """, (company_id,))
            summaries_created += 1
            continue
        
        # Get attribute summaries
        attrs = db.execute_query("""
            SELECT 
                AVG(CASE WHEN type_product_launch = 1 THEN 1.0 ELSE 0.0 END) as pct_product,
                AVG(CASE WHEN type_partnership = 1 THEN 1.0 ELSE 0.0 END) as pct_partner,
                AVG(CASE WHEN type_acquisition = 1 THEN 1.0 ELSE 0.0 END) as pct_acq,
                AVG(CASE WHEN type_transformation = 1 THEN 1.0 ELSE 0.0 END) as pct_transform,
                AVG(CASE WHEN type_investment = 1 THEN 1.0 ELSE 0.0 END) as pct_invest,
                AVG(CASE WHEN target_cost_reduction = 1 THEN 1.0 ELSE 0.0 END) as pct_cost,
                AVG(CASE WHEN target_revenue_growth = 1 THEN 1.0 ELSE 0.0 END) as pct_revenue,
                AVG(CASE WHEN target_efficiency = 1 THEN 1.0 ELSE 0.0 END) as pct_efficiency,
                AVG(CASE WHEN target_workforce_impact = 1 THEN 1.0 ELSE 0.0 END) as pct_workforce,
                AVG(specificity_score) as avg_specificity,
                AVG(CASE WHEN has_budget_disclosed = 1 THEN 1.0 ELSE 0.0 END) as pct_budget,
                SUM(budget_pct_of_revenue) as total_budget_pct,
                AVG(CASE WHEN has_fiscal_target = 1 THEN 1.0 ELSE 0.0 END) as pct_fiscal,
                AVG(CASE WHEN has_timeline = 1 THEN 1.0 ELSE 0.0 END) as pct_timeline,
                AVG(CASE WHEN spokesperson_role = 'ceo' THEN 1.0 ELSE 0.0 END) as pct_ceo,
                AVG(CASE WHEN spokesperson_role IN ('ceo', 'cfo', 'cto', 'cio', 'coo') THEN 1.0 ELSE 0.0 END) as pct_cxo
            FROM announcement_attributes aa
            JOIN ai_announcements a ON aa.announcement_id = a.announcement_id
            WHERE a.company_id = ?
        """, (company_id,))
        
        attr_row = attrs[0] if attrs else {}
        
        # Get primary AI domain (mode)
        domain = db.execute_query("""
            SELECT ai_domain, COUNT(*) as cnt
            FROM announcement_attributes aa
            JOIN ai_announcements a ON aa.announcement_id = a.announcement_id
            WHERE a.company_id = ? AND ai_domain IS NOT NULL
            GROUP BY ai_domain
            ORDER BY cnt DESC
            LIMIT 1
        """, (company_id,))
        primary_domain = domain[0]['ai_domain'] if domain else None
        
        # Get primary build_vs_buy (mode)
        build = db.execute_query("""
            SELECT build_vs_buy, COUNT(*) as cnt
            FROM announcement_attributes aa
            JOIN ai_announcements a ON aa.announcement_id = a.announcement_id
            WHERE a.company_id = ? AND build_vs_buy IS NOT NULL
            GROUP BY build_vs_buy
            ORDER BY cnt DESC
            LIMIT 1
        """, (company_id,))
        primary_build = build[0]['build_vs_buy'] if build else None
        
        # Check for major vendor usage
        vendors = db.execute_query("""
            SELECT COUNT(*) as cnt
            FROM announcement_attributes aa
            JOIN ai_announcements a ON aa.announcement_id = a.announcement_id
            WHERE a.company_id = ? 
            AND (named_vendor LIKE '%Microsoft%' OR named_vendor LIKE '%Google%' 
                 OR named_vendor LIKE '%Amazon%' OR named_vendor LIKE '%OpenAI%'
                 OR named_vendor LIKE '%NVIDIA%' OR named_vendor LIKE '%Anthropic%')
        """, (company_id,))
        uses_major_vendor = vendors[0]['cnt'] > 0 if vendors else False
        
        # Positive reactions
        positive = db.execute_query("""
            SELECT 
                COUNT(CASE WHEN car_3day > 0 THEN 1 END) * 1.0 / COUNT(*) as pct_positive,
                COUNT(CASE WHEN car_3day > 0 AND is_clean = 1 THEN 1 END) * 1.0 / 
                    NULLIF(COUNT(CASE WHEN is_clean = 1 THEN 1 END), 0) as pct_positive_clean
            FROM ai_announcements
            WHERE company_id = ? AND car_3day IS NOT NULL
        """, (company_id,))
        pos_row = positive[0] if positive else {}
        
        # Calculate days to first announcement from 2023-01-01
        first_date = row.get('first_date')
        days_to_first = None
        if first_date:
            from datetime import datetime
            first_dt = datetime.strptime(first_date, '%Y-%m-%d')
            start_dt = datetime(2023, 1, 1)
            days_to_first = (first_dt - start_dt).days
        
        # Insert summary
        db.execute_write("""
            INSERT OR REPLACE INTO company_ai_summary (
                company_id, total_ai_announcements, clean_announcements,
                announcements_2023, announcements_2024, announcements_2025,
                first_announcement_date, last_announcement_date, days_to_first_announcement,
                pct_product_launches, pct_partnerships, pct_acquisitions, pct_transformations, pct_investments,
                pct_cost_reduction, pct_revenue_growth, pct_efficiency, pct_workforce_impact,
                avg_specificity_score, pct_with_budget, total_budget_pct_rev,
                pct_with_fiscal_targets, pct_with_timeline, pct_ceo_announced, pct_cxo_announced,
                primary_ai_domain, primary_build_vs_buy, uses_major_vendor,
                avg_car_1day, avg_car_3day, avg_car_5day, total_car,
                pct_positive_reactions, avg_car_3day_clean, pct_positive_clean
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            company_id, total, row.get('clean'),
            row.get('y2023'), row.get('y2024'), row.get('y2025'),
            row.get('first_date'), row.get('last_date'), days_to_first,
            attr_row.get('pct_product'), attr_row.get('pct_partner'),
            attr_row.get('pct_acq'), attr_row.get('pct_transform'), attr_row.get('pct_invest'),
            attr_row.get('pct_cost'), attr_row.get('pct_revenue'),
            attr_row.get('pct_efficiency'), attr_row.get('pct_workforce'),
            attr_row.get('avg_specificity'), attr_row.get('pct_budget'),
            attr_row.get('total_budget_pct'), attr_row.get('pct_fiscal'),
            attr_row.get('pct_timeline'), attr_row.get('pct_ceo'), attr_row.get('pct_cxo'),
            primary_domain, primary_build, uses_major_vendor,
            row.get('avg_car_1day'), row.get('avg_car_3day'), row.get('avg_car_5day'),
            row.get('total_car'), pos_row.get('pct_positive'),
            row.get('avg_car_3day_clean'), pos_row.get('pct_positive_clean')
        ))
        summaries_created += 1
    logger.info(f"Created AI summaries for {summaries_created} companies")
    return summaries_created


def main():
    """Run all metric calculations."""
    db = DatabaseManager(str(DB_PATH))
    
    print("=" * 60)
    print("CALCULATING ANALYSIS METRICS")
    print("=" * 60)
    
    # Step 1: Calculate betas
    print("\n[1/5] Calculating company betas...")
    betas = calculate_company_betas(db)
    print(f"      Calculated {betas} betas")
    
    # Step 2: Calculate performance
    print("\n[2/5] Calculating company performance...")
    perf = calculate_company_performance(db)
    print(f"      Calculated performance for {perf} companies")
    
    # Step 3: Calculate CAR
    print("\n[3/5] Calculating announcement CAR...")
    car = calculate_announcement_car(db)
    print(f"      Calculated CAR for {car} announcements")
    
    # Step 4: Flag confounding events
    print("\n[4/5] Flagging confounding events...")
    flagged = flag_confounding_events(db)
    print(f"      Flagged {flagged} potentially contaminated announcements")
    
    # Step 5: Aggregate summaries
    print("\n[5/5] Aggregating company AI summaries...")
    summaries = aggregate_company_ai_summary(db)
    print(f"      Created {summaries} company summaries")
    
    print("\n" + "=" * 60)
    print("METRICS CALCULATION COMPLETE")
    print("=" * 60)
    
    # Quick summary
    result = db.execute_query("""
        SELECT 
            COUNT(*) as total_companies,
            SUM(CASE WHEN total_ai_announcements > 0 THEN 1 ELSE 0 END) as with_ai,
            AVG(avg_car_3day) as avg_car
        FROM company_ai_summary
    """)
    if result:
        r = result[0]
        print(f"\nCompanies with AI announcements: {r['with_ai']} / {r['total_companies']}")
        if r['avg_car']:
            print(f"Average 3-day CAR: {r['avg_car']*100:.2f}%")


if __name__ == "__main__":
    main()
