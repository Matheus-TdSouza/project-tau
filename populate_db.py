import requests
import time
import mysql.connector
from dotenv import load_dotenv
import os

load_dotenv()

MOEDA = 'solana'
SYMBOL = 'SOLUSDT'
INTERVAL = '5m'  # Mesmo do bot
LIMIT = 1000  # Max por chamada
DAYS_BACK = 30  # Quantos dias para trás carregar

def conectar_db():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME')
    )

def insert_ohlc(moeda, o, h, l, c, v, timestamp):
    conn = conectar_db()
    cursor = conn.cursor()
    # Insere com timestamp convertido (Binance dá em ms, MySQL usa seg)
    cursor.execute("""
        INSERT INTO precos_historicos (moeda, open_usd, high_usd, low_usd, close_usd, volume, data)
        VALUES (%s, %s, %s, %s, %s, %s, FROM_UNIXTIME(%s / 1000))
    """, (moeda, o, h, l, c, v, timestamp))
    conn.commit()
    conn.close()

# Calcula timestamps
end_time = int(time.time() * 1000)  # Agora em ms
start_time = end_time - (DAYS_BACK * 24 * 60 * 60 * 1000)  # Dias para trás

inserted = 0
while start_time < end_time:
    url = f"https://api.binance.com/api/v3/klines?symbol={SYMBOL}&interval={INTERVAL}&startTime={start_time}&limit={LIMIT}"
    response = requests.get(url)
    if response.status_code != 200:
        print(f"Erro na API: {response.text}")
        break
    data = response.json()
    if not data:
        break
    for candle in data:
        timestamp, o, h, l, c, v = candle[0], float(candle[1]), float(candle[2]), float(candle[3]), float(candle[4]), float(candle[5])
        insert_ohlc(MOEDA, o, h, l, c, v, timestamp)
        inserted += 1
    # Avança para próximo batch
    start_time = data[-1][0] + 1  # Após o último candle
    print(f"Inseridos {inserted} candles até agora...")
    time.sleep(1)  # Evita rate limit

print(f"Concluído! Inseridos {inserted} candles históricos.")