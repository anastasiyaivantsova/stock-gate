import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate import ai_brief

RESULT = dict(ticker="JNJ", company="Johnson & Johnson", verdict="PASS", why="No knockouts.",
              events=dict(news=[dict(title="J&J trial delayed to 2028", publisher="Yahoo", published="2026-12-18")]),
              recent_8k=[dict(date="2026-09-16", items=["New debt"])])


def test_prompt_contains_sources_and_rules():
    p = ai_brief.build_prompt(RESULT)
    assert "J&J trial delayed" in p and "New debt" in p and "Do not predict the share price" in p


def test_parse_tolerates_fences_and_limits_watch():
    text = "```json\n" + '{"summary": "S.", "watch": [' + ",".join(
        '{"item": "x", "date": "2026-01-01", "checks": ["Debt/Equity"], "why": "w"}' for _ in range(6)) + "]}\n```"
    out = ai_brief.parse(text)
    assert out["summary"] == "S." and len(out["watch"]) == 4


def test_no_key_no_brief(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert ai_brief.brief(RESULT) is None
