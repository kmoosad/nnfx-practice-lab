"""Vector Trend and Eye Trend Zones with the selected historical BandPass events."""

from functools import partial
import json
from pathlib import Path

from strategies.eye_age_supertrend_v1 import _observe
from strategies.vector_eye_hilbert_v1 import (
    AtrObservation, C1_OUTPUTS, C1_RULE_ID, EventObservation, HISTORY_START,
    LOOKBACK_CANDLES, calculate_c1, calculate_c2, observe_c1_for_pair, sizing_atr,
)

from . import exit


_MANIFEST = json.loads(Path(__file__).with_name("manifest.json").read_bytes())
EXIT_RULE_ID = _MANIFEST["signal_rules"]["exit"]["id"]
# The selected result predates the lab's reversal. Long events close shorts.
EXIT_OUTPUTS = ("doLongExit", "doShortExit")


def observe_exit(candles):
    # Use the common anchored history for all three roles, including BandPass.
    calculate = partial(exit.calculate, **_MANIFEST["parameters"]["exit"])
    return _observe(candles, calculate, EXIT_RULE_ID, EXIT_OUTPUTS)
