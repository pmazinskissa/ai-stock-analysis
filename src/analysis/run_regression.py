"""
Cross-sectional regression analysis for AI announcements and stock performance.
"""

import sys
from pathlib import Path
import pandas as pd
import numpy as np
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.database.db_utils import DatabaseManager
from src.utils.config import DB_PATH


def load_analysis_data(db: DatabaseManager) -> pd.DataFrame:
    """Load the analysis dataset from the database."""
    
    # Get company data with performance and AI summary
    query = """
        SELECT 
            c.company_id,
            c.ticker,
            c.company_name,
            c.sector,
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
            p.beta_avg,
            
            -- AI summary metrics
            COALESCE(a.total_ai_announcements, 0) as total_ai_announcements,
            COALESCE(a.clean_announcements, 0) as clean_announcements,
            a.announcements_2023,
            a.announcements_2024,
            a.announcements_2025,
            a.first_announcement_date,
            a.days_to_first_announcement,
            a.avg_specificity_score,
            a.pct_product_launches,
            a.pct_partnerships,
            a.pct_acquisitions,
            a.pct_transformations,
            a.pct_investments,
            a.pct_cost_reduction,
            a.pct_revenue_growth,
            a.pct_efficiency,
            a.pct_workforce_impact,
            a.pct_with_budget,
            a.pct_with_fiscal_targets,
            a.pct_with_timeline,
            a.pct_ceo_announced,
            a.pct_cxo_announced,
            a.primary_ai_domain,
            a.primary_build_vs_buy,
            a.uses_major_vendor,
            a.avg_car_3day,
            a.avg_car_3day_clean,
            a.pct_positive_reactions,
            a.total_car
            
        FROM companies c
        LEFT JOIN company_performance p ON c.company_id = p.company_id
        LEFT JOIN company_ai_summary a ON c.company_id = a.company_id
        WHERE p.total_return_2023_2025 IS NOT NULL
    """
    
    results = db.execute_query(query)
    df = pd.DataFrame(results)
    
    # Create derived variables
    df['has_ai_announcements'] = (df['total_ai_announcements'] > 0).astype(int)
    df['ai_announcement_count_log'] = np.log1p(df['total_ai_announcements'])
    df['is_ai_native'] = (df['ai_segment'] == 'ai_native').astype(int)
    df['market_cap_log'] = np.log(df['market_cap_jan_2023'].replace(0, np.nan))
    
    return df


def simple_ols(y, X, add_constant=True):
    """Simple OLS regression returning coefficients, t-stats, p-values, R-squared."""
    y = np.array(y).flatten()
    X = np.array(X)
    
    if add_constant:
        X = np.column_stack([np.ones(len(X)), X])
    
    # Remove NaN
    mask = ~(np.isnan(y) | np.any(np.isnan(X), axis=1))
    y = y[mask]
    X = X[mask]
    
    n, k = X.shape
    
    # OLS: beta = (X'X)^-1 X'y
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    
    # Residuals and R-squared
    y_hat = X @ beta
    residuals = y - y_hat
    ss_res = np.sum(residuals**2)
    ss_tot = np.sum((y - np.mean(y))**2)
    r_squared = 1 - ss_res/ss_tot if ss_tot > 0 else 0
    adj_r_squared = 1 - (1-r_squared)*(n-1)/(n-k)
    
    # Standard errors
    mse = ss_res / (n - k)
    se = np.sqrt(np.diag(XtX_inv) * mse)
    
    # t-stats and p-values
    t_stats = beta / se
    p_values = 2 * (1 - stats.t.cdf(np.abs(t_stats), n-k))
    
    return {
        'coefficients': beta,
        'std_errors': se,
        't_stats': t_stats,
        'p_values': p_values,
        'r_squared': r_squared,
        'adj_r_squared': adj_r_squared,
        'n_obs': n
    }


def format_regression_table(result, var_names):
    """Format regression results as a table."""
    print("\n" + "="*70)
    print(f"{'Variable':<30} {'Coef':>10} {'Std Err':>10} {'t-stat':>8} {'P>|t|':>8}")
    print("="*70)
    
    for i, name in enumerate(var_names):
        coef = result['coefficients'][i]
        se = result['std_errors'][i]
        t = result['t_stats'][i]
        p = result['p_values'][i]
        sig = '***' if p < 0.01 else '**' if p < 0.05 else '*' if p < 0.1 else ''
        print(f"{name:<30} {coef:>10.4f} {se:>10.4f} {t:>8.2f} {p:>7.3f} {sig}")
    
    print("-"*70)
    print(f"R-squared: {result['r_squared']:.4f}   Adj R-squared: {result['adj_r_squared']:.4f}   N: {result['n_obs']}")
    print("="*70)


def run_analysis(df: pd.DataFrame):
    """Run the main regression analysis."""
    
    print("\n" + "="*70)
    print("AI ANNOUNCEMENTS AND STOCK PERFORMANCE ANALYSIS")
    print("="*70)
    
    # =========================================================================
    # PART 1: Descriptive Statistics
    # =========================================================================
    print("\n" + "-"*70)
    print("PART 1: DESCRIPTIVE STATISTICS")
    print("-"*70)
    
    # Companies with vs without AI announcements
    with_ai = df[df['has_ai_announcements'] == 1]
    without_ai = df[df['has_ai_announcements'] == 0]
    
    print(f"\nCompanies with AI announcements: {len(with_ai)} ({len(with_ai)/len(df)*100:.1f}%)")
    print(f"Companies without AI announcements: {len(without_ai)} ({len(without_ai)/len(df)*100:.1f}%)")
    
    print("\nAverage Total Return (2023-2025):")
    print(f"  With AI announcements:    {with_ai['total_return_2023_2025'].mean()*100:>8.1f}%")
    print(f"  Without AI announcements: {without_ai['total_return_2023_2025'].mean()*100:>8.1f}%")
    print(f"  Difference:               {(with_ai['total_return_2023_2025'].mean() - without_ai['total_return_2023_2025'].mean())*100:>8.1f}%")
    
    # T-test for difference
    t_stat, p_val = stats.ttest_ind(
        with_ai['total_return_2023_2025'].dropna(),
        without_ai['total_return_2023_2025'].dropna()
    )
    print(f"  T-statistic: {t_stat:.2f}, P-value: {p_val:.4f}")
    
    print("\nAverage Excess Return vs S&P 500:")
    print(f"  With AI announcements:    {with_ai['excess_return_vs_sp500'].mean()*100:>8.1f}%")
    print(f"  Without AI announcements: {without_ai['excess_return_vs_sp500'].mean()*100:>8.1f}%")
    
    # AI-native vs others
    ai_native = df[df['is_ai_native'] == 1]
    non_native = df[df['is_ai_native'] == 0]
    
    print("\nAI-Native Companies Performance:")
    print(f"  AI-Native ({len(ai_native)} companies):     {ai_native['total_return_2023_2025'].mean()*100:>8.1f}%")
    print(f"  Non-Native ({len(non_native)} companies):   {non_native['total_return_2023_2025'].mean()*100:>8.1f}%")
    
    # =========================================================================
    # PART 2: By Sector Analysis
    # =========================================================================
    print("\n" + "-"*70)
    print("PART 2: SECTOR ANALYSIS")
    print("-"*70)
    
    sector_stats = df.groupby('sector').agg({
        'total_return_2023_2025': 'mean',
        'total_ai_announcements': 'mean',
        'has_ai_announcements': 'mean',
        'company_id': 'count'
    }).rename(columns={'company_id': 'n_companies'})
    
    sector_stats = sector_stats.sort_values('total_return_2023_2025', ascending=False)
    
    print(f"\n{'Sector':<30} {'Avg Return':>12} {'Avg AI Ann':>12} {'% with AI':>10}")
    print("-"*70)
    for sector, row in sector_stats.iterrows():
        print(f"{sector:<30} {row['total_return_2023_2025']*100:>11.1f}% {row['total_ai_announcements']:>12.1f} {row['has_ai_announcements']*100:>9.1f}%")
    
    # =========================================================================
    # PART 3: Regression Analysis
    # =========================================================================
    print("\n" + "-"*70)
    print("PART 3: REGRESSION ANALYSIS")
    print("-"*70)
    
    # Regression 1: Simple - Does having AI announcements matter?
    print("\n[Model 1] Total Return ~ Has AI Announcements")
    y = df['total_return_2023_2025']
    X = df[['has_ai_announcements']]
    result = simple_ols(y, X)
    format_regression_table(result, ['Constant', 'Has AI Announcements'])
    
    # Regression 2: With controls
    print("\n[Model 2] Total Return ~ AI Announcements + Controls")
    df_reg = df.dropna(subset=['total_return_2023_2025', 'market_cap_log', 'beta_avg'])
    y = df_reg['total_return_2023_2025']
    X = df_reg[['has_ai_announcements', 'is_ai_native', 'market_cap_log', 'beta_avg']]
    result = simple_ols(y, X)
    format_regression_table(result, ['Constant', 'Has AI Announcements', 'Is AI-Native', 'Log(Market Cap)', 'Beta'])
    
    # Regression 3: Number of announcements (for companies with AI)
    print("\n[Model 3] Total Return ~ Log(AI Announcement Count) [AI companies only]")
    df_ai = df[df['has_ai_announcements'] == 1].dropna(subset=['total_return_2023_2025', 'ai_announcement_count_log'])
    y = df_ai['total_return_2023_2025']
    X = df_ai[['ai_announcement_count_log']]
    result = simple_ols(y, X)
    format_regression_table(result, ['Constant', 'Log(AI Announcement Count)'])
    
    # Regression 4: CAR and stock performance
    print("\n[Model 4] Total Return ~ Avg 3-day CAR [AI companies only]")
    df_ai = df[df['has_ai_announcements'] == 1].dropna(subset=['total_return_2023_2025', 'avg_car_3day'])
    y = df_ai['total_return_2023_2025']
    X = df_ai[['avg_car_3day']]
    result = simple_ols(y, X)
    format_regression_table(result, ['Constant', 'Avg 3-day CAR'])
    
    # =========================================================================
    # PART 4: Announcement Characteristics Analysis
    # =========================================================================
    print("\n" + "-"*70)
    print("PART 4: ANNOUNCEMENT CHARACTERISTICS")
    print("-"*70)
    
    # Only for companies with AI announcements
    df_ai = df[df['has_ai_announcements'] == 1].copy()
    
    # Fill NaN with 0 for percentage columns
    pct_cols = [c for c in df_ai.columns if c.startswith('pct_')]
    df_ai[pct_cols] = df_ai[pct_cols].fillna(0)
    
    print("\n[Model 5] Total Return ~ Announcement Type Characteristics")
    y = df_ai['total_return_2023_2025'].dropna()
    X_cols = ['pct_product_launches', 'pct_partnerships', 'pct_transformations', 'pct_cost_reduction']
    X = df_ai.loc[y.index, X_cols]
    result = simple_ols(y, X)
    format_regression_table(result, ['Constant'] + X_cols)
    
    print("\n[Model 6] Total Return ~ Specificity and CEO Involvement")
    df_ai_clean = df_ai.dropna(subset=['total_return_2023_2025', 'avg_specificity_score', 'pct_ceo_announced'])
    y = df_ai_clean['total_return_2023_2025']
    X = df_ai_clean[['avg_specificity_score', 'pct_ceo_announced', 'pct_with_fiscal_targets']]
    result = simple_ols(y, X)
    format_regression_table(result, ['Constant', 'Avg Specificity Score', '% CEO Announced', '% With Fiscal Targets'])
    
    # =========================================================================
    # PART 5: Event Study Summary
    # =========================================================================
    print("\n" + "-"*70)
    print("PART 5: EVENT STUDY SUMMARY (Immediate Market Reaction)")
    print("-"*70)
    
    # Get announcement-level data
    db = DatabaseManager(str(DB_PATH))
    ann_data = db.execute_query("""
        SELECT 
            a.announcement_id,
            a.car_1day, a.car_3day, a.car_5day,
            a.is_clean,
            c.sector, c.ai_segment,
            attr.primary_type, attr.specificity_score, attr.spokesperson_role
        FROM ai_announcements a
        JOIN companies c ON a.company_id = c.company_id
        LEFT JOIN announcement_attributes attr ON a.announcement_id = attr.announcement_id
        WHERE a.car_3day IS NOT NULL
    """)
    ann_df = pd.DataFrame(ann_data)
    
    print(f"\nTotal announcements with CAR data: {len(ann_df)}")
    print(f"Clean announcements (no confounding): {ann_df['is_clean'].sum()}")
    
    print("\nAverage CAR by Window:")
    print(f"  1-day CAR:  {ann_df['car_1day'].mean()*100:>6.2f}%  (median: {ann_df['car_1day'].median()*100:.2f}%)")
    print(f"  3-day CAR:  {ann_df['car_3day'].mean()*100:>6.2f}%  (median: {ann_df['car_3day'].median()*100:.2f}%)")
    print(f"  5-day CAR:  {ann_df['car_5day'].mean()*100:>6.2f}%  (median: {ann_df['car_5day'].median()*100:.2f}%)")
    
    # Clean only
    clean = ann_df[ann_df['is_clean'] == 1]
    print("\nClean Announcements Only:")
    print(f"  3-day CAR:  {clean['car_3day'].mean()*100:>6.2f}%  (N={len(clean)})")
    
    # By announcement type
    print("\nCAR by Announcement Type (3-day):")
    type_cars = ann_df.groupby('primary_type')['car_3day'].agg(['mean', 'count'])
    type_cars = type_cars[type_cars['count'] >= 10].sort_values('mean', ascending=False)
    for ptype, row in type_cars.iterrows():
        if ptype:
            print(f"  {ptype:<25} {row['mean']*100:>6.2f}%  (N={int(row['count'])})")
    
    # By spokesperson
    print("\nCAR by Spokesperson (3-day):")
    spoke_cars = ann_df.groupby('spokesperson_role')['car_3day'].agg(['mean', 'count'])
    spoke_cars = spoke_cars[spoke_cars['count'] >= 10].sort_values('mean', ascending=False)
    for spoke, row in spoke_cars.iterrows():
        if spoke:
            print(f"  {spoke:<25} {row['mean']*100:>6.2f}%  (N={int(row['count'])})")
    
    # =========================================================================
    # PART 6: Key Findings Summary
    # =========================================================================
    print("\n" + "="*70)
    print("KEY FINDINGS SUMMARY")
    print("="*70)
    
    findings = []
    
    # Finding 1: AI announcements and returns
    diff = with_ai['total_return_2023_2025'].mean() - without_ai['total_return_2023_2025'].mean()
    if diff > 0:
        findings.append(f"1. Companies WITH AI announcements had {diff*100:.1f}% higher total returns than those without.")
    else:
        findings.append(f"1. Companies WITHOUT AI announcements had {-diff*100:.1f}% higher total returns than those with.")
    
    # Finding 2: Immediate market reaction
    avg_car = ann_df['car_3day'].mean()
    if avg_car > 0:
        findings.append(f"2. AI announcements generated a positive average 3-day CAR of {avg_car*100:.2f}%.")
    else:
        findings.append(f"2. AI announcements generated a negative average 3-day CAR of {avg_car*100:.2f}%.")
    
    # Finding 3: % positive
    pct_pos = (ann_df['car_3day'] > 0).mean()
    findings.append(f"3. {pct_pos*100:.1f}% of AI announcements had positive 3-day abnormal returns.")
    
    # Finding 4: AI-native performance
    native_ret = ai_native['total_return_2023_2025'].mean()
    findings.append(f"4. AI-native companies averaged {native_ret*100:.1f}% total return (2023-2025).")
    
    for f in findings:
        print(f"\n{f}")
    
    print("\n" + "="*70)


def main():
    """Main entry point."""
    db = DatabaseManager(str(DB_PATH))
    
    print("Loading analysis data...")
    df = load_analysis_data(db)
    print(f"Loaded {len(df)} companies for analysis")
    
    run_analysis(df)
    
    print("\nAnalysis complete!")


if __name__ == "__main__":
    main()
