"""Runs the screen for one ticker and logs the result (week ID + config version) to results/screens.jsonl."""
import json
from datetime import datetime, timezone
from pathlib import Path

from . import edgar
from .gate import Gate, checks_to_records
from .metrics import annual_table
from .overrides import apply_overrides

RESULTS_PATH = Path(__file__).resolve().parent.parent / "results" / "screens.jsonl"


def base_week(when=None):
    when = when or datetime.now(timezone.utc)
    year, week, _ = when.isocalendar()
    return f"WK-{year}-W{week:02d}"


def week_id(posture, when=None):
    return f"{base_week(when)}-{posture[0]}"


def screen_ticker(ticker, cfg, posture, user_agent, sector_override=None, posture_source=""):
    cik = edgar.ticker_to_cik(ticker, user_agent)
    profile = edgar.company_profile(cik, user_agent)
    facts = edgar.company_facts(cik, user_agent)
    df = annual_table(facts)
    sector = sector_override or cfg.sector_for_sic(profile["sic"])
    return run_screen(ticker, profile, df, cfg, posture, sector, posture_source)


def run_screen(ticker, profile, df, cfg, posture, sector, posture_source=""):
    week = week_id(posture)
    gate = Gate(cfg, sector, posture)
    if sector == "financials":
        result = dict(verdict="OUT OF SCOPE",
                      why="Banks/insurers need different tests (capital ratios, not Altman/coverage). Not covered in v1.",
                      checks=[])
    else:
        verdict, why, checks = gate.run(df)
        result = dict(verdict=verdict, why=why, checks=checks_to_records(checks))
    result.update(
        ticker=ticker.upper(), company=profile.get("name"), sic=profile.get("sic"),
        sic_description=profile.get("sic_description"), sector=sector, posture=posture,
        annual_report_url=profile.get("annual_report_url"),
        threshold_profile=cfg.profile_name,
        posture_source=posture_source,
        threshold_profile_values=(cfg.profile or {}).get("values", {}),
        data_quality=dict(
            reported=sum(1 for v in df.attrs.get("sources", {}).values() if v.startswith("10-K")),
            estimated=sum(1 for v in df.attrs.get("sources", {}).values() if v.startswith("≈")),
            missing=sum(1 for v in df.attrs.get("sources", {}).values() if v == "not in filing"),
        ),
        week_id=week, config_version=cfg.version,
        latest_fiscal_year=df.index[-1] if len(df) else None,
        screened_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    apply_overrides(result, gate)   # analyst judgment on top of the rules (logged separately)
    _append(result)
    result["financials"] = df
    result["profile"] = profile
    return result


def _append(result):
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_PATH, "a") as f:
        f.write(json.dumps(result, default=str) + "\n")
