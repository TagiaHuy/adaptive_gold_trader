# Adaptive Gold Trader

Automated XAU/USD trading system for MetaTrader 5.

**Version:** 1.0  
**Platform:** MetaTrader 5  
**Instrument:** XAU/USD  
**Language:** Python 3.12+  
**Initial mode:** DEMO ONLY

## Getting Started

### 1. Prerequisites

- Python 3.12 or higher
- MetaTrader 5 terminal (DEMO account)
- A supported operating system (Linux, Windows, macOS)

### 2. Create and activate a virtual environment

```bash
# Clone / enter the project directory
cd adaptive_gold_trader

# Create a virtual environment using Python 3.12
python3.12 -m venv .venv

# Activate the virtual environment
# Linux / macOS:
source .venv/bin/activate

# Windows (PowerShell):
.venv\Scripts\Activate.ps1

# Windows (cmd):
.venv\Scripts\activate.bat
```

Verify the Python version:

```bash
python --version
# Expected: Python 3.12.x
```

### 3. Install dependencies

```bash
# Upgrade pip, setuptools, wheel
pip install --upgrade pip setuptools wheel

# Install the package with all optional extras (mt5, test, lint, type)
pip install -e ".[mt5,test,lint,type]"

# Or install only the core runtime dependencies
pip install -e ".[mt5]"
```

### 4. Configure environment variables

```bash
# Copy the example environment file
cp .env.example .env

# Edit .env with your own values (MT5 demo credentials, database URL, etc.)
nano .env   # or your preferred editor
```

**Never commit `.env` to version control.** It is listed in `.gitignore`.

### 5. Initialize the database

```bash
# Run database migrations (Alembic)
alembic upgrade head
```

### 6. Run the system (DEMO mode)

```bash
python -m app.core.main
```

### 7. Run tests

```bash
# All tests
pytest

# Unit tests only
pytest -m unit

# Integration tests only
pytest -m integration

# Safety tests only
pytest -m safety

# With coverage report
pytest --cov=app --cov-report=term-missing
```

### 8. Linting and formatting

```bash
# Check for lint issues
ruff check app/ tests/

# Auto-fix fixable lint issues
ruff check --fix app/ tests/

# Format code
ruff format app/ tests/
```

### 9. Type checking

```bash
mypy app/
```

## Project Structure

```
adaptive_gold_trader/
├── app/
│   ├── core/           # Core application, logging, exceptions, configuration
│   ├── broker/         # MT5 broker integration
│   ├── market/         # Market data pipeline (ticks, candles, timeframes)
│   ├── analysis/       # Technical indicators, trend, volatility, structure, regime
│   ├── strategies/     # Four trading strategies + base classes
│   ├── adaptive/       # Adaptive strategy selection & weighting
│   ├── filters/        # Trading filters (spread, session, news, volatility)
│   ├── risk/           # Risk management (position sizing, stops, exposure, margin, circuit breaker)
│   ├── execution/      # Order building, execution engine, position manager, reconciler
│   ├── backtesting/    # Historical backtesting engine
│   ├── storage/        # Database models and persistence
│   ├── monitoring/     # Health monitoring and alerts
│   └── api/            # FastAPI routes and schemas
├── config/             # Configuration files
├── dashboard/          # Frontend dashboard
├── scripts/            # Utility scripts
├── tests/              # Test suite
├── pyproject.toml      # Project configuration and dependencies
├── .python-version     # Python version pin (3.12)
├── .env.example        # Example environment variables
├── .gitignore          # Git ignore patterns
└── README.md           # This file
```

## Risk Warning

This system is for **DEMO only**. Do not use with real funds without adequate independent evidence of profitability. Passing software tests does not establish a durable trading edge. Live trading is disabled by default.