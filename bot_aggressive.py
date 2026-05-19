# bot_aggressive.py  -  Project-Tau AGGRESSIVE
# ─────────────────────────────────────────────────────────────────────────────
# Same pipeline as conservative bot.py, but with:
#   • 5-minute timeframe (Solana-optimized)
#   • 2-of-3 filter strategy (instead of 4 mandatory filters)
#   • 2% risk per trade, max 25% exposure
#   • Stop-loss -2.8%, take-profit +4% with trailing
#   • Cooldown: 30 min after BUY, 2 h after stop-loss
#   • Max 1 consecutive buy (prevents position stacking)
#   • Risk reduction to 1% after 3 consecutive losses
#   • Isolated portfolio: uses 'solana_agg' prefix in database
# ─────────────────────────────────────────────────────────────────────────────

import os
import time
import threading
import schedule
from dotenv import load_dotenv

from core.exchange            import (get_ohlc_public, build_ccxt_client,
                                       fetch_ohlcv_ccxt, place_order_ccxt, TRADE_MODE)
from core.indicators          import compute_all
from core.strategy_aggressive import generate_signal
from core.portfolio           import (load_historical, store_ohlc,
                                       store_indicator_log, execute_trade,
                                       get_balance, get_entry_price,
                                       set_entry_price)
from reports.logger           import logger
from reports.daily_report     import generate as daily_report

load_dotenv()

# ── Unique identifier to isolate from conservative bot ──────────────────────
# Database uses the 'coin' column as key; prefixing separates portfolios.
COIN       = 'solana_agg'    # isolated portfolio in database
COIN_API   = 'solana'        # real pair queried on Binance
INTERVAL   = 300             # 5 minutes between cycles

# ── Aggressive configuration (Solana-optimized) ─────────────────────────────
CFG = {
    'SHORT_MA':            5,
    'LONG_MA':            20,   # EMA 5 / 20
    'MA_TYPE':         'EMA',   # use exponential moving averages
    'RSI_PERIOD':         14,
    'RSI_BUY_THRESHOLD':  30,   # updated: was 45
    'RSI_SELL_THRESHOLD': 70,   # updated: was 55
    'ADX_PERIOD':         14,
    'ADX_THRESHOLD':      22,   # updated: was 18
    'MACD_FAST':          12,
    'MACD_SLOW':          26,
    'MACD_SIGNAL':         9,
}

RISK_PCT         = 0.02   # 2% of balance per trade (updated: was 3%)
MAX_EXPOSURE_PCT = 0.25   # 25% of balance in position (updated: was 30%)
STOP_LOSS_PCT    = -0.028 # -2.8% (updated: was -1%)
TAKE_PROFIT_PCT  =  0.04  # +4% (updated: was +1.5%)
TRAILING_DROP    =  0.012 # sell if price drops 1.2% from peak after take-profit

# ── Cooldown & risk settings ────────────────────────────────────────────────
COOLDOWN_BUY_SEC   = 30 * 60   # 30 minutes after a BUY
COOLDOWN_STOP_SEC  = 2 * 3600  # 2 hours after a stop-loss
MAX_CONSECUTIVE_BUYS = 1       # prevents position stacking
LOSS_STREAK_LIMIT    = 3       # after 3 consecutive losses, reduce risk
REDUCED_RISK_PCT     = 0.01    # drops to 1% when on a losing streak

MIN_HISTORY = max(CFG['LONG_MA'], CFG['RSI_PERIOD'],
                  CFG['ADX_PERIOD'], CFG['MACD_SLOW'] + CFG['MACD_SIGNAL']) + 1

# ── Global state ────────────────────────────────────────────────────────────
entry_price    = get_entry_price(COIN)   # persisted across restarts
trailing_high  = None                     # highest price since take-profit zone
ccxt_client    = build_ccxt_client()
_cycle_lock    = threading.Lock()         # prevents overlapping cycles

# Cooldown / streak counters (reset on restart — acceptable)
_last_buy_ts   = 0.0
_last_stop_ts  = 0.0
_buys_seq      = 0      # consecutive buys without a full sell
_loss_streak   = 0      # consecutive stop-loss exits


# ── Helpers ─────────────────────────────────────────────────────────────────

def _fetch_candles():
    if TRADE_MODE == 'paper':
        return get_ohlc_public(COIN_API, interval='5m', limit=1)
    return fetch_ohlcv_ccxt(ccxt_client, COIN_API, timeframe='5m', limit=1)


def _execute(side: str, quantity: float, price: float, reason: str):
    if TRADE_MODE == 'paper':
        return execute_trade(COIN, side, quantity, price, reason)
    result = place_order_ccxt(ccxt_client, COIN_API, side.lower(), quantity)
    logger.info(f"[AGG] Order sent: {result}")
    return result


def _ensure_portfolio():
    """Ensure aggressive portfolio exists in database."""
    import mysql.connector
    conn = mysql.connector.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        database=os.getenv('DB_NAME', 'crypto_bot'),
    )
    cur = conn.cursor()
    cur.execute(
        "INSERT IGNORE INTO portfolio (coin, quantity, usd_balance) VALUES (%s, 0, 1000.00)",
        (COIN,)
    )
    conn.commit()
    conn.close()


def _effective_risk():
    """Return current risk % (reduced after consecutive losses)."""
    if _loss_streak >= LOSS_STREAK_LIMIT:
        return REDUCED_RISK_PCT
    return RISK_PCT


# ── Main cycle ──────────────────────────────────────────────────────────────

def check_price():
    global entry_price, trailing_high, _last_buy_ts, _last_stop_ts
    global _buys_seq, _loss_streak

    if not _cycle_lock.acquire(blocking=False):
        logger.debug("[AGG] Cycle skipped (previous still running).")
        return

    try:
        now = time.time()
        candles = _fetch_candles()
        o, h, l, c, v = candles[-1]
        current_price  = c
        logger.info(f"[AGG][{COIN_API.upper()}] ${current_price:.4f} | Mode: {TRADE_MODE}")
        store_ohlc(COIN, o, h, l, c, v)

        opens, highs, lows, closes, volumes = load_historical(COIN, limit=MIN_HISTORY + 5)
        if len(closes) < MIN_HISTORY:
            logger.warning(f"[AGG] Insufficient history ({len(closes)}/{MIN_HISTORY})")
            return

        ind    = compute_all(opens, highs, lows, closes, CFG)
        signal = generate_signal(ind, CFG)
        store_indicator_log(COIN, current_price, ind, signal)

        logger.debug(
            f"[AGG] RSI={ind.get('rsi', 0):.1f} | ADX={ind.get('adx', 0):.1f} | "
            f"MACD={ind.get('macd_cur', 0):.4f} | Signal={signal}"
        )

        usd_balance, current_qty = get_balance(COIN)
        risk_pct = _effective_risk()

        # ── BUY ──────────────────────────────────────────────────────────────
        if signal == 'BUY':
            # Cooldown checks
            if now - _last_buy_ts < COOLDOWN_BUY_SEC:
                logger.debug("[AGG] BUY skipped: buy cooldown active.")
            elif now - _last_stop_ts < COOLDOWN_STOP_SEC:
                logger.debug("[AGG] BUY skipped: post-stop cooldown active.")
            elif _buys_seq >= MAX_CONSECUTIVE_BUYS:
                logger.debug("[AGG] BUY skipped: max consecutive buys reached.")
            else:
                buy_qty = (usd_balance * risk_pct) / current_price if current_price > 0 else 0
                position_value = current_qty * current_price
                if position_value + buy_qty * current_price > usd_balance * MAX_EXPOSURE_PCT:
                    logger.warning("[AGG] BUY ignored: maximum exposure reached.")
                elif buy_qty > 0:
                    result = _execute('BUY', buy_qty, current_price, '2of3_filters')
                    logger.info(
                        f"[AGG] ✅ BUY {buy_qty:.6f} @ ${result['exec_price']:.4f} "
                        f"| Fee: ${result['fee_usd']:.4f} | Balance: ${result['new_balance']:.2f}"
                    )
                    # Update entry price using actual execution price
                    if current_qty > 0:
                        entry_price = (position_value + buy_qty * result['exec_price']) / (current_qty + buy_qty)
                    else:
                        entry_price = result['exec_price']
                    set_entry_price(COIN, entry_price)
                    trailing_high = None   # reset trailing on new position
                    _last_buy_ts = now
                    _buys_seq += 1

        # ── SELL (signal) — close full position ──────────────────────────────
        elif signal == 'SELL' and current_qty > 0:
            result = _execute('SELL', current_qty, current_price, '2of3_filters')
            logger.info(
                f"[AGG] 🔴 SELL {current_qty:.6f} @ ${result['exec_price']:.4f} "
                f"| Fee: ${result['fee_usd']:.4f} | Balance: ${result['new_balance']:.2f}"
            )
            entry_price = None
            trailing_high = None
            set_entry_price(COIN, None)
            _buys_seq = 0
            _loss_streak = 0   # profitable exit via signal resets streak

        # ── Stop-loss / Take-profit / Trailing ───────────────────────────────
        # Re-read balance to avoid stale qty after a trade above
        _, current_qty = get_balance(COIN)
        if entry_price and current_qty > 0:
            change = (current_price - entry_price) / entry_price

            # Stop-loss
            if change <= STOP_LOSS_PCT:
                logger.warning(f"[AGG] 🛑 Stop-loss ({change:.2%}) - selling everything.")
                result = _execute('SELL', current_qty, current_price, 'stop_loss')
                logger.info(f"[AGG] Stop executed | Balance: ${result['new_balance']:.2f}")
                entry_price = None
                trailing_high = None
                set_entry_price(COIN, None)
                _last_stop_ts = now
                _buys_seq = 0
                _loss_streak += 1
                if _loss_streak >= LOSS_STREAK_LIMIT:
                    logger.warning(f"[AGG] {_loss_streak} consecutive losses — risk reduced to {REDUCED_RISK_PCT:.0%}")

            # Trailing stop-loss (activated once take-profit threshold is reached)
            elif change >= TAKE_PROFIT_PCT:
                if trailing_high is None:
                    trailing_high = current_price
                    logger.info(f"[AGG] 🎯 Take-profit zone reached ({change:.2%}) — trailing activated.")
                else:
                    trailing_high = max(trailing_high, current_price)
                    drop_from_peak = (trailing_high - current_price) / trailing_high
                    if drop_from_peak >= TRAILING_DROP:
                        logger.info(
                            f"[AGG] 📉 Trailing stop triggered (peak=${trailing_high:.4f}, "
                            f"drop={drop_from_peak:.2%}) - selling everything."
                        )
                        result = _execute('SELL', current_qty, current_price, 'trailing_stop')
                        logger.info(f"[AGG] Trailing executed | Balance: ${result['new_balance']:.2f}")
                        entry_price = None
                        trailing_high = None
                        set_entry_price(COIN, None)
                        _buys_seq = 0
                        _loss_streak = 0

        if signal == 'HOLD':
            logger.debug("[AGG] HOLD - no action.")

    except Exception as e:
        logger.error(f"[AGG] Error in cycle: {e}", exc_info=True)
    finally:
        _cycle_lock.release()


# ── Initialization and scheduling ───────────────────────────────────────────

_ensure_portfolio()

logger.info(
    f"🚀 [AGG] AGGRESSIVE bot starting | SOL/USDT | {INTERVAL//60}min "
    f"| Stop:{STOP_LOSS_PCT:.1%} | Take:{TAKE_PROFIT_PCT:.0%}+trailing "
    f"| Risk:{RISK_PCT:.0%} | EMA {CFG['SHORT_MA']}/{CFG['LONG_MA']}"
)

schedule.every(INTERVAL / 60).minutes.do(check_price)
schedule.every().day.at("23:59").do(daily_report)

check_price()

while True:
    schedule.run_pending()
    time.sleep(1)
