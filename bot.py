import requests
import mysql.connector
from dotenv import load_dotenv
import os
import schedule
import time
import statistics  # Para calcular médias
import numpy as np

load_dotenv()

MOEDA = 'solana'
SYMBOL_MAP = {'solana': 'SOLUSDT'}
INTERVALO = 300  # 5 minutos em segundos (mude para 3600 para 1 hora)
RISK_PCT = 0.01  # 1% de risco por trade
MA_CURTA = 3  # Períodos para MA curta
MA_LONGA = 12  # Períodos para MA longa
RSI_PERIOD = 14  # Período padrão para RSI
RSI_BUY_THRESHOLD = 30  # RSI < 30 para compra (sobrevendido)
RSI_SELL_THRESHOLD = 70  # RSI > 70 para venda (sobrecomprado)
ADX_PERIOD = 14  # Período padrão para ADX
ADX_THRESHOLD = 30  # ADX > 30 indica tendência forte
MACD_FAST = 12  # Período rápido para MACD
MACD_SLOW = 26  # Período lento para MACD
MACD_SIGNAL = 9  # Período para linha de sinal
STOP_LOSS_PCT = -0.02  # -2% para stop-loss
TAKE_PROFIT_PCT = 0.05  # +5% para take-profit
entry_price = None  # Preço de entrada para stop/take (global, inicial None)

def conectar_db():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME')
    )

def get_ohlc_crypto(moeda):
    symbol = SYMBOL_MAP.get(moeda, 'SOLUSDT')
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval=5m&limit=1"
    response = requests.get(url)
    if response.status_code == 200:
        data = response.json()[0]
        return float(data[1]), float(data[2]), float(data[3]), float(data[4]), float(data[5])  # open, high, low, close, volume
    else:
        raise Exception("Erro ao obter OHLC")

def armazenar_ohlc(moeda, o, h, l, c, v):
    conn = conectar_db()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO precos_historicos (moeda, open_usd, high_usd, low_usd, close_usd, volume) VALUES (%s, %s, %s, %s, %s, %s)", (moeda, o, h, l, c, v))
    conn.commit()
    conn.close()

def carregar_historico(moeda, limite=max(MA_LONGA, RSI_PERIOD, ADX_PERIOD, MACD_SLOW) + 1):
    conn = conectar_db()
    cursor = conn.cursor()
    cursor.execute("SELECT open_usd, high_usd, low_usd, close_usd, volume FROM precos_historicos WHERE moeda = %s ORDER BY data DESC LIMIT %s", (moeda, limite))
    rows = cursor.fetchall()[::-1]  # Ordem cronológica
    conn.close()
    if not rows:
        return [], [], [], [], []
    opens, highs, lows, closes, volumes = zip(*rows)
    return list(opens), list(highs), list(lows), list(closes), list(volumes)

def calcular_ma(precos, periodos):
    if len(precos) < periodos:
        return None
    return statistics.mean(precos[-periodos:])

def calculate_rsi(closes, period=RSI_PERIOD):
    if len(closes) < period + 1:
        return None
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])
    if avg_loss == 0:
        return 100  # Evita divisão por zero
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0:
            rs = float('inf')
        else:
            rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
    return rsi  # Retorna o último RSI

def calculate_adx(highs, lows, closes, period=ADX_PERIOD):
    if len(highs) < period + 1:
        return None
    tr = []
    plus_dm = []
    minus_dm = []
    for i in range(1, len(highs)):
        tr_high = highs[i] - highs[i-1]
        tr_low = lows[i-1] - lows[i]
        prev_close = closes[i-1]
        tr.append(max(highs[i] - lows[i], abs(highs[i] - prev_close), abs(lows[i] - prev_close)))
        plus_dm_val = max(tr_high, 0) if tr_high > tr_low else 0
        minus_dm_val = max(tr_low, 0) if tr_low > tr_high else 0
        plus_dm.append(plus_dm_val)
        minus_dm.append(minus_dm_val)
    # Smooth com Wilder EMA
    atr = sum(tr[:period]) / period
    plus_di_smooth = sum(plus_dm[:period]) / period
    minus_di_smooth = sum(minus_dm[:period]) / period
    plus_di = 100 * (plus_di_smooth / atr) if atr != 0 else 0
    minus_di = 100 * (minus_di_smooth / atr) if atr != 0 else 0
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di) if (plus_di + minus_di) != 0 else 0
    adx = dx
    for i in range(period, len(tr)):
        atr = (atr * (period - 1) + tr[i]) / period
        plus_di_smooth = (plus_di_smooth * (period - 1) + plus_dm[i]) / period
        minus_di_smooth = (minus_di_smooth * (period - 1) + minus_dm[i]) / period
        plus_di = 100 * (plus_di_smooth / atr) if atr != 0 else 0
        minus_di = 100 * (minus_di_smooth / atr) if atr != 0 else 0
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di) if (plus_di + minus_di) != 0 else 0
        adx = (adx * (period - 1) + dx) / period
    return adx  # Último ADX

def calculate_macd(closes, fast=MACD_FAST, slow=MACD_SLOW, signal=MACD_SIGNAL):
    if len(closes) < slow:
        return None, None, None
    closes = np.array(closes)
    ema_fast = pd_ema(closes, fast)  # Função auxiliar para EMA (definida abaixo)
    ema_slow = pd_ema(closes, slow)
    macd_line = ema_fast - ema_slow
    macd_signal = pd_ema(macd_line[-signal - len(macd_line) + signal:], signal) if len(macd_line) >= signal else None
    if macd_signal is None:
        return None, None, None
    macd_histogram = macd_line[-1] - macd_signal[-1]
    return macd_line[-1], macd_signal[-1], macd_histogram  # Últimos valores

def pd_ema(series, period):  # Função auxiliar para EMA usando numpy (similar a pandas ewm)
    alpha = 2 / (period + 1)
    ema = np.zeros_like(series)
    ema[0] = series[0]
    for i in range(1, len(series)):
        ema[i] = alpha * series[i] + (1 - alpha) * ema[i-1]
    return ema[-1] if len(ema) > 0 else None  # Retorna o último EMA, mas calcula todo para uso em MACD

def atualizar_carteira(moeda, quantidade, preco, tipo):
    conn = conectar_db()
    cursor = conn.cursor()
    cursor.execute("SELECT saldo_usd, quantidade FROM carteira WHERE moeda = %s", (moeda,))
    resultado = cursor.fetchone()
    saldo_usd = float(resultado[0]) if resultado else 50.00  # Conversão para float
    qtd_atual = float(resultado[1]) if resultado else 0.0  # Conversão para float
    
    if tipo == 'COMPRA':
        custo = quantidade * preco
        if custo > saldo_usd:
            raise Exception("Saldo insuficiente")
        novo_saldo = saldo_usd - custo
        nova_qtd = qtd_atual + quantidade
    elif tipo == 'VENDA':
        if quantidade > qtd_atual:
            raise Exception("Quantidade insuficiente")
        ganho = quantidade * preco
        novo_saldo = saldo_usd + ganho
        nova_qtd = qtd_atual - quantidade
    
    cursor.execute("""
        INSERT INTO carteira (moeda, quantidade, saldo_usd) 
        VALUES (%s, %s, %s) 
        ON DUPLICATE KEY UPDATE quantidade = %s, saldo_usd = %s
    """, (moeda, nova_qtd, novo_saldo, nova_qtd, novo_saldo))
    
    cursor.execute("""
        INSERT INTO transacoes (tipo, moeda, quantidade, preco_usd, saldo_apos) 
        VALUES (%s, %s, %s, %s, %s)
    """, (tipo, moeda, quantidade, preco, novo_saldo))
    
    conn.commit()
    conn.close()

def checar_preco():
    global entry_price
    try:
        o, h, l, preco_atual, v = get_ohlc_crypto(MOEDA)
        print(f"Preço atual da {MOEDA.upper()}: ${preco_atual}")
        armazenar_ohlc(MOEDA, o, h, l, preco_atual, v)
        
        # Carrega histórico
        opens, highs, lows, closes, volumes = carregar_historico(MOEDA)
        if len(closes) < max(MA_LONGA, RSI_PERIOD, ADX_PERIOD, MACD_SLOW) + 1:
            print("Histórico insuficiente para calcular indicadores. Aguardando mais dados.")
            return
        
        # Calcula MAs (usando closes)
        ma_curta_atual = calcular_ma(closes, MA_CURTA)
        ma_longa_atual = calcular_ma(closes, MA_LONGA)
        ma_curta_anterior = calcular_ma(closes[:-1], MA_CURTA)
        ma_longa_anterior = calcular_ma(closes[:-1], MA_LONGA)
        
        if ma_curta_anterior is None or ma_longa_anterior is None:
            return
        
        # Calcula RSI e ADX
        rsi = calculate_rsi(closes)
        adx = calculate_adx(highs, lows, closes)
        if rsi is None or adx is None:
            return
        
        # Calcula MACD (atual e anterior para detectar crossover)
        macd_line_atual, macd_signal_atual, _ = calculate_macd(closes)
        macd_line_anterior, macd_signal_anterior, _ = calculate_macd(closes[:-1])
        if macd_line_atual is None or macd_line_anterior is None:
            return
        
        # Obtém saldo e quantidade atuais para cálculos dinâmicos (converte Decimal para float)
        conn = conectar_db()
        cursor = conn.cursor()
        cursor.execute("SELECT saldo_usd, quantidade FROM carteira WHERE moeda = %s", (MOEDA,))
        resultado = cursor.fetchone()
        saldo_usd = float(resultado[0]) if resultado else 50.00
        qtd_atual = float(resultado[1]) if resultado else 0.0
        conn.close()
        
        # Detecta crossover com filtros RSI, ADX e MACD
        if (ma_curta_anterior < ma_longa_anterior and ma_curta_atual > ma_longa_atual and
            rsi < RSI_BUY_THRESHOLD and adx > ADX_THRESHOLD and
            macd_line_anterior < macd_signal_anterior and macd_line_atual > macd_signal_atual):
            # Calcula quantidade dinâmica para compra (1% do saldo USD)
            qtd_compra = (saldo_usd * RISK_PCT) / preco_atual if preco_atual > 0 else 0
            if qtd_compra > 0:
                print(f"Sinal de COMPRA confirmado (MA crossover + RSI + ADX + MACD). Comprando {qtd_compra:.8f} {MOEDA.upper()}.")
                atualizar_carteira(MOEDA, qtd_compra, preco_atual, 'COMPRA')
                entry_price = preco_atual  # Define preço de entrada
        
        elif (ma_curta_anterior > ma_longa_anterior and ma_curta_atual < ma_longa_atual and
              rsi > RSI_SELL_THRESHOLD and adx > ADX_THRESHOLD and
              macd_line_anterior > macd_signal_anterior and macd_line_atual < macd_signal_atual):
            # Calcula quantidade dinâmica para venda (1% da quantidade atual)
            qtd_venda = qtd_atual * RISK_PCT
            if qtd_venda > 0:
                print(f"Sinal de VENDA confirmado (MA crossover + RSI + ADX + MACD). Vendendo {qtd_venda:.8f} {MOEDA.upper()}.")
                atualizar_carteira(MOEDA, qtd_venda, preco_atual, 'VENDA')
                if qtd_atual - qtd_venda <= 0:  # Se vendeu tudo, reseta entry
                    entry_price = None
        
        # Checa stop-loss/take-profit se houver posição aberta
        if entry_price is not None and qtd_atual > 0:
            change = (preco_atual - entry_price) / entry_price
            if change <= STOP_LOSS_PCT:
                print("Stop-loss acionado.")
                atualizar_carteira(MOEDA, qtd_atual, preco_atual, 'VENDA')  # Vende tudo
                entry_price = None
            elif change >= TAKE_PROFIT_PCT:
                print("Take-profit acionado.")
                atualizar_carteira(MOEDA, qtd_atual, preco_atual, 'VENDA')  # Vende tudo
                entry_price = None
    except Exception as e:
        print(f"Erro durante checagem: {str(e)}. Continuando...")

# Agende e inicie
schedule.every(INTERVALO / 60).minutes.do(checar_preco)
checar_preco()  # Primeira checagem
while True:
    schedule.run_pending()
    time.sleep(1)