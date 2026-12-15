"""C2 v1 completed-candle direction, independent of indicator and trade state."""
from dataclasses import dataclass
import math

# The packaged comparison helper is byte-identical to the lab dependency.
from strategies.t3_bandpass_v1.comparisons import compare_signal_numbers


class DirectionBlocked(ValueError):
    """Unsupported preparation or an unavailable exact input."""

    def __init__(self, code, detail=None):
        self.code = code
        self.detail = detail
        super().__init__(code + (': ' + detail if detail else ''))


class DirectionFailed(ValueError):
    """Invalid calculation evidence, state or preservation."""

    def __init__(self, code, detail=None):
        self.code = code
        self.detail = detail
        super().__init__(code + (': ' + detail if detail else ''))


def same_state(left, right):
    # Numeric categorical states may be integers or floats; Boolean is distinct.
    return (type(left) is type(right) and left == right or
            type(left) in (int, float) and type(right) in (int, float) and left == right)


def typed_value(value, kind, domain=None):
    """Normalize controlled numeric NaN only; never coerce a declared value."""
    if value is None:
        return None
    numeric = type(value) in (int, float)
    if kind in ('numeric', 'integer') and numeric:
        try:
            if kind == 'numeric' and math.isnan(value):
                return None
            valid = math.isfinite(value) and (kind != 'integer' or type(value) is int)
        except (OverflowError, TypeError):
            valid = False
    elif kind == 'boolean':
        valid = type(value) is bool
    elif kind == 'categorical':
        valid = type(value) in (str, int, float) and (not numeric or math.isfinite(value))
    else:
        valid = False
    if not valid:
        raise DirectionFailed('invalid_operand_value', kind)
    if domain is not None and not any(same_state(value, item) for item in domain):
        raise DirectionFailed('invalid_direction_state')
    return value


def condition_value(condition, values):
    def term(spec):
        return values[spec['operand']] if 'operand' in spec else spec['constant']
    left, right = term(condition['left']), term(condition['right'])
    if condition['comparison'] == 'exact_state':
        equal = same_state(left, right)
        if condition['operator'] not in ('eq', 'ne'):
            raise DirectionFailed('invalid_state_comparison')
        return equal if condition['operator'] == 'eq' else not equal
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (left, right)):
        raise DirectionFailed('invalid_numeric_comparison')
    if condition['comparison'] == 'research_9dp':
        relation = compare_signal_numbers(left, right)
    elif condition['comparison'] == 'source_exact':
        relation = (left > right) - (left < right)
    else:
        raise DirectionFailed('unknown_comparison_mode')
    return {'lt': relation < 0, 'gt': relation > 0, 'eq': relation == 0, 'ne': relation != 0}[condition['operator']]


@dataclass(frozen=True)
class DirectionEvaluation:
    directions: tuple[str, ...]
    remembered: tuple[str | None, ...]
    gate: tuple[bool | None, ...]
    available: tuple[bool, ...]
    operands: dict[str, tuple]


def evaluate_direction(definition, series):
    """Evaluate from index zero on every call; series are keyed by operand key."""
    if definition.get('document_type') != 'c2_direction_definition' or definition.get('schema_version') != 1:
        raise DirectionBlocked('direction_version_unsupported')
    persistent = definition['mode'] == 'persistent_current_relationships'
    if definition['mode'] not in ('current', 'persistent_current_relationships'):
        raise DirectionBlocked('direction_mode_unsupported')
    operands = definition['operands']
    keys = [o['key'] for o in operands]
    if not keys or len(set(keys)) != len(keys) or set(series) != set(keys):
        raise DirectionFailed('operand_binding_mismatch')
    if len({len(series[key]) for key in keys}) != 1:
        raise DirectionFailed('unaligned_series')
    by_key = {o['key']: o for o in operands}
    for key in definition['gates']:
        if key not in by_key or by_key[key]['kind'] != 'boolean':
            raise DirectionFailed('invalid_gate_binding')
    referenced = set(definition['gates'])
    for condition in definition['long'] + definition['short']:
        for term in (condition['left'], condition['right']):
            if 'operand' in term:
                referenced.add(term['operand'])
    if referenced != set(keys) or not definition['long'] or not definition['short']:
        raise DirectionFailed('condition_binding_mismatch')
    normalized = {o['key']: tuple(typed_value(v, o['kind'], o['domain']) for v in series[o['key']])
                  for o in operands}
    directions, remembered, gates, available = [], [], [], []
    state = 'neutral'
    for index in range(len(normalized[keys[0]])):
        values = {key: normalized[key][index] for key in keys}
        # Validate ALL required values before considering gates or missingness.
        ready = all(value is not None for value in values.values())
        gate = None if any(values[k] is None for k in definition['gates']) else all(values[k] for k in definition['gates'])
        if ready:
            long = all(condition_value(c, values) for c in definition['long'])
            short = all(condition_value(c, values) for c in definition['short'])
            if long and short:
                raise DirectionFailed('conflicting_direction_conditions')
            if long:
                state = 'long'
            elif short:
                state = 'short'
            elif not persistent:
                state = 'neutral'
            direction = state if gate else 'neutral'
        else:
            direction = 'unavailable'
        directions.append(direction)
        remembered.append(state if persistent else None)
        gates.append(gate)
        available.append(ready)
    return DirectionEvaluation(tuple(directions), tuple(remembered), tuple(gates), tuple(available), normalized)
