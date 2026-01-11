# AI Stock Analysis

Analyzing the correlation between AI announcement characteristics and S&P 500 stock performance (2023-2025).

## Overview

This tool examines how companies' AI-related announcements (8-K filings and press releases) correlate with their stock market performance. It uses a hybrid analytical approach:

1. **Announcement-Level Analysis**: Measures immediate market reaction (CAR) to each AI announcement
2. **Company-Level Analysis**: Correlates aggregated announcement characteristics with long-term stock performance

## Project Structure

```
ai-stock-analysis/
├── data/
│   ├── raw/                  # Downloaded data (8-Ks, prices)
│   ├── processed/            # Cleaned, parsed data
│   └── database.db           # SQLite database
├── src/
│   ├── data_collection/      # Data fetching scripts
│   ├── extraction/           # LLM extraction pipeline
│   ├── calculations/         # Returns, CAR, aggregations
│   ├── analysis/             # Regressions, visualizations
│   ├── database/             # Schema and DB utilities
│   └── utils/                # Configuration, helpers
├── notebooks/                # Jupyter notebooks
├── output/                   # Results and charts
├── requirements.txt          # Python dependencies
└── setup_database.py         # Database initialization
```

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API Keys

Copy `.env.example` to `.env` and add your API keys:

```bash
cp .env.example .env
```

Required:
- **ANTHROPIC_API_KEY**: For LLM extraction (Claude)

Optional:
- **FRED_API_KEY**: For risk-free rate data

### 3. Initialize Database

```bash
python setup_database.py
```

## Build Steps

| Step | Script | Description |
|------|--------|-------------|
| 1 | `setup_database.py` | Initialize SQLite database |
| 2 | `src/data_collection/fetch_sp500.py` | Fetch S&P 500 company list |
| 3 | `src/data_collection/fetch_prices.py` | Fetch stock prices |
| 4 | `src/data_collection/fetch_market_data.py` | Fetch market/sector data |
| 5 | `src/data_collection/fetch_fundamentals.py` | Fetch company fundamentals |
| 6 | `src/data_collection/fetch_8k.py` | Download 8-K filings |
| 7 | `src/extraction/screen_filings.py` | LLM screening (Haiku) |
| 8 | `src/extraction/extract_attributes.py` | LLM extraction (Sonnet) |
| 9 | `src/calculations/betas.py` | Calculate rolling betas |
| 10 | `src/calculations/car.py` | Calculate abnormal returns |
| 11 | `src/calculations/contamination.py` | Flag contaminated events |
| 12 | `src/calculations/returns.py` | Calculate company performance |
| 13 | `src/calculations/aggregation.py` | Aggregate AI summaries |
| 14 | `src/analysis/regressions.py` | Run statistical analysis |

## Key Concepts

### AI Segments
- **AI-Native**: Companies whose core business is AI (NVDA, MSFT, GOOGL, etc.)
- **AI-Adopter**: Companies with AI announcements but not AI-core
- **AI-Minimal**: Companies with no significant AI announcements

### Announcement Characteristics
- Type (product launch, partnership, acquisition, transformation, etc.)
- Specificity score (1-5)
- Financial targets disclosed
- Technology details (LLM, computer vision, etc.)
- Build vs. buy strategy

### Event Windows
- CAR[-1,+1]: 3-day window
- CAR[-1,+3]: 5-day window
- CAR[-1,+5]: 7-day window

## Data Sources

- **Stock Prices**: Yahoo Finance
- **8-K Filings**: SEC EDGAR
- **Risk-Free Rate**: FRED
- **LLM Extraction**: Anthropic Claude (Haiku + Sonnet)

## Analysis Outputs

### Announcement-Level Questions
1. Do specific fiscal targets get better market reactions?
2. Does CEO involvement improve reactions?
3. Do product launches outperform partnerships?
4. Does disclosed budget predict reaction magnitude?

### Company-Level Questions
5. Do more AI announcements correlate with outperformance?
6. Do early movers outperform late movers?
7. Do positive announcement reactions predict long-term success?
8. Does announcement specificity correlate with returns?

## License

Research use only.

## Documentation

See `AI-Stock-Analysis-SRS.md` for complete Software Requirements Specification.
