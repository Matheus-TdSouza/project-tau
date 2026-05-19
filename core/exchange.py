# core/exchange.py
"""
Market access layer.

Supports three modes without changing bot code:
    - paper   : reads real Binance prices, executes on MockExchange (database)
    - testnet : connects to testnet.binance.vision via ccxt
    - live    : connects to real Binance via ccxt
"""

import os
import requests
import ccxt
from dotenv import load_dotenv

load_dotenv()

SYMBOL_MAP = {
    'solana': 'SOLUSDT',
    'bitcoin': 'BTCUSDT',
    'ethereum': 'ETHUSDT',
}

TRADE_MODE = os.getenv('TRADE_MODE', 'paper')   # paper | testnet | live


# ── Public Binance access (no authentication) ───────────────────────────────

def get_ohlc_public(coin: str, interval: str = '5m', limit: int = 1):
    """
    Fetch OHLCV candles directly from Binance public API.
    Used in paper mode (no API key required).
    Returns a list of tuples (open, high, low, close, volume).
    """
    symbol = SYMBOL_MAP.get(coin, 'SOLUSDT')
    url = (
        f"https://api.binance.com/api/v3/klines"
        f"?symbol={symbol}&interval={interval}&limit={limit}"
    )
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    candles = response.json()
    return [
        (float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
        for c in candles
    ]


def get_current_price(coin: str) -> float:
    """Return the close price of the latest candle."""
    candles = get_ohlc_public(coin, interval='1m', limit=1)
    return candles[-1][3]   # close


# ── ccxt client (testnet or live) ───────────────────────────────────────────

def build_ccxt_client():
    """
    Build a ccxt client according to TRADE_MODE.
    Returns None in paper mode (not required).
    """
    if TRADE_MODE == 'paper':
        return None

    api_key = os.getenv('BINANCE_API_KEY', '')
    secret  = os.getenv('BINANCE_SECRET', '')

    client = ccxt.binance({
        'apiKey': api_key,
        'secret': secret,
        'enableRateLimit': True,
        'options': {'defaultType': 'spot'},
    })

    if TRADE_MODE == 'testnet':
        client.set_sandbox_mode(True)   # points to testnet.binance.vision

    return client


def fetch_ohlcv_ccxt(client, coin: str, timeframe: str = '5m', limit: int = 50):
    """
    Fetch candles through ccxt (testnet or live).
    Returns a list of (open, high, low, close, volume).
    """
    symbol = SYMBOL_MAP.get(coin, 'SOL/USDT').replace('USDT', '/USDT')
    raw = client.fetch_ohlcv(symbol, timeframe, limit=limit)
    return [(c[1], c[2], c[3], c[4], c[5]) for c in raw]


def place_order_ccxt(client, coin: str, side: str, amount: float):
    """
    Send market order through ccxt (testnet or live).
    side: 'buy' | 'sell'
    """
    symbol = SYMBOL_MAP.get(coin, 'SOL/USDT').replace('USDT', '/USDT')
    return client.create_market_order(symbol, side, amount)
