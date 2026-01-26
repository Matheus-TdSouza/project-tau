-- db-schema.sql
CREATE DATABASE crypto_bot;
USE crypto_bot;

CREATE TABLE portfolio (
    id INT AUTO_INCREMENT PRIMARY KEY,
    coin VARCHAR(10) UNIQUE NOT NULL,
    quantity DECIMAL(18, 8) DEFAULT 0,
    usd_balance DECIMAL(18, 2) DEFAULT 50.00
);

CREATE TABLE transactions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    type ENUM('BUY', 'SELL') NOT NULL,
    coin VARCHAR(10) NOT NULL,
    quantity DECIMAL(18, 8) NOT NULL,
    usd_price DECIMAL(18, 2) NOT NULL,
    transaction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    balance_after DECIMAL(18, 2) NOT NULL
);

CREATE TABLE historical_prices (
    id INT AUTO_INCREMENT PRIMARY KEY,
    coin VARCHAR(10) NOT NULL,
    open_usd DECIMAL(18, 2),
    close_usd DECIMAL(18, 2) NOT NULL,
    low_usd DECIMAL(18, 2),
    high_usd DECIMAL(18, 2),
    volume DECIMAL(18, 2),
    date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO portfolio (coin, quantity, usd_balance) VALUES ('solana', 0, 50.00);