"""Instrument metadata consumed by the frozen Vector Trend conversion."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CalculationContext:
    instrument: str
    dataset_sha256: str
    minimum_tick: int | float
