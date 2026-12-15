"""Vector Trend — completed-candle conversion of the supplied Pine v6 source.

The supplied source contains no author or license attribution.
Rendering-only support/resistance, shapes and candle painting are omitted.
regimeColor encodes the source palette branch, not cosmetic RGB values.
"""

from math import nan, sqrt
from .context import CalculationContext
from strategies.eye_age_supertrend_v1.interface import Candle, IndicatorOutput
from strategies.eye_age_supertrend_v1.exit_pine_compat import (
    atr, history, ne, nz, pine_max, pine_min, rma, safe_div, true_range,
)


def _source_value(candle, selector):
    o = float(candle.open)
    h = float(candle.high)
    l = float(candle.low)
    c = float(candle.close)
    return {
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "hl2": (h + l) / 2.0,
        "hlc3": (h + l + c) / 3.0,
        "ohlc4": (o + h + l + c) / 4.0,
    }[selector]


def calculate(
    candles,
    *,
    context: CalculationContext,
    src="close",
    alpha=0.12,
    noiseLength=20,
    bandMultiplier=2.7,
    atrLength=14,
    minimumATR=0.8,
    reversalStrength=0.5,
) -> IndicatorOutput:
    prices = tuple(_source_value(candle, src) for candle in candles)

    a2 = alpha * alpha
    c0 = alpha - 0.25 * a2
    c1 = 0.50 * a2
    c2 = -(alpha - 0.75 * a2)
    c3 = 2.0 * (1.0 - alpha)
    c4 = -(1.0 - alpha) * (1.0 - alpha)

    instant_trends = []
    momentums = []
    residual_squares = []
    for i, price in enumerate(prices):
        source1 = nz(history(prices, i, 1), price)
        source2 = nz(history(prices, i, 2), price)
        seed = (price + 2.0 * source1 + source2) / 4.0
        if i < 7:
            instantTrend = seed
        else:
            instantTrend = (
                c0 * price
                + c1 * source1
                + c2 * source2
                + c3 * nz(history(instant_trends, i, 1), seed)
                + c4 * nz(history(instant_trends, i, 2), seed)
            )
        instant_trends.append(instantTrend)
        trigger = 2.0 * instantTrend - nz(
            history(instant_trends, i, 2), instantTrend
        )
        trendMomentum = trigger - instantTrend
        momentums.append(trendMomentum)
        residual = price - instantTrend
        residual_squares.append(residual * residual)

    residual_powers = rma(residual_squares, noiseLength)
    atr_values = atr(candles, atrLength)
    true_ranges = true_range(candles)

    outputs = {
        "trendMomentum_div_atrValue": [],
        "defenseDistance_div_atrValue": [],
        "SQ": [],
        "regimeColor": [],
        "long": [],
        "short": [],
        "buySignal": [],
        "sellSignal": [],
        "buySignal_or_sellSignal": [],
    }
    regimes = outputs["SQ"]
    trails = []
    SQ_state = None
    confirmed = True

    for i, price in enumerate(prices):
        instantTrend = instant_trends[i]
        trendMomentum = momentums[i]
        bullishMomentum = trendMomentum > 0.0
        bearishMomentum = trendMomentum < 0.0

        residualRMS = sqrt(pine_max(
            nz(residual_powers[i], residual_squares[i]), 0.0
        ))
        # NNFX-019: preserve the source ATR floor using this call's instrument tick.
        atrValue = pine_max(
            nz(atr_values[i], true_ranges[i]), context.minimum_tick
        )
        noiseDistance = residualRMS * bandMultiplier
        minimumDistance = atrValue * minimumATR
        defenseDistance = pine_max(noiseDistance, minimumDistance)
        bullishBoundary = instantTrend - defenseDistance
        bearishBoundary = instantTrend + defenseDistance

        # Pine's var initializer executes once, on the first supplied bar.
        if i == 0:
            SQ_state = 1 if price >= instantTrend else -1
        previousSQ = nz(history(regimes, i, 1), SQ_state)
        initialTrail = (
            price - defenseDistance
            if previousSQ == 1
            else price + defenseDistance
        )
        previousTrail = nz(history(trails, i, 1), initialTrail)
        if previousSQ == 1:
            trendTrail = pine_max(previousTrail, bullishBoundary)
        else:
            trendTrail = pine_min(previousTrail, bearishBoundary)

        strongBearishBreak = price < instantTrend - atrValue * reversalStrength
        strongBullishBreak = price > instantTrend + atrValue * reversalStrength
        shortCondition = (
            previousSQ == 1
            and price < trendTrail
            and (bearishMomentum or strongBearishBreak)
        )
        longCondition = (
            previousSQ == -1
            and price > trendTrail
            and (bullishMomentum or strongBullishBreak)
        )
        long = longCondition and confirmed
        short = shortCondition and confirmed

        if long:
            SQ_state = 1
            trendTrail = pine_min(bullishBoundary, price - minimumDistance)
        elif short:
            SQ_state = -1
            trendTrail = pine_max(bearishBoundary, price + minimumDistance)
        else:
            SQ_state = previousSQ

        buySignal = (
            SQ_state == 1
            and ne(nz(history(regimes, i, 1), SQ_state), 1)
            and confirmed
        )
        sellSignal = (
            SQ_state == -1
            and ne(nz(history(regimes, i, 1), SQ_state), -1)
            and confirmed
        )
        # Preserve the categorical source palette branch; RGB styling is omitted.
        regimeColor = "longColor" if SQ_state == 1 else "shortColor"

        trails.append(trendTrail)
        outputs["trendMomentum_div_atrValue"].append(
            safe_div(trendMomentum, atrValue)
        )
        outputs["defenseDistance_div_atrValue"].append(
            safe_div(defenseDistance, atrValue)
        )
        regimes.append(SQ_state)
        outputs["regimeColor"].append(regimeColor)
        outputs["long"].append(long)
        outputs["short"].append(short)
        outputs["buySignal"].append(buySignal)
        outputs["sellSignal"].append(sellSignal)
        outputs["buySignal_or_sellSignal"].append(buySignal or sellSignal)

    return IndicatorOutput(
        timestamps=tuple(candle.timestamp for candle in candles),
        series={name: tuple(values) for name, values in outputs.items()},
    )
