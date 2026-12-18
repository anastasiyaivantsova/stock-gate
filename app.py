"""Stock Gate — first-look screen for public equities.

Run:  streamlit run app.py
"""
import json
import os

import pandas as pd
import streamlit as st


def _load_dotenv(path=".env"):
    """Reads KEY=value lines from a local .env file (kept out of git) into the environment."""
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

from stockgate.config import Config, list_profiles, load_profile, save_profile
from stockgate.demo import DEMO
from stockgate.macro import SERIES, get_snapshot
from stockgate import edgar
from stockgate import portfolio as pf
from stockgate.metrics import annual_table
from stockgate.overrides import TAG_OPTIONS, TARGETS, add_override, load_overrides, override_stats, tag_counts
from stockgate.screen import RESULTS_PATH, base_week, run_screen, screen_ticker, week_id

st.set_page_config(page_title="Stock Gate", layout="wide")
cfg = Config()

COLORS = {"PASS": "#1f9d55", "WARN": "#d4a017", "CONDITIONAL": "#d4a017", "FAIL": "#c53030",
          "MISSING": "#8a8f98", "N/A": "#8a8f98", "OUT OF SCOPE": "#8a8f98"}
POSTURE_COLORS = {"Green": "#1f9d55", "Yellow": "#d4a017", "Red": "#c53030"}


def badge(text, color, big=False):
    size = "1.25rem" if big else "0.8rem"
    pad = "6px 14px" if big else "2px 8px"
    return (f"<span style='background:{color};color:white;padding:{pad};border-radius:4px;"
            f"font-weight:700;font-size:{size};letter-spacing:.03em'>{text}</span>")


# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Inputs")
    tickers_raw = st.text_input("Tickers (comma-separated)", "JNJ, PFE, MRNA, ABT, TDOC")
    use_demo = st.checkbox("Add 2 synthetic demo companies", value=False,
                           help="Offline examples — clearly fake numbers, useful for showing how a FAIL looks.")
    posture_mode = st.radio("Market posture", ["Auto (FRED)"] + cfg.postures, index=0, horizontal=True,
                            help="Auto: computed once a week from Federal Reserve economic data (FRED). "
                                 "Pick a color to override it by hand — e.g. to see how a stock does in a Red market.")
    fred_key = st.text_input("FRED API key (optional)", os.environ.get("FRED_API_KEY", ""), type="password",
                             help="Free at fred.stlouisfed.org → My Account → API Keys. "
                                  "Without a key the app uses FRED's public CSV download instead.")
    sector_choice = st.selectbox("Sector thresholds", ["auto (from SEC industry code)", "default", "healthcare"])
    profiles = ["Default"] + list_profiles()
    prof_name = st.selectbox("Threshold profile", profiles,
                             index=profiles.index(st.session_state.get("profile", "Default"))
                             if st.session_state.get("profile", "Default") in profiles else 0,
                             help="Default = built-in values. Create your own on the Thresholds tab: "
                                  "fill in only what you want to change, empty fields use the default.")
    st.session_state["profile"] = prof_name
    cfg = Config(profile=load_profile(prof_name))
    email = st.text_input("Your email (SEC requires it in requests)", os.environ.get("SEC_EMAIL", ""))
    run = st.button("Run screen", type="primary", use_container_width=True)
    st.caption(f"Config version: `{cfg.version}` · profile: **{cfg.profile_name}**")

# ---------------- market context strip ----------------
@st.cache_data(ttl=6 * 3600, show_spinner="Reading this week's macro data from FRED…")
def load_snapshot(week, rules_json, key, refresh_token):
    import json as _json
    snap = get_snapshot(week, _json.loads(rules_json), api_key=key or None, refresh=refresh_token > 0)
    if snap["missing"] == len(SERIES):
        # raising means Streamlit doesn't cache the failure -> next page load tries again
        raise ConnectionError("no series could be downloaded (" + "; ".join(snap["errors"]) + ")")
    return snap


snap = None
if posture_mode.startswith("Auto"):
    try:
        snap = load_snapshot(base_week(), json.dumps(cfg.raw["macro"]), fred_key,
                             st.session_state.get("macro_refresh", 0))
    except Exception as e:
        snap = None
        st.warning(f"Couldn't reach FRED ({e}). Using Yellow until it works — or pick a posture by hand.")
if snap and snap["missing"] < len(SERIES):
    posture = snap["posture"]
    posture_source = f"auto — {snap['warnings']} of {len(SERIES)} macro warnings"
    regime = snap["regime"]
elif posture_mode.startswith("Auto"):
    posture, posture_source, regime = "Yellow", "fallback — no macro data", "unknown"
else:
    posture, posture_source, regime = posture_mode, "set by hand", "manual"

week = week_id(posture)
st.markdown(
    f"<div style='border:1px solid #444;border-radius:6px;padding:10px 16px;margin-bottom:6px;"
    f"background:rgba(127,127,127,.08);display:flex;gap:28px;align-items:center;flex-wrap:wrap'>"
    f"<b>MARKET CONTEXT</b>"
    f"<span>Regime: <i>{regime}</i></span>"
    f"<span>Posture: {badge(posture.upper(), POSTURE_COLORS[posture])} <small>({posture_source})</small></span>"
    f"<span>vs. S&P: <i>coming next</i></span>"
    f"<span>Week ID: <code>{week}</code></span>"
    f"<span>Thresholds: <b>{cfg.profile_name}</b></span></div>",
    unsafe_allow_html=True,
)
if snap:
    with st.expander("Why this posture? (macro signals from FRED)"):
        for sg in snap["signals"]:
            status = ("MISSING", "#8a8f98") if sg["warning"] is None else \
                     (("WARNING", "#c53030") if sg["warning"] else ("OK", "#1f9d55"))
            c1, c2, c3, c4 = st.columns([1, 2.4, 1.6, 5])
            c1.markdown(badge(*status), unsafe_allow_html=True)
            c2.markdown(sg["name"])
            c3.markdown(f"**{sg['value']}**" + (f"<br><small>as of {sg['as_of']}</small>" if sg["as_of"] else ""),
                        unsafe_allow_html=True)
            c4.caption(sg["detail"])
        r = cfg.raw["macro"]
        st.caption(f"Rule: {r['red_at_warnings']}+ warnings = Red, {r['yellow_at_warnings']}+ = Yellow, none = Green. "
                   f"Snapshot {snap['week_id']} built {snap['built_on']} from {snap['source']} — the same for every "
                   f"stock screened this week. Rules live in config/thresholds.json → \"macro\".")
        if snap.get("errors"):
            st.caption("Fetch errors: " + "; ".join(snap["errors"]))
        if st.button("Refresh macro data now"):
            st.session_state["macro_refresh"] = st.session_state.get("macro_refresh", 0) + 1
            get_snapshot(base_week(), cfg.raw["macro"], api_key=fred_key or None, refresh=True)
            load_snapshot.clear()
            st.rerun()

st.title("Stock Gate")
st.caption("First-look screen: is this stock even worth analyzing? "
           "One failed knockout check ends the review; warning signs add up; gaps in the data count against the stock. "
           "Data: SEC EDGAR filings (10-K). Not investment advice.")

tab_screen, tab_port, tab_ovr, tab_bench, tab_log = st.tabs(
    ["Screen", "Portfolio fit", "Override history", "Thresholds", "Audit log"])


def rescreen(idx):
    """Re-run one result with its cached financials so a new override shows up immediately."""
    r = st.session_state["results"][idx]
    st.session_state["results"][idx] = run_screen(
        r["ticker"], r["profile"], r["financials"], cfg, r["posture"], r["sector"], r.get("posture_source", ""))


def override_ui(r, idx, c):
    """Notes about past overrides + a form to add a new one."""
    o = c.get("override")
    if o:
        st.markdown(
            f"<div style='margin:-6px 0 8px 0;padding:6px 10px;border-left:3px solid #6b7cff;font-size:.85rem'>"
            f"✍️ <b>Analyst override</b> ({o['created_at'][:10]}): {o['original_status']} → {o['new_status']}"
            f"{' sev ' + str(o['new_severity']) if o['new_severity'] else ''} · <i>{o['reason']}</i>"
            f"{' · ' + ', '.join(o['tags']) if o['tags'] else ''}</div>", unsafe_allow_html=True)
    so = c.get("stale_override")
    if so and not o:
        st.markdown(
            f"<div style='margin:-6px 0 8px 0;padding:6px 10px;border-left:3px solid #8a8f98;font-size:.85rem'>"
            f"🕓 Earlier override for FY {so['fiscal_year']} (not applied — there's a newer 10-K, re-check): "
            f"<i>{so['reason']}</i></div>", unsafe_allow_html=True)
    for sc in c.get("similar_cases", []):
        st.markdown(
            f"<div style='margin:-6px 0 8px 0;padding:6px 10px;border-left:3px solid #d4a017;font-size:.85rem'>"
            f"💡 Similar past case: <b>{sc['ticker']}</b> FY {sc['fiscal_year']} failed this check with a "
            f"{sc['similarity']:.0%} similar profile and was overridden to {sc['new_status']}: "
            f"<i>{sc['reason']}</i></div>", unsafe_allow_html=True)
    if c["status"] in ("FAIL", "WARN", "MISSING") and not o:
        with st.expander(f"Override “{c['name']}”"):
            with st.form(key=f"ovr_{idx}_{c['id']}"):
                target = st.selectbox("Treat this check as", list(TARGETS), index=2 if c["kind"] == "knockout" else 0)
                tags = st.multiselect("Why (tags)", TAG_OPTIONS)
                reason = st.text_area("Your reasoning (required)",
                                      placeholder="e.g. Negative retained earnings come from 2017–2019 impairments "
                                                  "and litigation; FCF positive 5 yrs, coverage 2.4x.")
                if st.form_submit_button("Save override"):
                    try:
                        add_override(r, c["id"], target, reason, tags)
                        rescreen(idx)
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))

# ---------------- screen ----------------
with tab_screen:
    if run:
        override = None if sector_choice.startswith("auto") else sector_choice
        results = []
        tickers = [t.strip() for t in tickers_raw.split(",") if t.strip()]
        if tickers and not email:
            st.error("Enter your email in the sidebar — SEC blocks requests without a contact.")
            tickers = []
        ua = f"StockGate student project {email}"
        with st.spinner("Pulling filings from SEC EDGAR…"):
            for t in tickers:
                try:
                    results.append(screen_ticker(t, cfg, posture, ua, override, posture_source))
                except Exception as e:
                    st.warning(f"{t}: {e}")
        if use_demo:
            for name, (profile, facts) in DEMO.items():
                sector = override or cfg.sector_for_sic(profile["sic"])
                results.append(run_screen(name, profile, annual_table(facts), cfg, posture, sector, posture_source))
        st.session_state["results"] = results

    results = st.session_state.get("results", [])
    if not results:
        st.info("Enter tickers and your email in the sidebar, then press **Run screen**.")
    else:
        # summary table
        summary = pd.DataFrame([{
            "Ticker": r["ticker"], "Company": r["company"], "Sector": r["sector"],
            "FY": r["latest_fiscal_year"], "Verdict": r["verdict"],
            "Knockouts": sum(c["kind"] == "knockout" and c["status"] == "FAIL" for c in r["checks"]),
            "Warning pts": sum(c["severity"] for c in r["checks"]),
            "Missing": sum(c["status"] == "MISSING" for c in r["checks"]),
        } for r in results])
        st.subheader("Verdicts")
        st.dataframe(
            summary.style.map(lambda v: f"color:{COLORS.get(v, 'inherit')};font-weight:700", subset=["Verdict"]),
            hide_index=True, use_container_width=True)

        for idx, r in enumerate(results):
            st.divider()
            c1, c2 = st.columns([3, 1])
            c1.markdown(f"### {r['ticker']} — {r['company']}")
            c1.caption(f"{r['sic_description'] or '—'} · thresholds: **{r['sector']}** · "
                       f"latest 10-K FY end {r['latest_fiscal_year']} · week `{r['week_id']}`")
            c2.markdown(badge(r["verdict"], COLORS[r["verdict"]], big=True), unsafe_allow_html=True)
            dq = r.get("data_quality") or {}
            link = f" · [Open the 10-K on SEC.gov ↗]({r['annual_report_url']})" if r.get("annual_report_url") else ""
            if dq:
                st.caption(f"Data: {dq['reported']} lines reported in the 10-K · {dq['estimated']} estimated · "
                           f"{dq['missing']} not in filing{link}")
            st.markdown(f"**Why:** {r['why']}")
            if r.get("original_verdict"):
                st.caption(f"Rules alone said **{r['original_verdict']}** — an analyst override changed it.")

            if r["checks"]:
                for kind, title in [("knockout", "Knockout checks (any FAIL = stock is out)"),
                                    ("warning", "Warning signs (points add up)")]:
                    st.markdown(f"**{title}**")
                    rows = [c for c in r["checks"] if c["kind"] == kind]
                    for c in rows:
                        sev = f" · sev {c['severity']}" if c["severity"] else ""
                        cols = st.columns([1.1, 3, 1.4, 3.2, 4])
                        cols[0].markdown(badge(c["status"], COLORS[c["status"]]) + sev, unsafe_allow_html=True)
                        cols[1].markdown(c["name"])
                        cols[2].markdown(f"**{c['value']}**")
                        cols[3].caption(c["threshold"])
                        cols[4].caption(c["reason"])
                        if c.get("data_note"):
                            st.markdown(f"<div style='margin:-6px 0 8px 0;padding:4px 10px;border-left:3px dashed #8a8f98;"
                                        f"font-size:.8rem;color:#8a8f98'>≈ {c['data_note']}</div>", unsafe_allow_html=True)
                        override_ui(r, idx, c)
                with st.expander("Check inputs (raw numbers behind each result)"):
                    st.json({c["id"]: c["inputs"] for c in r["checks"]})

            with st.expander("Extracted financials from 10-Ks ($M)"):
                fin = r["financials"].copy()
                money = [col for col in fin.columns if col != "diluted_shares"]
                fin[money] = fin[money] / 1e6
                fin["diluted_shares"] = fin["diluted_shares"] / 1e6
                fin = fin.drop(columns=["ebit_is_proxy"], errors="ignore")
                table = fin.T.round(1)
                srcs = r["financials"].attrs.get("sources", {})
                table["source (latest year)"] = [srcs.get(i, "") for i in table.index]
                st.dataframe(table, use_container_width=True)
                st.caption("“10-K: TagName” = number reported by the company. “≈ estimated” = calculated by "
                           "Stock Gate because the filing doesn't contain that line. "
                           "“not in filing” = the company doesn't report it under any tag we read.")

# ---------------- portfolio fit ----------------
@st.cache_data(show_spinner=False)
def sector_of(ticker, user_agent):
    """Sector from the SEC industry code; funds/ETFs and unknown tickers -> 'Fund / ETF / other'."""
    try:
        cik = edgar.ticker_to_cik(ticker, user_agent)
        return pf.sector_for_sic(edgar.company_profile(cik, user_agent)["sic"])
    except Exception:
        return "Fund / ETF / other"


with tab_port:
    st.subheader("1 · Your portfolio")
    st.caption("Upload a positions export from your broker (Schwab: Accounts → Positions → Export; "
               "Fidelity: Positions → Download) and/or add holdings from other accounts by hand. "
               "Everything stays on this computer; account numbers are ignored.")

    saved = pf.list_saved()
    if saved:
        cL, cR = st.columns([3, 1])
        pick = cL.selectbox("Load a saved portfolio", ["—"] + saved)
        if cR.button("Load", use_container_width=True) and pick != "—":
            st.session_state["manual_rows"] = pf.load_saved(pick)
            st.session_state["uploaded_holdings"] = None
            st.rerun()

    files = st.file_uploader("Broker CSV export(s)", type=["csv"], accept_multiple_files=True)
    uploaded = []
    for f in files or []:
        try:
            df_up, notes = pf.parse_broker_csv(f.getvalue().decode("utf-8", errors="replace"),
                                               default_account=f.name.rsplit(".", 1)[0])
            uploaded.append(df_up)
            st.success(f"{f.name}: {len(df_up)} position(s), ${df_up['value'].sum():,.0f}"
                       + (" · " + " ".join(notes) if notes else ""))
        except ValueError as e:
            st.error(f"{f.name}: {e} If this keeps happening, send a screenshot of the first lines of the file.")
    if uploaded:
        st.session_state["uploaded_holdings"] = pf.combine(*uploaded)

    st.markdown("**Holdings in other accounts** (401k, IRA, Robinhood…) — add rows, use CASH for cash")
    manual_default = st.session_state.get("manual_rows")
    if manual_default is None or not len(manual_default):
        manual_default = pd.DataFrame([{"account": "Other account", "ticker": "", "value": None}])
    manual = st.data_editor(
        manual_default, num_rows="dynamic", hide_index=True, use_container_width=True, key="manual_editor",
        column_config={"account": st.column_config.TextColumn("Account"),
                       "ticker": st.column_config.TextColumn("Ticker"),
                       "value": st.column_config.NumberColumn("Value ($)", min_value=0, format="$%.0f")})

    holdings = pf.combine(st.session_state.get("uploaded_holdings"), manual)
    if holdings.empty:
        st.info("Upload a CSV or type at least one holding to continue.")
    else:
        if not email:
            st.warning("Enter your email in the sidebar so sectors can be looked up from SEC filings.")
        ua = f"StockGate student project {email}" if email else None
        tick = pf.by_ticker(holdings)
        sectors = {t: (sector_of(t, ua) if ua else "Fund / ETF / other") for t in tick.index if t != pf.CASH}
        view = pd.DataFrame({
            "Value ($)": tick.round(0),
            "Weight": (tick / tick.sum() * 100).round(1).astype(str) + "%",
            "Sector": [("Cash" if t == pf.CASH else sectors.get(t)) for t in tick.index],
            "Accounts": [", ".join(sorted(holdings.loc[holdings.ticker == t, "account"].unique())) for t in tick.index],
        }).sort_values("Value ($)", ascending=False)
        st.dataframe(view, use_container_width=True)
        st.caption(f"Total: ${tick.sum():,.0f} across {holdings['account'].nunique()} account(s). "
                   "Sector comes from the company's SEC industry code; ETFs and funds show as 'Fund / ETF / other' "
                   "(their holdings aren't looked through yet).")
        cS1, cS2 = st.columns([3, 1])
        save_name = cS1.text_input("Save this portfolio as", placeholder="e.g. my_portfolio")
        if cS2.button("Save", use_container_width=True) and save_name.strip():
            path = pf.save_portfolio(save_name.strip(), holdings)
            st.success(f"Saved to {path.parent.name}/{path.name} (on this computer only, not uploaded to GitHub).")

        st.subheader("2 · Your limits")
        cl1, cl2 = st.columns(2)
        limits = {"max_position_pct": cl1.number_input("Max % in one stock", 1.0, 100.0, 15.0, 1.0),
                  "max_sector_pct": cl2.number_input("Max % in one sector", 1.0, 100.0, 35.0, 1.0)}

        st.subheader("3 · What if I buy…")
        funding = st.radio("Paid with", ["New money (adds to the portfolio)", "Cash already in the portfolio"],
                           horizontal=True)
        screened = [r["ticker"] for r in st.session_state.get("results", []) if "(demo)" not in r["ticker"]]
        ideas = (screened + ["JNJ", "ABT"])[:2]
        default_sc = pd.DataFrame([
            {"scenario": "A", "ticker": ideas[0], "amount": 300.0},
            {"scenario": "B", "ticker": ideas[1], "amount": 300.0},
            {"scenario": "C", "ticker": ideas[0], "amount": 150.0},
            {"scenario": "C", "ticker": ideas[1], "amount": 150.0},
        ])
        sc = st.data_editor(
            default_sc, num_rows="dynamic", hide_index=True, use_container_width=True, key="scenario_editor",
            column_config={"scenario": st.column_config.SelectboxColumn("Scenario", options=["A", "B", "C"]),
                           "ticker": st.column_config.TextColumn("Buy ticker"),
                           "amount": st.column_config.NumberColumn("Amount ($)", min_value=0, format="$%.0f")})

        sc = sc.dropna(subset=["ticker", "amount"])
        sc = sc[sc["ticker"].astype(str).str.strip() != ""]
        sc["ticker"] = sc["ticker"].astype(str).str.upper().str.strip()
        for t in sc["ticker"].unique():
            if t not in sectors:
                sectors[t] = sector_of(t, ua) if ua else "Fund / ETF / other"

        mode = "cash" if funding.startswith("Cash") else "new"
        columns = {"Now": (tick, [])}
        for name, grp in sc.groupby("scenario"):
            buys = grp.groupby("ticker")["amount"].sum().to_dict()
            columns[name + ": " + " + ".join(f"${v:,.0f} {k}" for k, v in buys.items())] = \
                pf.apply_scenario(tick, buys, mode)
        summaries = {k: (pf.summarize(v[0], sectors, limits), v[1]) for k, v in columns.items()}

        all_secs = sorted({sname for sm, _ in summaries.values() for sname in sm["sectors"].index if sname != "Cash"},
                          key=lambda x: -summaries["Now"][0]["sectors"].get(x, 0))
        rows = {"Total value": {k: f"${sm['total']:,.0f}" for k, (sm, _) in summaries.items()},
                "Holdings (excl. cash)": {k: sm["n_holdings"] for k, (sm, _) in summaries.items()},
                "Largest position": {k: f"{sm['largest'][0]} {sm['largest'][1]:.1f}%" for k, (sm, _) in summaries.items()},
                "Cash": {k: f"{sm['cash_pct']:.1f}%" for k, (sm, _) in summaries.items()}}
        for sname in all_secs:
            rows[f"Sector · {sname}"] = {k: f"{sm['sectors'].get(sname, 0):.1f}%" for k, (sm, _) in summaries.items()}
        rows["Limit breaches"] = {k: len(sm["flags"]) for k, (sm, _) in summaries.items()}
        st.dataframe(pd.DataFrame(rows).T, use_container_width=True)

        verdicts = {r["ticker"]: r["verdict"] for r in st.session_state.get("results", [])}
        for k, (sm, notes) in summaries.items():
            if k == "Now":
                continue
            bought = [t for t in sc[sc["scenario"] == k[0]]["ticker"].unique()]
            gate = " · ".join(f"{t}: Stock Gate **{verdicts[t]}**" if t in verdicts else
                              f"{t}: not screened yet (run it on the Screen tab)" for t in bought)
            st.markdown(f"**{k}** — {gate}")
            before = {f["subject"] for f in summaries["Now"][0]["flags"]}
            for f in sm["flags"]:
                if f["subject"] not in before:
                    st.markdown(f"- ⚠️ **New breach:** {f['text']}")
            for f in sm["flags"]:
                if f["subject"] in before:
                    st.markdown(f"- Already over before this buy: {f['text']}")
            for n in notes:
                st.caption(n)
            if not sm["flags"]:
                st.markdown("- ✅ Within your limits.")
        st.caption("Funds/ETFs aren't counted against the single-stock limit (they're already diversified). "
                   "Uses dollar values from your statement — no price history yet. "
                   "Next: how each stock has moved together with the rest of the portfolio (correlation).")

# ---------------- override history ----------------
with tab_ovr:
    st.subheader("Override history")
    st.caption("Every time you disagree with a rule, it's saved here with your reasoning. "
               "Same stock + same 10-K year → applied automatically. New 10-K → you'll be asked to re-check. "
               "Other stocks with a similar profile → shown as a hint, never applied automatically.")
    ovr = load_overrides()
    if not ovr:
        st.write("No overrides yet. Use “Override …” under any FAIL / WARN check on the Screen tab.")
    else:
        st.dataframe(pd.DataFrame([{
            "date": o["created_at"][:10], "ticker": o["ticker"], "FY": o["fiscal_year"], "check": o["check_name"],
            "value": o["original_value"], "rule said": o["original_status"],
            "changed to": o["new_status"] + (f" ({o['new_severity']})" if o["new_severity"] else ""),
            "tags": ", ".join(o["tags"]), "reasoning": o["reason"]} for o in reversed(ovr)]),
            hide_index=True, use_container_width=True)
        st.markdown("**Which rules do you disagree with most?**")
        st.caption("If a check gets overridden in half or more of the cases where it fires, "
                   "its threshold in config/thresholds.json probably needs recalibrating.")
        st.dataframe(pd.DataFrame(override_stats()), hide_index=True, use_container_width=True)
        tc = tag_counts()
        if tc:
            st.markdown("**Most common reasons**")
            st.dataframe(pd.DataFrame(tc.most_common(), columns=["tag", "times"]), hide_index=True)

# ---------------- thresholds ----------------
with tab_bench:
    st.subheader("Thresholds — what counts as pass or fail")
    st.caption("Fill in **Your value** only for the settings you want to change. Empty = the default is used. "
               "Defaults depend on the posture and sector chosen; your values apply in every posture. "
               "Save under a name, then pick that profile in the sidebar and run the screen.")
    c1, c2 = st.columns(2)
    ed_sector = c1.selectbox("Show defaults for sector", ["healthcare", "default"])
    c2.markdown(f"Posture for defaults: **{posture}** (change it in the sidebar)")

    current = (cfg.profile or {}).get("values", {})
    rows = []
    for key in cfg.keys():
        kind, name, meaning = cfg.help.get(key, ["", key, ""])
        rows.append({"Type": kind, "Setting": name,
                     "Default": cfg.base_value(ed_sector, posture, key),
                     "Your value": current.get(key), "What it means": meaning, "_key": key})
    table = pd.DataFrame(rows)
    edited = st.data_editor(
        table.drop(columns=["_key"]), hide_index=True, use_container_width=True,
        disabled=["Type", "Setting", "Default", "What it means"],
        column_config={"Your value": st.column_config.NumberColumn(help="Leave empty to use the default")},
        key=f"editor_{cfg.profile_name}_{ed_sector}_{posture}")
    c3, c4 = st.columns([2, 1])
    new_name = c3.text_input("Save as profile", value="" if cfg.profile_name == "Default" else cfg.profile_name,
                             placeholder="e.g. Anastasiya, SMIF-conservative")
    if c4.button("Save profile", use_container_width=True):
        if not new_name.strip():
            st.error("Give the profile a name.")
        else:
            vals = {k: v for k, v in zip(table["_key"], edited["Your value"]) if pd.notna(v)}
            saved = save_profile(new_name, vals)
            st.session_state["profile"] = saved["name"]
            st.success(f"Saved “{saved['name']}” with {len(vals)} custom value(s). It's now selected in the sidebar — "
                       "press Run screen to use it.")
            st.rerun()
    st.markdown("**Roadmap**")
    for item in cfg.raw["roadmap"]:
        st.markdown(f"- {item}")

# ---------------- audit log ----------------
with tab_log:
    st.subheader("Audit log")
    st.caption("Each run is logged to `results/screens.jsonl` with the week ID and config version.")
    if RESULTS_PATH.exists():
        with open(RESULTS_PATH) as f:
            log = [json.loads(line) for line in f if line.strip()]
        st.dataframe(pd.DataFrame([{k: e.get(k) for k in
                     ["screened_at", "ticker", "verdict", "posture", "posture_source", "threshold_profile", "week_id", "config_version", "sector"]}
                     for e in reversed(log)]), hide_index=True, use_container_width=True)
    else:
        st.write("No screens yet.")
