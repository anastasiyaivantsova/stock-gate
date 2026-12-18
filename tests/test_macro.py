import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.config import Config
from stockgate.macro import evaluate, posture_from

RULES = Config().raw["macro"]


def daily(values, end="2026-12-11"):
    """values oldest->newest, one per day ending at `end`."""
    e = date.fromisoformat(end)
    return [((e - timedelta(days=len(values) - 1 - i)).isoformat(), v) for i, v in enumerate(values)]


def monthly(values, end_year=2026, end_month=11):
    out, y, m = [], end_year, end_month
    for v in reversed(values):
        out.append((f"{y}-{m:02d}-01", v))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


CALM = dict(
    yield_curve=daily([0.6] * 400),
    sahm=monthly([0.1] * 12),
    hy_spread=daily([3.2] * 200),
    cpi=monthly([300 * (1.02 ** (i / 12)) for i in range(14)]),   # ~2% inflation
)


def test_calm_economy_is_green():
    s = evaluate(CALM, RULES)
    assert [x["warning"] for x in s] == [False, False, False, False]
    assert posture_from(s, RULES)[0] == "Green"


def test_recent_inversion_counts_as_warning():
    data = dict(CALM, yield_curve=daily([-0.3] * 200 + [0.4] * 200))   # inverted ~7 months ago, positive now
    s = {x["key"]: x for x in evaluate(data, RULES)}
    assert s["yield_curve"]["warning"] is True
    assert posture_from(list(s.values()), RULES)[0] == "Yellow"


def test_three_warnings_is_red():
    data = dict(CALM,
                yield_curve=daily([-0.5] * 400),
                sahm=monthly([0.1] * 11 + [0.6]),
                hy_spread=daily([3.5] * 100 + [5.8] * 100))
    p, n, _ = posture_from(evaluate(data, RULES), RULES)
    assert (p, n) == ("Red", 3)


def test_missing_data_never_gives_green():
    p, n, missing = posture_from(evaluate({"yield_curve": CALM["yield_curve"]}, RULES), RULES)
    assert missing == 3 and p == "Yellow"
