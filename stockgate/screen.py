"""Runs the screen for one ticker and logs the result (week ID + config version) to results/screens.jsonl."""
import json
from datetime import datetime, timezone
from pathlib import Path

from . import edgar
from .gate import Gate, checks_to_records
from .metrics import annual_table
from .overrides import apply_overrides
from . import valuation as val
from . import events as ev
from . import fallback as fb
from . import peers as pr

RESULTS_PATH = Path(__file__).resolve().parent.parent / "results" / "screens.jsonl"


def base_week(when=None):
    when = when or datetime.now(timezone.utc)
    year, week, _ = when.isocalendar()
    return f"WK-{year}-W{week:02d}"


def week_id(posture, when=None):
    return f"{base_week(when)}-{posture[0]}"


def screen_ticker(ticker, cfg, posture, user_agent, sector_override=None, posture_source=""):
    """SEC 10-K data first. Backup: Yahoo statements for tickers with no SEC filings, or to fill missing lines."""
    try:
        cik = edgar.ticker_to_cik(ticker, user_agent)
    except ValueError:
        cik = None
    if cik is None:
        try:
            raw = fb.fetch_yahoo(ticker)
        except Exception as e:
            raise ValueError(f"{ticker.upper()} is not in the SEC list and Yahoo returned no statements for it "
                             f"({type(e).__name__}). Check the ticker.") from None
        profile = fb.yahoo_profile(ticker, raw)
        df = fb.yahoo_table(raw)
        sector = sector_override or profile["sector_hint"]
    else:
        profile = edgar.company_profile(cik, user_agent)
        df = annual_table(edgar.company_facts(cik, user_agent))
        if len(df) == 0 or any(v == "not in filing" for v in df.attrs.get("sources", {}).values()):
            try:
                n = fb.fill_gaps(df, fb.fetch_yahoo(ticker)) if len(df) else 0
                if n:
                    profile = dict(profile, data_source=f"SEC 10-K, {n} missing value(s) filled from Yahoo Finance")
            except Exception:
                pass   # backup is best-effort; the screen still runs and shows MISSING honestly
        sector = sector_override or cfg.sector_for_sic(profile["sic"])
    if not profile.get("industry"):
        try:
            profile = dict(profile, industry=pr.industry_of(ticker))
        except Exception:
            pass
    try:
        market = val.fetch_market_data(ticker)
    except Exception as e:   # prices are a bonus: the health screen still runs without them
        market = None
        profile = dict(profile, price_error=type(e).__name__)
    try:
        profile = dict(profile, events_raw=ev.fetch_events(ticker))
    except Exception as e:
        profile = dict(profile, events_raw=dict(errors=[f"events: {type(e).__name__}"], earnings=[], prices=[], news=[]))
    return run_screen(ticker, profile, df, cfg, posture, sector, posture_source, market)


def run_screen(ticker, profile, df, cfg, posture, sector, posture_source="", market=None):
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
        data_source=profile.get("data_source", "SEC 10-K filings"),
        industry=profile.get("industry"),
        threshold_profile=cfg.profile_name,
        posture_source=posture_source,
        threshold_profile_values=(cfg.profile or {}).get("values", {}),
        data_quality=dict(
            reported=sum(1 for v in df.attrs.get("sources", {}).values() if v.startswith("10-K")),
            estimated=sum(1 for v in df.attrs.get("sources", {}).values() if v.startswith("≈")),
            missing=sum(1 for v in df.attrs.get("sources", {}).values() if v in ("not in filing", "not available")),
            backup=sum(1 for v in df.attrs.get("sources", {}).values() if v.startswith("Yahoo")),
        ),
        week_id=week, config_version=cfg.version,
        latest_fiscal_year=df.index[-1] if len(df) else None,
        screened_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    market = market or profile.get("market")
    v = val.compute(df, market, cfg, posture) if len(df) else None
    if v and profile.get("currency_note"):
        v.update(label="NO VALUATION", expected_return=None)
        v["notes"].insert(0, profile["currency_note"] + " Valuation skipped to avoid mixing currencies.")
    if v and profile.get("price_error"):
        v["notes"].insert(0, "Price lookup failed: " + profile["price_error"])
    result["valuation"] = v
    result["market"] = market
    result["events"] = ev.summarize(profile.get("events_raw"))
    if result["events"] and result["events"].get("news"):
        result["events"]["news"] = ev.relevant_news(result["events"]["news"], ticker, profile.get("name"))
    result["recent_8k"] = profile.get("recent_8k", [])
    apply_overrides(result, gate)   # analyst judgment on top of the rules (logged separately)
    _append(result)
    result["financials"] = df
    result["profile"] = profile
    return result


def _append(result):
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_PATH, "a") as f:
        f.write(json.dumps(result, default=str) + "\n")
