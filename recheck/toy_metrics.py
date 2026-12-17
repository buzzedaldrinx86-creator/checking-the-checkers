"""Toy metrics for the demo and tests: two small metrics with bugs of the kinds found in real evaluation libraries, plus fixed versions.

buggy_corpus_f1: averages a running score, so the result depends on example order
                 (the failure type of OpenCompass #2734, RougeEvaluator).
buggy_overlap:   returns 0.0 when the reference is empty, scoring a data gap as a model failure
                 (the failure type of ragas #2964 and lighteval #1353).
"""
import math


def _f1(p: str, r: str) -> float:
    ps, rs = set(p.split()), set(r.split())
    if not ps or not rs:
        return float("nan")
    inter = len(ps & rs)
    if inter == 0:
        return 0.0
    prec, rec = inter / len(ps), inter / len(rs)
    return 2 * prec * rec / (prec + rec)


def buggy_corpus_f1(preds, refs):
    score = 0.0
    for p, r in zip(preds, refs):
        score = (score + _f1(p, r)) / 2  # running average: order-dependent
    return score


def fixed_corpus_f1(preds, refs):
    vals = [_f1(p, r) for p, r in zip(preds, refs)]
    return sum(vals) / len(vals)


def buggy_overlap(preds, refs):
    vals = [0.0 if math.isnan(v := _f1(p, r)) else v for p, r in zip(preds, refs)]
    return sum(vals) / len(vals)


def fixed_overlap(preds, refs):
    vals = [_f1(p, r) for p, r in zip(preds, refs)]
    return float("nan") if any(math.isnan(v) for v in vals) else sum(vals) / len(vals)


PREDS = ["the cat sat", "a dog ran", "birds fly high"]
REFS = ["the cat sat down", "the dog ran", "fish swim"]

if __name__ == "__main__":
    import sys
    f = fixed_corpus_f1 if "--fixed" in sys.argv else buggy_corpus_f1
    if "order" in sys.argv:
        a, b = f(PREDS, REFS), f(PREDS[::-1], REFS[::-1])
        print("forward", round(a, 6))
        print("reversed", round(b, 6))
        print("ORDER-DEPENDENT" if abs(a - b) > 1e-9 else "order-invariant")
    else:
        print("empty-reference score", buggy_overlap(["a b"], [""]))
