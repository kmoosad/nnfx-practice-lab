"""Replay a selected Vector/Eye experiment against frozen research and sampled partial candles.

Run as a module with the indicator lab on PYTHONPATH, its Python environment, and
the exported result artifacts. --extended holds the four retained OANDA captures.
"""

import argparse
from collections import Counter
import csv
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import patch
from zoneinfo import ZoneInfo

from nnfx import assessment, c2_direction, signals
from nnfx.interface import CalculationContext
from nnfx_practice.c2 import confirm_entry, validate_c2_package
from nnfx_practice.c2_direction import evaluate_direction
from nnfx_practice.candles import Candle
from nnfx_practice.manage_open import _observe
from strategies import vector_eye_bandpass_v1, vector_eye_hilbert_v1
from strategies.eye_age_supertrend_v1 import atr, signals as practice_signals


PACKAGES = {"hilbert": vector_eye_hilbert_v1, "bandpass": vector_eye_bandpass_v1}
DIRECTIONS = {1: "long", -1: "short", 0: "none", None: "unavailable"}


def artifact(path, ref):
    raw = path.read_bytes()
    if path.suffix == ".json":
        # The lab hashes canonical UTF-8 JSON. HTTP exports may escape Unicode.
        raw = (json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    assert sha256(raw).hexdigest() == ref["sha256"], path
    return raw


def frozen_calculators(source, contexts):
    result = {}
    for role, context in contexts.items():
        dependency = next(i["binding"] for i in context["inputs"] if i["name"] == "dependency_1")
        file = "c1_pine_compat.py" if role == "c2" else "exit_pine_compat.py"
        path = Path(atr.__file__).with_name(file)
        helper = ModuleType("nnfx.pine_compat")
        exec(compile(artifact(path, dependency), str(path), "exec"), helper.__dict__)
        with patch.dict(sys.modules, {helper.__name__: helper}):
            path = source / (role + ".py")
            module = ModuleType("frozen_" + role)
            exec(compile(artifact(path, context["candidate"]), str(path), "exec"), module.__dict__)
        result[role] = module.calculate
    return result


def replay_pair(args, strategy, manifest, plan, verification, result, calculators, pair_index):
    roles = {"c1": strategy.C1_OUTPUTS, "exit": strategy.EXIT_OUTPUTS}
    member = plan["pair_members"][pair_index]
    pair = member["pair"]
    code = pair.replace("/", "-")
    name = pair.replace("/", "_")
    source = args.evidence
    input_path = args.lab / "datasets/confirmation-v1" / (name + ".csv")
    rows = csv.DictReader(artifact(input_path, member["member"]).decode().splitlines())
    archive = tuple(Candle(datetime.fromisoformat(r["timestamp"]),
                           *(float(r[k]) for k in ("open", "high", "low", "close")), None) for r in rows)
    def read(suffix, ref):
        return json.loads(artifact(source / (name + "-" + suffix + ".json"), ref))
    base = read("baseline", member["baseline_observations"])
    recorded = read("c2", verification["pairs"][pair_index]["observations"])
    evidence = read("evidence", result["pairs"][pair_index]["evidence"])
    ledger = read("ledger", evidence["ledger"])["entry_decisions"]
    assert archive[0].timestamp == strategy.HISTORY_START
    assert tuple(c.timestamp for c in archive) == tuple(datetime.fromisoformat(r["timestamp"]) for r in base["candles"])
    assert base["pair"] == recorded["pair"] == result["pairs"][pair_index]["pair"] == pair
    params = manifest["parameters"]
    definition = manifest["signal_rules"]["c2"]["definition"]
    operand, = definition["operands"]
    key = operand["key"]
    context = CalculationContext(pair, plan["dataset"]["manifest_sha256"], .001 if pair == "CHF/JPY" else .00001)
    archived_outputs = {"c1": strategy.calculate_c1(archive, pair=code),
                        "exit": strategy.exit.calculate(archive, **params["exit"])}
    for role, names in roles.items():
        output = archived_outputs[role]
        assert output.timestamps == tuple(c.timestamp for c in archive)
        assert {k: [None if isinstance(v, float) and math.isnan(v) else v for v in series]
                for k, series in output.series.items()} == base[role + "_outputs"]
        events = practice_signals.paired_directional_events(output, *names, long_kind="boolean", short_kind="boolean")
        assert [DIRECTIONS[e.direction] for e in events] == [r[role + "_event"] for r in base["candles"]]
    assert list(atr.true_range_and_atr(archive)[1]) == [r["atr"] for r in base["candles"]]
    c2 = strategy.calculate_c2(archive, pair=code, parameters=params["c2"])
    assert c2.timestamps == tuple(c.timestamp for c in archive)
    values = c2.series[operand["python_name"]]
    assert list(values) == recorded["operands"][0]["values"]
    evaluation = evaluate_direction(definition, {key: values})
    for field in ("directions", "available", "gate", "remembered"):
        assert list(getattr(evaluation, field)) == recorded[field]
    for decision in ledger:
        i = decision["index"]
        assert decision["c1_direction"] == base["candles"][i]["c1_event"]
        assert decision["c2_direction"] == evaluation.directions[i]
        if decision["c2_applied"]:
            assert decision["reason"] == ("allowed" if evaluation.directions[i] == decision["c1_direction"] else "c2_opposite")
        else:
            assert i == len(archive) - 1
    counts = Counter()
    def compare(window, history):
        outcomes = {}
        for role, names in roles.items():
            kwargs = {"context": context} if role == "c1" else {}
            expected = calculators[role](history, **params[role], **kwargs)
            events = signals.paired_directional_events(expected, *names, long_kind="boolean", short_kind="boolean")
            obs = _observe(window, role, strategy, pair=code)
            direction = DIRECTIONS[events[-1].direction]
            assert obs.error is None and obs.direction == ("no_event" if direction == "none" else direction)
            assert obs.current == tuple(expected.series[n][-1] for n in names)
            assert obs.previous == tuple(expected.series[n][-2] for n in names)
            outcomes[role] = direction
        # The lab ATR runner requires 2,072 rows. The final ATR needs only the
        # last 14 true ranges and their preceding close.
        tail = history[-15:]
        original_atr = assessment.true_range_and_atr((tail[0],) * (len(archive) - len(tail)) + tail)[1][-1]
        assert strategy.sizing_atr(window).value == original_atr
        output = calculators["c2"](history, **params["c2"])
        expected = c2_direction.evaluate_direction(definition, {key: output.series[operand["python_name"]]})
        direction = expected.directions[-1]
        for candidate in ("long", "short"):
            obs = confirm_entry(strategy, manifest, window, code, candidate)
            verdict = "allowed" if direction == candidate else "c2_opposite"
            assert obs == dict(rule_id=plan["definition_id"], candle_start=history[-1].timestamp.isoformat(),
                               decision=verdict, direction=direction, operands={key: expected.operands[key][-1]},
                               available=expected.available[-1], remembered=expected.remembered[-1], gate=expected.gate[-1])
            if candidate == outcomes["c1"]:
                outcomes["entry"] = verdict
        counts.update([role + "_" + value for role, value in outcomes.items()])
        return outcomes

    # Select timestamps before looking at their provisional outputs. Vary just
    # the final OHLC, keeping every earlier candle and the capture size fixed.
    def partials(bar):
        for close in (bar.open, bar.high, bar.low):
            yield replace(bar, high=max(bar.open, close), low=min(bar.open, close), close=close)

    padding = tuple(replace(archive[0], timestamp=strategy.HISTORY_START - timedelta(days=i))
                    for i in range(strategy.LOOKBACK_CANDLES, 0, -1))
    endpoints = {next(d["index"] for d in ledger if d["reason"] == reason) for reason in ("allowed", "c2_opposite")}
    endpoints.update(next(i for i, row in enumerate(base["candles"]) if i >= plan["evaluation"]["start_index"]
                          and row["exit_event"] == direction) for direction in ("long", "short"))
    changed = 0
    for i in sorted(endpoints):
        scenarios = []
        for bar in partials(archive[i]):
            history = archive[:i] + (bar,)
            window = padding[-(strategy.LOOKBACK_CANDLES - len(history)):] + history
            scenarios.append(compare(window, history))
        changed += any(s != scenarios[0] for s in scenarios[1:])

    raw = (args.extended / (name + "-extended.json")).read_bytes()
    capture = json.loads(raw)
    rows = capture["earlier"]["body"]["candles"] + capture["recent"]["body"]["candles"]
    extended = tuple(Candle(datetime.fromisoformat(r["time"]), *(float(r["mid"][k]) for k in ("o", "h", "l", "c")),
                            r["volume"]) for r in rows)
    ny = ZoneInfo("America/New_York")
    history = tuple(c for c in extended if c.timestamp >= strategy.HISTORY_START and c.timestamp.astimezone(ny).weekday() not in (4, 5))
    assert tuple(replace(c, volume=None) for c in history[:len(archive)]) == archive
    assert history[-1] == extended[-1] and rows[-1]["complete"] is False
    recorded_partial = compare(extended[-strategy.LOOKBACK_CANDLES:], history)
    for bar in partials(extended[-1]):
        compare(extended[-strategy.LOOKBACK_CANDLES:-1] + (bar,), history[:-1] + (bar,))
    return dict(pair=pair, completed_candles=len(archive), decisions=dict(Counter(d["reason"] for d in ledger)),
                synthetic_partial_snapshots=3 * (1 + len(endpoints)), archive_dates_with_changing_outcomes=changed,
                provisional_observations=dict(sorted(counts.items())), extended_input_sha256=sha256(raw).hexdigest(),
                broker_partial=dict(requested_at=capture["recent"]["requested_at"], outcomes=recorded_partial))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exit", choices=PACKAGES, default="hilbert")
    for name in ("lab", "evidence", "extended", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Replay requires assertions enabled")
    strategy = PACKAGES[args.exit]
    manifest = json.loads(Path(strategy.__file__).with_name("manifest.json").read_bytes())
    validate_c2_package(strategy, manifest)
    provenance = manifest["research_provenance"]
    def read(name, ref):
        return json.loads(artifact(args.evidence / (name + ".json"), ref))
    result = read("result", provenance["result_artifact"])
    assert result["result_id"] == manifest["research_result_id"]
    plan = read("plan", result["plan"])
    assert result["plan"] == provenance["plan_artifact"] and result["total_pips"] == provenance["total_pips"]
    assert plan["baseline_result"] == provenance["baseline_result"]
    assert read("baseline-result", plan["baseline_result"])["result_id"] == provenance["baseline_result_id"]
    assert plan["verification"] == provenance["c2_verification"]
    assert plan["definition_id"] == manifest["signal_rules"]["c2"]["id"]
    verification = read("verification", plan["verification"])
    prep = read("preparation", plan["preparation_input"])
    assert read("definition", plan["definition"]) == manifest["signal_rules"]["c2"]["definition"]
    contexts = {"c1": plan["c1"], "exit": plan["exit"], "c2": prep["context"]}
    for role, ctx in contexts.items():
        assert {d["python_name"]: d["value"] for d in ctx["defaults"]} == manifest["parameters"][role]
        saved = provenance["roles"][role]
        assert all(saved[k] == ctx[k] for k in ("candidate", "rule_id", "converted_conversion", "rule_evidence"))
        assert ctx["converted_conversion"]["sha256"] == manifest["conversion_hashes"][role]
        if role != "c2":
            rule = manifest["signal_rules"][role]
            assert rule["id"] == ctx["rule_id"] and rule["evidence"] == ctx["rule_evidence"]
            outputs = {o["output_id"]: o["python_name"] for o in ctx["outputs"]}
            names = tuple(outputs[rule["definition"][side + "_output_id"]] for side in ("long", "short"))
            assert names == (strategy.C1_OUTPUTS if role == "c1" else strategy.EXIT_OUTPUTS)
    calculators = frozen_calculators(args.evidence, contexts)
    rows = [replay_pair(args, strategy, manifest, plan, verification, result, calculators, i)
            for i in range(len(plan["pair_members"]))]
    assert len(rows) == 4
    counts = Counter()
    for row in rows:
        counts.update(row["provisional_observations"])
    assert all(counts[k] for k in ("entry_allowed", "entry_c2_opposite", "exit_long", "exit_short"))
    report = dict(status="passed", source="frozen research, retained broker partial candles and synthetic partial snapshots",
                  result_id=result["result_id"], total_pips=result["total_pips"], qualified_total_candle_count=strategy.LOOKBACK_CANDLES,
                  history_initialization=manifest["history_initialization"], pairs=rows)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
