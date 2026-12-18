"""First-look screen: knockout checks + warning signs -> PASS / CONDITIONAL / FAIL.

  * Every check runs every time, so the result lists all reasons, not just the first.
  * If a check can't run (data gap) it shows MISSING and the stock can't get a clean PASS.
  * Thresholds are read from config/thresholds.json by (sector, posture).
"""
import math
from dataclasses import dataclass, field, asdict

PASS, WARN, FAIL, MISSING, NA = "PASS", "WARN", "FAIL", "MISSING", "N/A"


@dataclass
class Check:
    id: str
    name: str
    kind: str                 # "knockout" | "warning"
    status: str
    value: str = "—"
    threshold: str = "—"
    reason: str = ""
    severity: int = 0         # warning signs only: 0, 1 or 2
    data_note: str = ""       # set when a number behind the check is estimated, not reported
    inputs: dict = field(default_factory=dict)


def _ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def _v(df, col, i):
    """Value of column for the i-th year from the end (i=-1 latest). None if missing."""
    if len(df) < abs(i):
        return None
    x = df[col].iloc[i]
    return float(x) if _ok(x) else None


def _div(a, b):
    if not (_ok(a) and _ok(b)) or b == 0:
        return None
    return a / b


class Gate:
    def __init__(self, cfg, sector, posture):
        self.cfg, self.sector, self.posture = cfg, sector, posture

    def t(self, key):
        val, source = self.cfg.get(self.sector, self.posture, key)
        return val

    def tag(self, *keys):
        """Where the threshold came from, shown next to it: the user's own setting or the posture default."""
        sources = {self.cfg.get(self.sector, self.posture, k)[1] for k in keys}
        if "profile" in sources:
            return f"your setting ({self.cfg.profile_name})"
        sector = next((x for x in sources if x != "default"), None)
        return f"{self.posture} posture" + (f", {sector}" if sector else "")

    def label(self, op, key, fmt="{}"):
        val, _ = self.cfg.get(self.sector, self.posture, key)
        return f"{op} {fmt.format(val)} — {self.tag(key)}"

    # ---------------- knockout checks ----------------
    def altman(self, df):
        ta, tl = _v(df, "total_assets", -1), _v(df, "total_liabilities", -1)
        ca, cl = _v(df, "current_assets", -1), _v(df, "current_liabilities", -1)
        re, ebit, eq = _v(df, "retained_earnings", -1), _v(df, "operating_income", -1), _v(df, "equity", -1)
        inputs = dict(total_assets=ta, total_liabilities=tl, current_assets=ca,
                      current_liabilities=cl, retained_earnings=re, ebit=ebit, book_equity=eq)
        c = Check("altman_zpp", "Altman Z'' (distress risk)", "knockout", MISSING,
                  threshold=self.label("≥", "altman_zpp_min", "{:.2f}"), inputs=inputs)
        if not all(_ok(x) for x in inputs.values()) or ta == 0 or tl == 0:
            c.reason = "Not enough balance-sheet data to compute the score."
            return c
        z = 6.56 * (ca - cl) / ta + 3.26 * re / ta + 6.72 * ebit / ta + 1.05 * eq / tl
        c.value = f"{z:.2f}"
        if z < self.t("altman_zpp_min"):
            c.status, c.reason = FAIL, "Balance sheet is in the distress zone: weak liquidity, earnings or equity cushion."
        else:
            c.status, c.reason = PASS, "Outside the distress zone."
        return c

    def interest_coverage(self, df):
        ebit, intr, debt = _v(df, "operating_income", -1), _v(df, "interest_expense", -1), _v(df, "long_term_debt", -1)
        c = Check("interest_coverage", "Interest coverage (EBIT ÷ interest)", "knockout", MISSING,
                  threshold=self.label("≥", "interest_coverage_min", "{:.1f}x"),
                  inputs=dict(ebit=ebit, interest_expense=intr, long_term_debt=debt))
        if not _ok(intr) or intr == 0:
            if _ok(debt) and debt > 0:
                c.reason = "Company has long-term debt but interest expense isn't reported in a tag we read — verify manually."
                return c
            if _ok(debt) or _ok(ebit):
                c.status, c.value, c.reason = PASS, "no debt", "No meaningful interest burden."
                return c
            return c
        if not _ok(ebit):
            c.reason = "Operating income missing."
            return c
        cov = ebit / intr
        c.value = f"{cov:.1f}x"
        if cov < self.t("interest_coverage_min"):
            c.status, c.reason = FAIL, "Operating profit barely covers (or doesn't cover) interest payments."
        else:
            c.status, c.reason = PASS, "Earnings cover interest comfortably."
        return c

    def cash_burn(self, df):
        n = int(self.t("neg_fcf_years_kill"))
        fcf = [_v(df, "fcf", -i) for i in range(1, n + 1)]
        debt_now, debt_then = _v(df, "long_term_debt", -1), _v(df, "long_term_debt", -n) if len(df) >= n else None
        c = Check("cash_burn", f"Cash burn: negative FCF {n} yrs + rising debt", "knockout", MISSING,
                  threshold=f"not both ({n} yrs) — {self.tag('neg_fcf_years_kill')}",
                  inputs=dict(fcf_recent_first=fcf, debt_now=debt_now, debt_start=debt_then))
        if len(df) < n or not all(_ok(x) for x in fcf):
            c.reason = f"Need {n} years of cash-flow data."
            return c
        all_neg = all(x < 0 for x in fcf)
        debt_up = _ok(debt_now) and _ok(debt_then) and debt_now > debt_then
        c.value = f"FCF<0 {sum(x < 0 for x in fcf)}/{n} yrs" + (", debt ↑" if debt_up else "")
        if all_neg and debt_up:
            c.status, c.reason = FAIL, "Burning cash every year and funding it with more debt."
        elif all_neg:
            c.status, c.reason = PASS, "Burning cash but not adding debt (likely funded by equity — see dilution check)."
        else:
            c.status, c.reason = PASS, "Generates free cash flow in at least one recent year."
        return c

    def dilution(self, df):
        now, prev = _v(df, "diluted_shares", -1), _v(df, "diluted_shares", -2)
        c = Check("dilution", "Share dilution (YoY diluted shares)", "knockout", MISSING,
                  threshold=self.label("≤", "dilution_max_pct", "{:.0f}%"),
                  inputs=dict(shares_now=now, shares_prev=prev))
        g = _div(now, prev)
        if g is None:
            c.reason = "Diluted share count missing for the last two years."
            return c
        pct = (g - 1) * 100
        c.value = f"{pct:+.1f}%"
        if pct > self.t("dilution_max_pct"):
            c.status, c.reason = FAIL, "Existing shareholders are being heavily diluted."
        else:
            c.status, c.reason = PASS, "Share count under control."
        return c

    def negative_equity(self, df):
        eq = _v(df, "equity", -1)
        c = Check("negative_equity", "Stockholders' equity", "knockout", MISSING,
                  threshold="must be positive", inputs=dict(equity=eq))
        if not _ok(eq):
            c.reason = "Equity not reported."
            return c
        c.value = f"${eq/1e9:,.2f}B"
        if eq <= 0:
            c.status, c.reason = FAIL, "Liabilities exceed assets (negative book equity). Can be buybacks — verify, but it's a kill by default."
        else:
            c.status, c.reason = PASS, "Positive book equity."
        return c

    def mini_stress(self, df):
        rev, ebit, intr = _v(df, "revenue", -1), _v(df, "operating_income", -1), _v(df, "interest_expense", -1)
        cut, mcut, floor = self.t("stress_revenue_cut_pct"), self.t("stress_margin_cut_pp"), self.t("stress_coverage_min")
        c = Check("mini_stress", "Mini-stress: revenue & margin shock", "knockout", MISSING,
                  threshold=f"stressed coverage ≥ {floor:.2f}x (rev −{cut:.0f}%, margin −{mcut:.0f}pp) — {self.tag('stress_revenue_cut_pct', 'stress_margin_cut_pp', 'stress_coverage_min')}",
                  inputs=dict(revenue=rev, ebit=ebit, interest_expense=intr,
                              revenue_cut_pct=cut, margin_cut_pp=mcut, coverage_floor=floor))
        if not (_ok(rev) and _ok(ebit)) or rev == 0:
            c.reason = "Revenue or operating income missing."
            return c
        margin = ebit / rev
        s_rev = rev * (1 - cut / 100)
        s_ebit = s_rev * (margin - mcut / 100)
        c.inputs.update(stressed_revenue=s_rev, stressed_ebit=s_ebit)
        if not _ok(intr) or intr == 0:
            debt = _v(df, "long_term_debt", -1)
            if _ok(debt) and debt > 0:
                c.reason = "Has debt but interest expense not found — can't run the stress."
                return c
            c.status, c.value = PASS, f"stressed EBIT ${s_ebit/1e9:,.2f}B"
            c.reason = "No debt service to break under stress."
            return c
        cov = s_ebit / intr
        c.value = f"{cov:.2f}x"
        if cov < floor:
            c.status, c.reason = FAIL, "In a moderate downturn, operating profit would no longer cover interest."
        else:
            c.status, c.reason = PASS, "Survives the downturn scenario with interest still covered."
        return c

    # ---------------- warning signs ----------------
    def _sev(self, c, x, sev1, sev2, worse_is_lower, fmt):
        c.value = fmt.format(x)
        bad2 = x <= sev2 if worse_is_lower else x >= sev2
        bad1 = x <= sev1 if worse_is_lower else x > sev1
        if bad2:
            c.status, c.severity = WARN, 2
        elif bad1:
            c.status, c.severity = WARN, 1
        else:
            c.status = PASS
        return c

    def piotroski(self, df):
        c = Check("piotroski", "Piotroski F-score (quality, 0–9)", "warning", MISSING,
                  threshold=f"sev1 ≤ {self.t('piotroski_sev1_max')}, sev2 ≤ {self.t('piotroski_sev2_max')} — {self.tag('piotroski_sev1_max', 'piotroski_sev2_max')}")
        if len(df) < 2:
            c.reason = "Need two years of data."
            return c
        g = lambda col, i: _v(df, col, i)
        roa = lambda i: _div(g("net_income", i), g("total_assets", i))
        cr = lambda i: _div(g("current_assets", i), g("current_liabilities", i))
        lev = lambda i: _div(g("long_term_debt", i), g("total_assets", i))
        gm = lambda i: _div(g("gross_profit", i), g("revenue", i))
        at = lambda i: _div(g("revenue", i), g("total_assets", i))
        tests = {
            "ROA > 0": (roa(-1) > 0) if roa(-1) is not None else None,
            "CFO > 0": (g("cfo", -1) > 0) if _ok(g("cfo", -1)) else None,
            "ROA improving": (roa(-1) > roa(-2)) if None not in (roa(-1), roa(-2)) else None,
            "CFO > net income": (g("cfo", -1) > g("net_income", -1)) if _ok(g("cfo", -1)) and _ok(g("net_income", -1)) else None,
            "Leverage falling": (lev(-1) < lev(-2)) if None not in (lev(-1), lev(-2)) else None,
            "Current ratio rising": (cr(-1) > cr(-2)) if None not in (cr(-1), cr(-2)) else None,
            "No new shares": (g("diluted_shares", -1) <= g("diluted_shares", -2)) if _ok(g("diluted_shares", -1)) and _ok(g("diluted_shares", -2)) else None,
            "Gross margin rising": (gm(-1) > gm(-2)) if None not in (gm(-1), gm(-2)) else None,
            "Asset turnover rising": (at(-1) > at(-2)) if None not in (at(-1), at(-2)) else None,
        }
        c.inputs = tests
        known = [v for v in tests.values() if v is not None]
        if len(known) < 7:
            c.reason = f"Only {len(known)}/9 signals computable."
            return c
        score = sum(known)
        # scale to 9 if 1–2 signals are missing, and say so
        scaled = round(score * 9 / len(known))
        self._sev(c, scaled, self.t("piotroski_sev1_max"), self.t("piotroski_sev2_max"), True,
                  "{}/9" + ("" if len(known) == 9 else f" (from {len(known)} signals)"))
        c.reason = {0: "Fundamentals improving across most signals.",
                    1: "Mixed quality signals.",
                    2: "Most quality signals deteriorating."}[c.severity]
        return c

    def accruals(self, df):
        ni, cfo, ta = _v(df, "net_income", -1), _v(df, "cfo", -1), _v(df, "total_assets", -1)
        c = Check("accruals", "Earnings vs. cash gap (accruals ÷ assets)", "warning", MISSING,
                  threshold=f"sev1 > {self.t('accruals_sev1_pct'):.0f}%, sev2 ≥ {self.t('accruals_sev2_pct'):.0f}% — {self.tag('accruals_sev1_pct', 'accruals_sev2_pct')}",
                  inputs=dict(net_income=ni, cfo=cfo, total_assets=ta))
        x = _div((ni - cfo) if _ok(ni) and _ok(cfo) else None, ta)
        if x is None:
            c.reason = "Net income, operating cash flow or assets missing."
            return c
        self._sev(c, x * 100, self.t("accruals_sev1_pct"), self.t("accruals_sev2_pct"), False, "{:+.1f}%")
        c.reason = "Reported profit is well ahead of cash actually collected." if c.severity else "Profits are backed by cash."
        return c

    def revenue_growth(self, df):
        now, prev = _v(df, "revenue", -1), _v(df, "revenue", -2)
        c = Check("revenue_growth", "Revenue growth YoY", "warning", MISSING,
                  threshold=f"sev1 < {self.t('revenue_growth_sev1_pct'):.0f}%, sev2 ≤ {self.t('revenue_growth_sev2_pct'):.0f}% — {self.tag('revenue_growth_sev1_pct', 'revenue_growth_sev2_pct')}",
                  inputs=dict(revenue_now=now, revenue_prev=prev))
        g = _div(now, prev)
        if g is None:
            c.reason = "Two years of revenue needed."
            return c
        self._sev(c, (g - 1) * 100, self.t("revenue_growth_sev1_pct") - 1e-9, self.t("revenue_growth_sev2_pct"), True, "{:+.1f}%")
        c.reason = "Revenue is shrinking." if c.severity else "Revenue growing."
        return c

    def current_ratio(self, df):
        ca, cl = _v(df, "current_assets", -1), _v(df, "current_liabilities", -1)
        c = Check("current_ratio", "Current ratio (liquidity)", "warning", MISSING,
                  threshold=f"sev1 < {self.t('current_ratio_sev1'):.2f}, sev2 ≤ {self.t('current_ratio_sev2'):.2f} — {self.tag('current_ratio_sev1', 'current_ratio_sev2')}",
                  inputs=dict(current_assets=ca, current_liabilities=cl))
        x = _div(ca, cl)
        if x is None:
            c.reason = "Current assets/liabilities missing."
            return c
        self._sev(c, x, self.t("current_ratio_sev1") - 1e-9, self.t("current_ratio_sev2"), True, "{:.2f}")
        c.reason = "Short-term obligations exceed liquid assets." if c.severity else "Adequate short-term liquidity."
        return c

    def debt_to_equity(self, df):
        d, e = _v(df, "long_term_debt", -1), _v(df, "equity", -1)
        c = Check("debt_to_equity", "Long-term debt ÷ equity", "warning", MISSING,
                  threshold=f"sev1 > {self.t('debt_to_equity_sev1'):.2f}, sev2 ≥ {self.t('debt_to_equity_sev2'):.2f} — {self.tag('debt_to_equity_sev1', 'debt_to_equity_sev2')}",
                  inputs=dict(long_term_debt=d, equity=e))
        if _ok(e) and e <= 0:
            c.status, c.reason = NA, "Equity ≤ 0 — covered by the equity knockout check."
            return c
        intr = _v(df, "interest_expense", -1)
        if not _ok(d) and _ok(e):
            if _ok(intr) and intr > 0:
                c.reason = "Company pays interest but long-term debt wasn't found in the filing tags — verify manually."
                return c
            d = 0.0  # no debt tag and no interest expense -> genuinely no long-term debt
            c.inputs["long_term_debt"] = "not reported, no interest expense (treated as 0)"
        x = _div(d, e)
        if x is None:
            c.reason = "Equity missing."
            return c
        self._sev(c, x, self.t("debt_to_equity_sev1"), self.t("debt_to_equity_sev2"), False, "{:.2f}x")
        c.reason = "Heavily debt-financed." if c.severity else "Leverage reasonable."
        return c

    # ---------------- run ----------------
    def run(self, df):
        res = self._run(df)
        if "ebit_is_proxy" in df.columns and _v(df, "ebit_is_proxy", -1) == 1.0:
            for c in res[2]:
                if c.id in ("altman_zpp", "interest_coverage", "mini_stress") and c.status != MISSING:
                    c.value = f"≈ {c.value}"
                    c.data_note = ("Estimated: the 10-K has no operating-income line, so EBIT = pre-tax income + "
                                   "interest expense. One-off gains/losses in pre-tax income can distort it.")
        return res

    def _run(self, df):
        hard = [self.altman(df), self.interest_coverage(df), self.cash_burn(df),
                self.dilution(df), self.negative_equity(df), self.mini_stress(df)]
        warn = [self.piotroski(df), self.accruals(df), self.revenue_growth(df),
                 self.current_ratio(df), self.debt_to_equity(df)]
        checks = hard + warn
        verdict, why = self.decide(checks)
        return verdict, why, checks

    def decide(self, checks):
        kills = [c for c in checks if c.kind == "knockout" and c.status == FAIL]
        missing = [c for c in checks if c.status == MISSING]
        points = sum(c.severity for c in checks)  # incl. knockouts an analyst downgraded to WARN
        d = self.cfg.decision
        if kills:
            return "FAIL", f"{len(kills)} knockout(s): " + "; ".join(c.name for c in kills)
        if points > d["conditional_max_flag_points"]:
            return "FAIL", f"No knockouts, but {points} warning points (> {d['conditional_max_flag_points']})."
        if points > d["pass_max_flag_points"]:
            return "CONDITIONAL", f"No knockouts; {points} warning points — needs a closer look."
        if missing:
            return "CONDITIONAL", f"{len(missing)} check(s) couldn't run (missing data) — data gaps count against the stock."
        return "PASS", f"No knockouts; {points} warning point(s). Worth deeper analysis."


def checks_to_records(checks):
    return [asdict(c) for c in checks]
