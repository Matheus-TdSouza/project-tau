# core/strategy.py
"""
Conservative project-tau strategy:
MA crossover + RSI + ADX + MACD (all filters are mandatory).
"""


def generate_signal(ind: dict, cfg: dict) -> str:
    """
    Receives the indicator dictionary (compute_all) and config.
    Returns 'BUY', 'SELL' or 'HOLD'.
    """
    # Ensure all indicators are available
    required = ['short_ma_cur', 'long_ma_cur', 'short_ma_prev', 'long_ma_prev',
                'rsi', 'adx', 'macd_cur', 'sig_cur', 'macd_prev', 'sig_prev']
    if any(ind.get(k) is None for k in required):
        return 'HOLD'

    ma_cross_up   = ind['short_ma_prev'] < ind['long_ma_prev'] and ind['short_ma_cur'] > ind['long_ma_cur']
    ma_cross_down = ind['short_ma_prev'] > ind['long_ma_prev'] and ind['short_ma_cur'] < ind['long_ma_cur']
    macd_cross_up   = ind['macd_prev'] < ind['sig_prev'] and ind['macd_cur'] > ind['sig_cur']
    macd_cross_down = ind['macd_prev'] > ind['sig_prev'] and ind['macd_cur'] < ind['sig_cur']

    trend_ok = ind['adx'] > cfg['ADX_THRESHOLD']

    if (ma_cross_up and macd_cross_up and
            ind['rsi'] < cfg['RSI_BUY_THRESHOLD'] and trend_ok):
        return 'BUY'

    if (ma_cross_down and macd_cross_down and
            ind['rsi'] > cfg['RSI_SELL_THRESHOLD'] and trend_ok):
        return 'SELL'

    return 'HOLD'
