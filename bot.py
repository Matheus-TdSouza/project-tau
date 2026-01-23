# bot.py
import requests
import mysql.connector
from dotenv import load_dotenv
import os
import schedule
import time
import statistics  # For calculating averages
import numpy as np

load_dotenv()

COIN = 'solana'
SYMBOL_MAP = {'solana': 'SOLUSDT'}
INTERVAL = 300  # 5 minutes in seconds (change to 3600 for 1 hour)
RISK_PCT = 0.01  # 1% risk per trade
SHORT_MA = 3  # Periods for short MA
LONG_MA = 12  # Periods for long MA
RSI_PERIOD = 14  # Standard RSI period
RSI_BUY_THRESHOLD = 30  # RSI < 30 for buy (oversold)
RSI_SELL_THRESHOLD = 70  # RSI > 70 for sell (overbought)
ADX_PERIOD = 14  # Standard ADX period
ADX_THRESHOLD = 30  # ADX > 30 indicates strong trend
MACD_FAST = 12  # Fast period for MACD
MACD_SLOW = 26  # Slow period for MACD
MACD_SIGNAL = 9  # Period for signal line
STOP_LOSS_PCT = -0.02  # -2% for stop-loss
TAKE_PROFIT_PCT = 0.05  # +5% for take-profit
MAX_EXPOSURE_PCT = 0.10  # Maxiumum of 10% USD balance on position
entry_price = None  # Entry price for stop/take (global, initial None)

def connect_db():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME')
    )

def get_ohlc_crypto(coin):
    symbol = SYMBOL_MAP.get(coin, 'SOLUSDT')
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval=5m&limit=1"
    response = requests.get(url)
    if response.status_code == 200:
        data = response.json()[0]
        return float(data[1]), float(data[2]), float(data[3]), float(data[4]), float(data[5])  # open, high, low, close, volume
    else:
        raise Exception("Error fetching OHLC")

def store_ohlc(coin, o, h, l, c, v):
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO historical_prices (coin, open_usd, high_usd, low_usd, close_usd, volume) VALUES (%s, %s, %s, %s, %s, %s)", (coin, o, h, l, c, v))
    conn.commit()
    conn.close()

def load_historical(coin, limit=max(LONG_MA, RSI_PERIOD, ADX_PERIOD, MACD_SLOW + MACD_SIGNAL) + 1):
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("SELECT open_usd, high_usd, low_usd, close_usd, volume FROM historical_prices WHERE coin = %s ORDER BY date DESC LIMIT %s", (coin, limit))
    rows = cursor.fetchall()[::-1]  # Chronological order
    conn.close()
    if not rows:
        return [], [], [], [], []
    opens, highs, lows, closes, volumes = zip(*rows)
    # Convert Decimal to float for compatibility with numpy and calculations
    opens = [float(o) if o is not None else 0.0 for o in opens]
    highs = [float(h) if h is not None else 0.0 for h in highs]
    lows = [float(l) if l is not None else 0.0 for l in lows]
    closes = [float(c) if c is not None else 0.0 for c in closes]
    volumes = [float(v) if v is not None else 0.0 for v in volumes]
    return opens, highs, lows, closes, volumes

def calculate_ma(prices, periods):
    if len(prices) < periods:
        return None
    return statistics.mean(prices[-periods:])

def calculate_rsi(closes, period=RSI_PERIOD):
    if len(closes) < period + 1:
        return None
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])
    if avg_loss == 0:
        return 100  # Avoid division by zero
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0:
            rs = float('inf')
        else:
            rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
    return rsi  # Returns the last RSI

def calculate_adx(highs, lows, closes, period=ADX_PERIOD):
    if len(highs) < period + 1:
        return None
    tr = []
    plus_dm = []
    minus_dm = []
    for i in range(1, len(highs)):
        tr_high = highs[i] - highs[i-1]
        tr_low = lows[i-1] - lows[i]
        prev_close = closes[i-1]
        tr.append(max(highs[i] - lows[i], abs(highs[i] - prev_close), abs(lows[i] - prev_close)))
        plus_dm_val = max(tr_high, 0) if tr_high > tr_low else 0
        minus_dm_val = max(tr_low, 0) if tr_low > tr_high else 0
        plus_dm.append(plus_dm_val)
        minus_dm.append(minus_dm_val)
    # Smooth with Wilder EMA
    atr = sum(tr[:period]) / period
    plus_di_smooth = sum(plus_dm[:period]) / period
    minus_di_smooth = sum(minus_dm[:period]) / period
    plus_di = 100 * (plus_di_smooth / atr) if atr != 0 else 0
    minus_di = 100 * (minus_di_smooth / atr) if atr != 0 else 0
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di) if (plus_di + minus_di) != 0 else 0
    adx = dx
    for i in range(period, len(tr)):
        atr = (atr * (period - 1) + tr[i]) / period
        plus_di_smooth = (plus_di_smooth * (period - 1) + plus_dm[i]) / period
        minus_di_smooth = (minus_di_smooth * (period - 1) + minus_dm[i]) / period
        plus_di = 100 * (plus_di_smooth / atr) if atr != 0 else 0
        minus_di = 100 * (minus_di_smooth / atr) if atr != 0 else 0
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di) if (plus_di + minus_di) != 0 else 0
        adx = (adx * (period - 1) + dx) / period
    return adx  # Last ADX

def calculate_macd(closes, fast=MACD_FAST, slow=MACD_SLOW, signal=MACD_SIGNAL):
    if len(closes) < slow + signal - 1:
        return None, None, None
    closes = np.array(closes)
    ema_fast = pd_ema(closes, fast)
    ema_slow = pd_ema(closes, slow)
    macd_line = ema_fast - ema_slow
    macd_signal_array = pd_ema(macd_line, signal)
    macd_line_last = macd_line[-1]
    macd_signal_last = macd_signal_array[-1]
    macd_histogram = macd_line_last - macd_signal_last
    return macd_line_last, macd_signal_last, macd_histogram  # Last values

def pd_ema(series, period):  # Helper function for EMA using numpy (returns full array)
    alpha = 2 / (period + 1)
    ema = np.zeros_like(series)
    ema[0] = series[0]
    for i in range(1, len(series)):
        ema[i] = alpha * series[i] + (1 - alpha) * ema[i-1]
    return ema  # Returns the entire array

def update_portfolio(coin, quantity, price, type):
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("SELECT usd_balance, quantity FROM portfolio WHERE coin = %s", (coin,))
    result = cursor.fetchone()
    usd_balance = float(result[0]) if result else 50.00  # Convert to float
    current_qty = float(result[1]) if result else 0.0  # Convert to float
    
    if type == 'BUY':
        cost = quantity * price
        if cost > usd_balance:
            raise Exception("Insufficient balance")
        new_balance = usd_balance - cost
        new_qty = current_qty + quantity
    elif type == 'SELL':
        if quantity > current_qty:
            raise Exception("Insufficient quantity")
        gain = quantity * price
        new_balance = usd_balance + gain
        new_qty = current_qty - quantity
    
    cursor.execute("""
        INSERT INTO portfolio (coin, quantity, usd_balance) 
        VALUES (%s, %s, %s) 
        ON DUPLICATE KEY UPDATE quantity = %s, usd_balance = %s
    """, (coin, new_qty, new_balance, new_qty, new_balance))
    
    cursor.execute("""
        INSERT INTO transactions (type, coin, quantity, usd_price, balance_after) 
        VALUES (%s, %s, %s, %s, %s)
    """, (type, coin, quantity, price, new_balance))
    
    conn.commit()
    conn.close()

def check_price():
    global entry_price
    try:
        o, h, l, current_price, v = get_ohlc_crypto(COIN)
        print(f"Current price of {COIN.upper()}: ${current_price}")
        store_ohlc(COIN, o, h, l, current_price, v)
        
        # Load historical
        opens, highs, lows, closes, volumes = load_historical(COIN)
        if len(closes) < max(LONG_MA, RSI_PERIOD, ADX_PERIOD, MACD_SLOW + MACD_SIGNAL) + 1:
            print("Insufficient history to calculate indicators. Waiting for more data.")
            return
        
        # Calculate MAs (using closes)
        short_ma_current = calculate_ma(closes, SHORT_MA)
        long_ma_current = calculate_ma(closes, LONG_MA)
        short_ma_previous = calculate_ma(closes[:-1], SHORT_MA)
        long_ma_previous = calculate_ma(closes[:-1], LONG_MA)
        
        if short_ma_previous is None or long_ma_previous is None:
            return
        
        # Calculate RSI and ADX
        rsi = calculate_rsi(closes)
        adx = calculate_adx(highs, lows, closes)
        if rsi is None or adx is None:
            return
        
        # Calculate MACD (current and previous for crossover detection)
        macd_line_current, macd_signal_current, _ = calculate_macd(closes)
        macd_line_previous, macd_signal_previous, _ = calculate_macd(closes[:-1])
        if macd_line_current is None or macd_line_previous is None:
            return
        
        # Get current balance and quantity for dynamic calculations (convert Decimal to float)
        conn = connect_db()
        cursor = conn.cursor()
        cursor.execute("SELECT usd_balance, quantity FROM portfolio WHERE coin = %s", (COIN,))
        result = cursor.fetchone()
        usd_balance = float(result[0]) if result else 50.00
        current_qty = float(result[1]) if result else 0.0
        conn.close()
        
        # Detect crossover with RSI, ADX, and MACD filters
        if (short_ma_previous < long_ma_previous and short_ma_current > long_ma_current and
            rsi < RSI_BUY_THRESHOLD and adx > ADX_THRESHOLD and
            macd_line_previous < macd_signal_previous and macd_line_current > macd_signal_current):
            # Calculate proposed dynamic buy amount (1% of USD balance, subject to max exposure limit)
            buy_qty = (usd_balance * RISK_PCT) / current_price if current_price > 0 else 0
            current_position_value = current_qty * current_price
            proposed_cost = buy_qty * current_price
            new_position_value = current_position_value + proposed_cost
            max_allowed_value = usd_balance * MAX_EXPOSURE_PCT
            if new_position_value > max_allowed_value:
                print(f"BUY signal ignored: Maximum exposure of {MAX_EXPOSURE_PCT*100}% reached or exceeded.")
                return
            elif buy_qty > 0:
                print(f"BUY signal confirmed (MA crossover + RSI + ADX + MACD). Buying {buy_qty:.8f} {COIN.upper()}.")
                update_portfolio(COIN, buy_qty, current_price, 'BUY')
                if current_qty > 0:  # Avoid division by zero
                    entry_price = (current_position_value + proposed_cost) / (current_qty + buy_qty)
                else: 
                    entry_price = current_price  # Set entry price
        
        elif (short_ma_previous > long_ma_previous and short_ma_current < long_ma_current and
              rsi > RSI_SELL_THRESHOLD and adx > ADX_THRESHOLD and
              macd_line_previous > macd_signal_previous and macd_line_current < macd_signal_current):
            # Calculate dynamic sell amount (1% of current quantity)
            sell_qty = current_qty * RISK_PCT
            if sell_qty > 0:
                print(f"SELL signal confirmed (MA crossover + RSI + ADX + MACD). Selling {sell_qty:.8f} {COIN.upper()}.")
                update_portfolio(COIN, sell_qty, current_price, 'SELL')
                if current_qty - sell_qty <= 0:  # If sold everything, reset entry
                    entry_price = None
        
        # Check stop-loss/take-profit if position open
        if entry_price is not None and current_qty > 0:
            change = (current_price - entry_price) / entry_price
            if change <= STOP_LOSS_PCT:
                print("Stop-loss triggered.")
                update_portfolio(COIN, current_qty, current_price, 'SELL')  # Sell everything
                entry_price = None
            elif change >= TAKE_PROFIT_PCT:
                print("Take-profit triggered.")
                update_portfolio(COIN, current_qty, current_price, 'SELL')  # Sell everything
                entry_price = None
    except Exception as e:
        print(f"Error during check: {str(e)}. Continuing...")

# Schedule and start
schedule.every(INTERVAL / 60).minutes.do(check_price)
check_price()  # First check
while True:
    schedule.run_pending()
    time.sleep(1)