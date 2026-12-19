"""Siftwise — first-look screen for public equities.

Run:  streamlit run app.py
"""
import json
import os
import re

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

from stockgate.config import (PRESET_PREFIX, SECTOR_LABELS, Config, list_profiles, load_profile, presets,
                               save_profile)
from stockgate.demo import DEMO
from stockgate.macro import SERIES, get_snapshot
from stockgate.valuation import hurdle_parts
from stockgate import ai_brief
from stockgate import peers as pr
from stockgate.resolve import resolve_input
from stockgate import edgar
from stockgate import portfolio as pf
from stockgate.metrics import annual_table
from stockgate.overrides import TAG_OPTIONS, TARGETS, add_override, load_overrides, override_stats, tag_counts
from stockgate.screen import RESULTS_PATH, base_week, run_screen, screen_ticker, week_id

st.set_page_config(page_title="Siftwise — Free Stock Screener from SEC Filings", layout="wide", initial_sidebar_state="collapsed")
cfg = Config()

# One muted palette for every status: (text, background, border)
_GOOD, _WATCH, _BAD, _NONE = ("#1F6B47", "#E8F3ED", "#C3DFCF"), ("#8A5A00", "#FBF2DE", "#EFDCAE"), \
                             ("#9B2C2C", "#F9E7E7", "#ECC6C6"), ("#566070", "#EEF0F3", "#D6DAE1")
PALETTE = {"PASS": _GOOD, "OK": _GOOD, "Green": _GOOD,
           "WARN": _WATCH, "CONDITIONAL": _WATCH, "Yellow": _WATCH,
           "FAIL": _BAD, "WARNING": _BAD, "Red": _BAD,
           "MISSING": _NONE, "N/A": _NONE, "OUT OF SCOPE": _NONE,
           "ATTRACTIVE": _GOOD, "FAIR": _WATCH, "EXPENSIVE": _BAD, "NO VALUATION": _NONE}
COLORS = {k: v[0] for k, v in PALETTE.items()}   # text colour, used in tables


def badge(text, kind=None, big=False):
    fg, bg, border = PALETTE.get(kind or text, _NONE)
    size, pad = ("0.95rem", "5px 14px") if big else ("0.7rem", "2px 8px")
    return (f"<span style='display:inline-block;background:{bg};color:{fg};border:1px solid {border};"
            f"padding:{pad};border-radius:4px;font-weight:600;font-size:{size};letter-spacing:.06em;"
            f"text-transform:uppercase;white-space:nowrap'>{text}</span>")


st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root { --ink:#0F172A; --muted:#64748B; --faint:#94A3B8; --line:#E6E9EF; --accent:#4F46E5; --card:#FFFFFF; }
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important; }
.stApp { background:
  radial-gradient(900px 360px at 12% -8%, rgba(99,102,241,.10), rgba(99,102,241,0) 70%),
  radial-gradient(700px 300px at 95% -10%, rgba(20,184,166,.07), rgba(20,184,166,0) 70%),
  #F6F7F9; }
[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 3rem; max-width: 1180px; }
h1, h2, h3, h4 { letter-spacing: -0.015em; color: var(--ink); }
h3 { font-size: 1.15rem !important; font-weight: 600 !important; }
h4 { font-size: 1rem !important; font-weight: 600 !important; color: var(--ink); }
[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid var(--line); }
[data-testid="stSidebar"] h2 { font-size: .78rem; text-transform: uppercase; letter-spacing: .1em; color: var(--muted); }
/* pill tabs (works for both old and new Streamlit tab markup) */
[role="tablist"] { gap: 4px !important; background: #ECEEF3; padding: 4px !important; border-radius: 12px;
  width: fit-content; border-bottom: none !important; box-shadow: none !important; }
[role="tab"] { padding: 6px 14px !important; border-radius: 9px; font-weight: 500; color: var(--muted);
  height: auto !important; border: none !important; }
[role="tab"] p { font-size: .9rem; margin: 0; }
[role="tab"][aria-selected="true"] { background: #FFFFFF; color: var(--ink) !important;
  box-shadow: 0 1px 2px rgba(15,23,42,.08), 0 1px 1px rgba(15,23,42,.04); }
.react-aria-SelectionIndicator, [data-baseweb="tab-highlight"], [data-baseweb="tab-border"] { display: none !important; }
[data-testid="stTabs"] > div:first-child { border-bottom: none !important; }
/* inputs, buttons, expanders */
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="textarea"] { border-radius: 10px !important; }
.stButton > button, .stFormSubmitButton > button { border-radius: 10px; font-weight: 500; }
[data-testid="stExpander"] details { background: var(--card); border: 1px solid var(--line); border-radius: 12px; }
[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }
hr { margin: 1.4rem 0 !important; border-color: var(--line) !important; }
/* header */
.sg-eyebrow { font-size: .72rem; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; color: var(--accent); }
.sg-title { font-size: 2.1rem; font-weight: 700; color: var(--ink); margin: .15rem 0 .3rem 0; letter-spacing: -0.02em; }
.sg-sub { color: var(--muted); font-size: .93rem; max-width: 760px; margin-bottom: 1.2rem; line-height: 1.55; }
/* cards */
.sg-card, .sg-rcard, .sg-step { background: var(--card); border: 1px solid var(--line); border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04), 0 6px 16px rgba(15,23,42,.03); }
.sg-card { padding: 16px 20px; display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 14px 24px; margin-bottom: 1rem; }
.sg-label { font-size: .68rem; font-weight: 600; letter-spacing: .1em; text-transform: uppercase; color: var(--faint); }
.sg-value { font-size: .93rem; color: var(--ink); margin-top: 4px; font-weight: 500; }
.sg-steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin: 1.3rem 0 1rem 0; }
.sg-step { padding: 18px 20px; }
.sg-num { display: inline-flex; width: 26px; height: 26px; border-radius: 8px; background: #EEF0FF; color: var(--accent);
  font-size: .8rem; font-weight: 700; align-items: center; justify-content: center; margin-bottom: 10px; }
.sg-step b { display: block; font-size: .93rem; color: var(--ink); margin-bottom: 4px; }
.sg-step span { font-size: .83rem; color: var(--muted); line-height: 1.5; }
.sg-rcard { padding: 18px 20px; height: 100%; margin-bottom: 12px; transition: box-shadow .15s ease; }
.sg-rcard:hover { box-shadow: 0 1px 2px rgba(15,23,42,.05), 0 10px 24px rgba(15,23,42,.07); }
.sg-rhead { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
.sg-tk { font-size: 1.2rem; font-weight: 700; color: var(--ink); line-height: 1.2; letter-spacing: -0.01em; }
.sg-co { font-size: .78rem; color: var(--muted); margin-top: 2px; }
.sg-meta { font-size: .78rem; color: var(--muted); margin-top: 14px; padding-top: 12px; border-top: 1px solid #F0F2F6; }
.sg-why { font-size: .84rem; color: var(--ink); margin-top: 6px; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.sg-val { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 12px; padding-top: 10px;
  border-top: 1px solid #F0F2F6; font-size: .78rem; color: var(--muted); }
.sg-soon { background: #EEF0FF; color: #4F46E5; border-radius: 999px; padding: 2px 9px; font-weight: 600; }
.sg-kind { font-size: .66rem; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: var(--faint); }
.sg-note { margin: -4px 0 10px 0; padding: 7px 12px; border-left: 2px solid #CBD5E1; font-size: .84rem; color: #334155;
  background: #FFFFFF; border-radius: 0 8px 8px 0; }
</style>
""", unsafe_allow_html=True)


# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Settings")
    st.caption("Optional. The defaults work for most screens.")
    posture_mode = st.radio("Market posture", ["Auto (FRED)"] + cfg.postures, index=0, horizontal=True,
                            help="Auto: computed once a week from Federal Reserve economic data (FRED). "
                                 "Pick a color to override it by hand — e.g. to see how a stock does in a Red market.")
    # The FRED key is read only from .env / Streamlit Secrets on the server and never sent to the page,
    # so visitors of the public app can't see it.
    fred_key = os.environ.get("FRED_API_KEY", "")
    _sector_opts = ["auto (from industry code)"] + Config().sectors()
    sector_choice = st.selectbox("Sector thresholds", _sector_opts,
                                 format_func=lambda x: SECTOR_LABELS.get(x, x),
                                 help="Auto picks the rule set from the company's industry. "
                                      "See what differs per sector on the Thresholds tab.")
    profiles = ["Default"] + list_profiles()
    prof_name = st.selectbox("Threshold profile", profiles,
                             index=profiles.index(st.session_state.get("profile", "Default"))
                             if st.session_state.get("profile", "Default") in profiles else 0,
                             help="Default = built-in values. Presets = stricter or growth-friendly rules. "
                                  "Make your own on the Thresholds tab.")
    st.session_state["profile"] = prof_name
    cfg = Config(profile=load_profile(prof_name))
    st.caption(f"Config version: `{cfg.version}` · profile: **{cfg.profile_name}**")

# ---------------- header ----------------
HOW_TO = """
**How to use it**
1. Type tickers or company names (e.g. `JNJ, apple, eli lilly`) and your email, then press **Run screen**.
2. Read the verdict cards: **PASS** (worth a deeper look), **CONDITIONAL** (look, but know the weak spots),
   **FAIL** (a knockout check failed).
3. Pick a company under **Details** for the full picture, or open **Compare** to see them side by side.

Tip: type `DEMO` to add two made-up example companies (one healthy, one failing).

**What you get for each stock**
- **Summary**: health verdict, valuation tag, next earnings date and data quality in one line.
- **Checks**: 11 tests from the last 5 annual reports (bankruptcy risk, interest coverage, cash burn,
  dilution, a mini stress test, quality and liquidity signs), each with the number, the threshold and why.
- **Valuation**: price, P/E, EV/EBITDA, FCF yield, a rough expected return vs. a return hurdle, and peers.
- **News & events**: an optional AI summary, next earnings and how the stock moved on past reports,
  filtered headlines and the company's own SEC announcements (8-Ks).
- **Data**: every number with its source, so anything can be checked.

**Where the data comes from**
- SEC EDGAR (official 10-K and 8-K filings), FRED (macro), Yahoo Finance (prices, earnings dates,
  headlines, and a backup for companies without SEC filings), Gemini or Claude for the optional summary.
- Missing data is never treated as good news: it shows as MISSING and counts against the stock.

**What it is not**: a price forecast or investment advice. It tells you whether a stock is worth your time.
"""
h1, h2 = st.columns([5, 1], vertical_alignment="top")
h1.markdown("<div class='sg-eyebrow'>Equity research · first-look screen</div>"
            "<div class='sg-title'>Siftwise</div>"
            "<div class='sg-sub'>Is this stock even worth analyzing? One failed knockout check ends the review, "
            "warning signs add up, and gaps in the data count against the stock. Not investment advice.</div>",
            unsafe_allow_html=True)
with h2.popover("How it works", width="stretch"):
    st.markdown(HOW_TO)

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
        st.warning("Macro data from FRED is unavailable right now, so the posture falls back to Yellow. "
                   "Add FRED_API_KEY to .env or Streamlit Secrets, or pick a posture by hand in the side panel.")
        st.caption(f"Details: {e}")
if snap and snap["missing"] < len(SERIES):
    posture = snap["posture"]
    posture_source = f"auto — {snap['warnings']} of {len(SERIES)} macro warnings"
    regime = snap["regime"]
elif posture_mode.startswith("Auto"):
    posture, posture_source, regime = "Yellow", "fallback — no macro data", "unknown"
else:
    posture, posture_source, regime = posture_mode, "set by hand", "manual"

week = week_id(posture)
_hparts, _hurdle = hurdle_parts(cfg, posture)


def _fmt_money(x):
    if x is None:
        return "—"
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(x) >= div:
            return f"${x / div:,.1f}{suf}"
    return f"${x:,.0f}"


def _fmt(x, kind):
    if x is None:
        return "—"
    return {"x": f"{x:.1f}x", "pct": f"{x:.1f}%", "price": f"${x:,.2f}"}[kind]


def _cell(label, value):
    return f"<div><div class='sg-label'>{label}</div><div class='sg-value'>{value}</div></div>"


st.markdown(
    "<div class='sg-card'>"
    + _cell("Market posture", badge(posture, posture) + f"<div style='font-size:.75rem;color:#6B7686;margin-top:4px'>{posture_source}</div>")
    + _cell("Regime", regime.capitalize() if regime else "—")
    + _cell("Thresholds", cfg.profile_name)
    + _cell("Week", week)
    + _cell("Return hurdle", f"{_hurdle:.1f}%<div style='font-size:.75rem;color:#6B7686;margin-top:4px'>"
            + " + ".join(f"{p:g}" for _, p in _hparts) + " (S&amp;P, stock, posture)</div>")
    + "</div>",
    unsafe_allow_html=True,
)
if snap:
    with st.expander("Why this posture? (macro signals from FRED)"):
        for sg in snap["signals"]:
            status = "MISSING" if sg["warning"] is None else ("WARNING" if sg["warning"] else "OK")
            c1, c2, c3, c4 = st.columns([1, 2.4, 1.6, 5])
            c1.markdown(badge(status), unsafe_allow_html=True)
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

tab_screen, tab_cmp, tab_port, tab_bench, tab_hist = st.tabs(
    ["Screen", "Compare", "Portfolio fit", "Rules", "History"])


def rescreen(idx):
    """Re-run one result with its cached financials so a new override shows up immediately."""
    r = st.session_state["results"][idx]
    st.session_state["results"][idx] = run_screen(
        r["ticker"], r["profile"], r["financials"], cfg, r["posture"], r["sector"], r.get("posture_source", ""),
        r.get("market"))


def override_ui(r, idx, c):
    """Notes about past overrides + a form to add a new one."""
    o = c.get("override")
    if o:
        st.markdown(
            f"<div class='sg-note' style='border-left-color:#4F46E5'>"
            f"<b>Analyst override</b> ({o['created_at'][:10]}): {o['original_status']} → {o['new_status']}"
            f"{' sev ' + str(o['new_severity']) if o['new_severity'] else ''} · <i>{o['reason']}</i>"
            f"{' · ' + ', '.join(o['tags']) if o['tags'] else ''}</div>", unsafe_allow_html=True)
    so = c.get("stale_override")
    if so and not o:
        st.markdown(
            f"<div class='sg-note'>"
            f"<b>Earlier override</b> for FY {so['fiscal_year']} (not applied — there's a newer 10-K, re-check): "
            f"<i>{so['reason']}</i></div>", unsafe_allow_html=True)
    for sc in c.get("similar_cases", []):
        st.markdown(
            f"<div class='sg-note' style='border-left-color:#D9B86A'>"
            f"<b>Similar past case:</b> <b>{sc['ticker']}</b> FY {sc['fiscal_year']} failed this check with a "
            f"{sc['similarity']:.0%} similar profile and was overridden to {sc['new_status']}: "
            f"<i>{sc['reason']}</i></div>", unsafe_allow_html=True)


def override_form(r, idx):
    """One place to disagree with the rules, instead of a form under every check."""
    eligible = [c for c in r["checks"] if c["status"] in ("FAIL", "WARN", "MISSING") and not c.get("override")]
    if not eligible:
        return
    with st.expander("Disagree with a result? Override a check"):
        with st.form(key=f"ovr_{idx}"):
            labels = {f"{c['name']} — {c['status']} ({c['value']})": c for c in eligible}
            choice = st.selectbox("Check", list(labels))
            c = labels[choice]
            target = st.selectbox("Treat it as", list(TARGETS), index=2 if c["kind"] == "knockout" else 0)
            tags = st.multiselect("Why (tags)", TAG_OPTIONS)
            reason = st.text_area("Your reasoning (required)",
                                  placeholder="e.g. Negative retained earnings come from 2017–2019 impairments "
                                              "and litigation; FCF positive 5 yrs, coverage 2.4x.")
            st.caption("Saved with your reasoning. Re-applied to this stock until a new 10-K comes out; "
                       "shown as a hint for similar stocks.")
            if st.form_submit_button("Save override"):
                try:
                    add_override(r, labels[choice]["id"], target, reason, tags)
                    rescreen(idx)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

# ---------------- screen ----------------
EXAMPLE_TICKERS = "JNJ, TEVA, MRNA"
st.session_state.setdefault("tickers", "")
st.session_state.setdefault("email", os.environ.get("SEC_EMAIL", ""))


def _use_example():
    st.session_state["tickers"] = EXAMPLE_TICKERS
    st.session_state["autorun"] = True


def render_check(r, idx, c):
    sev = f" · {c['severity']} pt" + ("s" if c["severity"] > 1 else "") if c["severity"] else ""
    cols = st.columns([1.1, 3, 1.4, 3.2, 4])
    cols[0].markdown(badge(c["status"]), unsafe_allow_html=True)
    cols[1].markdown(f"<div class='sg-kind'>{'Knockout' if c['kind'] == 'knockout' else 'Warning sign'}{sev}</div>"
                     f"{c['name']}", unsafe_allow_html=True)
    cols[2].markdown(f"**{c['value']}**")
    cols[3].caption(c["threshold"])
    cols[4].caption(c["reason"])
    if c.get("data_note"):
        st.markdown(f"<div class='sg-note' style='border-left-style:dashed;color:#6B7686;font-size:.8rem'>"
                    f"≈ {c['data_note']}</div>", unsafe_allow_html=True)
    override_ui(r, idx, c)


def _check(r, cid):
    return next((c for c in r["checks"] if c["id"] == cid), None)


def summary_strip(r):
    v = r.get("valuation") or {}
    e = r.get("events") or {}
    dq = r.get("data_quality") or {}
    kills = sum(c["kind"] == "knockout" and c["status"] == "FAIL" for c in r["checks"])
    warns = sum(c["status"] == "WARN" for c in r["checks"])
    miss = sum(c["status"] == "MISSING" for c in r["checks"])
    small = "<div style='font-size:.75rem;color:#6B7686;margin-top:4px'>{}</div>"
    val_sub = (f"{v['expected_return']:.1f}% vs {v['hurdle']:.1f}% hurdle"
               if v.get("expected_return") is not None else "no price data")
    nxt = e.get("next_earnings")
    ev = (f"in {e['days_to']} days" + (small.format(f"usually ±{e['pattern']['typical_abs_move']:.1f}%")
                                       if (e.get("pattern") or {}).get("n") else small.format(nxt))
          ) if nxt and (e.get("days_to") or -1) >= 0 else "—"
    flags = f"{kills} knockout · {warns} warning" + (f" · {miss} missing" if miss else "")
    backup = dq.get("backup", 0)
    data = ("SEC 10-K" if not backup and not r.get("data_source", "").startswith("Yahoo")
            else ("Yahoo backup" if r.get("data_source", "").startswith("Yahoo") else f"10-K + {backup} from Yahoo"))
    st.markdown(
        "<div class='sg-card'>"
        + _cell("Health", badge(r["verdict"]) + small.format(flags))
        + _cell("Valuation", badge(v.get("label", "NO VALUATION")) + small.format(val_sub))
        + _cell("Next earnings", ev)
        + _cell("Data", data + small.format(f"FY {r['latest_fiscal_year']}"))
        + "</div>", unsafe_allow_html=True)


def checks_tab(r, idx):
    if not r["checks"]:
        st.info(r["why"])
        return
    attention = [c for c in r["checks"] if c["status"] in ("FAIL", "WARN", "MISSING") or c.get("override")]
    passed = [c for c in r["checks"] if c not in attention]
    st.markdown("**Needs attention**" if attention else "**Nothing flagged** — every check passed.")
    for c in attention:
        render_check(r, idx, c)
    if passed and st.toggle(f"Show passed checks ({len(passed)})", key=f"show_passed_{idx}"):
        for c in passed:
            render_check(r, idx, c)
    override_form(r, idx)


def peers_block(r, v):
    vm = v.get("metrics") or {}
    if not vm:
        return
    pkey = f"peers_{r['ticker']}"
    plist0, how = pr.default_peers(r["ticker"], r.get("sic"), r.get("sector"), r.get("industry"))
    default = ", ".join(plist0)
    with st.container(border=True):
        st.markdown("**Compared with peers**")
        if how:
            st.caption(f"Suggested peers: {how}. Edit the list if you know closer competitors.")
        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
        plist = c1.text_input("Peers", value=default, key=f"plist_{r['ticker']}",
                              placeholder="e.g. PFE, MRK, ABBV", help="Edit freely: tickers separated by commas.")
        if c2.button("Compare", key=f"pbtn_{r['ticker']}", width="stretch"):
            got, failed = [], []
            with st.spinner("Fetching peer multiples..."):
                for t in [x.strip().upper() for x in plist.split(",") if x.strip()][:8]:
                    try:
                        got.append(pr.fetch_peer(t))
                    except Exception:
                        failed.append(t)
            st.session_state[pkey] = dict(peers=got, failed=failed)
        res = st.session_state.get(pkey)
        if res:
            rows = pr.compare(vm, res["peers"])
            st.markdown(pr.headline(rows))
            table = [dict(Company=f"{r['ticker']} (this)", **{"P/E": vm.get("pe"), "EV/EBITDA": vm.get("ev_ebitda"),
                                                              "FCF yield %": vm.get("fcf_yield")})]
            table += [dict(Company=p["ticker"], **{"P/E": p["pe"], "EV/EBITDA": p["ev_ebitda"],
                                                   "FCF yield %": p["fcf_yield"]}) for p in res["peers"]]
            table.append(dict(Company="Peer median", **{x["label"] if x["key"] != "fcf_yield" else "FCF yield %":
                                                        x["median"] for x in rows}))
            st.dataframe(pd.DataFrame(table).round(1), hide_index=True, width="stretch")
            st.caption("Peer multiples from Yahoo Finance (trailing). "
                       + (f"No data for: {', '.join(res['failed'])}. " if res["failed"] else "")
                       + "Different accounting choices make peer gaps a starting point, not a verdict.")
        elif not default:
            st.caption("No default peer group for this industry yet: type a few similar companies and press Compare.")


def valuation_tab(r):
    v = r.get("valuation")
    if not v:
        st.info("No valuation: not enough data.")
        return
    vm = v.get("metrics") or {}
    st.markdown(
        "<div class='sg-card'>"
        + _cell("Price", _fmt(vm.get("price"), "price"))
        + _cell("Market cap", _fmt_money(vm.get("market_cap")))
        + _cell("P/E", _fmt(vm.get("pe"), "x"))
        + _cell("EV / EBITDA", _fmt(vm.get("ev_ebitda"), "x"))
        + _cell("FCF yield", _fmt(vm.get("fcf_yield"), "pct"))
        + _cell("vs. hurdle", badge(v["label"]))
        + "</div>", unsafe_allow_html=True)
    if v.get("expected_return") is not None:
        st.markdown(
            f"Rough expected return **{v['expected_return']:.1f}%** "
            f"= FCF yield {v['fcf_yield']:.1f}% + revenue growth {v['growth']:.1f}% · "
            f"hurdle **{v['hurdle']:.1f}%** = "
            + " + ".join(f"{name[0].lower() + name[1:] if not name.startswith('S&P') else name} {p:g}%"
                         for name, p in v["hurdle_parts"]))
    mk = v.get("market") or {}
    st.caption(" · ".join(v.get("notes", []) +
                          ([f"Price from {mk.get('source')}, {mk.get('as_of')}."] if mk.get("source") else [])
                          + ["A rough screen, not a price target."]))
    peers_block(r, v)


def ai_block(r, e, filings):
    if not ((e and e.get("news")) or filings):
        return
    prov = ai_brief.provider()
    if not prov:
        st.caption("Tip: add GEMINI_API_KEY or ANTHROPIC_API_KEY (in .env or Streamlit Secrets) "
                   "to get a neutral AI summary of the news below.")
        return
    bkey = f"brief_{r['ticker']}"
    with st.container(border=True):
        st.markdown("**AI news brief**")
        if bkey not in st.session_state:
            if st.button(f"Summarize the news ({prov})", key=f"bbtn_{r['ticker']}"):
                with st.spinner("Reading headlines and filings..."):
                    try:
                        st.session_state[bkey] = ai_brief.brief(r)
                    except Exception as ex:
                        st.session_state[bkey] = dict(error=type(ex).__name__ + (
                            f" {ex.response.status_code}" if getattr(ex, "response", None) is not None else ""))
                st.rerun()
            return
        b = st.session_state[bkey]
        if b.get("error"):
            st.warning(f"AI brief failed ({b['error']}). Check the API key and try again later.")
            del st.session_state[bkey]
            return
        st.markdown(b["summary"])
        if b.get("watch"):
            st.markdown("What to watch in the next filing")
            for w in b["watch"]:
                st.markdown(f"- **{w.get('item', '')}** ({w.get('date', '')}) → "
                            f"{', '.join(w.get('checks', []))}: {w['why']}")
        st.caption(f"Written by {b['provider']} from the headlines and 8-Ks below, {b['as_of']}. "
                   "A summary, not a forecast or advice; open the sources to verify.")


def news_tab(r):
    e = r.get("events") or {}
    filings = r.get("recent_8k") or []
    ai_block(r, e, filings)
    nxt = e.get("next_earnings")
    pat = e.get("pattern") or {}
    st.markdown(
        "<div class='sg-card'>"
        + _cell("Next earnings", (f"{nxt}<div style='font-size:.75rem;color:#6B7686;margin-top:4px'>"
                                  f"in {e['days_to']} days</div>") if nxt and (e.get("days_to") or -1) >= 0 else "—")
        + _cell("Typical move on report", f"±{pat['typical_abs_move']:.1f}%" if pat.get("n") else "—")
        + _cell("Up after report", f"{pat['up']} of {pat['n']}" if pat.get("n") else "—")
        + _cell("EPS beat estimate", f"{pat['beats']} of {pat['beats_known']}" if pat.get("beats_known") else "—")
        + "</div>", unsafe_allow_html=True)
    for line in e.get("lines", []):
        st.markdown(f"<div class='sg-note'>{line}</div>" if "either way" in line else line, unsafe_allow_html=True)
    if pat.get("rows"):
        with st.expander(f"Past reports ({pat['n']})"):
            st.dataframe(pd.DataFrame([dict(
                Report=x["date"], **{"EPS est.": x["eps_estimate"], "EPS actual": x["eps_actual"],
                                     "Beat": {True: "yes", False: "no", None: "—"}[x["beat"]],
                                     "Price move (2-day)": f"{x['move_pct']:+.1f}%"}) for x in reversed(pat["rows"])]),
                hide_index=True, width="stretch")
    cL, cR = st.columns(2)
    with cL:
        st.markdown("**Latest headlines**")
        if e.get("news"):
            for n in e["news"]:
                st.markdown(f"- [{n['title']}]({n['url']}) <span style='color:#8A94A6;font-size:.8rem'>"
                            f"· {n['publisher']} {n['published']}</span>", unsafe_allow_html=True)
        else:
            st.caption("No company-specific headlines found right now.")
    with cR:
        st.markdown("**Official announcements (SEC 8-K)**")
        if filings:
            for f in filings:
                flag = " " + badge("Check", "FAIL") if f.get("red_flag") else ""
                st.markdown(f"- {f['date']} · [{', '.join(f['items'])}]({f['url']}){flag}", unsafe_allow_html=True)
        else:
            st.caption("No 8-K filings (companies without SEC filings don't have them).")
    st.caption("Prices, earnings dates and headlines: Yahoo Finance"
               + (f", {e['as_of']}" if e.get("as_of") else "") + ". "
               + ("Not available: " + ", ".join(e["errors"]) + ". " if e.get("errors") else "")
               + "History shows how big the swing usually is, not which way the next one goes.")


def data_tab(r):
    dq = r.get("data_quality") or {}
    link = f" · [Open the 10-K on SEC.gov ↗]({r['annual_report_url']})" if r.get("annual_report_url") else ""
    st.markdown(f"**Source:** {r.get('data_source', 'SEC 10-K filings')}{link}")
    if dq:
        st.caption(f"Latest year: {dq.get('reported', 0)} lines reported in the 10-K · {dq.get('backup', 0)} from Yahoo "
                   f"backup · {dq.get('estimated', 0)} estimated · {dq.get('missing', 0)} missing")
    fin = r["financials"].copy()
    money = [col for col in fin.columns if col != "diluted_shares"]
    fin[money] = fin[money] / 1e6
    fin["diluted_shares"] = fin["diluted_shares"] / 1e6
    fin = fin.drop(columns=["ebit_is_proxy"], errors="ignore")
    table = fin.T.round(1)
    srcs = r["financials"].attrs.get("sources", {})
    table["source (latest year)"] = [srcs.get(i, "") for i in table.index]
    st.markdown("**Annual financials ($M, shares in M)**")
    st.dataframe(table, width="stretch")
    st.caption("“10-K: TagName” = reported by the company. “Yahoo Finance” = backup source used because the "
               "filing doesn't tag that line (or the company doesn't file with the SEC). “≈ estimated” = "
               "calculated by Siftwise. “not in filing / not available” = no source has it.")
    with st.expander("Check inputs (raw numbers behind each result)"):
        st.json({c["id"]: c["inputs"] for c in r["checks"]})


def render_details(r, idx):
    c1, c2 = st.columns([3, 1])
    c1.markdown(f"### {r['ticker']} — {(r['company'] or '').title()}")
    c1.caption(f"{r['sic_description'] or '—'} · thresholds: **{r['sector']}**")
    c2.markdown(f"<div style='text-align:right;margin-top:10px'>{badge(r['verdict'], big=True)}</div>",
                unsafe_allow_html=True)
    summary_strip(r)
    st.markdown(f"**Why:** {r['why']}")
    if r.get("original_verdict"):
        st.caption(f"Rules alone said **{r['original_verdict']}** — an analyst override changed it.")
    t1, t2, t3, t4 = st.tabs(["Checks", "Valuation", "News & events", "Data & sources"])
    with t1:
        checks_tab(r, idx)
    with t2:
        valuation_tab(r)
    with t3:
        news_tab(r)
    with t4:
        data_tab(r)


def compare_view(results):
    def cv(r, cid):
        c = _check(r, cid)
        return c["value"] if c else "—"
    rows = []
    for r in results:
        v = r.get("valuation") or {}
        vm = v.get("metrics") or {}
        e = r.get("events") or {}
        rows.append({
            "Ticker": r["ticker"], "Health": r["verdict"], "Valuation": v.get("label", "—"),
            "Exp. return %": v.get("expected_return"), "P/E": vm.get("pe"), "EV/EBITDA": vm.get("ev_ebitda"),
            "FCF yield %": vm.get("fcf_yield"), "Rev. growth %": v.get("growth"),
            "Altman Z''": cv(r, "altman_zpp"), "Coverage": cv(r, "interest_coverage"),
            "Piotroski": cv(r, "piotroski"), "Debt/Equity": cv(r, "debt_to_equity"),
            "Next earnings": e.get("next_earnings") or "—",
            "Typical move %": (e.get("pattern") or {}).get("typical_abs_move"),
        })
    df = pd.DataFrame(rows).set_index("Ticker")
    return df.apply(lambda col: col.map(lambda x: "—" if x is None or (isinstance(x, float) and pd.isna(x))
                                         else (f"{x:.1f}" if isinstance(x, float) else str(x))))


with tab_screen:
    # ---- 1. one simple input row ----
    c_t, c_e, c_b = st.columns([5, 3, 1.4], vertical_alignment="bottom")
    tickers_raw = c_t.text_input("Tickers or company names", key="tickers", placeholder="e.g. JNJ, apple, eli lilly",
                                 help="Tickers or names, separated by commas, spaces or \"and\": e.g. `apple and microsoft`, `JNJ PFE`, `johnson & johnson, sandoz`. US companies use SEC 10-K filings; foreign ones (e.g. Sandoz) fall back to Yahoo Finance.")
    email = c_e.text_input("Your email", key="email", placeholder="you@example.com",
                           help="The SEC asks every data request to carry a contact email. It isn't stored anywhere.")
    run = c_b.button("Run screen", type="primary", width="stretch") or st.session_state.pop("autorun", False)
    st.caption("Market posture, sector rules and your own thresholds live in the side panel (›, top left). "
               "The defaults work for most screens.")

    if run:
        override = None if sector_choice.startswith("auto") else sector_choice
        results = []
        # tickers or company names, separated by commas, spaces, "and", "и", "&" ...
        use_demo = bool(re.search(r"\bdemo\b", tickers_raw, flags=re.I))   # DEMO adds two synthetic examples
        raw_wo_demo = re.sub(r"\bdemo\b", " ", tickers_raw, flags=re.I).strip(" ,;")
        tickers, notes = [], []
        if not raw_wo_demo and not use_demo:
            st.error("Type at least one ticker or company name, e.g. JNJ or apple.")
        elif raw_wo_demo and not email:
            st.error("Add your email next to the tickers — the SEC blocks requests without a contact.")
        elif raw_wo_demo:
            try:
                tickers, notes = resolve_input(raw_wo_demo, f"Siftwise student project {email}")
            except Exception as e:
                st.error(f"Couldn't read the SEC company list ({type(e).__name__}). Try again in a minute.")
        st.session_state["match_notes"] = notes
        ua = f"Siftwise student project {email}"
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
        if results:
            st.session_state["results"] = results

    results = st.session_state.get("results", [])

    # ---- empty state: show the path, not a wall of options ----
    if not results:
        st.markdown(
            "<div class='sg-steps'>"
            "<div class='sg-step'><div class='sg-num'>1</div><b>Type tickers</b>"
            "<span>One or several US-listed companies, e.g. JNJ, ABT.</span></div>"
            "<div class='sg-step'><div class='sg-num'>2</div><b>Run the screen</b>"
            "<span>Siftwise reads the last 5 annual reports (SEC, or Yahoo as a backup) and runs 11 checks.</span></div>"
            "<div class='sg-step'><div class='sg-num'>3</div><b>Read the verdict</b>"
            "<span>PASS, CONDITIONAL or FAIL, plus valuation and news. Compare several stocks in the Compare tab.</span></div>"
            "</div>", unsafe_allow_html=True)
        st.button(f"Try an example: {EXAMPLE_TICKERS}", on_click=_use_example)
    else:
        # ---- 2. verdict cards: the answer first ----
        st.markdown("#### Verdicts")
        if st.session_state.get("match_notes"):
            st.caption("Matched: " + " · ".join(st.session_state["match_notes"])
                       + ". Not the company you meant? Type its ticker instead.")
        for row_start in range(0, len(results), 3):
            cols = st.columns(3)
            for col, r in zip(cols, results[row_start:row_start + 3]):
                kills = sum(c["kind"] == "knockout" and c["status"] == "FAIL" for c in r["checks"])
                pts = sum(c["severity"] for c in r["checks"])
                miss = sum(c["status"] == "MISSING" for c in r["checks"])
                meta = (f"{kills} knockout{'s' if kills != 1 else ''} · {pts} warning pt{'s' if pts != 1 else ''}"
                        + (f" · {miss} missing" if miss else ""))
                company = (r["company"] or "").title()
                v = r.get("valuation") or {}
                vm = v.get("metrics") or {}
                val_line = (f"<div class='sg-val'><span class='sg-kind'>Valuation</span> "
                            f"{badge(v.get('label', 'NO VALUATION'))}"
                            f"<span>P/E {_fmt(vm.get('pe'), 'x')} · FCF yield {_fmt(vm.get('fcf_yield'), 'pct')}</span></div>")
                e = r.get("events") or {}
                if e.get("soon"):
                    val_line += (f"<div class='sg-val'><span class='sg-kind'>Event</span>"
                                 f"<span class='sg-soon'>Earnings in {e['days_to']}d</span>"
                                 + (f"<span>usually ±{e['pattern']['typical_abs_move']:.0f}%</span>"
                                    if e.get('pattern', {}).get('n') else "") + "</div>")
                col.markdown(
                    f"<div class='sg-rcard'><div class='sg-rhead'><div><div class='sg-tk'>{r['ticker']}</div>"
                    f"<div class='sg-co'>{company}</div></div>{badge(r['verdict'])}</div>"
                    f"<div class='sg-meta'>{meta}</div><div class='sg-why'>{r['why']}</div>{val_line}</div>",
                    unsafe_allow_html=True)

        # ---- 3. details for one company at a time ----
        st.markdown("#### Details")
        names = [r["ticker"] for r in results]
        if st.session_state.get("detail_pick") not in names:
            st.session_state.pop("detail_pick", None)
        pick = st.radio("Company", names, horizontal=True, label_visibility="collapsed", key="detail_pick")
        idx = names.index(pick) if pick in names else 0
        r = results[idx]

        render_details(r, idx)

# ---------------- compare ----------------
with tab_cmp:
    res_all = st.session_state.get("results", [])
    if len(res_all) < 2:
        st.info("Screen two or more tickers on the Screen tab (e.g. JNJ, PFE, MRK) to see them side by side here.")
    else:
        st.markdown("#### Side by side")
        st.caption("Every number comes from the same screen you just ran. Health = financial-strength verdict; "
                   "Valuation = expected return vs. the hurdle.")
        st.dataframe(compare_view(res_all).T, width="stretch")
        ok = [r["ticker"] for r in res_all if r["verdict"] == "PASS"]
        cheap = [r["ticker"] for r in res_all if (r.get("valuation") or {}).get("label") == "ATTRACTIVE"]
        both = [t for t in ok if t in cheap]
        st.markdown(f"**Healthy (PASS):** {', '.join(ok) or 'none'} · **Attractive valuation:** "
                    f"{', '.join(cheap) or 'none'} · **Both:** {', '.join(both) or 'none'}")
        st.caption("A shortlist for deeper research, not a buy list.")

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
        if cR.button("Load", width="stretch") and pick != "—":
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
        manual_default, num_rows="dynamic", hide_index=True, width="stretch", key="manual_editor",
        column_config={"account": st.column_config.TextColumn("Account"),
                       "ticker": st.column_config.TextColumn("Ticker"),
                       "value": st.column_config.NumberColumn("Value ($)", min_value=0, format="$%.0f")})

    holdings = pf.combine(st.session_state.get("uploaded_holdings"), manual)
    if holdings.empty:
        st.info("Upload a CSV or type at least one holding to continue.")
    else:
        if not email:
            st.warning("Enter your email on the Screen tab so sectors can be looked up from SEC filings.")
        ua = f"Siftwise student project {email}" if email else None
        tick = pf.by_ticker(holdings)
        sectors = {t: (sector_of(t, ua) if ua else "Fund / ETF / other") for t in tick.index if t != pf.CASH}
        view = pd.DataFrame({
            "Value ($)": tick.round(0),
            "Weight": (tick / tick.sum() * 100).round(1).astype(str) + "%",
            "Sector": [("Cash" if t == pf.CASH else sectors.get(t)) for t in tick.index],
            "Accounts": [", ".join(sorted(holdings.loc[holdings.ticker == t, "account"].unique())) for t in tick.index],
        }).sort_values("Value ($)", ascending=False)
        st.dataframe(view, width="stretch")
        st.caption(f"Total: ${tick.sum():,.0f} across {holdings['account'].nunique()} account(s). "
                   "Sector comes from the company's SEC industry code; ETFs and funds show as 'Fund / ETF / other' "
                   "(their holdings aren't looked through yet).")
        cS1, cS2 = st.columns([3, 1])
        save_name = cS1.text_input("Save this portfolio as", placeholder="e.g. my_portfolio")
        if cS2.button("Save", width="stretch") and save_name.strip():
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
            default_sc, num_rows="dynamic", hide_index=True, width="stretch", key="scenario_editor",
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
        st.dataframe(pd.DataFrame(rows).T, width="stretch")

        verdicts = {r["ticker"]: r["verdict"] for r in st.session_state.get("results", [])}
        for k, (sm, notes) in summaries.items():
            if k == "Now":
                continue
            bought = [t for t in sc[sc["scenario"] == k[0]]["ticker"].unique()]
            gate = " · ".join(f"{t}: Siftwise **{verdicts[t]}**" if t in verdicts else
                              f"{t}: not screened yet (run it on the Screen tab)" for t in bought)
            st.markdown(f"**{k}** — {gate}")
            before = {f["subject"] for f in summaries["Now"][0]["flags"]}
            for f in sm["flags"]:
                if f["subject"] not in before:
                    st.markdown(f"- **New breach:** {f['text']}")
            for f in sm["flags"]:
                if f["subject"] in before:
                    st.markdown(f"- Already over before this buy: {f['text']}")
            for n in notes:
                st.caption(n)
            if not sm["flags"]:
                st.markdown("- Within your limits.")
        st.caption("Funds/ETFs aren't counted against the single-stock limit (they're already diversified). "
                   "Uses dollar values from your statement — no price history yet. "
                   "Next: how each stock has moved together with the rest of the portfolio (correlation).")

# ---------------- override history ----------------
with tab_hist:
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
            hide_index=True, width="stretch")
        st.markdown("**Which rules do you disagree with most?**")
        st.caption("If a check gets overridden in half or more of the cases where it fires, "
                   "its threshold in config/thresholds.json probably needs recalibrating.")
        st.dataframe(pd.DataFrame(override_stats()), hide_index=True, width="stretch")
        tc = tag_counts()
        if tc:
            st.markdown("**Most common reasons**")
            st.dataframe(pd.DataFrame(tc.most_common(), columns=["tag", "times"]), hide_index=True)

# ---------------- thresholds ----------------
def _txt(v):
    return "" if v is None else (f"{v:g}" if isinstance(v, (int, float)) else str(v))


def _num_or_none(v):
    try:
        return float(str(v).replace(",", ".").replace("%", "").strip()) if str(v or "").strip() else None
    except ValueError:
        return None


with tab_bench:
    st.subheader("Thresholds — what counts as pass or fail")

    # ---- 1. presets: one click instead of 19 numbers ----
    st.markdown("**Start from a preset**")
    pre = presets()
    pcols = st.columns(len(pre) + 1)
    options = [("Default", "Balanced (default)", "The built-in rules. Good for most large companies.")] + \
              [(PRESET_PREFIX + n, n, v.get("_about", "")) for n, v in pre.items()]
    for col, (key, label, about) in zip(pcols, options):
        with col.container(border=True):
            active = cfg.profile_name == key or (key == "Default" and cfg.profile_name == "Default")
            st.markdown(f"**{label}**" + ("  ✓" if active else ""))
            st.caption(about)
            if st.button("In use" if active else "Use this", key=f"preset_{label}", disabled=active, width="stretch"):
                st.session_state["profile"] = key
                st.rerun()
    st.caption("A preset applies to every screen until you switch back. To fine-tune it, edit values below and "
               "save under your own name.")

    # ---- 2. rule table ----
    st.markdown("**Health-check rules**")
    c1, c2 = st.columns(2)
    ed_sector = c1.selectbox("Show defaults for sector", cfg.sectors(), format_func=lambda x: SECTOR_LABELS.get(x, x))
    c2.markdown(f"Posture for defaults: **{posture}** (change it in the sidebar)")
    note = cfg.raw.get("sector_notes", {}).get(ed_sector)
    if note:
        st.caption(f"{SECTOR_LABELS.get(ed_sector, ed_sector)}: {note}")

    current = (cfg.profile or {}).get("values", {})
    rows = []
    for key in cfg.keys():
        kind, name, meaning = cfg.help.get(key, ["", key, ""])
        base = cfg.base_value(ed_sector, posture, key)
        differs = ed_sector != "default" and base != cfg.base_value("default", posture, key)
        rows.append({"Type": kind, "Setting": name + (" •" if differs else ""), "Default": base,
                     "Your value": _txt(current.get(key)), "What it means": meaning, "_key": key})
    table = pd.DataFrame(rows)
    edited = st.data_editor(
        table.drop(columns=["_key"]), hide_index=True, width="stretch",
        disabled=["Type", "Setting", "Default", "What it means"],
        column_config={"Your value": st.column_config.TextColumn(help="Type a number. Leave empty to use the default")},
        key=f"editor_{cfg.profile_name}_{ed_sector}_{posture}")
    if ed_sector != "default":
        st.caption("• = differs from the default rules for this sector.")

    # ---- 3. valuation assumptions ----
    st.markdown("**Valuation assumptions**")
    vbase = cfg.raw["valuation"]
    vrows = [("val_sp500_expected_return_pct", "S&P 500 expected return (%/yr)", vbase["sp500_expected_return_pct"],
              "Long-run return you'd expect from an index fund. The bar a single stock must clear."),
             ("val_single_stock_premium_pct", "Single-stock premium (pp)", vbase["single_stock_premium_pct"],
              "Extra return you want for the risk of owning one company instead of the index."),
             ("val_posture_premium_Green", "Extra in Green market (pp)", vbase["posture_premium_pct"]["Green"], ""),
             ("val_posture_premium_Yellow", "Extra in Yellow market (pp)", vbase["posture_premium_pct"]["Yellow"],
              "Asks for more return when macro signals are weaker."),
             ("val_posture_premium_Red", "Extra in Red market (pp)", vbase["posture_premium_pct"]["Red"], ""),
             ("val_fair_band_pct", "FAIR band (pp below hurdle)", vbase["fair_band_pct"],
              "Within this many points under the hurdle = FAIR; further below = EXPENSIVE."),
             ("val_growth_cap_pct", "Max growth used (%/yr)", vbase["growth_cap_pct"],
              "Caps revenue growth in the estimate so one great year doesn't dominate.")]
    vtable = pd.DataFrame([{"Setting": n, "Default": d, "Your value": _txt(current.get(k)), "What it means": m, "_key": k}
                           for k, n, d, m in vrows])
    vedited = st.data_editor(
        vtable.drop(columns=["_key"]), hide_index=True, width="stretch",
        disabled=["Setting", "Default", "What it means"],
        column_config={"Your value": st.column_config.TextColumn(help="Type a number. Leave empty to use the default")},
        key=f"veditor_{cfg.profile_name}")

    # ---- 4. save ----
    c3, c4 = st.columns([2, 1], vertical_alignment="bottom")
    is_custom = cfg.profile_name != "Default" and not cfg.profile_name.startswith(PRESET_PREFIX)
    new_name = c3.text_input("Save as your own profile", value=cfg.profile_name if is_custom else "",
                             placeholder="e.g. Anastasiya, SMIF-conservative")
    if c4.button("Save profile", width="stretch"):
        if not new_name.strip():
            st.error("Give the profile a name.")
        elif new_name.strip().startswith(PRESET_PREFIX.strip()):
            st.error("That name is reserved for presets; pick another.")
        else:
            vals, bad = {}, []
            for keys, col, names in ((table["_key"], edited["Your value"], table["Setting"]),
                                     (vtable["_key"], vedited["Your value"], vtable["Setting"])):
                for k, v, n in zip(keys, col, names):
                    num = _num_or_none(v)
                    if num is not None:
                        vals[k] = num
                    elif str(v or "").strip():
                        bad.append(n)
            if bad:
                st.error("Not a number: " + ", ".join(bad))
                st.stop()
            saved = save_profile(new_name, vals)
            st.session_state["profile"] = saved["name"]
            st.success(f"Saved “{saved['name']}” with {len(vals)} custom value(s). It's now selected in the sidebar — "
                       "press Run screen to use it.")
            st.rerun()
    st.markdown("**Roadmap**")
    for item in cfg.raw["roadmap"]:
        st.markdown(f"- {item}")

# ---------------- audit log ----------------
with tab_hist:
    st.divider()
    st.subheader("Screens run")
    st.caption("Every screen on this app, newest first, with the rules that were in force. "
               "Later this becomes the track record: did the verdicts turn out right?")
    if RESULTS_PATH.exists():
        with open(RESULTS_PATH) as f:
            log = [json.loads(line) for line in f if line.strip()]
        st.dataframe(pd.DataFrame([{k: e.get(k) for k in
                     ["screened_at", "ticker", "verdict", "posture", "posture_source", "threshold_profile", "week_id", "config_version", "sector"]}
                     for e in reversed(log)]).fillna("—"), hide_index=True, width="stretch")
    else:
        st.write("No screens yet.")
