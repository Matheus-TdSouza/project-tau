# reports/comparison.py
"""
Weekly comparison report: Conservative vs Aggressive.
Saves to logs/comparison_YYYY-MM-DD.txt and prints to console.
"""

import os
from datetime import date, timedelta
import mysql.connector
from dotenv import load_dotenv
from reports.logger import logger

load_dotenv()

INITIAL_BALANCE = 1000.0   # initial balance for both bots


def _connect():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        database=os.getenv('DB_NAME', 'crypto_bot'),
    )


def _get_metrics(coin: str, since: str) -> dict:
    """Calculate performance metrics for one bot since 'since' (YYYY-MM-DD)."""
    conn = _connect()
    cur  = conn.cursor(dictionary=True)

    # All period transactions
    cur.execute(
        "SELECT `type`, quantity, usd_price, fee_usd, balance_after, transaction_date "
        "FROM transactions "
        "WHERE coin = %s AND DATE(transaction_date) >= %s "
        "ORDER BY transaction_date",
        (coin, since)
    )
    trades = cur.fetchall()

    # Current balance
    cur.execute("SELECT usd_balance, quantity FROM portfolio WHERE coin = %s", (coin,))
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        return {}

    current_balance = float(row['usd_balance'])
    current_qty     = float(row['quantity'])

    n_total  = len(trades)
    n_buy    = sum(1 for t in trades if t['type'] == 'BUY')
    n_sell   = sum(1 for t in trades if t['type'] == 'SELL')
    total_fees = sum(float(t.get('fee_usd') or 0) for t in trades)

    # Per-trade PnL (compare consecutive balance_after values on SELLs)
    sell_trades  = [t for t in trades if t['type'] == 'SELL']
    wins         = 0
    losses       = 0
    pnl_per_trade = []

    for i, t in enumerate(sell_trades):
        # Approximation: PnL = balance change on that SELL
        bal_after = float(t['balance_after'])
        # Find previous balance (last transaction before this one)
        idx = trades.index(t)
        bal_before = float(trades[idx - 1]['balance_after']) if idx > 0 else INITIAL_BALANCE
        pnl = bal_after - bal_before
        pnl_per_trade.append(pnl)
        if pnl > 0:
            wins += 1
        else:
            losses += 1

    win_rate   = wins / len(sell_trades) if sell_trades else 0
    total_pnl  = current_balance - INITIAL_BALANCE
    pct_return = total_pnl / INITIAL_BALANCE

    # Simplified Sharpe (average return / trade stddev)
    if len(pnl_per_trade) > 1:
        import statistics
        avg_ret = statistics.mean(pnl_per_trade)
        std_ret = statistics.stdev(pnl_per_trade)
        sharpe  = (avg_ret / std_ret) if std_ret > 0 else 0.0
    else:
        sharpe = 0.0

    # Maximum drawdown
    balance_curve = [INITIAL_BALANCE] + [float(t['balance_after']) for t in trades]
    peak = balance_curve[0]
    max_dd = 0.0
    for b in balance_curve:
        if b > peak:
            peak = b
        dd = (peak - b) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd

    return {
        'current_balance': current_balance,
        'total_pnl':       total_pnl,
        'pct_return':      pct_return,
        'n_total':         n_total,
        'n_buy':           n_buy,
        'n_sell':          n_sell,
        'win_rate':        win_rate,
        'total_fees':      total_fees,
        'sharpe':          sharpe,
        'max_drawdown':    max_dd,
    }


def weekly_comparison():
    today = date.today()
    since = (today - timedelta(days=7)).isoformat()

    con = _get_metrics('solana',     since)
    agg = _get_metrics('solana_agg', since)

    if not con or not agg:
        logger.warning("[COMPARISON] Insufficient data to generate report.")
        return

    def _bar(value, max_val, width=20, fill='█', empty='░'):
        filled = int(round(value / max_val * width)) if max_val else 0
        return fill * filled + empty * (width - filled)

    max_abs_pnl = max(abs(con['total_pnl']), abs(agg['total_pnl']), 1)

    lines = [
        "",
        "╔══════════════════════════════════════════════════════════════╗",
        "║          WEEKLY COMPARISON REPORT - Project-Tau             ║",
        f"║  Period : {since}  ->  {today.isoformat()}                   ║",
        "╠══════════════════════╦═══════════════════╦═══════════════════╣",
        "║ Metric               ║   CONSERVATIVE    ║    AGGRESSIVE     ║",
        "╠══════════════════════╬═══════════════════╬═══════════════════╣",
        f"║ Final balance       ║ ${con['current_balance']:>13.2f}    ║ ${agg['current_balance']:>13.2f}    ║",
        f"║ PnL total           ║ ${con['total_pnl']:>+13.2f}    ║ ${agg['total_pnl']:>+13.2f}    ║",
        f"║ Return (%)          ║ {con['pct_return']:>+13.2%}    ║ {agg['pct_return']:>+13.2%}    ║",
        f"║ # trades            ║ {con['n_total']:>13}    ║ {agg['n_total']:>13}    ║",
        f"║   → BUY             ║ {con['n_buy']:>13}    ║ {agg['n_buy']:>13}    ║",
        f"║   → SELL            ║ {con['n_sell']:>13}    ║ {agg['n_sell']:>13}    ║",
        f"║ Win rate            ║ {con['win_rate']:>13.1%}    ║ {agg['win_rate']:>13.1%}    ║",
        f"║ Total fees          ║ ${con['total_fees']:>13.4f}    ║ ${agg['total_fees']:>13.4f}    ║",
        f"║ Sharpe (approx.)    ║ {con['sharpe']:>13.3f}    ║ {agg['sharpe']:>13.3f}    ║",
        f"║ Max drawdown        ║ {con['max_drawdown']:>13.2%}    ║ {agg['max_drawdown']:>13.2%}    ║",
        "╠══════════════════════╩═══════════════════╩═══════════════════╣",
        "║  PnL visual                                                  ║",
        f"║  CON  {_bar(max(con['total_pnl'],0), max_abs_pnl)}  ${con['total_pnl']:>+8.2f}    ║",
        f"║  AGG  {_bar(max(agg['total_pnl'],0), max_abs_pnl)}  ${agg['total_pnl']:>+8.2f}    ║",
        "╠══════════════════════════════════════════════════════════════╣",
    ]

    # Verdict
    if con['pct_return'] > agg['pct_return'] and con['max_drawdown'] < agg['max_drawdown']:
        verdict = "Conservative wins on both return AND risk."
    elif agg['pct_return'] > con['pct_return'] and agg['max_drawdown'] > con['max_drawdown']:
        verdict = "Aggressive had higher return, but with higher risk."
    elif agg['pct_return'] > con['pct_return']:
        verdict = "Aggressive wins on return with similar risk."
    else:
        verdict = "Ambiguous result - manual analysis recommended."

    lines += [
        f"║  {verdict:<60}║",
        "╚══════════════════════════════════════════════════════════════╝",
        "",
    ]

    report = '\n'.join(lines)

    os.makedirs('logs', exist_ok=True)
    fname = f"logs/comparison_{today.isoformat()}.txt"
    with open(fname, 'w', encoding='utf-8') as f:
        f.write(report)

    logger.info(f"Comparison report saved: {fname}")
    print(report)
    return report
