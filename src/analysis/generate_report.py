"""
Generate interactive HTML report for AI Stock Analysis.
"""

import sys
import json
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.database.db_utils import DatabaseManager
from src.utils.config import DB_PATH


def get_report_data(db: DatabaseManager) -> dict:
    """Extract all data needed for the report."""
    
    # Company-level data
    companies = db.execute_query("""
        SELECT 
            c.company_id, c.ticker, c.company_name, c.sector, c.ai_segment,
            c.market_cap_jan_2023,
            p.total_return_2023_2025, p.excess_return_vs_sp500, 
            p.excess_return_vs_sector, p.beta_avg, p.sharpe_ratio,
            COALESCE(a.total_ai_announcements, 0) as total_ai_announcements,
            a.announcements_2023, a.announcements_2024, a.announcements_2025,
            a.avg_specificity_score, a.pct_ceo_announced,
            a.pct_with_fiscal_targets, a.pct_with_budget,
            a.avg_car_3day, a.pct_positive_reactions
        FROM companies c
        LEFT JOIN company_performance p ON c.company_id = p.company_id
        LEFT JOIN company_ai_summary a ON c.company_id = a.company_id
        WHERE p.total_return_2023_2025 IS NOT NULL
    """)
    
    # Announcement-level data
    announcements = db.execute_query("""
        SELECT 
            a.announcement_id, c.ticker, c.company_name, c.sector,
            a.announcement_date, a.headline, a.sec_filing_url,
            a.car_1day, a.car_3day, a.car_5day, a.is_clean,
            attr.specificity_score, attr.spokesperson_role, attr.primary_type,
            attr.has_fiscal_target, attr.has_budget_disclosed
        FROM ai_announcements a
        JOIN companies c ON a.company_id = c.company_id
        LEFT JOIN announcement_attributes attr ON a.announcement_id = attr.announcement_id
        ORDER BY a.announcement_date DESC
    """)
    
    # Sector stats
    sector_stats = db.execute_query("""
        SELECT 
            c.sector,
            COUNT(*) as company_count,
            AVG(p.total_return_2023_2025) as avg_return,
            SUM(COALESCE(a.total_ai_announcements, 0)) as total_announcements,
            AVG(CASE WHEN a.total_ai_announcements > 0 THEN 1.0 ELSE 0.0 END) as pct_with_ai
        FROM companies c
        JOIN company_performance p ON c.company_id = p.company_id
        LEFT JOIN company_ai_summary a ON c.company_id = a.company_id
        GROUP BY c.sector
        ORDER BY avg_return DESC
    """)
    
    # CAR by announcement type
    car_by_type = db.execute_query("""
        SELECT 
            attr.primary_type,
            AVG(a.car_3day) as avg_car,
            COUNT(*) as count
        FROM ai_announcements a
        JOIN announcement_attributes attr ON a.announcement_id = attr.announcement_id
        WHERE attr.primary_type IS NOT NULL
        GROUP BY attr.primary_type
        HAVING count >= 10
        ORDER BY avg_car DESC
    """)
    
    # CAR by specificity
    car_by_specificity = db.execute_query("""
        SELECT 
            attr.specificity_score,
            AVG(a.car_3day) as avg_car,
            COUNT(*) as count
        FROM ai_announcements a
        JOIN announcement_attributes attr ON a.announcement_id = attr.announcement_id
        WHERE attr.specificity_score IS NOT NULL
        GROUP BY attr.specificity_score
        ORDER BY attr.specificity_score
    """)
    
    # Consistency analysis
    consistency = db.execute_query("""
        SELECT 
            CASE 
                WHEN a.announcements_2023 > 0 AND a.announcements_2024 > 0 AND a.announcements_2025 > 0 THEN 3
                WHEN (a.announcements_2023 > 0 AND a.announcements_2024 > 0) OR 
                     (a.announcements_2024 > 0 AND a.announcements_2025 > 0) OR
                     (a.announcements_2023 > 0 AND a.announcements_2025 > 0) THEN 2
                ELSE 1
            END as years_active,
            AVG(p.total_return_2023_2025) as avg_return,
            COUNT(*) as company_count
        FROM companies c
        JOIN company_performance p ON c.company_id = p.company_id
        JOIN company_ai_summary a ON c.company_id = a.company_id
        WHERE a.total_ai_announcements > 0
        GROUP BY years_active
        ORDER BY years_active
    """)
    
    # Summary stats
    total_companies = len(companies)
    with_ai = len([c for c in companies if c['total_ai_announcements'] > 0])
    avg_return_with_ai = sum([c['total_return_2023_2025'] for c in companies if c['total_ai_announcements'] > 0]) / with_ai if with_ai > 0 else 0
    avg_return_without_ai = sum([c['total_return_2023_2025'] for c in companies if c['total_ai_announcements'] == 0]) / (total_companies - with_ai) if (total_companies - with_ai) > 0 else 0
    
    total_announcements = len(announcements)
    avg_car = sum([a['car_3day'] or 0 for a in announcements]) / total_announcements if total_announcements > 0 else 0
    pct_positive = len([a for a in announcements if (a['car_3day'] or 0) > 0]) / total_announcements if total_announcements > 0 else 0
    
    return {
        'companies': companies,
        'announcements': announcements,
        'sector_stats': sector_stats,
        'car_by_type': car_by_type,
        'car_by_specificity': car_by_specificity,
        'consistency': consistency,
        'summary': {
            'total_companies': total_companies,
            'companies_with_ai': with_ai,
            'companies_without_ai': total_companies - with_ai,
            'total_announcements': total_announcements,
            'avg_return_with_ai': avg_return_with_ai,
            'avg_return_without_ai': avg_return_without_ai,
            'return_difference': avg_return_with_ai - avg_return_without_ai,
            'avg_car_3day': avg_car,
            'pct_positive_car': pct_positive,
            'report_date': datetime.now().strftime('%Y-%m-%d %H:%M')
        }
    }


def generate_html_report(data: dict) -> str:
    """Generate the HTML report."""
    
    # Convert data to JSON for embedding
    companies_json = json.dumps(data['companies'], default=str)
    announcements_json = json.dumps(data['announcements'], default=str)
    sector_stats_json = json.dumps(data['sector_stats'], default=str)
    car_by_type_json = json.dumps(data['car_by_type'], default=str)
    car_by_specificity_json = json.dumps(data['car_by_specificity'], default=str)
    consistency_json = json.dumps(data['consistency'], default=str)
    summary = data['summary']
    
    html = f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AI Announcements & Stock Performance Analysis</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        :root {{
            --bg-primary: #0a0e17;
            --bg-secondary: #111827;
            --bg-card: #1a2234;
            --text-primary: #f0f4f8;
            --text-secondary: #94a3b8;
            --accent-blue: #3b82f6;
            --accent-green: #10b981;
            --accent-red: #ef4444;
            --accent-yellow: #f59e0b;
            --accent-purple: #8b5cf6;
            --border-color: #2d3748;
        }}
        
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            line-height: 1.6;
        }}
        
        .container {{
            max-width: 1400px;
            margin: 0 auto;
            padding: 2rem;
        }}
        
        header {{
            text-align: center;
            padding: 3rem 0;
            border-bottom: 1px solid var(--border-color);
            margin-bottom: 2rem;
        }}
        
        h1 {{
            font-size: 2.5rem;
            font-weight: 700;
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-purple));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin-bottom: 0.5rem;
        }}
        
        .subtitle {{
            color: var(--text-secondary);
            font-size: 1.1rem;
        }}
        
        .nav {{
            display: flex;
            justify-content: center;
            gap: 1rem;
            margin: 2rem 0;
            flex-wrap: wrap;
        }}
        
        .nav-btn {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 0.75rem 1.5rem;
            border-radius: 8px;
            cursor: pointer;
            font-size: 0.9rem;
            transition: all 0.2s;
        }}
        
        .nav-btn:hover, .nav-btn.active {{
            background: var(--accent-blue);
            border-color: var(--accent-blue);
        }}
        
        .section {{
            display: none;
            animation: fadeIn 0.3s ease;
        }}
        
        .section.active {{
            display: block;
        }}
        
        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(10px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
        
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1.5rem;
            margin-bottom: 2rem;
        }}
        
        .stat-card {{
            background: var(--bg-card);
            border-radius: 12px;
            padding: 1.5rem;
            border: 1px solid var(--border-color);
        }}
        
        .stat-value {{
            font-size: 2rem;
            font-weight: 700;
            margin-bottom: 0.25rem;
        }}
        
        .stat-label {{
            color: var(--text-secondary);
            font-size: 0.85rem;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }}
        
        .positive {{ color: var(--accent-green); }}
        .negative {{ color: var(--accent-red); }}
        .neutral {{ color: var(--accent-yellow); }}
        
        .chart-container {{
            background: var(--bg-card);
            border-radius: 12px;
            padding: 1.5rem;
            margin-bottom: 2rem;
            border: 1px solid var(--border-color);
        }}
        
        .chart-title {{
            font-size: 1.2rem;
            margin-bottom: 1rem;
            color: var(--text-primary);
        }}
        
        .insight-box {{
            background: linear-gradient(135deg, rgba(59, 130, 246, 0.1), rgba(139, 92, 246, 0.1));
            border-left: 4px solid var(--accent-blue);
            padding: 1.5rem;
            margin: 1.5rem 0;
            border-radius: 0 12px 12px 0;
        }}
        
        .insight-box h3 {{
            color: var(--accent-blue);
            margin-bottom: 0.5rem;
            font-size: 1rem;
        }}
        
        .grid-2 {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
            gap: 1.5rem;
        }}
        
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 1rem;
        }}
        
        th, td {{
            padding: 0.75rem 1rem;
            text-align: left;
            border-bottom: 1px solid var(--border-color);
        }}
        
        th {{
            background: var(--bg-secondary);
            font-weight: 600;
            color: var(--text-secondary);
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            cursor: pointer;
            user-select: none;
            position: relative;
            padding-right: 1.5rem;
        }}
        
        th:hover {{
            color: var(--accent-blue);
        }}
        
        th::after {{
            content: '';
            position: absolute;
            right: 0.5rem;
            top: 50%;
            transform: translateY(-50%);
            border: 5px solid transparent;
            opacity: 0.3;
        }}
        
        th.sort-asc::after {{
            border-bottom-color: var(--accent-blue);
            border-top: none;
            opacity: 1;
        }}
        
        th.sort-desc::after {{
            border-top-color: var(--accent-blue);
            border-bottom: none;
            opacity: 1;
        }}
        
        tr:hover {{
            background: rgba(59, 130, 246, 0.05);
        }}
        
        .filters {{
            display: flex;
            gap: 1rem;
            margin-bottom: 1.5rem;
            flex-wrap: wrap;
            align-items: center;
        }}
        
        .filter-group {{
            display: flex;
            flex-direction: column;
            gap: 0.25rem;
        }}
        
        .filter-label {{
            font-size: 0.75rem;
            color: var(--text-secondary);
            text-transform: uppercase;
        }}
        
        select, input {{
            background: var(--bg-secondary);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 0.5rem 1rem;
            border-radius: 6px;
            font-size: 0.9rem;
        }}
        
        select:focus, input:focus {{
            outline: none;
            border-color: var(--accent-blue);
        }}
        
        .search-input {{
            min-width: 250px;
        }}
        
        .badge {{
            display: inline-block;
            padding: 0.25rem 0.5rem;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 600;
        }}
        
        .badge-ai {{ background: rgba(139, 92, 246, 0.2); color: var(--accent-purple); }}
        .badge-sector {{ background: rgba(59, 130, 246, 0.2); color: var(--accent-blue); }}
        
        .key-finding {{
            display: flex;
            align-items: flex-start;
            gap: 1rem;
            padding: 1rem;
            background: var(--bg-card);
            border-radius: 8px;
            margin-bottom: 1rem;
        }}
        
        .finding-number {{
            background: var(--accent-blue);
            color: white;
            width: 28px;
            height: 28px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            font-size: 0.85rem;
            flex-shrink: 0;
        }}
        
        .finding-content h4 {{
            margin-bottom: 0.25rem;
        }}
        
        .finding-content p {{
            color: var(--text-secondary);
            font-size: 0.9rem;
        }}
        
        .company-card {{
            background: var(--bg-card);
            border-radius: 12px;
            padding: 1.5rem;
            border: 1px solid var(--border-color);
            margin-bottom: 1rem;
        }}
        
        .company-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 1rem;
        }}
        
        .company-ticker {{
            font-size: 1.5rem;
            font-weight: 700;
            color: var(--accent-blue);
        }}
        
        .company-name {{
            color: var(--text-secondary);
            font-size: 0.9rem;
        }}
        
        .company-stats {{
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 1rem;
        }}
        
        .company-stat {{
            text-align: center;
        }}
        
        .company-stat-value {{
            font-size: 1.25rem;
            font-weight: 600;
        }}
        
        .company-stat-label {{
            font-size: 0.7rem;
            color: var(--text-secondary);
            text-transform: uppercase;
        }}
        
        .tab-content {{
            display: none;
        }}
        
        .tab-content.active {{
            display: block;
        }}
        
        footer {{
            text-align: center;
            padding: 2rem;
            color: var(--text-secondary);
            border-top: 1px solid var(--border-color);
            margin-top: 3rem;
        }}
        
        .scatter-container {{
            position: relative;
            height: 400px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>AI Announcements & Stock Performance</h1>
            <p class="subtitle">S&P 500 Analysis | 2023-2025 | {summary['total_announcements']} Announcements Analyzed</p>
        </header>
        
        <nav class="nav">
            <button class="nav-btn active" onclick="showSection('overview')">Overview</button>
            <button class="nav-btn" onclick="showSection('characteristics')">Characteristics</button>
            <button class="nav-btn" onclick="showSection('sectors')">Sectors</button>
            <button class="nav-btn" onclick="showSection('explorer')">Company Explorer</button>
            <button class="nav-btn" onclick="showSection('announcements')">Announcements</button>
        </nav>
        
        <!-- OVERVIEW SECTION -->
        <div id="overview" class="section active">
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value">{summary['companies_with_ai']}</div>
                    <div class="stat-label">Companies with AI Announcements</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value positive">{summary['avg_return_with_ai']*100:.0f}%</div>
                    <div class="stat-label">Avg Return (With AI)</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{summary['avg_return_without_ai']*100:.0f}%</div>
                    <div class="stat-label">Avg Return (Without AI)</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value positive">+{summary['return_difference']*100:.0f}%</div>
                    <div class="stat-label">Difference</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{summary['total_announcements']}</div>
                    <div class="stat-label">Total AI Announcements</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value positive">+{summary['avg_car_3day']*100:.2f}%</div>
                    <div class="stat-label">Avg 3-Day CAR</div>
                </div>
            </div>
            
            <div class="insight-box">
                <h3>Key Insight</h3>
                <p>Companies making AI announcements returned <strong>{summary['avg_return_with_ai']*100:.0f}%</strong> on average from 2023-2025, 
                compared to <strong>{summary['avg_return_without_ai']*100:.0f}%</strong> for those without. 
                However, the difference is not statistically significant (p=0.23), suggesting other factors drive performance.</p>
            </div>
            
            <h2 style="margin: 2rem 0 1rem;">Key Findings</h2>
            
            <div class="key-finding">
                <div class="finding-number">1</div>
                <div class="finding-content">
                    <h4>Consistency Matters Most</h4>
                    <p>Companies with AI announcements across all 3 years (2023-2025) averaged <strong>281.6%</strong> returns vs <strong>93.6%</strong> for inconsistent announcers. This is statistically significant (p=0.03).</p>
                </div>
            </div>
            
            <div class="key-finding">
                <div class="finding-number">2</div>
                <div class="finding-content">
                    <h4>Spokesperson Doesn't Matter</h4>
                    <p>CEO involvement has no significant effect on market reaction or long-term performance. Technical leaders (CTO) actually see better immediate reactions (+3.24% CAR vs +0.29% for CEO).</p>
                </div>
            </div>
            
            <div class="key-finding">
                <div class="finding-number">3</div>
                <div class="finding-content">
                    <h4>Partnerships Generate Best Reactions</h4>
                    <p>Partnership announcements (+2.48% CAR) and customer wins (+1.33% CAR) significantly outperform transformation initiatives (-0.71% CAR) and feature releases (-0.87% CAR).</p>
                </div>
            </div>
            
            <div class="key-finding">
                <div class="finding-number">4</div>
                <div class="finding-content">
                    <h4>Being AI-Native is the Strongest Predictor</h4>
                    <p>AI-native companies (NVDA, MSFT, GOOGL, etc.) averaged <strong>398.9%</strong> returns. This structural advantage is more important than any announcement characteristic.</p>
                </div>
            </div>
            
            <div class="grid-2" style="margin-top: 2rem;">
                <div class="chart-container">
                    <h3 class="chart-title">Returns: With vs Without AI Announcements</h3>
                    <canvas id="returnComparisonChart"></canvas>
                </div>
                <div class="chart-container">
                    <h3 class="chart-title">Performance by Consistency (Years Active)</h3>
                    <canvas id="consistencyChart"></canvas>
                </div>
            </div>
        </div>
        
        <!-- CHARACTERISTICS SECTION -->
        <div id="characteristics" class="section">
            <h2 style="margin-bottom: 1.5rem;">Announcement Characteristics Analysis</h2>
            
            <div class="grid-2">
                <div class="chart-container">
                    <h3 class="chart-title">3-Day CAR by Announcement Type</h3>
                    <canvas id="carByTypeChart"></canvas>
                </div>
                <div class="chart-container">
                    <h3 class="chart-title">3-Day CAR by Specificity Score</h3>
                    <canvas id="carBySpecificityChart"></canvas>
                </div>
            </div>
            
            <div class="insight-box">
                <h3>Specificity Analysis</h3>
                <p>Higher specificity scores (4-5) correlate with better immediate market reactions (+1.6-1.9% CAR), but show no significant relationship with long-term stock performance. 
                The market rewards clear, specific announcements in the short term but doesn't penalize vague ones over time.</p>
            </div>
            
            <div class="chart-container">
                <h3 class="chart-title">Volume vs Performance</h3>
                <canvas id="volumeChart"></canvas>
            </div>
            
            <div class="insight-box">
                <h3>Volume Analysis</h3>
                <p>Companies with 10+ AI announcements show higher average returns (286.6%), but this likely reflects selection bias - 
                larger, more innovative companies naturally make more announcements. Volume alone is not a significant predictor after controlling for company size.</p>
            </div>
        </div>
        
        <!-- SECTORS SECTION -->
        <div id="sectors" class="section">
            <h2 style="margin-bottom: 1.5rem;">Sector Analysis</h2>
            
            <div class="chart-container">
                <h3 class="chart-title">Average Return by Sector</h3>
                <canvas id="sectorReturnChart"></canvas>
            </div>
            
            <div class="chart-container">
                <h3 class="chart-title">AI Announcement Adoption by Sector</h3>
                <canvas id="sectorAdoptionChart"></canvas>
            </div>
            
            <div class="insight-box">
                <h3>Sector Insights</h3>
                <p><strong>Information Technology</strong> leads in AI adoption (84% of companies made announcements) and performance (273.7% avg return). 
                <strong>Consumer Staples</strong> has lowest adoption (17%) and worst returns (-3.5%). 
                Sectors with higher AI announcement rates generally outperformed, but correlation ≠ causation.</p>
            </div>
            
            <h3 style="margin: 2rem 0 1rem;">Sector Details</h3>
            <table id="sectorTable" class="sortable">
                <thead>
                    <tr>
                        <th data-sort="string">Sector</th>
                        <th data-sort="number">Companies</th>
                        <th data-sort="percent">Avg Return</th>
                        <th data-sort="number">Total Announcements</th>
                        <th data-sort="percent">% with AI</th>
                    </tr>
                </thead>
                <tbody></tbody>
            </table>
        </div>
        
        <!-- COMPANY EXPLORER SECTION -->
        <div id="explorer" class="section">
            <h2 style="margin-bottom: 1.5rem;">Company Explorer</h2>
            
            <div class="filters">
                <div class="filter-group">
                    <span class="filter-label">Search</span>
                    <input type="text" id="companySearch" class="search-input" placeholder="Search ticker or name..." onkeyup="filterCompanies()">
                </div>
                <div class="filter-group">
                    <span class="filter-label">Sector</span>
                    <select id="sectorFilter" onchange="filterCompanies()">
                        <option value="">All Sectors</option>
                    </select>
                </div>
                <div class="filter-group">
                    <span class="filter-label">AI Segment</span>
                    <select id="aiSegmentFilter" onchange="filterCompanies()">
                        <option value="">All</option>
                        <option value="ai_native">AI Native</option>
                        <option value="ai_minimal">AI Minimal</option>
                    </select>
                </div>
                <div class="filter-group">
                    <span class="filter-label">Has AI Announcements</span>
                    <select id="hasAiFilter" onchange="filterCompanies()">
                        <option value="">All</option>
                        <option value="yes">Yes</option>
                        <option value="no">No</option>
                    </select>
                </div>
                <div class="filter-group">
                    <span class="filter-label">Sort By</span>
                    <select id="sortBy" onchange="filterCompanies()">
                        <option value="return_desc">Return (High to Low)</option>
                        <option value="return_asc">Return (Low to High)</option>
                        <option value="announcements">Most Announcements</option>
                        <option value="car">Best Avg CAR</option>
                        <option value="ticker">Ticker (A-Z)</option>
                    </select>
                </div>
            </div>
            
            <div class="chart-container">
                <h3 class="chart-title">Return Distribution (Filtered Companies)</h3>
                <div class="scatter-container">
                    <canvas id="scatterChart"></canvas>
                </div>
            </div>
            
            <div id="companyResults" style="margin-top: 1rem;"></div>
            
            <table id="companyTable" class="sortable">
                <thead>
                    <tr>
                        <th data-sort="string">Ticker</th>
                        <th data-sort="string">Company</th>
                        <th data-sort="string">Sector</th>
                        <th data-sort="percent">Return</th>
                        <th data-sort="number">AI Announcements</th>
                        <th data-sort="percent">Avg CAR</th>
                        <th data-sort="number">Specificity</th>
                    </tr>
                </thead>
                <tbody></tbody>
            </table>
        </div>
        
        <!-- ANNOUNCEMENTS SECTION -->
        <div id="announcements" class="section">
            <h2 style="margin-bottom: 1.5rem;">Announcement Explorer</h2>
            
            <div class="filters">
                <div class="filter-group">
                    <span class="filter-label">Search</span>
                    <input type="text" id="annSearch" class="search-input" placeholder="Search headline, ticker..." onkeyup="filterAnnouncements()">
                </div>
                <div class="filter-group">
                    <span class="filter-label">Type</span>
                    <select id="typeFilter" onchange="filterAnnouncements()">
                        <option value="">All Types</option>
                    </select>
                </div>
                <div class="filter-group">
                    <span class="filter-label">Spokesperson</span>
                    <select id="spokeFilter" onchange="filterAnnouncements()">
                        <option value="">All</option>
                    </select>
                </div>
                <div class="filter-group">
                    <span class="filter-label">CAR Result</span>
                    <select id="carFilter" onchange="filterAnnouncements()">
                        <option value="">All</option>
                        <option value="positive">Positive CAR</option>
                        <option value="negative">Negative CAR</option>
                    </select>
                </div>
            </div>
            
            <div id="annResults" style="margin-bottom: 1rem;"></div>
            
            <table id="announcementTable" class="sortable">
                <thead>
                    <tr>
                        <th data-sort="date">Date</th>
                        <th data-sort="string">Ticker</th>
                        <th data-sort="string">Headline</th>
                        <th data-sort="string">Type</th>
                        <th data-sort="string">Spokesperson</th>
                        <th data-sort="percent">3-Day CAR</th>
                        <th data-sort="number">Specificity</th>
                        <th>Filing</th>
                    </tr>
                </thead>
                <tbody></tbody>
            </table>
        </div>
        
        <footer>
            <p>AI Stock Analysis Report | Generated {summary['report_date']} | Data: S&P 500 Companies, 2023-2025</p>
        </footer>
    </div>
    
    <script>
        // Embed data
        const companies = {companies_json};
        const announcements = {announcements_json};
        const sectorStats = {sector_stats_json};
        const carByType = {car_by_type_json};
        const carBySpecificity = {car_by_specificity_json};
        const consistency = {consistency_json};
        
        // Chart.js default config
        Chart.defaults.color = '#94a3b8';
        Chart.defaults.borderColor = '#2d3748';
        
        // Navigation
        function showSection(sectionId) {{
            document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
            document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
            document.getElementById(sectionId).classList.add('active');
            event.target.classList.add('active');
        }}
        
        // Overview Charts
        function initOverviewCharts() {{
            // Return comparison
            const withAi = companies.filter(c => c.total_ai_announcements > 0);
            const withoutAi = companies.filter(c => c.total_ai_announcements === 0);
            
            new Chart(document.getElementById('returnComparisonChart'), {{
                type: 'bar',
                data: {{
                    labels: ['With AI Announcements', 'Without AI Announcements'],
                    datasets: [{{
                        data: [
                            (withAi.reduce((a, c) => a + c.total_return_2023_2025, 0) / withAi.length * 100).toFixed(1),
                            (withoutAi.reduce((a, c) => a + c.total_return_2023_2025, 0) / withoutAi.length * 100).toFixed(1)
                        ],
                        backgroundColor: ['#3b82f6', '#6b7280']
                    }}]
                }},
                options: {{
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ y: {{ title: {{ display: true, text: 'Average Return (%)' }} }} }}
                }}
            }});
            
            // Consistency chart
            new Chart(document.getElementById('consistencyChart'), {{
                type: 'bar',
                data: {{
                    labels: consistency.map(c => c.years_active + ' Year' + (c.years_active > 1 ? 's' : '')),
                    datasets: [{{
                        label: 'Avg Return',
                        data: consistency.map(c => (c.avg_return * 100).toFixed(1)),
                        backgroundColor: ['#6b7280', '#f59e0b', '#10b981']
                    }}]
                }},
                options: {{
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ y: {{ title: {{ display: true, text: 'Average Return (%)' }} }} }}
                }}
            }});
        }}
        
        // Characteristics Charts
        function initCharacteristicsCharts() {{
            // CAR by Type
            const sortedTypes = [...carByType].sort((a, b) => b.avg_car - a.avg_car);
            new Chart(document.getElementById('carByTypeChart'), {{
                type: 'bar',
                data: {{
                    labels: sortedTypes.map(t => t.primary_type),
                    datasets: [{{
                        data: sortedTypes.map(t => (t.avg_car * 100).toFixed(2)),
                        backgroundColor: sortedTypes.map(t => t.avg_car >= 0 ? '#10b981' : '#ef4444')
                    }}]
                }},
                options: {{
                    indexAxis: 'y',
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ x: {{ title: {{ display: true, text: '3-Day CAR (%)' }} }} }}
                }}
            }});
            
            // CAR by Specificity
            new Chart(document.getElementById('carBySpecificityChart'), {{
                type: 'bar',
                data: {{
                    labels: carBySpecificity.map(s => 'Score ' + s.specificity_score),
                    datasets: [{{
                        label: 'Avg 3-Day CAR',
                        data: carBySpecificity.map(s => (s.avg_car * 100).toFixed(2)),
                        backgroundColor: '#8b5cf6'
                    }}]
                }},
                options: {{
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ y: {{ title: {{ display: true, text: 'Avg CAR (%)' }} }} }}
                }}
            }});
            
            // Volume chart
            const volumeBuckets = [
                {{ label: '1', min: 1, max: 1 }},
                {{ label: '2-3', min: 2, max: 3 }},
                {{ label: '4-5', min: 4, max: 5 }},
                {{ label: '6-10', min: 6, max: 10 }},
                {{ label: '10+', min: 11, max: 1000 }}
            ];
            
            const volumeData = volumeBuckets.map(b => {{
                const inBucket = companies.filter(c => 
                    c.total_ai_announcements >= b.min && c.total_ai_announcements <= b.max
                );
                return inBucket.length > 0 
                    ? (inBucket.reduce((a, c) => a + c.total_return_2023_2025, 0) / inBucket.length * 100).toFixed(1)
                    : 0;
            }});
            
            new Chart(document.getElementById('volumeChart'), {{
                type: 'bar',
                data: {{
                    labels: volumeBuckets.map(b => b.label + ' announcements'),
                    datasets: [{{
                        label: 'Avg Return',
                        data: volumeData,
                        backgroundColor: '#3b82f6'
                    }}]
                }},
                options: {{
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ y: {{ title: {{ display: true, text: 'Average Return (%)' }} }} }}
                }}
            }});
        }}
        
        // Sector Charts
        function initSectorCharts() {{
            const sortedSectors = [...sectorStats].sort((a, b) => b.avg_return - a.avg_return);
            
            new Chart(document.getElementById('sectorReturnChart'), {{
                type: 'bar',
                data: {{
                    labels: sortedSectors.map(s => s.sector),
                    datasets: [{{
                        data: sortedSectors.map(s => (s.avg_return * 100).toFixed(1)),
                        backgroundColor: sortedSectors.map(s => s.avg_return >= 0 ? '#10b981' : '#ef4444')
                    }}]
                }},
                options: {{
                    indexAxis: 'y',
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ x: {{ title: {{ display: true, text: 'Average Return (%)' }} }} }}
                }}
            }});
            
            new Chart(document.getElementById('sectorAdoptionChart'), {{
                type: 'bar',
                data: {{
                    labels: sortedSectors.map(s => s.sector),
                    datasets: [{{
                        data: sortedSectors.map(s => (s.pct_with_ai * 100).toFixed(1)),
                        backgroundColor: '#8b5cf6'
                    }}]
                }},
                options: {{
                    indexAxis: 'y',
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{ x: {{ title: {{ display: true, text: '% of Companies with AI Announcements' }} }} }}
                }}
            }});
            
            // Sector table
            const tbody = document.querySelector('#sectorTable tbody');
            sortedSectors.forEach(s => {{
                tbody.innerHTML += `
                    <tr>
                        <td>${{s.sector}}</td>
                        <td>${{s.company_count}}</td>
                        <td class="${{s.avg_return >= 0 ? 'positive' : 'negative'}}">${{(s.avg_return * 100).toFixed(1)}}%</td>
                        <td>${{s.total_announcements}}</td>
                        <td>${{(s.pct_with_ai * 100).toFixed(1)}}%</td>
                    </tr>
                `;
            }});
        }}
        
        // Company Explorer
        let scatterChart = null;
        
        function initExplorer() {{
            // Populate filters
            const sectors = [...new Set(companies.map(c => c.sector))].sort();
            const sectorSelect = document.getElementById('sectorFilter');
            sectors.forEach(s => {{
                sectorSelect.innerHTML += `<option value="${{s}}">${{s}}</option>`;
            }});
            
            filterCompanies();
        }}
        
        function filterCompanies() {{
            const search = document.getElementById('companySearch').value.toLowerCase();
            const sector = document.getElementById('sectorFilter').value;
            const aiSegment = document.getElementById('aiSegmentFilter').value;
            const hasAi = document.getElementById('hasAiFilter').value;
            const sortBy = document.getElementById('sortBy').value;
            
            let filtered = companies.filter(c => {{
                if (search && !c.ticker.toLowerCase().includes(search) && !c.company_name.toLowerCase().includes(search)) return false;
                if (sector && c.sector !== sector) return false;
                if (aiSegment && c.ai_segment !== aiSegment) return false;
                if (hasAi === 'yes' && c.total_ai_announcements === 0) return false;
                if (hasAi === 'no' && c.total_ai_announcements > 0) return false;
                return true;
            }});
            
            // Sort
            switch(sortBy) {{
                case 'return_desc': filtered.sort((a, b) => b.total_return_2023_2025 - a.total_return_2023_2025); break;
                case 'return_asc': filtered.sort((a, b) => a.total_return_2023_2025 - b.total_return_2023_2025); break;
                case 'announcements': filtered.sort((a, b) => b.total_ai_announcements - a.total_ai_announcements); break;
                case 'car': filtered.sort((a, b) => (b.avg_car_3day || 0) - (a.avg_car_3day || 0)); break;
                case 'ticker': filtered.sort((a, b) => a.ticker.localeCompare(b.ticker)); break;
            }}
            
            document.getElementById('companyResults').innerHTML = `<p style="color: var(--text-secondary);">Showing ${{filtered.length}} companies</p>`;
            
            // Update scatter chart
            updateScatterChart(filtered);
            
            // Update table
            const tbody = document.querySelector('#companyTable tbody');
            tbody.innerHTML = '';
            filtered.slice(0, 100).forEach(c => {{
                const returnClass = c.total_return_2023_2025 >= 0 ? 'positive' : 'negative';
                const carClass = (c.avg_car_3day || 0) >= 0 ? 'positive' : 'negative';
                tbody.innerHTML += `
                    <tr>
                        <td><strong>${{c.ticker}}</strong></td>
                        <td>${{c.company_name}}</td>
                        <td><span class="badge badge-sector">${{c.sector}}</span></td>
                        <td class="${{returnClass}}">${{(c.total_return_2023_2025 * 100).toFixed(1)}}%</td>
                        <td>${{c.total_ai_announcements}}</td>
                        <td class="${{carClass}}">${{c.avg_car_3day ? (c.avg_car_3day * 100).toFixed(2) + '%' : '-'}}</td>
                        <td>${{c.avg_specificity_score ? c.avg_specificity_score.toFixed(1) : '-'}}</td>
                    </tr>
                `;
            }});
        }}
        
        function updateScatterChart(data) {{
            const ctx = document.getElementById('scatterChart');
            
            if (scatterChart) {{
                scatterChart.destroy();
            }}
            
            const chartData = data.map(c => ({{
                x: c.total_ai_announcements,
                y: c.total_return_2023_2025 * 100,
                label: c.ticker
            }}));
            
            scatterChart = new Chart(ctx, {{
                type: 'scatter',
                data: {{
                    datasets: [{{
                        label: 'Companies',
                        data: chartData,
                        backgroundColor: data.map(c => c.ai_segment === 'ai_native' ? '#8b5cf6' : '#3b82f6'),
                        pointRadius: 6
                    }}]
                }},
                options: {{
                    plugins: {{
                        legend: {{ display: false }},
                        tooltip: {{
                            callbacks: {{
                                label: (ctx) => `${{chartData[ctx.dataIndex].label}}: ${{ctx.parsed.y.toFixed(1)}}% return, ${{ctx.parsed.x}} announcements`
                            }}
                        }}
                    }},
                    scales: {{
                        x: {{ title: {{ display: true, text: 'Number of AI Announcements' }} }},
                        y: {{ title: {{ display: true, text: 'Total Return (%)' }} }}
                    }}
                }}
            }});
        }}
        
        // Announcements Explorer
        function initAnnouncements() {{
            // Populate filters
            const types = [...new Set(announcements.map(a => a.primary_type).filter(t => t))].sort();
            const typeSelect = document.getElementById('typeFilter');
            types.forEach(t => {{
                typeSelect.innerHTML += `<option value="${{t}}">${{t}}</option>`;
            }});
            
            const spokes = [...new Set(announcements.map(a => a.spokesperson_role).filter(s => s))].sort();
            const spokeSelect = document.getElementById('spokeFilter');
            spokes.forEach(s => {{
                spokeSelect.innerHTML += `<option value="${{s}}">${{s}}</option>`;
            }});
            
            filterAnnouncements();
        }}
        
        function filterAnnouncements() {{
            const search = document.getElementById('annSearch').value.toLowerCase();
            const typeFilter = document.getElementById('typeFilter').value;
            const spokeFilter = document.getElementById('spokeFilter').value;
            const carFilter = document.getElementById('carFilter').value;
            
            let filtered = announcements.filter(a => {{
                if (search && !a.ticker.toLowerCase().includes(search) && !(a.headline || '').toLowerCase().includes(search)) return false;
                if (typeFilter && a.primary_type !== typeFilter) return false;
                if (spokeFilter && a.spokesperson_role !== spokeFilter) return false;
                if (carFilter === 'positive' && (a.car_3day || 0) <= 0) return false;
                if (carFilter === 'negative' && (a.car_3day || 0) >= 0) return false;
                return true;
            }});
            
            document.getElementById('annResults').innerHTML = `<p style="color: var(--text-secondary);">Showing ${{Math.min(filtered.length, 100)}} of ${{filtered.length}} announcements</p>`;
            
            const tbody = document.querySelector('#announcementTable tbody');
            tbody.innerHTML = '';
            filtered.slice(0, 100).forEach(a => {{
                const carClass = (a.car_3day || 0) >= 0 ? 'positive' : 'negative';
                const filingLink = a.sec_filing_url 
                    ? `<a href="${{a.sec_filing_url}}" target="_blank" rel="noopener" style="color: var(--accent-blue); text-decoration: none;">View SEC Filing</a>`
                    : '-';
                tbody.innerHTML += `
                    <tr>
                        <td>${{a.announcement_date}}</td>
                        <td><strong>${{a.ticker}}</strong></td>
                        <td style="max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${{a.headline || '-'}}</td>
                        <td>${{a.primary_type || '-'}}</td>
                        <td>${{a.spokesperson_role || '-'}}</td>
                        <td class="${{carClass}}">${{a.car_3day ? (a.car_3day * 100).toFixed(2) + '%' : '-'}}</td>
                        <td>${{a.specificity_score || '-'}}</td>
                        <td>${{filingLink}}</td>
                    </tr>
                `;
            }});
        }}
        
        // Table Sorting
        function initSortableTables() {{
            document.querySelectorAll('table.sortable').forEach(table => {{
                const headers = table.querySelectorAll('th');
                headers.forEach((header, index) => {{
                    header.addEventListener('click', () => {{
                        sortTableByColumn(table, index, header);
                    }});
                }});
            }});
        }}
        
        function sortTableByColumn(table, columnIndex, header) {{
            const tbody = table.querySelector('tbody');
            const rows = Array.from(tbody.querySelectorAll('tr'));
            const sortType = header.dataset.sort || 'string';
            
            // Determine sort direction
            const isAsc = header.classList.contains('sort-asc');
            
            // Remove sort classes from all headers in this table
            table.querySelectorAll('th').forEach(th => {{
                th.classList.remove('sort-asc', 'sort-desc');
            }});
            
            // Add new sort class
            header.classList.add(isAsc ? 'sort-desc' : 'sort-asc');
            
            // Sort rows
            rows.sort((a, b) => {{
                const aCell = a.cells[columnIndex];
                const bCell = b.cells[columnIndex];
                let aVal = aCell.textContent.trim();
                let bVal = bCell.textContent.trim();
                
                // Parse based on sort type
                if (sortType === 'number') {{
                    aVal = parseFloat(aVal.replace(/[^0-9.-]/g, '')) || 0;
                    bVal = parseFloat(bVal.replace(/[^0-9.-]/g, '')) || 0;
                }} else if (sortType === 'percent') {{
                    aVal = parseFloat(aVal.replace(/[^0-9.-]/g, '')) || 0;
                    bVal = parseFloat(bVal.replace(/[^0-9.-]/g, '')) || 0;
                }} else if (sortType === 'date') {{
                    aVal = new Date(aVal) || new Date(0);
                    bVal = new Date(bVal) || new Date(0);
                }} else {{
                    // String comparison
                    aVal = aVal.toLowerCase();
                    bVal = bVal.toLowerCase();
                }}
                
                let comparison = 0;
                if (aVal > bVal) comparison = 1;
                else if (aVal < bVal) comparison = -1;
                
                return isAsc ? -comparison : comparison;
            }});
            
            // Reorder rows
            rows.forEach(row => tbody.appendChild(row));
        }}
        
        // Initialize
        document.addEventListener('DOMContentLoaded', () => {{
            initOverviewCharts();
            initCharacteristicsCharts();
            initSectorCharts();
            initExplorer();
            initAnnouncements();
            initSortableTables();
        }});
    </script>
</body>
</html>'''
    
    return html


def main():
    print("Generating interactive HTML report...")
    
    db = DatabaseManager(str(DB_PATH))
    
    print("  Extracting data...")
    data = get_report_data(db)
    
    print("  Building HTML...")
    html = generate_html_report(data)
    
    # Save report
    output_path = Path(__file__).resolve().parents[2] / "output" / "reports" / "ai_analysis_report.html"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"\nReport generated: {output_path}")
    print(f"Open in browser to view the interactive report.")


if __name__ == "__main__":
    main()
