# This source code is subject to the terms of the Mozilla Public License 2.0 at https://mozilla.org/MPL/2.0/
# © blackcat1402
# [blackcat] L2 Ehlers Hilbert Channel Breakout Trading System -- V2
# Source core algorithm attribution: John F. Ehlers.
# NNFX completed-candle calculation conversion; source Pine version 6.

import math
from strategies.eye_age_supertrend_v1.interface import Candle, IndicatorOutput
from strategies.eye_age_supertrend_v1.exit_pine_compat import (
    atr, exact_int, history, ne, nz, pine_max, pine_min, safe_div,
)


def hilbertPeriod(src):
    """Source-specific Hilbert recurrence, with fresh written-call state."""
    PI = 2.0 * math.asin(1.0)
    names = (
        'smoother', 'detrender', 'i1', 'q1', 'jI', 'jQ',
        'i2', 'q2', 'x1', 'x2', 'y1', 'y2', 're', 'im', 'period',
    )
    state = {name: 0.0 for name in names}
    committed = {name: [] for name in names}
    result = []
    for bar, current in enumerate(src):
        if bar > 5:
            state['smoother'] = (
                4 * current + 3 * nz(history(src, bar, 1))
                + 2 * nz(history(src, bar, 2)) + nz(history(src, bar, 3))
            ) / 10
            state['detrender'] = (
                .25 * state['smoother']
                + .75 * nz(history(committed['smoother'], bar, 2))
                - .75 * nz(history(committed['smoother'], bar, 4))
                - .25 * nz(history(committed['smoother'], bar, 6))
            ) * (.046 * nz(history(committed['period'], bar, 1)) + .332)
            state['q1'] = (
                .25 * state['detrender']
                + .75 * nz(history(committed['detrender'], bar, 2))
                - .75 * nz(history(committed['detrender'], bar, 4))
                - .25 * nz(history(committed['detrender'], bar, 6))
            ) * (.046 * nz(history(committed['period'], bar, 1)) + .332)
            state['i1'] = nz(history(committed['detrender'], bar, 3))
            state['jI'] = (
                .25 * state['i1']
                + .75 * nz(history(committed['i1'], bar, 2))
                - .75 * nz(history(committed['i1'], bar, 4))
                - .25 * nz(history(committed['i1'], bar, 6))
            )
            state['jQ'] = (
                .25 * state['q1']
                + .75 * nz(history(committed['q1'], bar, 2))
                - .75 * nz(history(committed['q1'], bar, 4))
                - .25 * nz(history(committed['q1'], bar, 6))
            )
            state['i2'] = state['i1'] - state['jQ']
            state['q2'] = state['q1'] + state['jI']
            state['i2'] = .15 * state['i2'] + .85 * nz(history(committed['i2'], bar, 1))
            state['q2'] = .15 * state['q2'] + .85 * nz(history(committed['q2'], bar, 1))
            state['x1'] = state['i2'] * nz(history(committed['i2'], bar, 1))
            state['x2'] = state['i2'] * nz(history(committed['q2'], bar, 1))
            state['y1'] = state['q2'] * nz(history(committed['q2'], bar, 1))
            state['y2'] = state['q2'] * nz(history(committed['i2'], bar, 1))
            state['re'] = state['x1'] + state['y1']
            state['im'] = state['x2'] - state['y2']
            state['re'] = .2 * state['re'] + .8 * nz(history(committed['re'], bar, 1))
            state['im'] = .2 * state['im'] + .8 * nz(history(committed['im'], bar, 1))
            atanVal = (
                math.atan(safe_div(state['im'], state['re']))
                if ne(state['im'], 0) and ne(state['re'], 0) else 0.0
            )
            state['period'] = safe_div(2 * PI, atanVal) if ne(atanVal, 0) else state['period']
            prior_period = nz(history(committed['period'], bar, 1))
            state['period'] = 1.5 * prior_period if state['period'] > 1.5 * prior_period else state['period']
            state['period'] = .67 * prior_period if state['period'] < .67 * prior_period else state['period']
            state['period'] = 6 if state['period'] < 6 else state['period']
            state['period'] = 50 if state['period'] > 50 else state['period']
            state['period'] = .2 * state['period'] + .8 * prior_period
        # These vars are declared outside the conditional and commit every call.
        for name in names:
            committed[name].append(state[name])
        result.append(state['period'])
    return tuple(result)


def _price_series(candles, selector):
    values = []
    for candle in candles:
        if selector == 'open':
            value = float(candle.open)
        elif selector == 'high':
            value = float(candle.high)
        elif selector == 'low':
            value = float(candle.low)
        elif selector == 'close':
            value = float(candle.close)
        elif selector == 'hl2':
            value = (float(candle.high) + float(candle.low)) / 2
        elif selector == 'hlc3':
            value = (float(candle.high) + float(candle.low) + float(candle.close)) / 3
        else:  # ohlc4; parameter-domain validation belongs to the common boundary.
            value = (float(candle.open) + float(candle.high) + float(candle.low) + float(candle.close)) / 4
        values.append(value)
    return tuple(values)


def calculate(
    candles, *,
    PriceInput='hl2',
    ChannelModeInput='Adaptive (Hilbert)',
    entryKInput=1.0,
    exitKInput=1.0,
    entryValInput=15,
    exitValInput=15,
    minLenInput=3,
    maxLenInput=50,
    triggerInput='High / Low',
    enableShortInput=True,
    confirmOnCloseInput=True,
    useExclusivityInput=True,
    allowReversalInput=False,
    cooldownBarsInput=0,
    useChannelExitInput=True,
    useMidExitInput=False,
    useRiskExitInput=True,
    atrLenInput=14,
    slMultInput=2.0,
    tpMultInput=3.0,
):
    # NNFX-014: rendering switches, notification delivery and dashboard-only
    # statistics are omitted. Numeric plot data and color states are unmasked.
    output_names = (
        'upperChannel', 'lowerChannel', 'midChannel',
        'lastEntryLevel', 'lastExitLevel', 'slLevel', 'tpLevel',
        'periodVal', 'entryLen', 'exitLen', 'posState',
        'distUpperPct', 'distLowerPct', 'channelWidthPct', 'cumPnlPct',
        'bandFill', 'positionBackground',
        'longBreak', 'shortBreak', 'longEntry', 'shortEntry',
        'longExit', 'shortExit', 'slHit', 'tpHit',
    )
    series = {name: [] for name in output_names}
    high = tuple(float(c.high) for c in candles)
    low = tuple(float(c.low) for c in candles)
    close = tuple(float(c.close) for c in candles)
    periods = hilbertPeriod(_price_series(candles, PriceInput))
    volatility = atr(candles, atrLenInput)
    adaptiveMode = ChannelModeInput == 'Adaptive (Hilbert)'
    useCloseTrigger = triggerInput == 'Close'

    posState = 0
    entryDir = 0
    entryPrice = math.nan
    barsInTrade = 0
    lastSignalBar = -1
    cumMult = 1.0
    lastEntryLevel = math.nan
    lastExitLevel = math.nan

    for bar in range(len(candles)):
        periodVal = periods[bar]
        entryLenF = entryKInput * periodVal if adaptiveMode else float(entryValInput)
        exitLenF = exitKInput * periodVal if adaptiveMode else float(exitValInput)
        # int is the explicit source cast, not an implicit rounding repair.
        entryLen = exact_int(int(pine_min(pine_max(entryLenF + .5, float(minLenInput)), float(maxLenInput)) if adaptiveMode else entryLenF + .5))
        exitLen = exact_int(int(pine_min(pine_max(exitLenF + .5, float(minLenInput)), float(maxLenInput)) if adaptiveMode else exitLenF + .5))
        upperChannel = math.nan
        lowerChannel = math.nan
        if bar >= entryLen:
            hi = history(high, bar, 1)
            # Pine chooses the loop direction from the endpoints. A length of
            # one executes count=2,1; do not replace this with an empty loop.
            counts = range(2, entryLen + 1) if entryLen >= 2 else range(2, entryLen - 1, -1)
            for count in counts:
                hi = pine_max(hi, history(high, bar, exact_int(count)))
            upperChannel = hi
        if bar >= exitLen:
            lo = history(low, bar, 1)
            counts = range(2, exitLen + 1) if exitLen >= 2 else range(2, exitLen - 1, -1)
            for count in counts:
                lo = pine_min(lo, history(low, bar, exact_int(count)))
            lowerChannel = lo
        midChannel = (upperChannel + lowerChannel) / 2 if not math.isnan(upperChannel) and not math.isnan(lowerChannel) else math.nan
        current_close = close[bar]
        longBreak = not math.isnan(upperChannel) and (current_close > upperChannel if useCloseTrigger else high[bar] > upperChannel)
        shortBreak = not math.isnan(lowerChannel) and (current_close < lowerChannel if useCloseTrigger else low[bar] < lowerChannel)

        # Risk levels and hit tests deliberately precede this bar's transition.
        atrVal = volatility[bar]
        slLevel = entryPrice - entryDir * slMultInput * atrVal if not math.isnan(entryPrice) and ne(entryDir, 0) else math.nan
        tpLevel = entryPrice + entryDir * tpMultInput * atrVal if not math.isnan(entryPrice) and ne(entryDir, 0) else math.nan
        slHit = ne(entryDir, 0) and barsInTrade >= 1 and not math.isnan(slLevel) and (low[bar] <= slLevel if entryDir == 1 else high[bar] >= slLevel)
        tpHit = ne(entryDir, 0) and barsInTrade >= 1 and not math.isnan(tpLevel) and (high[bar] >= tpLevel if entryDir == 1 else low[bar] <= tpLevel)
        riskExit = useRiskExitInput and (slHit or tpHit)
        bandLongExit = useChannelExitInput and posState == 1 and not math.isnan(lowerChannel) and current_close < lowerChannel
        bandShortExit = useChannelExitInput and posState == -1 and not math.isnan(upperChannel) and current_close > upperChannel
        midLongExit = useMidExitInput and posState == 1 and not math.isnan(midChannel) and current_close < midChannel
        midShortExit = useMidExitInput and posState == -1 and not math.isnan(midChannel) and current_close > midChannel
        longExitSrc = (bandLongExit or midLongExit or riskExit) and posState == 1
        shortExitSrc = (bandShortExit or midShortExit or riskExit) and posState == -1

        # Completed candles establish isconfirmed=True, not chart-only state.
        sigOK = (not confirmOnCloseInput) or True
        cooldownOK = lastSignalBar < 0 or bar - lastSignalBar >= cooldownBarsInput
        rawLongEntry = longBreak and sigOK and cooldownOK and (ne(posState, 1) if allowReversalInput else posState == 0)
        rawShortEntry = enableShortInput and shortBreak and sigOK and cooldownOK and (ne(posState, -1) if allowReversalInput else posState == 0)
        rawLongExit = longExitSrc and sigOK
        rawShortExit = shortExitSrc and sigOK
        # Preserve the executable source ordering, not its 'exit wins' comment.
        longExit = rawLongExit and not rawLongEntry and not rawShortEntry if useExclusivityInput else rawLongExit
        shortExit = rawShortExit and not rawLongEntry and not rawShortEntry if useExclusivityInput else rawShortExit
        longEntry = rawLongEntry and not longExit and not shortExit if useExclusivityInput else rawLongEntry
        shortEntry = rawShortEntry and not longExit and not shortExit if useExclusivityInput else rawShortEntry

        tradePnlPct = 0.0
        closedTrade = False
        if longEntry:
            if posState == -1:
                tradePnlPct = safe_div(current_close - entryPrice, entryPrice) * -100
                closedTrade = True
            posState = 1
            entryDir = 1
            entryPrice = current_close
            barsInTrade = 0
            lastSignalBar = bar
            lastEntryLevel = upperChannel
        elif shortEntry:
            if posState == 1:
                tradePnlPct = safe_div(current_close - entryPrice, entryPrice) * 100
                closedTrade = True
            posState = -1
            entryDir = -1
            entryPrice = current_close
            barsInTrade = 0
            lastSignalBar = bar
            lastEntryLevel = lowerChannel
        elif longExit or shortExit:
            tradePnlPct = 0.0 if math.isnan(entryPrice) else safe_div(current_close - entryPrice, entryPrice) * 100 * entryDir
            closedTrade = True
            posState = 0
            entryDir = 0
            entryPrice = math.nan
            barsInTrade = 0
            lastSignalBar = bar
            lastExitLevel = lowerChannel if longExit else upperChannel
        if closedTrade:
            cumMult *= 1 + tradePnlPct / 100
        if ne(posState, 0):
            barsInTrade += 1
        cumPnlPct = (cumMult - 1) * 100
        distUpperPct = safe_div(upperChannel - current_close, current_close) * 100 if not math.isnan(upperChannel) and ne(current_close, 0) else math.nan
        distLowerPct = safe_div(current_close - lowerChannel, current_close) * 100 if not math.isnan(lowerChannel) and ne(current_close, 0) else math.nan
        channelWidthPct = safe_div(upperChannel - lowerChannel, current_close) * 100 if not math.isnan(upperChannel) and not math.isnan(lowerChannel) and ne(current_close, 0) else math.nan

        # Exact color representation: hexadecimal RGB followed by Pine transparency.
        bandFill = '#0ecb81@88' if posState == 1 else '#f6465d@88' if posState == -1 else '#787b86@93'
        positionBackground = '#0ecb81@92' if posState == 1 else '#f6465d@92' if posState == -1 else None
        values = {
            'upperChannel': upperChannel, 'lowerChannel': lowerChannel,
            'midChannel': midChannel, 'lastEntryLevel': lastEntryLevel,
            'lastExitLevel': lastExitLevel, 'slLevel': slLevel, 'tpLevel': tpLevel,
            'periodVal': periodVal, 'entryLen': float(entryLen),
            'exitLen': float(exitLen), 'posState': float(posState),
            'distUpperPct': distUpperPct, 'distLowerPct': distLowerPct,
            'channelWidthPct': channelWidthPct, 'cumPnlPct': cumPnlPct,
            'bandFill': bandFill, 'positionBackground': positionBackground,
            'longBreak': longBreak, 'shortBreak': shortBreak,
            'longEntry': longEntry, 'shortEntry': shortEntry,
            'longExit': longExit, 'shortExit': shortExit,
            'slHit': slHit, 'tpHit': tpHit,
        }
        for name in output_names:
            series[name].append(values[name])
    return IndicatorOutput(
        timestamps=tuple(c.timestamp for c in candles),
        series={name: tuple(series[name]) for name in output_names},
    )
