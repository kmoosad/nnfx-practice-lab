"""C2 practice selection, partial-candle evaluation and entry-only broker effects."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from nnfx_practice.broker import PracticeBroker
from nnfx_practice.c2 import confirm_entry
from nnfx_practice.candles import Candle
from nnfx_practice.config import ConfigurationError
from nnfx_practice.dashboard import create_app
from nnfx_practice.evidence import canonical_json
from nnfx_practice.lifecycle import initialize_qualification
from nnfx_practice.master import run_master
from nnfx_practice.strategy import STRATEGIES, select_strategy
from strategies import t3_bandpass_v1 as baseline
from strategies.t3_bandpass_v1.interface import IndicatorOutput
from .m07_support import EVIDENCE, Service, World
from .support import NotebookCase
from . import test_m02


def definition(mode="current", comparison="source_exact"):
    def condition(operator):
        return dict(left={"operand": "x"}, operator=operator, right={"constant": 0},
                    comparison=comparison)
    return dict(document_type="c2_direction_definition", schema_version=1, mode=mode,
                operands=[dict(key="x", python_name="trend", origin="retained", kind="numeric", domain=None)],
                long=[condition("gt")], short=[condition("lt")], gates=[])


def make_manifest(rule):
    manifest = json.loads(Path(baseline.__file__).with_name("manifest.json").read_bytes())
    encoded = json.dumps(rule, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    reference = {"id": "fixture-artifact", "sha256": "c" * 64}
    manifest.update(strategy_version="synthetic_c2", research_result_id="fixture-c2-result")
    manifest["parameters"]["c2"] = {"scale": 1}
    manifest["conversion_hashes"]["c2"] = "d" * 64
    manifest["signal_rules"]["c2"] = dict(id="fixture-rule", description="Long above zero, short below zero.", definition=rule,
                                          evidence=dict(id="fixture-definition", sha256=sha256(encoded).hexdigest()))
    manifest["research_provenance"].update(baseline_result_id="fixture-baseline",
        result_artifact=reference, plan_artifact=reference, c2_verification=reference)
    manifest["research_provenance"]["roles"]["c2"] = {"title": "Synthetic trend"}
    return manifest


class DirectionChecks(unittest.TestCase):
    def test_independent_partial_snapshots_replay_history_and_preserve_precision(self):
        start = datetime(2026, 11, 15, 22, tzinfo=UTC)
        history = (Candle(start, 1, 3, 1, 3, 1), Candle(start + timedelta(days=1), 2, 2, 2, 2, 1))
        def calculate(candles, *, pair, parameters):
            return IndicatorOutput(tuple(c.timestamp for c in candles),
                                   {"trend": tuple(c.close - 2 for c in candles)})
        strategy = SimpleNamespace(calculate_c2=calculate)
        for mode, comparison, expected in (
            ("current", "source_exact", ("neutral", "short", "long")),
            ("current", "research_9dp", ("neutral", "short", "neutral")),
            ("persistent_current_relationships", "source_exact", ("long", "short", "long")),
        ):
            manifest = make_manifest(definition(mode, comparison))
            for close, direction in zip((2, 1, 2.0000000001), expected, strict=True):
                with self.subTest(mode=mode, comparison=comparison, close=close):
                    candles = (*history[:-1], replace(history[-1], high=3, low=1, close=close))
                    obs = confirm_entry(strategy, manifest, candles, "EUR-USD", "long")
                    self.assertEqual(obs["direction"], direction)
                    self.assertEqual(obs["operands"]["x"], close - 2)


    def test_anchored_history_uses_exposed_outputs_and_current_close(self):
        start = datetime(2026, 10, 1, 21, tzinfo=UTC)
        candles = tuple(Candle(start + timedelta(days=i), 1, 2, 1, 1.5, 1) for i in range(29))
        rule = definition()
        rule["operands"][0]["origin"] = "exposed"
        rule["operands"].append(dict(key="price", kind="numeric", domain=None, origin="candle_close"))
        for side in ("long", "short"):
            rule[side][0]["right"] = {"operand": "price"}
        manifest = make_manifest(rule)
        origin = candles[3].timestamp  # Sunday open in New York.
        manifest["history_initialization"] = {"mode": "anchored", "start": origin.isoformat(),
                                               "calendar": "new_york_weekdays"}
        def calculate(history, **kwargs):
            self.assertEqual(history[0].timestamp, origin)
            self.assertEqual(len(history), 20)
            return IndicatorOutput(tuple(c.timestamp for c in history), {"trend": (2,) * len(history)})
        strategy = SimpleNamespace(calculate_c2=calculate)
        observation = confirm_entry(strategy, manifest, candles, "EUR-USD", "long")
        self.assertEqual(observation["operands"], {"price": 1.5, "x": 2})
        self.assertEqual(observation["decision"], "allowed")
        self.assertEqual(confirm_entry(strategy, manifest, candles[4:], "EUR-USD", "long")["decision"], "c2_error")

    def test_timestamp_alignment_and_conflicting_conditions_fail_the_pair(self):
        start = datetime(2026, 11, 15, 22, tzinfo=UTC)
        candles = (Candle(start, 1, 2, 1, 1.5, 1),)
        rule = definition()
        rule["short"] = rule["long"]
        manifest = make_manifest(rule)
        for timestamp, error in ((start, "conflicting_direction_conditions"),
                                 (start + timedelta(days=1), "c2_timestamp_mismatch")):
            output = IndicatorOutput((timestamp,), {"trend": (1,)})
            strategy = SimpleNamespace(calculate_c2=Mock(return_value=output))
            evidence = confirm_entry(strategy, manifest, candles, "GBP-USD", "long")
            self.assertEqual((evidence["decision"], evidence["error"]), ("c2_error", error))


class C2ControllerChecks(NotebookCase):
    def setUp(self):
        super().setUp()
        self.manifest = make_manifest(definition())
        path = self.root / "config.toml"
        path.write_text(path.read_text().replace('"controller-a"', '"controller-d"')
                        .replace('"notebook-a"', '"notebook-d"').replace('"fixture-v1"', '"synthetic_c2"', 1))
        self.write_private(count=baseline.LOOKBACK_CANDLES)
        package = self.root / "strategies" / "synthetic_c2"
        package.mkdir()
        self.package_manifest = package / "manifest.json"
        self.package_manifest.write_text(json.dumps(self.manifest))
        self.bound = self.binding("controller-d")
        self.world = World(self)
        self.broker = PracticeBroker(self.bound, transport=self.world, now=self.clock.now)
        self.values = {}
        self.c2 = Mock(side_effect=self.calculate)
        self.strategy = SimpleNamespace(__file__=str(package / "__init__.py"),
            LOOKBACK_CANDLES=baseline.LOOKBACK_CANDLES, observe_c1=self.world.observe,
            observe_exit=lambda _: baseline.EventObservation(self.world.exit_signal, baseline.EXIT_RULE_ID, ()),
            sizing_atr=lambda _: baseline.AtrObservation(self.world.atr), calculate_c2=self.c2)
        self.enterContext(patch.dict(STRATEGIES, synthetic_c2=self.strategy))
        initialize_qualification(self.root, "controller-d", self.broker, service=Service(), evidence=EVIDENCE)
        self.db = self.notebook(self.bound)
        self.world.calls.clear()

    def calculate(self, candles, *, pair, parameters):
        self.assertEqual(parameters, {"scale": 1})
        self.assertEqual(self.world.capture, (pair, "new"))
        return IndicatorOutput(tuple(c.timestamp for c in candles),
                               {"trend": (self.values[pair],) * len(candles)})

    def run_controller(self, run_id):
        self.run_id = run_id
        return run_master(self.root, "controller-d", self.broker, evidence=EVIDENCE, run_id=run_id,
                          config_hash="c" * 64, code_hash="d" * 64, elapsed=self.clock.monotonic)

    def decision(self, pair):
        return self.db.execute("SELECT * FROM pair_decisions WHERE run_id=? AND pair=? AND stage='manage_new'",
                               (self.run_id, pair)).fetchone()

    def test_matches_open_two_legs_and_vetoes_stop_before_sizing(self):
        self.values = {"EUR-USD": 1, "GBP-USD": -1, "AUD-USD": -1, "NZD-USD": 0,
                       "USD-CHF": None, "USD-JPY": float("inf")}
        self.world.signals = dict.fromkeys(self.values, "long")
        self.world.signals["GBP-USD"] = "short"
        self.run_controller("c2-mixed")
        for pair, reason in zip(self.values, ("allowed", "allowed", "c2_opposite", "c2_neutral",
                                              "c2_unavailable", "c2_error"), strict=True):
            row = self.decision(pair)
            evidence = json.loads(row["triggers_json"])["c2"]
            self.assertEqual(evidence["decision"], reason)
            self.assertEqual(evidence["rule_id"], "fixture-rule")
            self.assertEqual(row["requested_action"], "enter" if reason == "allowed" else "skip")
            if reason == "allowed":
                self.assertEqual(row["outcome"], "completed")
                self.assertEqual(self.db.execute("SELECT count(*) FROM trade_legs WHERE set_id=?",
                                                 (row["set_id"],)).fetchone()[0], 2)
            else:
                self.assertEqual(row["outcome"], "failed" if reason == "c2_error" else "skipped")
                self.assertIsNone(row["sizing_json"])
                self.assertIsNone(row["set_id"])
                self.assertFalse(any(pair.replace("-", "_") in c.path and "/candles?" not in c.path
                                     for c in self.world.calls))
        self.assertEqual(self.c2.call_count, 6)
        self.assertEqual(sum(c.method == "POST" for c in self.world.calls), 4)
        client = create_app(self.root, now=self.clock.now).test_client()
        page = client.get("/controllers/controller-d/runs/c2-mixed").get_data(as_text=True)
        self.assertIn("C2 was neutral on the entry candle", page)
        journal = client.get("/notebooks/notebook-d").get_data(as_text=True)
        self.assertIn("Entry filter (C2)", journal)
        self.assertIn("Synthetic trend", journal)
        self.assertIn("Long above zero, short below zero.", journal)

    def test_reversal_closes_open_legs_and_veto_expires(self):
        test_m02.ReconciliationChecks.register(self)
        self.world.trades = {str(i): test_m02.open_trade(i, leg=leg, stop_id=str(i + 10))
                             for leg, i in enumerate((40, 41), 1)}
        self.world.open_signal = "short"
        self.world.signals["EUR-USD"] = "short"
        self.values["EUR-USD"] = 1
        self.run_controller("c2-reversal")
        self.assertEqual(self.decision("EUR-USD")["reason"], "c2_opposite")
        self.assertEqual(self.db.execute("SELECT count(*) FROM trade_legs WHERE broker_state='closed'").fetchone()[0], 2)
        self.assertFalse(any(c.method == "POST" for c in self.world.calls))
        self.clock.current += timedelta(days=1)
        self.world.signals.clear()
        self.values["EUR-USD"] = -1
        self.run_controller("c2-next-day")
        self.assertIsNone(self.decision("EUR-USD")["triggers_json"])
        self.c2.assert_called_once()
        self.assertFalse(any(c.method == "POST" for c in self.world.calls))

    def test_invalid_atr_precedes_c2_and_legacy_versions_cannot_start_a_new_experiment(self):
        self.world.atr = 0
        self.world.signals["EUR-USD"] = "long"
        self.run_controller("c2-invalid-atr")
        self.c2.assert_not_called()
        self.assertIsNone(self.decision("EUR-USD")["sizing_json"])
        registry = self.root / "config.toml"
        registry.write_text(registry.read_text().replace("synthetic_c2", "t3_bandpass_v1"))
        legacy = self.root / "strategies" / "t3_bandpass_v1"
        legacy.mkdir()
        (legacy / "manifest.json").write_bytes(Path(baseline.__file__).with_name("manifest.json").read_bytes())
        with self.assertRaisesRegex(ConfigurationError, "qualified C2"):
            select_strategy(self.binding("controller-d"))

    def test_original_practice_bindings_remain_selectable_and_reject_replacement(self):
        for suffix, version in (("a", "t3_bandpass_v1"), ("b", "drm_adaptive_bandpass_v1"),
                                ("c", "eye_age_supertrend_v1")):
            module = STRATEGIES[version]
            experiment = replace(self.bound.experiment, controller_id="practice-" + suffix,
                                 notebook_id="notebook-" + suffix)
            with self.assertRaisesRegex(ConfigurationError, "original strategy"):
                select_strategy(replace(self.bound, experiment=experiment))
            manifest = json.loads(Path(module.__file__).with_name("manifest.json").read_bytes())
            body = canonical_json(manifest)
            bound = replace(self.bound, experiment=replace(experiment, strategy_version=version),
                            connection=replace(self.bound.connection, lookback_candles=module.LOOKBACK_CANDLES),
                            manifest=replace(self.bound.manifest, body=body, hash=sha256(body.encode()).hexdigest(),
                                             lookback_candles=module.LOOKBACK_CANDLES))
            self.assertIs(select_strategy(bound), module)

    def test_invalid_definition_or_missing_calculator_rejected_at_selection(self):
        self.manifest["signal_rules"]["c2"]["definition"]["mode"] = "other"
        self.package_manifest.write_text(json.dumps(self.manifest))
        with self.assertRaises(ConfigurationError):
            select_strategy(self.binding("controller-d"))
        self.package_manifest.write_text(self.bound.manifest.body)
        self.strategy.calculate_c2 = None
        with self.assertRaises(ConfigurationError):
            select_strategy(self.bound)
