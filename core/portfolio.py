# core/portfolio.py
"""
Paper trading portfolio - compatible with project-tau schema.
Adds: explicit fee, simulated slippage, indicator logging.
"""

import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

FEE_PCT      = 0.001    # 0.1%  - same as Binance Spot
SLIPPAGE_PCT = 0.0005   # 0.05% - simulated market impact


def _connect():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        database=os.getenv('DB_NAME', 'crypto_bot'),
    )


# ── Read operations ─────────────────────────────────────────────────────────

def get_balance(coin: str) -> tuple:
    """Return (usd_balance: float, quantity: float)."""
    conn = _connect()
    cur  = conn.cursor()
    cur.execute("SELECT usd_balance, quantity FROM portfolio WHERE coin = %s", (coin,))
    row = cur.fetchone()
    conn.close()
    if row:
        return float(row[0]), float(row[1])
    return 1000.0, 0.0   # default when portfolio row does not exist yet


def get_entry_price(coin: str):
    """Return persisted avg_entry_price (float or None)."""
    conn = _connect()
    cur  = conn.cursor()
    cur.execute("SELECT avg_entry_price FROM portfolio WHERE coin = %s", (coin,))
    row = cur.fetchone()
    conn.close()
    if row and row[0] is not None:
        return float(row[0])
    return None


def set_entry_price(coin: str, price):
    """Persist avg_entry_price (pass None to clear)."""
    conn = _connect()
    cur  = conn.cursor()
    cur.execute("UPDATE portfolio SET avg_entry_price = %s WHERE coin = %s", (price, coin))
    conn.commit()
    conn.close()


def load_historical(coin: str, limit: int = 50) -> tuple:
    """Return (opens, highs, lows, closes, volumes) in chronological order."""
    conn = _connect()
    cur  = conn.cursor()
    cur.execute(
        "SELECT open_usd, high_usd, low_usd, close_usd, volume "
        "FROM historical_prices WHERE coin = %s ORDER BY date DESC LIMIT %s",
        (coin, limit)
    )
    rows = cur.fetchall()[::-1]
    conn.close()
    if not rows:
        return [], [], [], [], []
    cols = list(zip(*rows))
    return (
        [float(x) if x else 0.0 for x in cols[0]],
        [float(x) if x else 0.0 for x in cols[1]],
        [float(x) if x else 0.0 for x in cols[2]],
        [float(x) if x else 0.0 for x in cols[3]],
        [float(x) if x else 0.0 for x in cols[4]],
    )


# ── Write operations ────────────────────────────────────────────────────────

def store_ohlc(coin: str, o, h, l, c, v):
    conn = _connect()
    cur  = conn.cursor()
    cur.execute(
        "INSERT INTO historical_prices (coin, open_usd, high_usd, low_usd, close_usd, volume) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (coin, o, h, l, c, v)
    )
    conn.commit()
    conn.close()


def store_indicator_log(coin: str, price, ind: dict, signal: str):
    conn = _connect()
    cur  = conn.cursor()
    cur.execute(
        "INSERT INTO indicator_log "
        "(`coin`, `price`, `rsi`, `adx`, `macd_line`, `macd_signal`, `short_ma`, `long_ma`, `signal`) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            coin, price,
            ind.get('rsi'), ind.get('adx'),
            ind.get('macd_cur'), ind.get('sig_cur'),
            ind.get('short_ma_cur'), ind.get('long_ma_cur'),
            signal,
        )
    )
    conn.commit()
    conn.close()


def execute_trade(coin: str, side: str, quantity: float,
                  price: float, reason: str = '') -> dict:
    """
    Execute BUY or SELL in the virtual wallet with fee and slippage.
    Returns a dict with execution details or raises Exception.
    """
    # Apply slippage: buy pays more, sell receives less
    if side == 'BUY':
        exec_price = price * (1 + SLIPPAGE_PCT)
    else:
        exec_price = price * (1 - SLIPPAGE_PCT)

    cost_gross  = quantity * exec_price
    fee_usd     = cost_gross * FEE_PCT
    slippage_usd = abs(price - exec_price) * quantity

    usd_balance, current_qty = get_balance(coin)

    if side == 'BUY':
        total_cost = cost_gross + fee_usd
        if total_cost > usd_balance:
            raise ValueError(f"Insufficient balance: ${usd_balance:.2f} < ${total_cost:.2f}")
        new_balance = usd_balance - total_cost
        new_qty     = current_qty + quantity
    else:
        if quantity > current_qty:
            raise ValueError(f"Insufficient quantity: {current_qty:.8f} < {quantity:.8f}")
        proceeds    = cost_gross - fee_usd
        new_balance = usd_balance + proceeds
        new_qty     = current_qty - quantity

    conn = _connect()
    cur  = conn.cursor()

    # Update portfolio
    cur.execute(
        "INSERT INTO portfolio (coin, quantity, usd_balance) VALUES (%s,%s,%s) "
        "ON DUPLICATE KEY UPDATE quantity=%s, usd_balance=%s",
        (coin, new_qty, new_balance, new_qty, new_balance)
    )

    # Record transaction
    cur.execute(
        "INSERT INTO transactions "
        "(`type`, coin, quantity, usd_price, fee_usd, slippage_usd, balance_after, signal_reason) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (side, coin, quantity, exec_price, fee_usd, slippage_usd, new_balance, reason)
    )
    conn.commit()
    conn.close()

    return {
        'side': side, 'quantity': quantity, 'exec_price': exec_price,
        'fee_usd': fee_usd, 'new_balance': new_balance, 'new_qty': new_qty,
    }
