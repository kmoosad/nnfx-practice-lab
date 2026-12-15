"""Regression checks for the selected 8,746-pip experiment on provisional candles."""

from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json
import math
from pathlib import Path

from nnfx_practice.c2 import confirm_entry
from nnfx_practice.candles import Candle
from nnfx_practice.config import ConfigurationError, PERMITTED_PAIRS
from nnfx_practice.manage_open import _observe
from nnfx_practice.qualification import _check_indicator_precisions
from nnfx_practice.signal_actions import exit_reasons
from nnfx_practice.strategy import select_strategy
from strategies import vector_eye_hilbert_v1 as strategy
from .support import NotebookCase


PACKAGE = Path(strategy.__file__).parent
MANIFEST = json.loads((PACKAGE / "manifest.json").read_bytes())


def provisional_window(index, move):
    bars = []
    for day in range(100):
        stamp = strategy.HISTORY_START + timedelta(days=day)
        if stamp.weekday() not in (4, 5):
            price = 1 + .015 * math.sin(len(bars) / 6)
            bars.append(Candle(stamp, price, price + .001, price - .001, price, 1))
        if len(bars) == index + 1:
            break
    last = bars[-1]
    close = last.open + move
    bars[-1] = replace(last, high=max(close, last.high), low=min(close, last.low), close=close)
    padding = tuple(replace(bars[0], timestamp=strategy.HISTORY_START - timedelta(days=i))
                    for i in range(strategy.LOOKBACK_CANDLES - len(bars), 0, -1))
    return padding + tuple(bars)


class VectorEyeHilbertChecks(NotebookCase):
    def test_fresh_entry_and_open_position_use_the_provisional_observations(self):
        for move, c1, c2 in ((0, "no_event", "short"), (.09, "long", "long")):
            window = provisional_window(58, move)
            self.assertEqual(_observe(window, "c1", strategy, pair="EUR-USD").direction, c1)
            gate = confirm_entry(strategy, MANIFEST, window, "EUR-USD", "long")
            self.assertEqual((gate["direction"], gate["decision"]),
                             (c2, "allowed" if move else "c2_opposite"))
        for move, expected in ((0, ()), (.09, ("exit",))):
            window = provisional_window(48, move)
            exit_event = _observe(window, "exit", strategy, pair="CHF-JPY")
            self.assertEqual(exit_reasons("long", c1="no_event", exit_signal=exit_event.direction), expected)
        bad = _observe(window, "c1", strategy, pair="unknown")
        self.assertEqual((bad.direction, bad.error), ("unavailable", "indicator_calculation_failed"))

    def test_qualified_package_can_bind_an_independent_experiment(self):
        self.write_registry(notebook_a="notebook-d")
        path = self.root / "config.toml"
        path.write_text(path.read_text().replace('"controller-a"', '"controller-d"')
                        .replace('"fixture-v1"', '"vector_eye_hilbert_v1"', 1))
        folder = self.root / "strategies" / PACKAGE.name
        folder.mkdir()
        (folder / "manifest.json").write_bytes((PACKAGE / "manifest.json").read_bytes())
        self.write_private(count=strategy.LOOKBACK_CANDLES)
        binding = self.binding("controller-d")
        self.assertIs(select_strategy(binding), strategy)
        for controller, notebook in (("practice-a", "notebook-d"), ("practice-d", "notebook-c")):
            with self.assertRaises(ConfigurationError):
                select_strategy(replace(binding, experiment=replace(binding.experiment, controller_id=controller,
                                                                    notebook_id=notebook)))
        self.assertEqual(MANIFEST["implementation_hashes"],
                         {f.name: sha256(f.read_bytes()).hexdigest() for f in PACKAGE.glob("*.py")})
        for name, digest in MANIFEST["dependency_hashes"].items():
            self.assertEqual(sha256((PACKAGE.parents[1] / name).read_bytes()).hexdigest(), digest)
        self.assertEqual(sha256((PACKAGE / "qualification.json").read_bytes()).hexdigest(),
                         MANIFEST["qualification_report_sha256"])

    def test_intended_account_must_supply_the_minimum_tick_used_for_each_pair(self):
        expected = MANIFEST["instrument_display_precisions"]
        self.assertEqual(set(expected), set(PERMITTED_PAIRS))
        rows = [dict(name=pair.replace("-", "_"), displayPrecision=precision) for pair, precision in expected.items()]
        account = {"instruments": {"evidence": {"body": {"instruments": rows}}}}
        _check_indicator_precisions(account, expected)
        for bad in (rows[1:], rows + [rows[0]], [dict(rows[0], displayPrecision=1)] + rows[1:]):
            with self.assertRaisesRegex(ConfigurationError, "display precision"):
                _check_indicator_precisions({"instruments": {"evidence": {"body": {"instruments": bad}}}}, expected)
