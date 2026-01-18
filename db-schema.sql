CREATE DATABASE crypto_bot;

USE crypto_bot;

CREATE TABLE carteira (
    id INT AUTO_INCREMENT PRIMARY KEY,
    moeda VARCHAR(10) UNIQUE NOT NULL,
    quantidade DECIMAL(18, 8) DEFAULT 0,
    saldo_usd DECIMAL(18, 2) DEFAULT 50.00
);

CREATE TABLE transacoes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    tipo ENUM('COMPRA', 'VENDA') NOT NULL,
    moeda VARCHAR(10) NOT NULL,
    quantidade DECIMAL(18, 8) NOT NULL,
    preco_usd DECIMAL(18, 2) NOT NULL,
    data_transacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    saldo_apos DECIMAL(18, 2) NOT NULL
);

CREATE TABLE precos_historicos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    moeda VARCHAR(10) NOT NULL,
    open_usd DECIMAL(18, 2),
    close_usd DECIMAL(18, 2) NOT NULL,
    low_usd DECIMAL(18, 2),
    high_usd DECIMAL(18, 2),
    volume DECIMAL(18, 2),
    data TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO carteira (moeda, quantidade, saldo_usd) VALUES ('solana', 0, 50.00);

SELECT * FROM precos_historicos ORDER BY data DESC;

SELECT * FROM carteira;