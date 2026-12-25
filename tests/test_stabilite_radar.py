from tests.stabilite_radar import bilan


def test_bilan_compte_les_entreprises_communes():
    b = bilan([["A", "B"], ["A", "C"], ["A", "B"]])
    assert b["recouvrement"] == 0.56 and b["minimum"] == 0.33 and b["presence"] == {"A": 3, "B": 2, "C": 1}
    assert bilan([["A"]])["recouvrement"] is None and bilan([["A"], []])["recouvrement"] == 0
