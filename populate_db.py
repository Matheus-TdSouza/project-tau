# populate_db.py
import requests
import time
import mysql.connector
from dotenv import load_dotenv
import os

load_dotenv()

COIN = 'solana'
SYMBOL = 'SOLUSDT'
INTERVAL = '5m'  # Same as bot
LIMIT = 1000  # Max per call
DAYS_BACK = 30  # How many days back to load

def connect_db():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME')
    )

def insert_ohlc(coin, o, h, l, c, v, timestamp):
    conn = connect_db()
    cursor = conn.cursor()
    # Insert with converted timestamp (Binance gives ms, MySQL uses sec)
    cursor.execute("""
        INSERT INTO historical_prices (coin, open_usd, high_usd, low_usd, close_usd, volume, date)
        VALUES (%s, %s, %s, %s, %s, %s, FROM_UNIXTIME(%s / 1000))
    """, (coin, o, h, l, c, v, timestamp))
    conn.commit()
    conn.close()

# Calculate timestamps
end_time = int(time.time() * 1000)  # Now in ms
start_time = end_time - (DAYS_BACK * 24 * 60 * 60 * 1000)  # Days back

inserted = 0
while start_time < end_time:
    url = f"https://api.binance.com/api/v3/klines?symbol={SYMBOL}&interval={INTERVAL}&startTime={start_time}&limit={LIMIT}"
    response = requests.get(url)
    if response.status_code != 200:
        print(f"API error: {response.text}")
        break
    data = response.json()
    if not data:
        break
    for candle in data:
        timestamp, o, h, l, c, v = candle[0], float(candle[1]), float(candle[2]), float(candle[3]), float(candle[4]), float(candle[5])
        insert_ohlc(COIN, o, h, l, c, v, timestamp)
        inserted += 1
    # Advance to next batch
    start_time = data[-1][0] + 1  # After last candle
    print(f"Inserted {inserted} candles so far...")
    time.sleep(1)  # Avoid rate limit

print(f"Completed! Inserted {inserted} historical candles.")