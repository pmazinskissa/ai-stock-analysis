"""
Deep analysis of AI announcement characteristics and stock performance.
Focuses on: Specificity, Volume, Consistency, and Spokesperson.
"""

import sys
from pathlib import Path
import pandas as pd
import numpy as np
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.database.db_utils import DatabaseManager
from src.utils.config import DB_PATH


def simple_ols(y, X, add_constant=True):
    """Simple OLS regression."""
    y = np.array(y).flatten()
    X = np.array(X)
    
    if add_constant:
        X = np.column_stack([np.ones(len(X)), X])
    
    mask = ~(np.isnan(y) | np.any(np.isnan(X), axis=1))
    y, X = y[mask], X[mask]
    n, k = X.shape
    
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    y_hat = X @ beta
    residuals = y - y_hat
    ss_res = np.sum(residuals**2)
    ss_tot = np.sum((y - np.mean(y))**2)
    r_squared = 1 - ss_res/ss_tot if ss_tot > 0 else 0
    adj_r_squared = 1 - (1-r_squared)*(n-1)/(n-k)
    mse = ss_res / (n - k)
    se = np.sqrt(np.diag(XtX_inv) * mse)
    t_stats = beta / se
    p_values = 2 * (1 - stats.t.cdf(np.abs(t_stats), n-k))
    
    return {'coef': beta, 'se': se, 't': t_stats, 'p': p_values, 
            'r2': r_squared, 'adj_r2': adj_r_squared, 'n': n}


def print_regression(result, var_names):
    """Print regression results."""
    print(f"\n{'Variable':<35} {'Coef':>10} {'t-stat':>8} {'P>|t|':>8}")
    print("-"*65)
    for i, name in enumerate(var_names):
        sig = '***' if result['p'][i] < 0.01 else '**' if result['p'][i] < 0.05 else '*' if result['p'][i] < 0.1 else ''
        print(f"{name:<35} {result['coef'][i]:>10.4f} {result['t'][i]:>8.2f} {result['p'][i]:>7.3f} {sig}")
    print(f"\nR-squared: {result['r2']:.4f}   Adj R-squared: {result['adj_r2']:.4f}   N: {result['n']}")


def main():
    db = DatabaseManager(str(DB_PATH))
    
    print("="*75)
    print("AI ANNOUNCEMENT CHARACTERISTICS & STOCK PERFORMANCE")
    print("="*75)
    
    # Load company-level data
    company_data = db.execute_query("""
        SELECT 
            c.company_id, c.ticker, c.company_name, c.sector, c.ai_segment,
            c.market_cap_jan_2023, c.revenue_2022,
            p.total_return_2023_2025, p.excess_return_vs_sp500, 
            p.excess_return_vs_sector, p.beta_avg,
            a.total_ai_announcements, a.clean_announcements,
            a.announcements_2023, a.announcements_2024, a.announcements_2025,
            a.avg_specificity_score, a.pct_ceo_announced, a.pct_cxo_announced,
            a.pct_with_fiscal_targets, a.pct_with_budget, a.pct_with_timeline,
            a.avg_car_3day, a.avg_car_3day_clean, a.pct_positive_reactions
        FROM companies c
        JOIN company_performance p ON c.company_id = p.company_id
        LEFT JOIN company_ai_summary a ON c.company_id = a.company_id
    """)
    df = pd.DataFrame(company_data)
    df_ai = df[df['total_ai_announcements'] > 0].copy()
    
    # Load announcement-level data
    ann_data = db.execute_query("""
        SELECT 
            a.announcement_id, a.company_id, a.announcement_date,
            a.car_1day, a.car_3day, a.car_5day, a.is_clean,
            c.ticker, c.sector,
            attr.specificity_score, attr.spokesperson_role,
            attr.has_fiscal_target, attr.has_budget_disclosed, attr.has_timeline,
            attr.primary_type
        FROM ai_announcements a
        JOIN companies c ON a.company_id = c.company_id
        LEFT JOIN announcement_attributes attr ON a.announcement_id = attr.announcement_id
    """)
    ann_df = pd.DataFrame(ann_data)
    
    # =========================================================================
    # SECTION 1: SPECIFICITY ANALYSIS
    # =========================================================================
    print("\n" + "="*75)
    print("1. SPECIFICITY SCORE ANALYSIS")
    print("="*75)
    
    print("\nSpecificity Score Distribution (1=vague, 5=highly specific):")
    spec_dist = ann_df.groupby('specificity_score').agg({
        'car_3day': ['mean', 'median', 'count']
    }).round(4)
    print(f"\n{'Score':<8} {'Avg CAR':>12} {'Median CAR':>12} {'Count':>10}")
    print("-"*45)
    for score in [1, 2, 3, 4, 5]:
        if score in spec_dist.index:
            row = spec_dist.loc[score]
            print(f"{score:<8} {row[('car_3day', 'mean')]*100:>11.2f}% {row[('car_3day', 'median')]*100:>11.2f}% {int(row[('car_3day', 'count')]):>10}")
    
    # Specificity and immediate market reaction
    print("\n[Announcement-level] CAR ~ Specificity Score")
    ann_clean = ann_df[ann_df['specificity_score'].notna()].copy()
    y = ann_clean['car_3day']
    X = ann_clean[['specificity_score']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', 'Specificity Score'])
    
    # Specificity and long-term performance
    print("\n[Company-level] Total Return ~ Avg Specificity Score")
    df_spec = df_ai[df_ai['avg_specificity_score'].notna()].copy()
    y = df_spec['total_return_2023_2025']
    X = df_spec[['avg_specificity_score']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', 'Avg Specificity Score'])
    
    # High vs Low specificity companies
    df_spec['high_specificity'] = df_spec['avg_specificity_score'] >= 3
    high_spec = df_spec[df_spec['high_specificity']]
    low_spec = df_spec[~df_spec['high_specificity']]
    
    print(f"\nCompanies with High Specificity (>=3): {len(high_spec)}")
    print(f"  Avg Total Return: {high_spec['total_return_2023_2025'].mean()*100:.1f}%")
    print(f"Companies with Low Specificity (<3): {len(low_spec)}")
    print(f"  Avg Total Return: {low_spec['total_return_2023_2025'].mean()*100:.1f}%")
    
    # =========================================================================
    # SECTION 2: VOLUME (NUMBER OF ANNOUNCEMENTS)
    # =========================================================================
    print("\n" + "="*75)
    print("2. VOLUME (NUMBER OF ANNOUNCEMENTS) ANALYSIS")
    print("="*75)
    
    # Create volume buckets
    df_ai['volume_bucket'] = pd.cut(df_ai['total_ai_announcements'], 
                                     bins=[0, 1, 3, 5, 10, 100],
                                     labels=['1', '2-3', '4-5', '6-10', '10+'])
    
    print("\nStock Performance by Number of AI Announcements:")
    print(f"\n{'Volume':<12} {'Avg Return':>14} {'Median Return':>14} {'Companies':>12}")
    print("-"*55)
    for bucket in ['1', '2-3', '4-5', '6-10', '10+']:
        subset = df_ai[df_ai['volume_bucket'] == bucket]
        if len(subset) > 0:
            print(f"{bucket:<12} {subset['total_return_2023_2025'].mean()*100:>13.1f}% {subset['total_return_2023_2025'].median()*100:>13.1f}% {len(subset):>12}")
    
    # Regression: Volume and returns
    print("\n[Company-level] Total Return ~ Log(AI Announcement Count)")
    df_ai['log_announcements'] = np.log1p(df_ai['total_ai_announcements'])
    y = df_ai['total_return_2023_2025']
    X = df_ai[['log_announcements']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', 'Log(Announcement Count)'])
    
    # Top 10 by volume
    print("\nTop 10 Companies by AI Announcement Volume:")
    top_volume = df_ai.nlargest(10, 'total_ai_announcements')[['ticker', 'company_name', 'total_ai_announcements', 'total_return_2023_2025']]
    print(f"\n{'Ticker':<8} {'Company':<30} {'# Ann':>8} {'Return':>12}")
    print("-"*62)
    for _, row in top_volume.iterrows():
        print(f"{row['ticker']:<8} {row['company_name'][:28]:<30} {int(row['total_ai_announcements']):>8} {row['total_return_2023_2025']*100:>11.1f}%")
    
    # =========================================================================
    # SECTION 3: CONSISTENCY (ANNOUNCEMENTS ACROSS YEARS)
    # =========================================================================
    print("\n" + "="*75)
    print("3. CONSISTENCY (ANNOUNCEMENTS ACROSS YEARS) ANALYSIS")
    print("="*75)
    
    # Calculate consistency score
    df_ai['has_2023'] = (df_ai['announcements_2023'] > 0).astype(int)
    df_ai['has_2024'] = (df_ai['announcements_2024'] > 0).astype(int)
    df_ai['has_2025'] = (df_ai['announcements_2025'] > 0).astype(int)
    df_ai['years_active'] = df_ai['has_2023'] + df_ai['has_2024'] + df_ai['has_2025']
    
    print("\nStock Performance by Years with AI Announcements:")
    print(f"\n{'Years Active':<15} {'Avg Return':>14} {'Median Return':>14} {'Companies':>12}")
    print("-"*58)
    for years in [1, 2, 3]:
        subset = df_ai[df_ai['years_active'] == years]
        if len(subset) > 0:
            print(f"{years:<15} {subset['total_return_2023_2025'].mean()*100:>13.1f}% {subset['total_return_2023_2025'].median()*100:>13.1f}% {len(subset):>12}")
    
    # Regression: Consistency and returns
    print("\n[Company-level] Total Return ~ Years Active (Consistency)")
    y = df_ai['total_return_2023_2025']
    X = df_ai[['years_active']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', 'Years Active (1-3)'])
    
    # Companies consistent across all 3 years
    consistent = df_ai[df_ai['years_active'] == 3]
    inconsistent = df_ai[df_ai['years_active'] < 3]
    
    t_stat, p_val = stats.ttest_ind(
        consistent['total_return_2023_2025'].dropna(),
        inconsistent['total_return_2023_2025'].dropna()
    )
    
    print(f"\nConsistent (all 3 years): {len(consistent)} companies")
    print(f"  Avg Return: {consistent['total_return_2023_2025'].mean()*100:.1f}%")
    print(f"Inconsistent (<3 years): {len(inconsistent)} companies")  
    print(f"  Avg Return: {inconsistent['total_return_2023_2025'].mean()*100:.1f}%")
    print(f"T-test: t={t_stat:.2f}, p={p_val:.4f}")
    
    # =========================================================================
    # SECTION 4: SPOKESPERSON ANALYSIS
    # =========================================================================
    print("\n" + "="*75)
    print("4. SPOKESPERSON ANALYSIS (WHO ISSUES ANNOUNCEMENTS)")
    print("="*75)
    
    # Announcement-level: CAR by spokesperson
    print("\nImmediate Market Reaction (3-day CAR) by Spokesperson:")
    spoke_stats = ann_df.groupby('spokesperson_role').agg({
        'car_3day': ['mean', 'median', 'count', 'std']
    }).round(4)
    
    print(f"\n{'Spokesperson':<18} {'Avg CAR':>10} {'Median':>10} {'Std Dev':>10} {'Count':>8}")
    print("-"*60)
    for role in spoke_stats.index:
        if role and spoke_stats.loc[role, ('car_3day', 'count')] >= 5:
            row = spoke_stats.loc[role]
            print(f"{role:<18} {row[('car_3day', 'mean')]*100:>9.2f}% {row[('car_3day', 'median')]*100:>9.2f}% {row[('car_3day', 'std')]*100:>9.2f}% {int(row[('car_3day', 'count')]):>8}")
    
    # Company-level: CEO involvement and returns
    print("\n[Company-level] Total Return ~ % CEO Announced")
    df_spoke = df_ai[df_ai['pct_ceo_announced'].notna()].copy()
    y = df_spoke['total_return_2023_2025']
    X = df_spoke[['pct_ceo_announced']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', '% CEO Announced'])
    
    # High CEO vs Low CEO involvement
    df_spoke['high_ceo'] = df_spoke['pct_ceo_announced'] >= 0.5
    high_ceo = df_spoke[df_spoke['high_ceo']]
    low_ceo = df_spoke[~df_spoke['high_ceo']]
    
    print(f"\nHigh CEO Involvement (>=50% of announcements): {len(high_ceo)} companies")
    print(f"  Avg Return: {high_ceo['total_return_2023_2025'].mean()*100:.1f}%")
    print(f"Low CEO Involvement (<50%): {len(low_ceo)} companies")
    print(f"  Avg Return: {low_ceo['total_return_2023_2025'].mean()*100:.1f}%")
    
    # C-suite (CEO, CFO, CTO, CIO, COO) involvement
    print("\n[Company-level] Total Return ~ % C-Suite Announced")
    y = df_spoke['total_return_2023_2025']
    X = df_spoke[['pct_cxo_announced']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', '% C-Suite Announced'])
    
    # =========================================================================
    # SECTION 5: COMBINED MODEL
    # =========================================================================
    print("\n" + "="*75)
    print("5. COMBINED MODEL (All Characteristics)")
    print("="*75)
    
    # Prepare data for combined model
    df_model = df_ai.copy()
    df_model = df_model.dropna(subset=['total_return_2023_2025', 'avg_specificity_score', 
                                        'log_announcements', 'years_active', 'pct_ceo_announced'])
    
    print(f"\nSample size: {len(df_model)} companies with AI announcements")
    
    print("\n[Model A] Total Return ~ Specificity + Volume + Consistency + CEO")
    y = df_model['total_return_2023_2025']
    X = df_model[['avg_specificity_score', 'log_announcements', 'years_active', 'pct_ceo_announced']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', 'Avg Specificity', 'Log(Volume)', 'Years Active', '% CEO'])
    
    # Add controls
    df_model['log_mktcap'] = np.log(df_model['market_cap_jan_2023'].replace(0, np.nan))
    df_model['is_ai_native'] = (df_model['ai_segment'] == 'ai_native').astype(int)
    df_model = df_model.dropna(subset=['log_mktcap', 'beta_avg'])
    
    print("\n[Model B] With Controls (Market Cap, Beta, AI-Native)")
    y = df_model['total_return_2023_2025']
    X = df_model[['avg_specificity_score', 'log_announcements', 'years_active', 
                  'pct_ceo_announced', 'log_mktcap', 'beta_avg', 'is_ai_native']]
    result = simple_ols(y, X)
    print_regression(result, ['Constant', 'Avg Specificity', 'Log(Volume)', 'Years Active', 
                              '% CEO', 'Log(Mkt Cap)', 'Beta', 'AI-Native'])
    
    # =========================================================================
    # SECTION 6: FISCAL TARGETS & BUDGET DISCLOSURE
    # =========================================================================
    print("\n" + "="*75)
    print("6. FISCAL TARGETS & BUDGET DISCLOSURE")
    print("="*75)
    
    # Companies with fiscal targets
    print("\nCompanies by % of Announcements with Fiscal Targets:")
    df_ai['has_targets'] = df_ai['pct_with_fiscal_targets'] > 0
    with_targets = df_ai[df_ai['has_targets']]
    without_targets = df_ai[~df_ai['has_targets']]
    
    print(f"  With fiscal targets in at least 1 announcement: {len(with_targets)} companies")
    print(f"    Avg Return: {with_targets['total_return_2023_2025'].mean()*100:.1f}%")
    print(f"  No fiscal targets: {len(without_targets)} companies")
    print(f"    Avg Return: {without_targets['total_return_2023_2025'].mean()*100:.1f}%")
    
    # Budget disclosure
    print("\nCompanies by % of Announcements with Budget Disclosed:")
    df_ai['has_budget'] = df_ai['pct_with_budget'] > 0
    with_budget = df_ai[df_ai['has_budget']]
    without_budget = df_ai[~df_ai['has_budget']]
    
    print(f"  With budget in at least 1 announcement: {len(with_budget)} companies")
    print(f"    Avg Return: {with_budget['total_return_2023_2025'].mean()*100:.1f}%")
    print(f"  No budget disclosed: {len(without_budget)} companies")
    print(f"    Avg Return: {without_budget['total_return_2023_2025'].mean()*100:.1f}%")
    
    # =========================================================================
    # SUMMARY
    # =========================================================================
    print("\n" + "="*75)
    print("SUMMARY OF KEY FINDINGS")
    print("="*75)
    
    print("""
    SPECIFICITY:
    - Higher specificity announcements tend to have slightly better market reactions
    - Company-level: No strong statistical relationship with long-term returns
    
    VOLUME:
    - More AI announcements correlate with higher returns (positive coefficient)
    - Companies with 10+ announcements show the highest average returns
    - However, this may reflect selection bias (larger, more active companies)
    
    CONSISTENCY:
    - Companies with AI announcements in all 3 years (2023-2025) outperform
    - Sustained AI communication strategy appears beneficial
    
    SPOKESPERSON:
    - CEO involvement does NOT significantly improve market reaction or returns
    - Board and division head announcements show higher CAR than CEO
    - C-Suite involvement generally neutral on long-term performance
    
    FISCAL TARGETS & BUDGET:
    - Companies disclosing fiscal targets have LOWER average returns
    - Budget disclosure shows mixed results
    - Overly specific financial commitments may create expectations risk
    """)


if __name__ == "__main__":
    main()
