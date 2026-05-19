# Project-Tau — Setup and Comparison Guide (Alpha 1.1.0 - 05/19/2026)

## Project Structure

```text
project-tau/
├── bot.py                      # CONSERVATIVE bot (runs standalone)
├── bot_aggressive.py           # AGGRESSIVE bot (runs standalone)
├── run_both.py                 # ⭐ Runs BOTH in parallel with live comparison
├── core/
│   ├── exchange.py             # Market access (paper/testnet/live)
│   ├── indicators.py           # RSI, ADX, MACD, MA (pure functions)
│   ├── strategy.py             # Conservative strategy (4 mandatory filters)
│   ├── strategy_aggressive.py  # Aggressive strategy (2 out of 3 filters)
│   └── portfolio.py            # Virtual portfolio + database (with avg_entry_price)
├── reports/
│   ├── logger.py               # Daily rotating logs (30 days retention)
│   ├── daily_report.py         # Daily performance report per bot
│   └── comparison.py           # ⭐ Weekly comparative report
├── logs/                       # Auto-generated
├── db-schema.sql
├── requirements.txt
└── .env.example
```

---

## Profile Comparison (Updated for Aggressive Bot)

| Parameter                  | CONSERVATIVE  | AGGRESSIVE (Solana-optimized)          |
|---------------------------|---------------|----------------------------------------|
| File                      | `bot.py`      | `bot_aggressive.py`                    |
| Timeframe                 | 5 minutes     | **5 minutes** (was 1m)                 |
| Filters for signal        | 4 mandatory   | 2 out of 3                             |
| RSI buy threshold         | < 30          | **< 30** (was 45)                      |
| RSI sell threshold        | > 70          | **> 70** (was 55)                      |
| Minimum ADX               | 30            | **22** (was 18)                        |
| Moving averages           | SMA 3 / 12    | **EMA 5 / 20**                         |
| Risk per trade            | 1% of balance | **2%** (was 3%)                        |
| Max exposure              | 10%           | **25%** (was 30%)                      |
| Stop-loss                 | -2%           | **-2.8%** (was -1%)                    |
| Take-profit               | +5%           | **+4% with trailing** (was +1.5%)      |
| Cooldown after BUY        | None          | **30 minutes**                         |
| Cooldown after stop-loss  | None          | **2 hours**                            |
| Max consecutive buys      | Unlimited     | **1** (prevents position stacking)     |
| Risk reduction on losses  | None          | **Drops to 1% after 3 losses**         |
| Portfolio in DB           | `solana`      | `solana_agg`                           |

---

## Key Improvements in This Version

- **Persistent entry price** – Stored in `portfolio.avg_entry_price`, survives restarts.
- **Concurrency lock** – Prevents overlapping trade cycles.
- **Fixed SELL logic** – Signal now closes the full position (no fractional sales).
- **Cooldown system** – Avoids rapid-fire buys and prevents “revenge trading” after a loss.
- **Dynamic risk** – Reduces position size after consecutive losing trades.
- **Trailing stop-loss** – Locks in profits after take-profit is reached.
- **Better Solana parameters** – Tuned to real volatility (5–9% daily swings).

---

## Prerequisites

- Python 3.10+
- MySQL 8.0+ (or MariaDB 10.6+)

---

## First-time Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Create database and tables
mysql -u root -p < db-schema.sql

# 3. Configure environment
cp .env.example .env
```

### Minimal `.env` (paper trading, no API keys)

```env
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your_password
DB_NAME=crypto_bot
TRADE_MODE=paper
```

> Note for live/testnet: Add `BINANCE_API_KEY` and `BINANCE_SECRET` to `.env`.

---

## How to Run

### Compare both bots (recommended for a 1-week experiment)

```bash
python run_both.py
```

- Runs conservative and aggressive bots in separate threads.
- Daily reports at 23:59 → `logs/report_YYYY-MM-DD.txt`
- Weekly comparison → `logs/comparison_YYYY-MM-DD.txt`

### Run only conservative

```bash
python bot.py
```

### Run only aggressive

```bash
python bot_aggressive.py
```

### Manually generate weekly comparison

```bash
python -c "from reports.comparison import weekly_comparison; weekly_comparison()"
```

---

## Running 24/7 on a VPS (systemd)

```bash
sudo nano /etc/systemd/system/project-tau.service
```

```ini
[Unit]
Description=Project-Tau Crypto Bot
After=network.target mysql.service

[Service]
WorkingDirectory=/path/to/project-tau
ExecStart=/usr/bin/python3 run_both.py
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now project-tau
sudo journalctl -u project-tau -f
```

---

## Operation Modes

| TRADE_MODE | Executes orders on   | API Key required? |
|------------|----------------------|-------------------|
| `paper`    | Virtual MySQL wallet | No                |
| `testnet`  | Binance Testnet      | Yes (testnet keys)|
| `live`     | Binance real exchange| Yes (real keys)   |

---

## Monitoring Recommendations

While the bot runs, watch for:

- `buys_seq` in aggressive logs – should never exceed 1.
- Cooldown messages – if absent, cooldown logic may be misconfigured.
- Stop-loss / take-profit frequency – too many stops mean parameters are too tight.
- Daily fees – if >5% of balance, reduce trade frequency.
- Drawdown – keep below 15% for aggressive, 8% for conservative.

For a detailed analysis of your transaction history, refer to the built-in weekly comparison report.

---

## ⚠️ Legal Disclaimer & No Financial Advice

This repository and all associated files, code, scripts, documentation, examples, and other materials (collectively, the **“Content”**) are provided **“AS IS”** and **“AS AVAILABLE”**, without warranties of any kind, whether express or implied, including but not limited to warranties of merchantability, fitness for a particular purpose, accuracy, or non-infringement.

Nothing in this repository constitutes financial, investment, legal, tax, or accounting advice. The Content is provided strictly for educational, research, and informational purposes only and must not be relied upon as a basis for making financial or investment decisions, including but not limited to decisions involving cryptocurrencies, digital assets, decentralized finance (DeFi), or blockchain-based systems.

By accessing, using, downloading, copying, modifying, compiling, executing, or distributing any part of this repository, you expressly acknowledge and agree that the author(s), maintainer(s), and contributors shall not be liable for any losses or damages, including but not limited to direct, indirect, incidental, consequential, special, exemplary, or punitive damages, or any financial losses arising from or related to the use, misuse, or inability to use the Content.

This includes, without limitation:

- Loss of funds or profits
- Failed or delayed transactions
- Market volatility or liquidation events
- Exchange outages or API failures
- Incorrect trading signals or strategy behavior
- Software bugs, vulnerabilities, or unexpected behavior
- Regulatory restrictions or legal consequences

You assume full responsibility and risk for evaluating, testing, auditing, and verifying the suitability, security, correctness, and compliance of the Content for any intended use, including usage in production, commercial, or live trading environments.

If you do not agree to these terms, you must not use, access, download, or distribute this repository or any derivative works thereof.

