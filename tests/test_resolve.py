import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.resolve import by_name, resolve_one, split_input

IDX = [("AAPL", "Apple Inc."), ("MSFT", "MICROSOFT CORP"), ("JNJ", "JOHNSON & JOHNSON"),
       ("LLY", "ELI LILLY & Co"), ("PFE", "PFIZER INC"), ("APLE", "Apple Hospitality REIT, Inc."),
       ("KO", "COCA COLA CO"), ("TEVA", "TEVA PHARMACEUTICAL INDUSTRIES LTD")]


def r(raw):
    return [resolve_one(p, IDX, use_yahoo=False)[0] for p in split_input(raw, IDX)]


def test_names_pick_biggest_match():
    assert by_name("apple", IDX)[0] == "AAPL"
    assert by_name("coca-cola", IDX)[0] == "KO"
    assert by_name("banana", IDX) is None


def test_mixed_inputs():
    assert r("apple and microsoft") == ["AAPL", "MSFT"]
    assert r("JNJ PFE") == ["JNJ", "PFE"]
    assert r("johnson & johnson, pfizer") == ["JNJ", "PFE"]
    assert r("eli lilly и teva") == ["LLY", "TEVA"]
    assert r("sdzny & teva") == ["SDZNY", "TEVA"]   # not in SEC list: kept as typed, Yahoo backup handles it


def test_note_only_for_names():
    assert resolve_one("JNJ", IDX, False) == ("JNJ", "")
    assert "Apple Inc." in resolve_one("apple", IDX, False)[1]
