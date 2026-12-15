"""Selected Vector Trend, Eye Trend Zones and Hilbert Channel research result."""

from functools import partial
import json
from pathlib import Path

from strategies.eye_age_supertrend_v1 import (
    AtrObservation, EventObservation, HISTORY_START, LOOKBACK_CANDLES,
    _observe, c1 as eye_trend_zones, sizing_atr,
)

from . import c1, exit


_MANIFEST = json.loads(Path(__file__).with_name("manifest.json").read_bytes())
C1_RULE_ID = _MANIFEST["signal_rules"]["c1"]["id"]
EXIT_RULE_ID = _MANIFEST["signal_rules"]["exit"]["id"]
C1_OUTPUTS = ("buySignal", "sellSignal")
EXIT_OUTPUTS = ("shortExit", "longExit")


def calculate_c1(candles, *, pair):
    precision = _MANIFEST["instrument_display_precisions"][pair]
    context = c1.CalculationContext(
        pair.replace("-", "/"), _MANIFEST["research_provenance"]["dataset"]["manifest_sha256"],
        10.0 ** -precision,
    )
    return c1.calculate(candles, context=context, **_MANIFEST["parameters"]["c1"])


def observe_c1_for_pair(candles, *, pair):
    return _observe(candles, partial(calculate_c1, pair=pair), C1_RULE_ID, C1_OUTPUTS)


def observe_exit(candles):
    calculate = partial(exit.calculate, **_MANIFEST["parameters"]["exit"])
    return _observe(candles, calculate, EXIT_RULE_ID, EXIT_OUTPUTS)


def calculate_c2(candles, *, pair, parameters):
    return eye_trend_zones.calculate(candles, **parameters)
