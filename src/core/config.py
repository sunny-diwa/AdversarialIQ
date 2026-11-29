"""
Global Configuration & Environment Settings for S&P 500 AI Trader Terminal
"""

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# Logging setup
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("SP500Trader")

# Directory Paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
SP500_FILE = DATA_DIR / "sp500.json"
PORTFOLIO_FILE = DATA_DIR / "portfolio.json"
DB_FILE = DATA_DIR / "adversarial_memory.db"

# Ensure data directory exists
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Load local .env configuration automatically
try:
    from dotenv import load_dotenv
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=True)
except Exception:
    pass

# Server Network Configuration
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
ENV = os.environ.get("ENV", "development")
IS_DEV = ENV.lower() == "development"

# SEC EDGAR Identity (User-Agent header required by SEC fair access policy)
SEC_EDGAR_IDENTITY = os.environ.get("SEC_EDGAR_IDENTITY", "AdversarialIQ diwasunnyhack519@gmail.com")

# 1. Alpaca US Paper Trading API
ALPACA_ENABLED = os.environ.get("ALPACA_ENABLED", "true").strip().lower() not in ("false", "0", "no", "off")
ALPACA_API_KEY = os.environ.get("ALPACA_API_KEY", "").strip()
ALPACA_SECRET_KEY = os.environ.get("ALPACA_SECRET_KEY", "").strip()
ALPACA_BASE_URL = os.environ.get("ALPACA_BASE_URL", "https://paper-api.alpaca.markets").strip().rstrip("/")

# 2. AI Model Provider Credentials
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MISTRAL_API_KEY = os.environ.get("MISTRAL_API_KEY", "").strip()
NVIDIA_API_KEY = os.environ.get("NVIDIA_API_KEY", "").strip()
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").strip()
CLOUDFLARE_ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "ddfb0276dee45a708e3d018d8c6b9843").strip()
CLOUDFLARE_API_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", os.environ.get("CLOUDFLARE_API_KEY", "")).strip()

# 3. External Data Layer API Keys
FRED_API_KEY = os.environ.get("FRED_API_KEY", "").strip()
FINNHUB_API_KEY = os.environ.get("FINNHUB_API_KEY", "").strip()

# Environment Credentials Manifest Generator (Boolean presence only, no secrets exposed)
ENV_STATUS_FILE = DATA_DIR / "env_status.json"

def sync_env_status() -> Dict[str, bool]:
    """Generates an audit status map indicating which environment variables are present."""
    status_map = {
        "GROQ_API_KEY": bool(GROQ_API_KEY),
        "GEMINI_API_KEY": bool(GEMINI_API_KEY),
        "MISTRAL_API_KEY": bool(MISTRAL_API_KEY),
        "NVIDIA_API_KEY": bool(NVIDIA_API_KEY),
        "CLOUDFLARE_API_TOKEN": bool(CLOUDFLARE_API_TOKEN),
        "CLOUDFLARE_ACCOUNT_ID": bool(CLOUDFLARE_ACCOUNT_ID),
        "ALPACA_API_KEY": bool(ALPACA_API_KEY),
        "ALPACA_SECRET_KEY": bool(ALPACA_SECRET_KEY),
        "FINNHUB_API_KEY": bool(FINNHUB_API_KEY),
        "FRED_API_KEY": bool(FRED_API_KEY),
    }
    try:
        with open(ENV_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(status_map, f, indent=2)
    except Exception as e:
        logger.warning(f"Failed to write env_status.json: {e}")
    return status_map

# Automatically sync status on module load
sync_env_status()

# Load S&P 500 Master Catalog
SP500_STOCKS: List[dict] = []
if SP500_FILE.exists():
    try:
        with open(SP500_FILE, "r", encoding="utf-8") as f:
            SP500_STOCKS = json.load(f)
        logger.info(f"Loaded {len(SP500_STOCKS)} S&P 500 stocks from catalog.")
    except Exception as e:
        logger.error(f"Error loading S&P 500 file: {e}")

SP500_MAP = {s["symbol"]: s for s in SP500_STOCKS}

# High-Liquidity Preset Universe for live scanner
SCANNER_PRESET_STOCKS = [
    "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "BRK-B",
    "JPM", "V", "UNH", "XOM", "JNJ", "WMT", "PG", "MA", "LLY", "HD",
    "CVX", "MRK", "ABBV", "COST", "KO", "PEP", "AVGO", "BAC", "AMD",
    "TMO", "CSCO", "ADBE", "ORCL", "NFLX", "CRM", "INTC", "QCOM", "WFC"
]

# In-Memory Cache System
CACHE: Dict[str, dict] = {}
CACHE_TTL = {
    "quote": 2,           # 2 seconds
    "history": 15,        # 15 seconds
    "company": 60,        # 1 minute
    "sec_filings": 300,   # 5 minutes
    "insider": 300,       # 5 minutes
    "news": 60,           # 1 minute
    "macro": 120,         # 2 minutes
    "scanner": 20,        # 20 seconds
    "benchmarks": 3,      # 3 seconds
    "calendar": 600,      # 10 minutes
}

def get_cached(key: str, ttl_seconds: int) -> Optional[Any]:
    entry = CACHE.get(key)
    if not entry:
        return None
    if time.time() - entry["timestamp"] > ttl_seconds:
        del CACHE[key]
        return None
    return entry["data"]

def set_cached(key: str, data: Any):
    CACHE[key] = {
        "timestamp": time.time(),
        "data": data
    }
