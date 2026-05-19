# bot.py  -  Project-Tau (refactored)
# ─────────────────────────────────────────────────────────────────────────────
# Compatible with the original project-tau. Main improvements:
#   • Split modules (exchange, indicators, portfolio, strategy)
#   • paper / testnet / live support through TRADE_MODE in .env
#   • Explicit fee and slippage in paper trading
#   • Per-cycle indicator logging for performance analysis
#   • Automatic daily report at 23:59
#   • Risk management: stop-loss, take-profit, max exposure
# ─────────────────────────────────────────────────────────────────────────────

import os
import time
import schedule
from dotenv import load_dotenv

from core.exchange   import (get_ohlc_public, build_ccxt_client,
                              fetch_ohlcv_ccxt, place_order_ccxt, TRADE_MODE)
from core.indicators import compute_all
from core.strategy   import generate_signal
from core.portfolio  import (get_balance, load_historical, store_ohlc,
                              store_indicator_log, execute_trade, FEE_PCT,
                              get_entry_price, set_entry_price)
from reports.logger      import logger
from reports.daily_report import generate as daily_report

load_dotenv()

# ── Configuration (same parameters as original project-tau) ─────────────────

COIN       = 'solana'
INTERVAL   = 300          # seconds between cycles (5 min)

CFG = {
    'SHORT_MA':           3,
    'LONG_MA':           12,
    'RSI_PERIOD':        14,
    'RSI_BUY_THRESHOLD': 30,
    'RSI_SELL_THRESHOLD':70,
    'ADX_PERIOD':        14,
    'ADX_THRESHOLD':     30,
    'MACD_FAST':         12,
    'MACD_SLOW':         26,
    'MACD_SIGNAL':        9,
}

RISK_PCT          = 0.01   # 1% of balance per trade
MAX_EXPOSURE_PCT  = 0.10   # maximum 10% of balance in position
STOP_LOSS_PCT     = -0.02  # -2%
TAKE_PROFIT_PCT   =  0.05  # +5%

MIN_HISTORY = max(CFG['LONG_MA'], CFG['RSI_PERIOD'],
                  CFG['ADX_PERIOD'], CFG['MACD_SLOW'] + CFG['MACD_SIGNAL']) + 1

# ── Global state (kept compatible with original) ────────────────────────────

entry_price  = get_entry_price(COIN)   # persisted across restarts
ccxt_client  = build_ccxt_client()     # None in paper mode


# ── Helper functions ────────────────────────────────────────────────────────

def _fetch_candles():
    """Fetch the latest candle according to operation mode."""
    if TRADE_MODE == 'paper':
        return get_ohlc_public(COIN, interval='5m', limit=1)
    else:
        return fetch_ohlcv_ccxt(ccxt_client, COIN, timeframe='5m', limit=1)


def _execute(side: str, quantity: float, price: float, reason: str):
    """Route the order to the mock engine or real exchange."""
    if TRADE_MODE == 'paper':
        return execute_trade(COIN, side, quantity, price, reason)
    else:
        result = place_order_ccxt(ccxt_client, COIN, side.lower(), quantity)
        logger.info(f"Order sent to exchange: {result}")
        return result


# ── Main cycle ───────────────────────────────────────────────────────────────

def check_price():
    global entry_price

    try:
        # 1. Fetch current price and store in database
        candles = _fetch_candles()
        o, h, l, c, v = candles[-1]
        current_price  = c
        logger.info(f"[{COIN.upper()}] Current price: ${current_price:.4f} | Mode: {TRADE_MODE}")
        store_ohlc(COIN, o, h, l, c, v)

        # 2. Load historical data
        opens, highs, lows, closes, volumes = load_historical(COIN, limit=MIN_HISTORY + 5)
        if len(closes) < MIN_HISTORY:
            logger.warning(f"Insufficient history ({len(closes)}/{MIN_HISTORY}). Waiting...")
            return

        # 3. Compute indicators
        ind = compute_all(opens, highs, lows, closes, CFG)
        logger.debug(
            f"RSI={ind.get('rsi', 0):.1f} | ADX={ind.get('adx', 0):.1f} | "
            f"MACD={ind.get('macd_cur', 0):.4f} | Signal={ind.get('sig_cur', 0):.4f}"
        )

        # 4. Generate signal
        signal = generate_signal(ind, CFG)
        store_indicator_log(COIN, current_price, ind, signal)

        # 5. Read current balance
        usd_balance, current_qty = get_balance(COIN)

        # 6. Execute BUY
        if signal == 'BUY':
            buy_qty = (usd_balance * RISK_PCT) / current_price if current_price > 0 else 0

            # Check maximum exposure
            position_value = current_qty * current_price
            proposed_value = position_value + buy_qty * current_price
            if proposed_value > usd_balance * MAX_EXPOSURE_PCT:
                logger.warning("BUY ignored: maximum exposure reached.")
            elif buy_qty > 0:
                result = _execute('BUY', buy_qty, current_price, 'MA+RSI+ADX+MACD')
                logger.info(
                    f"✅ BUY {buy_qty:.6f} {COIN.upper()} @ ${result['exec_price']:.4f} "
                    f"| Fee: ${result['fee_usd']:.4f} | Balance: ${result['new_balance']:.2f}"
                )
                # Update average entry price
                if current_qty > 0:
                    entry_price = (position_value + buy_qty * result['exec_price']) / (current_qty + buy_qty)
                else:
                    entry_price = result['exec_price']
                set_entry_price(COIN, entry_price)

        # 7. Execute SELL (signal) — close full position
        elif signal == 'SELL' and current_qty > 0:
            result = _execute('SELL', current_qty, current_price, 'MA+RSI+ADX+MACD')
            logger.info(
                f"🔴 SELL {current_qty:.6f} {COIN.upper()} @ ${result['exec_price']:.4f} "
                f"| Fee: ${result['fee_usd']:.4f} | Balance: ${result['new_balance']:.2f}"
            )
            entry_price = None
            set_entry_price(COIN, None)

        # 8. Stop-loss / Take-profit (re-read balance to avoid stale qty)
        _, current_qty = get_balance(COIN)
        if entry_price and current_qty > 0:
            change = (current_price - entry_price) / entry_price
            if change <= STOP_LOSS_PCT:
                logger.warning(f"🛑 Stop-loss triggered ({change:.2%}) - selling everything.")
                result = _execute('SELL', current_qty, current_price, 'stop_loss')
                logger.info(f"Stop-loss executed | Balance: ${result['new_balance']:.2f}")
                entry_price = None
                set_entry_price(COIN, None)
            elif change >= TAKE_PROFIT_PCT:
                logger.info(f"🎯 Take-profit triggered ({change:.2%}) - selling everything.")
                result = _execute('SELL', current_qty, current_price, 'take_profit')
                logger.info(f"Take-profit executed | Balance: ${result['new_balance']:.2f}")
                entry_price = None
                set_entry_price(COIN, None)

        if signal == 'HOLD':
            logger.debug("Signal: HOLD - no action taken.")

    except Exception as e:
        logger.error(f"Error in cycle: {e}", exc_info=True)


# ── Scheduling ───────────────────────────────────────────────────────────────

logger.info(f"🚀 Project-Tau starting | Mode: {TRADE_MODE.upper()} | Pair: {COIN.upper()}/USDT")
logger.info(f"   Interval: {INTERVAL}s | Stop: {STOP_LOSS_PCT:.0%} | Take: {TAKE_PROFIT_PCT:.0%}")

schedule.every(INTERVAL / 60).minutes.do(check_price)
schedule.every().day.at("23:59").do(daily_report)

check_price()   # run immediately at startup

while True:
    schedule.run_pending()
    time.sleep(1)
