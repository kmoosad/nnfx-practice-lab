"""Explicit, immutable strategy selection for independent practice experiments."""

from hashlib import sha256
import json
from pathlib import Path

from strategies import (
    drm_adaptive_bandpass_v1, eye_age_supertrend_v1, t3_bandpass_v1,
    vector_eye_bandpass_v1, vector_eye_hilbert_v1,
)

from .c2 import validate_c2_package
from .config import ConfigurationError
from .evidence import canonical_json


STRATEGIES = {
    "t3_bandpass_v1": t3_bandpass_v1,
    "drm_adaptive_bandpass_v1": drm_adaptive_bandpass_v1,
    "eye_age_supertrend_v1": eye_age_supertrend_v1,
    "vector_eye_hilbert_v1": vector_eye_hilbert_v1,
    "vector_eye_bandpass_v1": vector_eye_bandpass_v1,
}


# Only the three established experiments open without C2.
LEGACY_BINDINGS = frozenset({
    ("practice-a", "notebook-a", "t3_bandpass_v1"),
    ("practice-b", "notebook-b", "drm_adaptive_bandpass_v1"),
    ("practice-c", "notebook-c", "eye_age_supertrend_v1"),
})


def manifest_for_hash(digest):
    for strategy in STRATEGIES.values():
        manifest = json.loads(Path(strategy.__file__).with_name("manifest.json").read_bytes())
        if sha256(canonical_json(manifest).encode()).hexdigest() == digest:
            return manifest
    raise ConfigurationError("Strategy manifest does not match a qualified packaged version")


def select_strategy(binding):
    strategy = STRATEGIES.get(binding.experiment.strategy_version)
    if strategy is None:
        raise ConfigurationError("Unknown qualified strategy version")
    packaged = json.loads(Path(strategy.__file__).with_name("manifest.json").read_bytes())
    if (binding.manifest.body != canonical_json(packaged)
            or binding.manifest.hash != sha256(binding.manifest.body.encode()).hexdigest()
            or binding.manifest.lookback_candles != strategy.LOOKBACK_CANDLES
            or binding.connection.lookback_candles != strategy.LOOKBACK_CANDLES):
        raise ConfigurationError("Strategy requires its exact qualified manifest and candle count")
    experiment = binding.experiment
    identity = (experiment.controller_id, experiment.notebook_id, experiment.strategy_version)
    if identity not in LEGACY_BINDINGS:
        if any(identity[0] == ctrl or identity[1] == book for ctrl, book, _ in LEGACY_BINDINGS):
            raise ConfigurationError("Existing controller and notebook require their original strategy")
        validate_c2_package(strategy, packaged)
    return strategy
