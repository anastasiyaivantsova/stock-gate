import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.peers import compare, default_peers, headline


def test_default_peers_prefers_industry_and_excludes_self():
    p, how = default_peers("SDZNY", sic=None, sector="healthcare", industry="Drug Manufacturers - Specialty & Generic")
    assert "SDZNY" not in p and "TEVA" in p and "PFE" not in p and "industry" in how
    p2, how2 = default_peers("JNJ", sic=2834)
    assert "JNJ" not in p2 and "SEC industry code" in how2


def test_compare_and_headline():
    peers = [dict(pe=15.0, ev_ebitda=11.0, fcf_yield=5.0), dict(pe=17.0, ev_ebitda=13.0, fcf_yield=4.0),
             dict(pe=None, ev_ebitda=12.0, fcf_yield=None)]
    rows = compare(dict(pe=24.0, ev_ebitda=15.4, fcf_yield=3.2), peers)
    pe = rows[0]
    assert pe["median"] == 16.0 and round(pe["gap"]) == 50 and pe["n"] == 2
    assert "50% above peers" in headline(rows)
    fcf = rows[2]
    assert round(fcf["gap"], 1) == -1.3
