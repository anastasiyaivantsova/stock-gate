# Stock Gate

A rules-based first-look screen for US public equities. It answers one question before anyone spends hours on a stock pitch: **is this stock even worth analyzing?**

The app pulls official 10-K data from SEC EDGAR and checks it against benchmarks you can edit. The result is **PASS / CONDITIONAL / FAIL**, with a plain-English reason for every check.

## How it works

**Market posture.** Every week the app reads four recession-risk signals from FRED, the Federal Reserve's economic database: the yield curve (T10Y2Y), the Sahm rule (SAHMREALTIME), the high-yield credit spread (BAMLH0A0HYM2) and CPI inflation (CPIAUCSL). The number of warning signals sets the posture: none → Green, 1–2 → Yellow, 3+ → Red. The snapshot is saved per week, so every stock screened that week faces the same market conditions. You can also pick a posture by hand to see how a stock would do in a different market. In a Red week the bar goes up: coverage floors are higher, the stress test is harsher, and dilution limits are tighter. Thresholds are looked up by *(sector, posture)*, so the same stock can pass in a calm market and fail in a stressed one even though its own numbers haven't changed.

**Knockout checks.** If a stock fails any one of these, it's out.

| Check | What it catches |
|---|---|
| Altman Z'' | Balance-sheet distress |
| Interest coverage | Earnings that barely cover interest |
| Cash burn + rising debt | Negative FCF for N years, paid for with new debt |
| Share dilution | Existing shareholders being diluted |
| Negative equity | Liabilities larger than assets |
| Revenue & margin shock | After revenue falls X% and margin falls Y pp, is interest still covered? |

**Warning signs.** Each sign scores 1 or 2 points, and the points add up. The signs are Piotroski F-score, accruals (profit running ahead of cash), falling revenue, current ratio and debt/equity.

**Verdict.**
- Any knockout → FAIL.
- 0–2 points → PASS.
- 3–4 points → CONDITIONAL.
- 5 or more → FAIL.
- If a check can't run because data is missing, it shows as MISSING and the stock can't get a clean PASS.

**Analyst overrides.** Rules are a starting point, not the final word. When you disagree with a check, you can override it, but only with written reasoning and tags. The override is saved to `results/overrides.jsonl`, and from then on:
- It is re-applied automatically to the same stock and the same 10-K year. The screen still shows what the rules alone said.
- When a new 10-K comes out, it is marked stale and not applied, because the numbers changed and a human has to look again.
- For other stocks that fail the same check with a similar profile, it appears as a hint and is never applied automatically.
- It feeds an override-rate table. A rule overridden in half or more of the cases where it fires is probably miscalibrated.

**Portfolio fit.** A stock can be healthy and still be the wrong buy for *you*. On the Portfolio fit tab you can upload a positions export from your broker (Schwab, Fidelity or a simple ticker/value CSV) and add holdings from other accounts by hand. You then compare up to three "what if I buy…" scenarios, paid with new money or with cash already in the portfolio. For each scenario the app shows position and sector weights before and after, flags any new breach of your own limits (max % in one stock, max % in one sector), and shows the stock's screen verdict. Funds and ETFs don't count against the single-stock limit. Portfolio data stays on your computer, account numbers are ignored, and the `portfolio/` folder is excluded from git.

**Log.** Every run is saved to `results/screens.jsonl` with the week ID and config version.

**Your own thresholds.** Defaults live in `config/thresholds.json`, set by sector and posture. On the **Thresholds** tab, any user can type in their own values, only for the settings they care about, and save them as a named profile (`config/profiles/<name>.json`). An empty field falls back to the default. Every result shows which source a threshold came from ("Yellow posture" or "your setting"), and every logged run records the profile used.

## Data notes

- **Source.** All fundamentals come from the company's own 10-K filings on SEC EDGAR via the XBRL API. Each company page links to the actual 10-K, so any number can be checked by eye.
- **Reported vs. estimated.** When a filing doesn't contain a line, Stock Gate estimates it and marks it with **≈**:
  - EBIT, when there is no operating-income line (e.g. Johnson & Johnson): pre-tax income + interest expense. One-off gains or losses in pre-tax income can distort this estimate.
  - Gross profit: revenue − cost of revenue.
  - Total liabilities: total assets − equity.
- **Missing data.** If a number can't be found or estimated, the check shows MISSING. It is never treated as a pass.
- **Tag matching.** Companies label the same line item with different XBRL tags. Each item has a list of fallback tags, and the "Extracted financials" table shows which tag was used.
- **Coverage.** The tool covers US-listed companies that file 10-Ks with the SEC. Foreign OTC ADRs, such as Sandoz (SDZNY), don't file financials there and can't be screened yet.

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Optional: put your free FRED API key in a file called `.env` in the project folder as `FRED_API_KEY=...`. The file is git-ignored. Without a key the app falls back to FRED's public CSV download.

Enter tickers and your email in the sidebar. SEC asks every API client for a contact email. Run the tests with `python -m pytest -q`.

## Roadmap

- [ ] Compare the stock's expected return with the S&P 500's
- [ ] Portfolio fit, next step: correlation with existing holdings (needs price history), ETF look-through
- [ ] Financials sector (banks/insurers) with capital-ratio tests

## Data & disclaimer

Fundamentals come from SEC EDGAR's public XBRL API. This is an educational project, not investment advice.
