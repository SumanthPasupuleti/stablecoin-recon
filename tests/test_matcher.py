import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import matcher  # noqa: E402

DATA = ROOT / "data" / "synthetic"
EXPECTED = {
    "clean": "exact", "network_fee_other_asset": "exact",
    "duplicate_delivery": "exact", "multi_transfer_tx": "exact",
    "late_settlement": "late", "fee_deduction": "unexplained_difference",
    "fx_difference": "fx_explained", "partial_split": "exact_split",
    "impostor_token": "unsupported_token", "ambiguous_match": "no_bank_reference",
}


def run():
    results = matcher.reconcile_dir(DATA)
    by_id = defaultdict(list)
    for r in results:
        by_id[r["instruction_id"]].append(r["result"])
    return results, by_id


def test_outcome_counts_match_athena():
    results, _ = run()
    assert Counter(r["result"] for r in results) == {
        "exact": 168, "exact_split": 4, "fx_explained": 6, "late": 5,
        "no_bank_reference": 6, "unexplained_difference": 8, "unsupported_token": 3}


def test_every_answer_key_row_graded_correct():
    _, by_id = run()
    key = [r for r in matcher.read_csv(DATA / "answer_key.csv") if r["instruction_id"]]
    assert len(key) == 200
    wrong = [(k["instruction_id"], k["exception_type"], by_id[k["instruction_id"]])
             for k in key
             if by_id[k["instruction_id"]] != [EXPECTED[k["exception_type"]]]]
    assert wrong == []
