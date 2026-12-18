"""Weekly macro snapshot -> market posture (Green / Yellow / Red), from FRED.

Four standard recession-risk signals, each either WARNING or OK:
  1. Yield curve      T10Y2Y        10y minus 2y Treasury. Warning if inverted now or at any point in the last 12 months
                                     (recessions have historically started after the curve un-inverts).
  2. Labor market     SAHMREALTIME  Sahm rule indicator. Warning at >= 0.50 (unemployment rising fast from its low).
  3. Credit stress    BAMLH0A0HYM2  High-yield bond spread (%). Warning if above a level OR up sharply in 3 months.
  4. Inflation        CPIAUCSL      CPI year-over-year. Warning if well above the Fed's 2% target.

Number of warnings -> posture, using the rules in config/thresholds.json ("macro").
The snapshot is computed once per week and saved to data/macro/<week_id>.json, so every stock screened
that week is judged against exactly the same market conditions.

Data access: with a FRED API key (free) we use the official API; without one we fall back to FRED's
public CSV download link. Either way the source is the St. Louis Fed.
"""
import csv
import io
import json
from datetime import date, timedelta
from pathlib import Path

import requests

MACRO_DIR = Path(__file__).resolve().parent.parent / "data" / "macro"
API_URL = "https://api.stlouisfed.org/fred/series/observations"
CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

SERIES = {
    "yield_curve": ("T10Y2Y", "10y − 2y Treasury spread (pp)"),
    "sahm": ("SAHMREALTIME", "Sahm rule recession indicator (pp)"),
    "hy_spread": ("BAMLH0A0HYM2", "High-yield bond spread (%)"),
    "cpi": ("CPIAUCSL", "Consumer price index"),
}

REGIME_NAMES = {"Green": "Expansion", "Yellow": "Mixed / late cycle", "Red": "Recession risk"}


# ---------------- fetching ----------------
def fetch_series(series_id, api_key=None, start=None):
    """Returns [(date, float)] oldest -> newest, skipping missing values ('.')."""
    start = start or (date.today() - timedelta(days=3 * 365)).isoformat()
    if api_key:
        r = requests.get(API_URL, params=dict(series_id=series_id, api_key=api_key, file_type="json",
                                              observation_start=start), timeout=30)
        r.raise_for_status()
        rows = [(o["date"], o["value"]) for o in r.json()["observations"]]
    else:
        r = requests.get(CSV_URL, params=dict(id=series_id, cosd=start), timeout=30)
        r.raise_for_status()
        reader = csv.reader(io.StringIO(r.text))
        next(reader)  # header
        rows = [(row[0], row[1]) for row in reader if len(row) >= 2]
    out = []
    for d, v in rows:
        try:
            out.append((d, float(v)))
        except ValueError:
            continue
    return out


def _value_on_or_before(series, target):
    vals = [v for d, v in series if d <= target]
    return vals[-1] if vals else None


# ---------------- rules ----------------
def evaluate(data, rules):
    """data: {key: [(date, value)]}. Returns list of signal dicts. Pure function -> easy to test."""
    signals = []

    yc = data.get("yield_curve") or []
    if yc:
        now_d, now = yc[-1]
        cutoff = (date.fromisoformat(now_d) - timedelta(days=365)).isoformat()
        min_12m = min(v for d, v in yc if d >= cutoff)
        warn = now < 0 or min_12m < 0
        signals.append(dict(key="yield_curve", name="Yield curve (10y − 2y)", value=f"{now:+.2f} pp",
                            as_of=now_d, warning=warn,
                            detail=("Inverted now." if now < 0 else
                                    f"Was inverted in the last 12 months (low {min_12m:+.2f}); un-inversion has "
                                    "historically come before recessions." if warn else
                                    "Normal (positive) and not inverted in the last 12 months.")))
    else:
        signals.append(_missing("yield_curve", "Yield curve (10y − 2y)"))

    sahm = data.get("sahm") or []
    if sahm:
        d, v = sahm[-1]
        lim = rules["sahm_warning_at"]
        signals.append(dict(key="sahm", name="Labor market (Sahm rule)", value=f"{v:.2f}", as_of=d,
                            warning=v >= lim,
                            detail=f"Warning at ≥ {lim:.2f}: unemployment is rising quickly from its recent low."
                            if v >= lim else f"Below {lim:.2f}: no sharp rise in unemployment."))
    else:
        signals.append(_missing("sahm", "Labor market (Sahm rule)"))

    hy = data.get("hy_spread") or []
    if hy:
        d, v = hy[-1]
        past = _value_on_or_before(hy, (date.fromisoformat(d) - timedelta(days=91)).isoformat())
        chg = v - past if past is not None else 0.0
        lvl, jump = rules["hy_spread_warning_level"], rules["hy_spread_warning_3m_rise"]
        warn = v >= lvl or chg >= jump
        signals.append(dict(key="hy_spread", name="Credit stress (high-yield spread)",
                            value=f"{v:.2f}% ({chg:+.2f} in 3m)", as_of=d, warning=warn,
                            detail=(f"Warning if ≥ {lvl:.1f}% or up ≥ {jump:.1f} pp in 3 months: lenders are "
                                    "demanding much more to lend to risky companies." if warn else
                                    f"Below {lvl:.1f}% and no sharp jump: credit markets calm.")))
    else:
        signals.append(_missing("hy_spread", "Credit stress (high-yield spread)"))

    cpi = data.get("cpi") or []
    if len(cpi) >= 13:
        d, v = cpi[-1]
        yoy = (v / cpi[-13][1] - 1) * 100
        lim = rules["inflation_warning_yoy"]
        signals.append(dict(key="cpi", name="Inflation (CPI YoY)", value=f"{yoy:.1f}%", as_of=d,
                            warning=yoy >= lim,
                            detail=f"Warning at ≥ {lim:.1f}% (Fed target is 2%): keeps rates high, squeezes margins."
                            if yoy >= lim else f"Below {lim:.1f}%."))
    else:
        signals.append(_missing("cpi", "Inflation (CPI YoY)"))
    return signals


def _missing(key, name):
    return dict(key=key, name=name, value="—", as_of=None, warning=None, detail="Data unavailable.")


def posture_from(signals, rules):
    n = sum(1 for s in signals if s["warning"])
    missing = sum(1 for s in signals if s["warning"] is None)
    if n >= rules["red_at_warnings"]:
        p = "Red"
    elif n >= rules["yellow_at_warnings"] or missing >= 2:
        p = "Yellow"   # with half the data missing we don't claim an all-clear
    else:
        p = "Green"
    return p, n, missing


# ---------------- snapshot ----------------
def get_snapshot(week, rules, api_key=None, refresh=False):
    """Load this week's snapshot from disk, or build it from FRED and save it."""
    MACRO_DIR.mkdir(parents=True, exist_ok=True)
    path = MACRO_DIR / f"{week}.json"
    if path.exists() and not refresh:
        with open(path) as f:
            return json.load(f)
    data, errors = {}, []
    for key, (sid, _) in SERIES.items():
        try:
            data[key] = fetch_series(sid, api_key)
        except Exception as e:  # one series failing shouldn't kill the snapshot
            errors.append(f"{sid}: {type(e).__name__}")
    signals = evaluate(data, rules)
    posture, n, missing = posture_from(signals, rules)
    snap = dict(week_id=week, built_on=date.today().isoformat(), posture=posture,
                regime=REGIME_NAMES[posture], warnings=n, missing=missing,
                signals=signals, errors=errors, source="FRED API" if api_key else "FRED public CSV")
    if missing < len(SERIES):   # don't save a snapshot that has no data at all
        with open(path, "w") as f:
            json.dump(snap, f, indent=2)
    return snap
