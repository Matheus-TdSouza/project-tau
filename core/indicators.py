# core/indicators.py
"""
Technical indicators identical to the original project-tau,
reorganized as pure functions (no global state).
"""

import statistics
import numpy as np


def calculate_ma(prices: list, periods: int):
    if len(prices) < periods:
        return None
    return statistics.mean(prices[-periods:])


def _ema_array(series: np.ndarray, period: int) -> np.ndarray:
    """Full EMA (array) - internal helper."""
    alpha = 2 / (period + 1)
    ema = np.zeros_like(series, dtype=float)
    ema[0] = series[0]
    for i in range(1, len(series)):
        ema[i] = alpha * series[i] + (1 - alpha) * ema[i - 1]
    return ema


def calculate_rsi(closes: list, period: int = 14):
    if len(closes) < period + 1:
        return None
    arr = np.array(closes, dtype=float)
    deltas = np.diff(arr)
    gains  = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1 + rs))


def calculate_adx(highs: list, lows: list, closes: list, period: int = 14):
    if len(highs) < period + 1:
        return None
    tr, plus_dm, minus_dm = [], [], []

    for i in range(1, len(highs)):
        h, l, pc = highs[i], lows[i], closes[i - 1]
        tr.append(max(h - l, abs(h - pc), abs(l - pc)))
        up   = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm.append(up   if up > down and up > 0   else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)

    atr      = sum(tr[:period]) / period
    p_smooth = sum(plus_dm[:period]) / period
    m_smooth = sum(minus_dm[:period]) / period

    def _di(smooth, atr_): return 100 * smooth / atr_ if atr_ else 0
    def _dx(p, m):
        s = p + m
        return 100 * abs(p - m) / s if s else 0

    adx = _dx(_di(p_smooth, atr), _di(m_smooth, atr))

    for i in range(period, len(tr)):
        atr      = (atr      * (period - 1) + tr[i])       / period
        p_smooth = (p_smooth * (period - 1) + plus_dm[i])  / period
        m_smooth = (m_smooth * (period - 1) + minus_dm[i]) / period
        adx      = (adx      * (period - 1) + _dx(_di(p_smooth, atr), _di(m_smooth, atr))) / period

    return adx


def calculate_macd(closes: list, fast: int = 12, slow: int = 26, signal: int = 9):
    if len(closes) < slow + signal - 1:
        return None, None, None
    arr  = np.array(closes, dtype=float)
    macd = _ema_array(arr, fast) - _ema_array(arr, slow)
    sig  = _ema_array(macd, signal)
    return float(macd[-1]), float(sig[-1]), float(macd[-1] - sig[-1])


def calculate_ema(prices: list, period: int):
    """Single-value EMA of the last `period` prices."""
    if len(prices) < period:
        return None
    arr = np.array(prices, dtype=float)
    return float(_ema_array(arr, period)[-1])


def compute_all(opens, highs, lows, closes, cfg: dict) -> dict:
    """
    Compute all indicators at once and return a dict.
    cfg: dictionary with SHORT_MA, LONG_MA, RSI_PERIOD, ADX_PERIOD,
         MACD_FAST, MACD_SLOW, MACD_SIGNAL.
         Optional: MA_TYPE ('SMA' or 'EMA', default 'SMA').
    """
    ma_fn = calculate_ema if cfg.get('MA_TYPE') == 'EMA' else calculate_ma
    short_ma_cur  = ma_fn(closes,      cfg['SHORT_MA'])
    long_ma_cur   = ma_fn(closes,      cfg['LONG_MA'])
    short_ma_prev = ma_fn(closes[:-1], cfg['SHORT_MA'])
    long_ma_prev  = ma_fn(closes[:-1], cfg['LONG_MA'])
    rsi           = calculate_rsi(closes, cfg['RSI_PERIOD'])
    adx           = calculate_adx(highs, lows, closes, cfg['ADX_PERIOD'])
    macd_cur, sig_cur, hist_cur   = calculate_macd(closes,      cfg['MACD_FAST'], cfg['MACD_SLOW'], cfg['MACD_SIGNAL'])
    macd_prev, sig_prev, _        = calculate_macd(closes[:-1], cfg['MACD_FAST'], cfg['MACD_SLOW'], cfg['MACD_SIGNAL'])

    return {
        'short_ma_cur':  short_ma_cur,
        'long_ma_cur':   long_ma_cur,
        'short_ma_prev': short_ma_prev,
        'long_ma_prev':  long_ma_prev,
        'rsi':           rsi,
        'adx':           adx,
        'macd_cur':      macd_cur,
        'sig_cur':       sig_cur,
        'macd_prev':     macd_prev,
        'sig_prev':      sig_prev,
        'hist':          hist_cur,
    }
