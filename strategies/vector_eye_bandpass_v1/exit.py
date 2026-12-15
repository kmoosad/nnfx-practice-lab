"""Adapt the packaged BandPass return type to the anchored event reader."""

from strategies.drm_adaptive_bandpass_v1 import exit as bandpass
from strategies.eye_age_supertrend_v1.interface import IndicatorOutput


def calculate(candles, **parameters):
    output = bandpass.calculate(candles, **parameters)
    return IndicatorOutput(output.timestamps, output.series)
