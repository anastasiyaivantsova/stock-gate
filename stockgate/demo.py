"""Two clearly SYNTHETIC companies for offline demos and tests. Not real data."""


def _facts(rows):
    """rows: {year: {item_tag: value}} -> minimal XBRL companyfacts structure."""
    flow_tags = {"Revenues", "CostOfRevenue", "OperatingIncomeLoss", "NetIncomeLoss", "InterestExpense",
                 "NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
                 "WeightedAverageNumberOfDilutedSharesOutstanding"}
    us = {}
    for year, items in rows.items():
        for tag, val in items.items():
            unit = "shares" if "Shares" in tag else "USD"
            pt = {"end": f"{year}-12-31", "val": val, "form": "10-K", "fy": year, "fp": "FY",
                  "filed": f"{year + 1}-02-20"}
            if tag in flow_tags:
                pt["start"] = f"{year}-01-01"
            us.setdefault(tag, {"units": {unit: []}})["units"][unit].append(pt)
    return {"facts": {"us-gaap": us}}


B = 1e9

SOLID = _facts({
    y: {
        "Revenues": r * B, "CostOfRevenue": r * 0.40 * B, "OperatingIncomeLoss": r * 0.22 * B,
        "NetIncomeLoss": r * 0.16 * B, "InterestExpense": 0.4 * B,
        "NetCashProvidedByUsedInOperatingActivities": r * 0.21 * B,
        "PaymentsToAcquirePropertyPlantAndEquipment": r * 0.05 * B,
        "WeightedAverageNumberOfDilutedSharesOutstanding": s * B,
        "Assets": a * B, "Liabilities": a * 0.5 * B, "AssetsCurrent": a * 0.30 * B,
        "LiabilitiesCurrent": a * 0.18 * B, "RetainedEarningsAccumulatedDeficit": a * 0.35 * B,
        "StockholdersEquity": a * 0.5 * B, "LongTermDebtNoncurrent": d * B,
    }
    for y, r, s, a, d in [(2021, 40, 1.00, 80, 12), (2022, 42, 0.99, 83, 11.5), (2023, 44, 0.98, 86, 11),
                          (2024, 46.5, 0.97, 89, 10.5), (2025, 49, 0.96, 92, 10)]
})

HYPE = _facts({
    y: {
        "Revenues": r * B, "CostOfRevenue": r * 0.55 * B, "OperatingIncomeLoss": e * B,
        "NetIncomeLoss": (e - 0.15) * B, "InterestExpense": 0.15 * B,
        "NetCashProvidedByUsedInOperatingActivities": c * B,
        "PaymentsToAcquirePropertyPlantAndEquipment": 0.1 * B,
        "WeightedAverageNumberOfDilutedSharesOutstanding": s * B,
        "Assets": 4 * B, "Liabilities": l * B, "AssetsCurrent": 1.2 * B,
        "LiabilitiesCurrent": 1.1 * B, "RetainedEarningsAccumulatedDeficit": re * B,
        "StockholdersEquity": (4 - l) * B, "LongTermDebtNoncurrent": d * B,
    }
    for y, r, e, c, s, l, re, d in [(2021, 0.6, -0.30, -0.25, 0.20, 1.5, -1.0, 1.0),
                                     (2022, 0.9, -0.35, -0.30, 0.23, 1.9, -1.4, 1.3),
                                     (2023, 1.3, -0.40, -0.32, 0.27, 2.3, -1.8, 1.7),
                                     (2024, 1.8, -0.30, -0.28, 0.31, 2.7, -2.1, 2.1),
                                     (2025, 2.4, -0.20, -0.22, 0.36, 3.0, -2.3, 2.4)]
})

DEMO = {
    "SOLID (demo)": ({"name": "Solid Health Co — SYNTHETIC", "sic": 2834, "sic_description": "Pharmaceutical Preparations"}, SOLID),
    "HYPE (demo)": ({"name": "Hype Bio Inc — SYNTHETIC", "sic": 2836, "sic_description": "Biological Products"}, HYPE),
}
