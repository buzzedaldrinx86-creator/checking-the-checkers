"""Behavioural checks for metric functions: does the score stay put when it should?

Each check takes metric(predictions, references) -> float and example data. They test
properties, not code, so they work on any library. Several failure types in the casebook
are failures of exactly these properties. A passed check is evidence about the inputs tried,
not a proof.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

Metric = Callable[[Sequence[Any], Sequence[Any]], float]

# Raising one of these on undefined input is an honest answer. Anything else
# (ImportError, TypeError, KeyError, OverflowError ...) is a crash, not a refusal to score.
HONEST_ERRORS: tuple[type[BaseException], ...] = (ValueError, ZeroDivisionError)


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str
    values: list[Any] = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.passed


def _is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def same_score(a: Any, b: Any, tol: float = 1e-9) -> bool:
    """Equal within a relative tolerance. NaN equals NaN; an infinity equals only the same infinity."""
    if a is None or b is None:
        return a is b
    if not (_is_num(a) and _is_num(b)):
        return a == b
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    if math.isinf(a) or math.isinf(b):
        return a == b
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def order_invariant(metric: Metric, preds: Sequence, refs: Sequence, *, trials: int = 20,
                    seed: int = 0, tol: float = 1e-9) -> CheckResult:
    """Shuffling (prediction, reference) pairs together must not change a corpus score."""
    if trials < 1:
        raise ValueError("trials must be at least 1")
    if len(preds) != len(refs) or len(preds) < 2:
        raise ValueError("need at least two aligned (prediction, reference) pairs")
    base = metric(list(preds), list(refs))
    vals = [base]
    for name, idx in [("reversed", list(range(len(preds)))[::-1])] + [
            (f"shuffle {t + 1}", random.Random(seed + t).sample(range(len(preds)), len(preds))) for t in range(trials)]:
        v = metric([preds[i] for i in idx], [refs[i] for i in idx])
        vals.append(v)
        if not same_score(v, base, tol):
            return CheckResult("order_invariant", False, f"score {v!r} after {name}, {base!r} before", vals)
    return CheckResult("order_invariant", True, f"same score over reversal and {trials} shuffles", vals)


def duplication_invariant(metric: Metric, preds: Sequence, refs: Sequence, *, tol: float = 1e-9) -> CheckResult:
    """For a mean-type metric, repeating the whole dataset twice must not change the score.
    Not valid for sums, counts or metrics that depend on dataset size."""
    a = metric(list(preds), list(refs))
    b = metric(list(preds) * 2, list(refs) * 2)
    return CheckResult("duplication_invariant", same_score(a, b, tol), f"{a!r} once, {b!r} doubled", [a, b])


def undefined_not_scored(metric: Metric, bad_preds: Sequence, bad_refs: Sequence, *,
                         control: tuple[Sequence, Sequence]) -> CheckResult:
    """Undefined input (e.g. an empty reference) must give NaN, None or an honest error,
    not a definite score. `control` is valid input of the same shape; it must score as a
    finite number, so a metric that fails on everything cannot pass this check."""
    try:
        c = metric(list(control[0]), list(control[1]))
    except Exception as e:
        return CheckResult("undefined_not_scored", False, f"inconclusive: valid control input raised {type(e).__name__}")
    if not (_is_num(c) and math.isfinite(c)):
        return CheckResult("undefined_not_scored", False, f"inconclusive: valid control input scored {c!r}")
    try:
        v = metric(list(bad_preds), list(bad_refs))
    except HONEST_ERRORS as e:
        return CheckResult("undefined_not_scored", True, f"raised {type(e).__name__} (control scored {c!r})", [c])
    except Exception as e:
        return CheckResult("undefined_not_scored", False, f"crashed with {type(e).__name__}: {e}", [c])
    if v is None or (_is_num(v) and math.isnan(v)):
        return CheckResult("undefined_not_scored", True, f"returned {v!r} (control scored {c!r})", [c, v])
    return CheckResult("undefined_not_scored", False, f"undefined input scored as definite value {v!r}", [c, v])


def run_all(metric: Metric, preds: Sequence, refs: Sequence) -> list[CheckResult]:
    return [order_invariant(metric, preds, refs), duplication_invariant(metric, preds, refs)]
