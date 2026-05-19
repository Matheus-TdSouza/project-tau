# reports/daily_report.py
"""
Generate daily performance report from database tables.
"""

import os
from datetime import date
import mysql.connector
from dotenv import load_dotenv
from reports.logger import logger

load_dotenv()


def _connect():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', ''),
        database=os.getenv('DB_NAME', 'crypto_bot'),
    )


def generate():
    today = date.today().isoformat()
    conn  = _connect()
    cur   = conn.cursor(dictionary=True)

    # Today's transactions
    cur.execute(
        "SELECT `type`, quantity, usd_price, fee_usd, balance_after, signal_reason "
        "FROM transactions WHERE DATE(transaction_date) = %s ORDER BY transaction_date",
        (today,)
    )
    trades = cur.fetchall()

    # Current balance
    cur.execute("SELECT coin, usd_balance, quantity FROM portfolio")
    portfolio = cur.fetchall()

    conn.close()

    n_buy  = sum(1 for t in trades if t['type'] == 'BUY')
    n_sell = sum(1 for t in trades if t['type'] == 'SELL')
    total_fees = sum(float(t['fee_usd']) for t in trades)
    last_balance = float(trades[-1]['balance_after']) if trades else None

    report_lines = [
        f"{'='*50}",
        f"  DAILY REPORT — {today}",
        f"{'='*50}",
        f"  Trades today : {len(trades)} (BUY={n_buy}, SELL={n_sell})",
        f"  Fees paid    : ${total_fees:.4f}",
    ]

    if last_balance:
        report_lines.append(f"  Final balance : ${last_balance:.2f}")

    report_lines.append(f"\n  Current portfolio:")
    for p in portfolio:
        report_lines.append(
            f"    {p['coin'].upper()}: {float(p['quantity']):.8f} units | "
            f"${float(p['usd_balance']):.2f} USD"
        )

    if trades:
        report_lines.append(f"\n  Last 5 transactions:")
        for t in trades[-5:]:
            report_lines.append(
                f"    [{t['type']}] {float(t['quantity']):.6f} @ "
                f"${float(t['usd_price']):.2f} | reason: {t.get('signal_reason','—')}"
            )

    report_lines.append('='*50)
    report = '\n'.join(report_lines)

    # Save to file and log it
    os.makedirs('logs', exist_ok=True)
    with open(f'logs/report_{today}.txt', 'w', encoding='utf-8') as f:
        f.write(report)

    logger.info(f"Daily report generated: logs/report_{today}.txt")
    print(report)
    return report
