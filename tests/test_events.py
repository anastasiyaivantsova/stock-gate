import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.events import earnings_pattern, summarize, _news_item

PRICES = [dict(date=d, close=c) for d, c in [
    ("2026-01-05", 100), ("2026-01-06", 100), ("2026-01-08", 110),   # report 01-07 -> +10%
    ("2026-04-06", 110), ("2026-04-08", 99),                         # report 04-07 -> -10%
    ("2026-07-06", 99), ("2026-07-08", 103.95)]]                     # report 07-07 -> +5%
EARN = [dict(date="2026-01-07", eps_estimate=1.0, eps_actual=1.1, surprise_pct=10),
        dict(date="2026-04-07", eps_estimate=1.0, eps_actual=0.8, surprise_pct=-20),
        dict(date="2026-07-07", eps_estimate=1.0, eps_actual=1.0, surprise_pct=0),
        dict(date="2026-12-28", eps_estimate=1.0, eps_actual=None, surprise_pct=None)]


def test_pattern_moves_and_beats():
    p = earnings_pattern(EARN, PRICES, today="2026-12-18")
    assert p["n"] == 3
    assert [round(r["move_pct"], 1) for r in p["rows"]] == [10.0, -10.0, 5.0]
    assert round(p["typical_abs_move"], 1) == 10.0 and p["up"] == 2
    assert p["beats"] == 2 and p["beats_known"] == 3


def test_upcoming_report_from_earnings_list_and_soon_flag():
    s = summarize(dict(earnings=EARN, prices=PRICES, news=[]), today="2026-12-18")
    assert s["next_earnings"] == "2026-12-28" and s["days_to"] == 10 and s["soon"]
    assert any("either way" in line for line in s["lines"])


def test_news_formats():
    new = {"content": {"title": "T", "canonicalUrl": {"url": "https://x"}, "provider": {"displayName": "Reuters"},
                       "pubDate": "2026-12-17T10:00:00Z"}}
    old = {"title": "T2", "link": "https://y", "publisher": "AP", "providerPublishTime": 1766000000}
    assert _news_item(new)["publisher"] == "Reuters" and _news_item(new)["published"] == "2026-12-17"
    assert _news_item(old)["url"] == "https://y"
    assert _news_item({"content": {}}) is None


def test_recent_8k_labels_and_red_flags():
    from stockgate.edgar import recent_8k
    sub = {"filings": {"recent": {"form": ["8-K", "10-Q", "8-K"], "items": ["2.02,9.01", "", "4.02"],
                                  "filingDate": ["2026-11-01", "2026-10-30", "2026-09-01"],
                                  "accessionNumber": ["0001-26-1", "0001-26-2", "0001-26-3"],
                                  "primaryDocument": ["a.htm", "b.htm", "c.htm"]}}}
    out = recent_8k(1, sub)
    assert [x["items"] for x in out] == [["Earnings results"], ["Restatement warning"]]
    assert [x["red_flag"] for x in out] == [False, True]


def test_relevant_news_drops_generic_stories():
    from stockgate.events import relevant_news
    news = [dict(title="Cummins or Johnson & Johnson: pick one"), dict(title="Her Divorce Settlement Left Her $450,000"),
            dict(title="Nanobiotix slips as J&J-run trial delayed"), dict(title="JNJ hits a new high")]
    out = relevant_news(news, "JNJ", "JOHNSON & JOHNSON")
    assert [n["title"][:5] for n in out] == ["Cummi", "Nanob", "JNJ h"]
