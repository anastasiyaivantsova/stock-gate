"""Turns raw XBRL company facts into a clean annual table (one row per fiscal year).

Companies switch XBRL tags over time (e.g. 'Revenues' -> 'RevenueFromContract...'),
so each line item has a list of fallback tags; for each year the first tag that has
a value wins. Anything not found stays None -- it is never guessed.
"""
from datetime import date

import pandas as pd

# line item -> (taxonomy, [tags in priority order], kind)  kind: "flow" (annual period) or "instant"
TAGS = {
    "revenue": ("us-gaap", [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ], "flow"),
    "cost_of_revenue": ("us-gaap", [
        "CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
    ], "flow"),
    "gross_profit": ("us-gaap", ["GrossProfit"], "flow"),
    "operating_income": ("us-gaap", ["OperatingIncomeLoss"], "flow"),
    "pretax_income": ("us-gaap", [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomesticAndForeign",
    ], "flow"),
    "net_income": ("us-gaap", ["NetIncomeLoss", "ProfitLoss"], "flow"),
    "interest_expense": ("us-gaap", [
        "InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
        "InterestAndDebtExpense",
    ], "flow"),
    "cfo": ("us-gaap", [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ], "flow"),
    "capex": ("us-gaap", [
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
    ], "flow"),
    "diluted_shares": ("us-gaap", ["WeightedAverageNumberOfDilutedSharesOutstanding"], "flow"),
    "total_assets": ("us-gaap", ["Assets"], "instant"),
    "total_liabilities": ("us-gaap", ["Liabilities"], "instant"),
    "current_assets": ("us-gaap", ["AssetsCurrent"], "instant"),
    "current_liabilities": ("us-gaap", ["LiabilitiesCurrent"], "instant"),
    "retained_earnings": ("us-gaap", ["RetainedEarningsAccumulatedDeficit"], "instant"),
    "equity": ("us-gaap", [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ], "instant"),
    "long_term_debt": ("us-gaap", [
        "LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebtAndFinanceLeasesNoncurrent", "LongTermNotesAndLoans", "LongTermDebt",
        "SeniorNotesNoncurrent", "SeniorNotes",
    ], "instant"),
    "cash": ("us-gaap", [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndCashEquivalentsAtCarryingValueIncludingDiscontinuedOperations",
    ], "instant"),
    "dep_amort": ("us-gaap", [
        "DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet", "Depreciation",
    ], "flow"),
}

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "40-F"}


def _annual_points(facts, taxonomy, tag, kind):
    """Return {fiscal_year_end_date: value} for one tag, annual filings only, latest filing wins."""
    node = facts.get("facts", {}).get(taxonomy, {}).get(tag)
    if not node:
        return {}
    units = node.get("units", {})
    rows = units.get("USD") or units.get("shares") or units.get("USD/shares") or []
    out = {}
    for r in rows:
        if r.get("form") not in ANNUAL_FORMS:
            continue
        end = r.get("end")
        if not end:
            continue
        if kind == "flow":
            start = r.get("start")
            if not start:
                continue
            days = (date.fromisoformat(end) - date.fromisoformat(start)).days
            if not 350 <= days <= 380:
                continue  # skip quarters / partial periods reported inside 10-Ks
        filed = r.get("filed", "")
        if end not in out or filed > out[end][1]:
            out[end] = (r["val"], filed)
    return {k: v[0] for k, v in out.items()}


def annual_table(facts, years=5):
    """DataFrame indexed by fiscal year-end (oldest -> newest), one column per line item."""
    series, src = {}, {}
    for item, (tax, tags, kind) in TAGS.items():
        merged, used = {}, {}
        for tag in tags:
            for end, val in _annual_points(facts, tax, tag, kind).items():
                if end not in merged:          # earlier tag in the list has priority
                    merged[end], used[end] = val, tag
        series[item], src[item] = merged, used

    # fiscal years = period ends of full-year income/cash-flow statements.
    # (Balance-sheet dates alone are unreliable: some 10-Ks also tag quarter-end balances.)
    ends = sorted(set(series["revenue"]) | set(series["net_income"]) | set(series["cfo"]))
    if not ends:
        ends = sorted(series["total_assets"])
    # collapse ends that are within a few days of each other (52/53-week years)
    ends = [e for i, e in enumerate(ends)
            if i == len(ends) - 1 or (date.fromisoformat(ends[i + 1]) - date.fromisoformat(e)).days > 300]
    ends = ends[-years:]

    df = pd.DataFrame(index=ends, columns=list(TAGS.keys()), dtype="float64")
    for item, vals in series.items():
        for end in ends:
            if end in vals:
                df.loc[end, item] = vals[end]

    latest = ends[-1] if ends else None
    sources = {item: (f"10-K: {src[item][latest]}" if latest in src[item] else "not in filing")
               for item in TAGS}

    return derive(df, sources)


def derive(df, sources):
    """Fill derived items (gross profit, liabilities, EBIT proxy, FCF) and attach sources. Shared with the Yahoo fallback."""
    latest = df.index[-1] if len(df) else None
    # derived items (only when inputs exist)
    gp_missing = df["gross_profit"].isna() & df["revenue"].notna() & df["cost_of_revenue"].notna()
    df.loc[gp_missing, "gross_profit"] = df["revenue"] - df["cost_of_revenue"]
    if latest in df.index and gp_missing.get(latest, False):
        sources["gross_profit"] = "≈ estimated: revenue − cost of revenue"
    liab_missing = df["total_liabilities"].isna() & df["total_assets"].notna() & df["equity"].notna()
    df.loc[liab_missing, "total_liabilities"] = df["total_assets"] - df["equity"]
    if latest in df.index and liab_missing.get(latest, False):
        sources["total_liabilities"] = "≈ estimated: total assets − equity"
    # EBIT proxy: many large companies (e.g. JNJ) don't report an operating-income line.
    # Then EBIT ~= pre-tax income + interest expense. Flagged so checks can say so.
    df["ebit_is_proxy"] = 0.0
    proxy = df["operating_income"].isna() & df["pretax_income"].notna()
    df.loc[proxy, "operating_income"] = df["pretax_income"] + df["interest_expense"].fillna(0)
    df.loc[proxy, "ebit_is_proxy"] = 1.0
    if latest in df.index and proxy.get(latest, False):
        sources["operating_income"] = "≈ estimated: pre-tax income + interest expense (no operating-income line in 10-K)"
    df["fcf"] = df["cfo"] - df["capex"].fillna(0)
    df.loc[df["cfo"].isna(), "fcf"] = float("nan")
    sources["fcf"] = "calculated: operating cash flow − capex"
    df.index.name = "fiscal_year_end"
    df.attrs["sources"] = sources
    return df
