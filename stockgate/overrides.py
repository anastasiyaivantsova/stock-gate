"""Analyst overrides: the human judgment layer.

How it works
  * An override is saved with a required written reason, tags, and a snapshot of the numbers.
  * Same ticker + same check + same fiscal year  -> the override is applied automatically.
  * A new 10-K (new fiscal year)                 -> the old override is shown as "stale" and NOT applied:
                                                    the numbers changed, so a human has to look again.
  * Other tickers failing the same check with a similar profile -> shown as a hint, never auto-applied.
  * Override stats per check -> if a check gets overridden most of the time, its threshold is probably wrong.
"""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

OVERRIDES_PATH = Path(__file__).resolve().parent.parent / "results" / "overrides.jsonl"
SCREENS_PATH = Path(__file__).resolve().parent.parent / "results" / "screens.jsonl"

TAG_OPTIONS = [
    "Legacy write-offs / old losses",
    "Turnaround — current numbers improving",
    "Buyback-driven (negative equity)",
    "One-off charge / litigation",
    "Data or tag issue in filing",
    "Normal for this sector",
]

# what a failed/warned check can be overridden to: (status, severity)
TARGETS = {"PASS": ("PASS", 0), "WARN (1 pt)": ("WARN", 1), "WARN (2 pts)": ("WARN", 2)}

SIMILARITY_MIN = 0.75


def _load(path):
    if not path.exists():
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def load_overrides():
    return _load(OVERRIDES_PATH)


def signature(checks, exclude_id):
    """Profile of a stock = status of every OTHER check. Used to find similar past cases."""
    return sorted(f"{c['id']}:{c['status']}" for c in checks if c["id"] != exclude_id)


def _similarity(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def add_override(result, check_id, target_label, reason, tags):
    if len(reason.strip()) < 20:
        raise ValueError("Write at least a sentence explaining why (20+ characters).")
    check = next(c for c in result["checks"] if c["id"] == check_id)
    status, severity = TARGETS[target_label]
    entry = dict(
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ticker=result["ticker"], company=result["company"], sector=result["sector"],
        fiscal_year=str(result["latest_fiscal_year"]), posture=result["posture"],
        config_version=result["config_version"],
        check_id=check_id, check_name=check["name"],
        original_status=check.get("original_status", check["status"]),
        original_value=check["value"], threshold=check["threshold"],
        new_status=status, new_severity=severity,
        reason=reason.strip(), tags=list(tags),
        profile=signature(result["checks"], check_id),
        inputs=check["inputs"],
    )
    OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OVERRIDES_PATH, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")
    return entry


def apply_overrides(result, gate):
    """Mutates result['checks'] in place for active overrides; recomputes the verdict.

    Adds to each check: 'override' (active), 'stale_override' (older fiscal year), 'similar_cases'.
    """
    if not result["checks"]:
        return result
    all_ovr = load_overrides()
    fy = str(result["latest_fiscal_year"])
    original_verdict = result["verdict"]
    any_applied = False

    for c in result["checks"]:
        mine = [o for o in all_ovr if o["ticker"] == result["ticker"] and o["check_id"] == c["id"]]
        active = [o for o in mine if o["fiscal_year"] == fy]
        stale = [o for o in mine if o["fiscal_year"] != fy]
        c["override"] = active[-1] if active else None
        c["stale_override"] = stale[-1] if stale else None
        if c["override"] and c["status"] in ("FAIL", "WARN", "MISSING"):
            c["original_status"], c["original_severity"] = c["status"], c["severity"]
            c["status"], c["severity"] = c["override"]["new_status"], c["override"]["new_severity"]
            any_applied = True

        c["similar_cases"] = []
        if c["status"] in ("FAIL", "WARN") and not c["override"]:
            sig = signature(result["checks"], c["id"])
            for o in all_ovr:
                if o["check_id"] != c["id"] or o["ticker"] == result["ticker"]:
                    continue
                sim = _similarity(sig, o["profile"])
                if sim >= SIMILARITY_MIN:
                    c["similar_cases"].append(dict(similarity=round(sim, 2), **{k: o[k] for k in
                        ("ticker", "fiscal_year", "created_at", "new_status", "new_severity", "reason", "tags")}))
            c["similar_cases"].sort(key=lambda x: -x["similarity"])
            c["similar_cases"] = c["similar_cases"][:3]

    if any_applied:
        verdict, why = gate.decide(_as_objects(result["checks"]))
        result["original_verdict"] = original_verdict
        result["verdict"] = verdict
        result["why"] = f"{why} (rule-based verdict was {original_verdict}; analyst override applied)"
    return result


class _Obj:
    def __init__(self, d):
        self.__dict__.update(d)


def _as_objects(checks):
    return [_Obj(c) for c in checks]


def override_stats():
    """Per check: how many distinct (ticker, FY) fails/warns vs. how many were overridden."""
    flagged = {}
    for s in _load(SCREENS_PATH):
        for c in s.get("checks", []):
            st = c.get("original_status", c["status"])
            if st in ("FAIL", "WARN"):
                flagged.setdefault(c["id"], set()).add((s["ticker"], str(s.get("latest_fiscal_year"))))
    overridden = {}
    for o in load_overrides():
        overridden.setdefault(o["check_id"], set()).add((o["ticker"], o["fiscal_year"]))
    rows = []
    for cid in sorted(set(flagged) | set(overridden)):
        n_flag, n_ovr = len(flagged.get(cid, set())), len(overridden.get(cid, set()))
        rate = n_ovr / n_flag if n_flag else 0
        note = ""
        if n_flag >= 3 and rate >= 0.5:
            note = "Overridden in half or more of cases — threshold may be miscalibrated."
        rows.append(dict(check=cid, flagged=n_flag, overridden=n_ovr, override_rate=f"{rate:.0%}", note=note))
    return rows


def tag_counts():
    return Counter(t for o in load_overrides() for t in o["tags"])
