# run_both.py  -  Run conservative + aggressive in parallel
# ─────────────────────────────────────────────────────────────────────────────
# Usage: python run_both.py
#
# Each bot runs in its own thread with its own scheduler.
# Logs share the same file (prefixes [AGG] and [BOT] distinguish them).
# ─────────────────────────────────────────────────────────────────────────────

import threading
import schedule
import time
import os
import sys

from dotenv import load_dotenv
load_dotenv()

# ── Import cycle pieces from each bot ───────────────────────────────────────

# Conservative
from core.exchange            import build_ccxt_client, TRADE_MODE
from core.indicators          import compute_all
from core.strategy            import generate_signal           as signal_con
from core.portfolio           import (get_balance, load_historical,
                                       store_ohlc, store_indicator_log,
                                       execute_trade, set_entry_price,
                                       get_entry_price)
from core.exchange            import get_ohlc_public, fetch_ohlcv_ccxt, place_order_ccxt

# Aggressive
from core.strategy_aggressive import generate_signal           as signal_agg

from reports.logger           import logger
from reports.daily_report     import generate as daily_report
from reports.comparison       import weekly_comparison


# ── Configurations ──────────────────────────────────────────────────────────

CON_CFG = {
    'SHORT_MA': 3,  'LONG_MA': 12,
    'RSI_PERIOD': 14, 'RSI_BUY_THRESHOLD': 30, 'RSI_SELL_THRESHOLD': 70,
    'ADX_PERIOD': 14, 'ADX_THRESHOLD': 30,
    'MACD_FAST': 12,  'MACD_SLOW': 26, 'MACD_SIGNAL': 9,
}
CON_RISK, CON_MAX_EXP = 0.01, 0.10
CON_STOP, CON_TAKE    = -0.02, 0.05
CON_INTERVAL          = 5        # minutes

AGG_CFG = {
    'SHORT_MA': 5,  'LONG_MA': 20, 'MA_TYPE': 'EMA',
    'RSI_PERIOD': 14, 'RSI_BUY_THRESHOLD': 30, 'RSI_SELL_THRESHOLD': 70,
    'ADX_PERIOD': 14, 'ADX_THRESHOLD': 22,
    'MACD_FAST': 12,  'MACD_SLOW': 26, 'MACD_SIGNAL': 9,
}
AGG_RISK, AGG_MAX_EXP = 0.02, 0.25
AGG_STOP, AGG_TAKE    = -0.028, 0.04
AGG_INTERVAL          = 5        # minutes (Solana-optimized)

ccxt_client = build_ccxt_client()


# ── Generic loop (reused by both bots) ─────────────────────────────────────

def _run_cycle(label, coin_db, coin_api, cfg, risk_pct, max_exp,
               stop_pct, take_pct, signal_fn, entry_holder):
    """
    Single decision cycle.
    entry_holder: one-element list used as a mutable reference to entry_price.
    """
    try:
        if TRADE_MODE == 'paper':
            candles  = get_ohlc_public(coin_api, interval='5m', limit=1)
        else:
            candles = fetch_ohlcv_ccxt(ccxt_client, coin_api, timeframe='5m', limit=1)

        o, h, l, c, v = candles[-1]
        current_price  = c
        store_ohlc(coin_db, o, h, l, c, v)

        min_hist = max(cfg['LONG_MA'], cfg['RSI_PERIOD'],
                       cfg['ADX_PERIOD'], cfg['MACD_SLOW'] + cfg['MACD_SIGNAL']) + 1
        opens, highs, lows, closes, _ = load_historical(coin_db, limit=min_hist + 5)

        if len(closes) < min_hist:
            logger.info(f"[{label}] Waiting for history ({len(closes)}/{min_hist})...")
            return

        ind    = compute_all(opens, highs, lows, closes, cfg)
        signal = signal_fn(ind, cfg)
        store_indicator_log(coin_db, current_price, ind, signal)

        logger.info(
            f"[{label}] ${current_price:.4f} | RSI={ind.get('rsi',0):.1f} "
            f"ADX={ind.get('adx',0):.1f} | {signal}"
        )

        usd_balance, current_qty = get_balance(coin_db)
        entry_price = entry_holder[0]

        # BUY
        if signal == 'BUY':
            buy_qty = (usd_balance * risk_pct) / current_price if current_price > 0 else 0
            pos_val = current_qty * current_price
            if pos_val + buy_qty * current_price > usd_balance * max_exp:
                logger.warning(f"[{label}] BUY blocked: max exposure.")
            elif buy_qty > 0:
                if TRADE_MODE == 'paper':
                    r = execute_trade(coin_db, 'BUY', buy_qty, current_price, f'{label}_signal')
                else:
                    r = place_order_ccxt(ccxt_client, coin_api, 'buy', buy_qty)
                exec_p = r.get('exec_price', current_price) if isinstance(r, dict) else current_price
                logger.info(f"[{label}] ✅ BUY {buy_qty:.6f} @ ${exec_p:.4f}")
                entry_holder[0] = (
                    (pos_val + buy_qty * exec_p) / (current_qty + buy_qty)
                    if current_qty > 0 else exec_p
                )
                set_entry_price(coin_db, entry_holder[0])

        # SELL (signal) — close full position
        elif signal == 'SELL' and current_qty > 0:
            if TRADE_MODE == 'paper':
                r = execute_trade(coin_db, 'SELL', current_qty, current_price, f'{label}_signal')
            else:
                r = place_order_ccxt(ccxt_client, coin_api, 'sell', current_qty)
            logger.info(f"[{label}] 🔴 SELL {current_qty:.6f} @ ${current_price:.4f}")
            entry_holder[0] = None
            set_entry_price(coin_db, None)

        # Stop / Take (re-read to avoid stale qty)
        _, current_qty = get_balance(coin_db)
        if entry_price and current_qty > 0:
            chg = (current_price - entry_price) / entry_price
            if chg <= stop_pct:
                logger.warning(f"[{label}] 🛑 Stop-loss {chg:.2%}")
                if TRADE_MODE == 'paper':
                    execute_trade(coin_db, 'SELL', current_qty, current_price, 'stop_loss')
                else:
                    place_order_ccxt(ccxt_client, coin_api, 'sell', current_qty)
                entry_holder[0] = None
                set_entry_price(coin_db, None)
            elif chg >= take_pct:
                logger.info(f"[{label}] 🎯 Take-profit {chg:.2%}")
                if TRADE_MODE == 'paper':
                    execute_trade(coin_db, 'SELL', current_qty, current_price, 'take_profit')
                else:
                    place_order_ccxt(ccxt_client, coin_api, 'sell', current_qty)
                entry_holder[0] = None
                set_entry_price(coin_db, None)

    except Exception as e:
        logger.error(f"[{label}] Error: {e}", exc_info=True)


# ── Threads ─────────────────────────────────────────────────────────────────

def run_conservative():
    ep = [get_entry_price('solana')]
    sched = schedule.Scheduler()
    sched.every(CON_INTERVAL).minutes.do(
        _run_cycle, 'CON', 'solana', 'solana', CON_CFG,
        CON_RISK, CON_MAX_EXP, CON_STOP, CON_TAKE, signal_con, ep
    )
    sched.every().day.at("23:58").do(daily_report)
    _run_cycle('CON', 'solana', 'solana', CON_CFG,
               CON_RISK, CON_MAX_EXP, CON_STOP, CON_TAKE, signal_con, ep)
    while True:
        sched.run_pending()
        time.sleep(1)


def run_aggressive():
    ep = [get_entry_price('solana_agg')]
    sched = schedule.Scheduler()
    sched.every(AGG_INTERVAL).minutes.do(
        _run_cycle, 'AGG', 'solana_agg', 'solana', AGG_CFG,
        AGG_RISK, AGG_MAX_EXP, AGG_STOP, AGG_TAKE, signal_agg, ep
    )
    sched.every().day.at("23:59").do(weekly_comparison)
    _run_cycle('AGG', 'solana_agg', 'solana', AGG_CFG,
               AGG_RISK, AGG_MAX_EXP, AGG_STOP, AGG_TAKE, signal_agg, ep)
    while True:
        sched.run_pending()
        time.sleep(1)


# ── Main ────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    # Ensure aggressive portfolio exists
    import mysql.connector
    conn = mysql.connector.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        database=os.getenv('DB_NAME', 'crypto_bot'),
    )
    conn.cursor().execute(
        "INSERT IGNORE INTO portfolio (coin, quantity, usd_balance) VALUES ('solana_agg', 0, 1000.00)"
    )
    conn.commit()
    conn.close()

    logger.info("=" * 60)
    logger.info("  PROJECT-TAU - COMPARISON MODE (CON + AGG in parallel)")
    logger.info(f"  TRADE_MODE : {TRADE_MODE.upper()}")
    logger.info(f"  Conservative: 5min | Stop -2% | Take +5% | Risk 1%")
    logger.info(f"  Aggressive  : 5min | Stop -2.8% | Take +4%+trail | Risk 2%")
    logger.info("=" * 60)

    t_con = threading.Thread(target=run_conservative, name="Conservative", daemon=True)
    t_agg = threading.Thread(target=run_aggressive,   name="Aggressive",   daemon=True)

    t_con.start()
    t_agg.start()

    # Keep main process alive and show status every 10 min
    while True:
        alive = f"CON={'✅' if t_con.is_alive() else '❌'}  AGG={'✅' if t_agg.is_alive() else '❌'}"
        logger.info(f"[RUNNER] Active threads - {alive}")
        time.sleep(600)
