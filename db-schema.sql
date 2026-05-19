-- db-schema.sql  (compatible with original project-tau + extensions)

CREATE DATABASE IF NOT EXISTS crypto_bot;
USE crypto_bot;

-- Virtual portfolio (paper trading)
CREATE TABLE IF NOT EXISTS portfolio (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    coin            VARCHAR(10) UNIQUE NOT NULL,
    quantity        DECIMAL(18, 8) DEFAULT 0,
    usd_balance     DECIMAL(18, 2) DEFAULT 1000.00,  -- increased for more realistic tests
    avg_entry_price DECIMAL(18, 4) DEFAULT NULL      -- persists across restarts
);

-- Transaction history
CREATE TABLE IF NOT EXISTS transactions (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    `type`           ENUM('BUY', 'SELL') NOT NULL,
    coin             VARCHAR(10) NOT NULL,
    quantity         DECIMAL(18, 8) NOT NULL,
    usd_price        DECIMAL(18, 2) NOT NULL,
    fee_usd          DECIMAL(18, 6) DEFAULT 0,
    slippage_usd     DECIMAL(18, 6) DEFAULT 0,
    transaction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    balance_after    DECIMAL(18, 2) NOT NULL,
    signal_reason    VARCHAR(100)
);

-- OHLCV price history
CREATE TABLE IF NOT EXISTS historical_prices (
    id        INT AUTO_INCREMENT PRIMARY KEY,
    coin      VARCHAR(10) NOT NULL,
    open_usd  DECIMAL(18, 4),
    high_usd  DECIMAL(18, 4),
    low_usd   DECIMAL(18, 4),
    close_usd DECIMAL(18, 4) NOT NULL,
    volume    DECIMAL(24, 4),
    date      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_coin_date (coin, date)
);

-- Indicator log per cycle (new - for performance analysis)
CREATE TABLE IF NOT EXISTS indicator_log (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    coin         VARCHAR(10) NOT NULL,
    price        DECIMAL(18, 4),
    rsi          DECIMAL(8, 4),
    adx          DECIMAL(8, 4),
    macd_line    DECIMAL(12, 6),
    macd_signal  DECIMAL(12, 6),
    short_ma     DECIMAL(18, 4),
    long_ma      DECIMAL(18, 4),
    `signal`     ENUM('BUY','SELL','HOLD'),
    logged_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Initial balance - conservative
INSERT INTO portfolio (coin, quantity, usd_balance)
VALUES ('solana', 0, 1000.00)
ON DUPLICATE KEY UPDATE usd_balance = usd_balance;

-- Initial balance - aggressive (isolated portfolio)
INSERT INTO portfolio (coin, quantity, usd_balance)
VALUES ('solana_agg', 0, 1000.00)
ON DUPLICATE KEY UPDATE usd_balance = usd_balance;
