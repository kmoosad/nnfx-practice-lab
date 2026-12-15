"""Use a frozen C2 definition on the entry candidate's own candle capture."""

from datetime import datetime
from hashlib import sha256
import json
import re

from .c2_direction import DirectionBlocked, DirectionFailed, evaluate_direction
from .candles import anchored_history
from .config import ConfigurationError


def _artifact(binding):
    return (isinstance(binding["id"], str) and binding["id"].strip()
            and re.fullmatch(r"[0-9a-f]{64}", binding["sha256"]))


def validate_c2_package(strategy, manifest):
    """The packaged manifest is the trusted copy of a qualified research selection."""
    try:
        role = manifest["signal_rules"]["c2"]
        definition = role["definition"]
        # Research artifact hashes include the terminating newline and UTF-8 text.
        raw = json.dumps(definition, ensure_ascii=False, allow_nan=False, sort_keys=True,
                         separators=(",", ":")).encode() + b"\n"
        provenance = manifest["research_provenance"]
        if (not role["id"] or sha256(raw).hexdigest() != role["evidence"]["sha256"]
                or not role["evidence"]["id"] or not provenance["baseline_result_id"]
                or not all(_artifact(provenance[key]) for key in ("result_artifact", "plan_artifact", "c2_verification"))
                or not provenance["roles"]["c2"]["title"]
                or not manifest["conversion_hashes"]["c2"]
                or not isinstance(manifest["parameters"]["c2"], dict)
                or not callable(strategy.calculate_c2)):
            raise ValueError
        operands = definition["operands"]
        if any("domain" not in op or op["kind"] not in ("numeric", "integer", "boolean", "categorical")
               or op["origin"] not in ("retained", "exposed", "candle_close")
               or (op["origin"] != "candle_close" and not op["python_name"]) for op in operands):
            raise ValueError
        for condition in (*definition["long"], *definition["short"]):
            comparison = condition["comparison"]
            operators = ("eq", "ne") if comparison == "exact_state" else ("lt", "gt", "eq", "ne")
            if comparison not in ("research_9dp", "source_exact", "exact_state") or condition["operator"] not in operators:
                raise ValueError
            if any(set(condition[side]) not in ({"operand"}, {"constant"}) for side in ("left", "right")):
                raise ValueError
        evaluate_direction(definition, {op["key"]: () for op in operands})
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ConfigurationError("New strategies require a qualified C2 result and direction definition") from None


def confirm_entry(strategy, manifest, candles, pair, direction):
    """Return one auditable decision for an eligible C1 event. Carry no run state."""
    rule = manifest["signal_rules"]["c2"]
    definition = rule["definition"]
    observation = {"rule_id": rule["id"], "candle_start": candles[-1].timestamp.isoformat()}
    try:
        history = manifest.get("history_initialization")
        if history is not None:
            candles = anchored_history(candles, datetime.fromisoformat(history["start"]))
        try:
            output = strategy.calculate_c2(candles, pair=pair, parameters=manifest["parameters"]["c2"])
        except Exception:
            # A conversion failure belongs to this pair. Broker and notebook operations run outside this boundary.
            return dict(observation, decision="c2_error", error="c2_calculation_failed")
        if output.timestamps != tuple(candle.timestamp for candle in candles):
            raise DirectionFailed("c2_timestamp_mismatch")
        series = {op["key"]: (tuple(c.close for c in candles) if op["origin"] == "candle_close"
                              else output.series[op["python_name"]]) for op in definition["operands"]}
        if any(len(values) != len(candles) for values in series.values()):
            raise DirectionFailed("c2_operand_alignment")
        evaluated = evaluate_direction(definition, series)
    except (DirectionFailed, DirectionBlocked) as failure:
        return dict(observation, decision="c2_error", error=failure.code)
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
        return dict(observation, decision="c2_error", error="c2_calculation_failed")

    current = evaluated.directions[-1]
    if current in ("long", "short"):
        decision = "allowed" if current == direction else "c2_opposite"
    else:
        decision = "c2_" + current
    return dict(observation, decision=decision, direction=current, available=evaluated.available[-1],
                operands={key: values[-1] for key, values in evaluated.operands.items()},
                remembered=evaluated.remembered[-1], gate=evaluated.gate[-1])
