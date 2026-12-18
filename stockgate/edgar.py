"""Pulls official company filings from SEC EDGAR (free, no API key).

SEC asks every client to send a User-Agent with a name and email.
Responses are cached in data/cache so repeated runs don't hit the SEC again.
"""
import json
import time
from pathlib import Path

import requests

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
CACHE_MAX_AGE_HOURS = 24

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


def _get_json(url, user_agent, cache_name):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / cache_name
    if path.exists() and (time.time() - path.stat().st_mtime) < CACHE_MAX_AGE_HOURS * 3600:
        with open(path) as f:
            return json.load(f)
    resp = requests.get(url, headers={"User-Agent": user_agent}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    with open(path, "w") as f:
        json.dump(data, f)
    time.sleep(0.15)  # stay well under SEC's 10 requests/second limit
    return data


def ticker_to_cik(ticker, user_agent):
    data = _get_json(TICKERS_URL, user_agent, "company_tickers.json")
    t = ticker.upper().strip()
    for row in data.values():
        if row["ticker"].upper() == t:
            return int(row["cik_str"])
    raise ValueError(f"Ticker {t} not found in SEC list")


def company_facts(cik, user_agent):
    return _get_json(FACTS_URL.format(cik=cik), user_agent, f"facts_{cik}.json")


def company_profile(cik, user_agent):
    d = _get_json(SUBMISSIONS_URL.format(cik=cik), user_agent, f"sub_{cik}.json")
    sic = d.get("sic")
    return {
        "name": d.get("name"),
        "sic": int(sic) if sic else None,
        "sic_description": d.get("sicDescription"),
        "annual_report_url": _latest_annual_url(cik, d),
    }


def _latest_annual_url(cik, sub):
    """Link to the most recent 10-K (or 20-F) document on sec.gov, so any number can be checked by eye."""
    recent = sub.get("filings", {}).get("recent", {})
    for i, form in enumerate(recent.get("form", [])):
        if form in ("10-K", "20-F", "40-F"):
            acc = recent["accessionNumber"][i].replace("-", "")
            return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{recent['primaryDocument'][i]}"
    return None
