# core/strategy_aggressive.py
"""
AGGRESSIVE Strategy - Project-Tau
─────────────────────────────────────────────────────────────────────────────
Differences compared to the conservative strategy:

    Conservative                  Aggressive
  ─────────────────────────────────────────────────────
    4 mandatory filters           2 out of 3 filters are enough
    RSI < 30 (oversold)           RSI < 45 (early momentum)
    ADX > 30 (strong trend)       ADX > 18 (moderate trend)
    Mandatory MA crossover        MA crossover OR MACD crossover
    5 min timeframe               1 min timeframe (faster candles)
    1% risk / trade               3% risk / trade
    Max 10% exposure              Max 30% exposure
    Stop-loss  -2%                Stop-loss  -1%   (faster exit)
    Take-profit +5%               Take-profit +1.5% (locks profit earlier)
─────────────────────────────────────────────────────────────────────────────
"""


def generate_signal(ind: dict, cfg: dict) -> str:
    """
    Return 'BUY', 'SELL' or 'HOLD'.

    Logic: signal triggers if at least 2 out of 3 groups agree.

    Group 1 - Price momentum (MA crossover)
    Group 2 - Trend momentum (MACD crossover)
    Group 3 - Strength + not overbought/oversold (ADX + RSI)
    """
    required = ['short_ma_cur', 'long_ma_cur', 'short_ma_prev', 'long_ma_prev',
                'rsi', 'adx', 'macd_cur', 'sig_cur', 'macd_prev', 'sig_prev']
    if any(ind.get(k) is None for k in required):
        return 'HOLD'

    # ── Group 1: MA crossover ───────────────────────────────────────────────
    ma_cross_up   = (ind['short_ma_prev'] < ind['long_ma_prev'] and
                     ind['short_ma_cur']  > ind['long_ma_cur'])
    ma_cross_down = (ind['short_ma_prev'] > ind['long_ma_prev'] and
                     ind['short_ma_cur']  < ind['long_ma_cur'])

    # ── Group 2: MACD crossover ─────────────────────────────────────────────
    macd_cross_up   = (ind['macd_prev'] < ind['sig_prev'] and
                       ind['macd_cur']  > ind['sig_cur'])
    macd_cross_down = (ind['macd_prev'] > ind['sig_prev'] and
                       ind['macd_cur']  < ind['sig_cur'])

    # ── Group 3: ADX + RSI ──────────────────────────────────────────────────
    trend_ok   = ind['adx'] > cfg['ADX_THRESHOLD']        # ADX > 18
    rsi_buy_ok = ind['rsi'] < cfg['RSI_BUY_THRESHOLD']    # RSI < 45
    rsi_sel_ok = ind['rsi'] > cfg['RSI_SELL_THRESHOLD']   # RSI > 55

    # ── BUY score (2 out of 3 groups) ───────────────────────────────────────
    buy_score = sum([ma_cross_up, macd_cross_up, (trend_ok and rsi_buy_ok)])
    if buy_score >= 2:
        return 'BUY'

    # ── SELL score (2 out of 3 groups) ──────────────────────────────────────
    sell_score = sum([ma_cross_down, macd_cross_down, (trend_ok and rsi_sel_ok)])
    if sell_score >= 2:
        return 'SELL'

    # ── Extra signal: extreme RSI with MACD confirmation (fast entry) ───────
    if ind['rsi'] < 25 and macd_cross_up:
        return 'BUY'
    if ind['rsi'] > 75 and macd_cross_down:
        return 'SELL'

    return 'HOLD'
