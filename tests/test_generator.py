import hashlib, subprocess, sys
from decimal import Decimal
import pandas as pd
import pytest

D = "data/synthetic/"
FILES = ["payment_instruction", "bank_line", "onramp_order", "wallet_transfer", "answer_key"]


@pytest.fixture(scope="module")
def data():
    subprocess.run([sys.executable, "generator/generate.py"], check=True, capture_output=True)
    return {f: pd.read_csv(D + f + ".csv", keep_default_na=False, dtype=str) for f in FILES}


def of_type(data, kind):
    k = data["answer_key"]
    return k[k.exception_type == kind]


def test_row_counts(data):
    assert len(data["payment_instruction"]) == 200
    assert len(data["bank_line"]) == 196
    assert len(data["onramp_order"]) == 196
    assert len(data["wallet_transfer"]) == 214
    assert len(data["answer_key"]) == 205


def test_instruction_ids_and_invoices_unique(data):
    pi = data["payment_instruction"]
    assert pi.instruction_id.is_unique
    assert pi.invoice_number.is_unique


def test_every_instruction_has_exactly_one_answer(data):
    k = data["answer_key"]
    k = k[k.instruction_id != ""]
    assert sorted(k.instruction_id) == sorted(data["payment_instruction"].instruction_id)


def test_planted_counts(data):
    expected = {"clean": 152, "fee_deduction": 8, "fx_difference": 6, "multi_transfer_tx": 6,
                "ambiguous_match": 6, "late_settlement": 5, "network_fee_other_asset": 5,
                "duplicate_delivery": 5, "internal_wallet_transfer": 5, "partial_split": 4,
                "impostor_token": 3}
    got = data["answer_key"].exception_type.value_counts().to_dict()
    assert got == expected


def test_duplicate_deliveries_are_exactly_the_planted_ones(data):
    wt = data["wallet_transfer"]
    dup_mask = wt.duplicated(["network", "tx_hash", "log_index"], keep="first")
    planted = set(of_type(data, "duplicate_delivery").duplicate_transfer_id)
    assert set(wt[dup_mask].transfer_id) == planted
    assert len(planted) == 5


def test_impostor_tokens_use_a_different_contract(data):
    wt, orders = data["wallet_transfer"], data["onramp_order"]
    good = set(orders.token_contract)
    assert len(good) == 1
    bad = wt[~wt.token_contract.isin(good)]
    assert len(bad) == 3
    assert (bad.token_symbol == "USDC").all()


def test_internal_transfers_are_between_company_wallets(data):
    wt = data["wallet_transfer"]
    internal = wt[wt.is_internal == "true"]
    vendors = set(data["payment_instruction"].destination_addr)
    assert len(internal) == 5
    assert not internal.to_addr.isin(vendors).any()


def test_batches_share_one_hash_with_three_logs(data):
    wt = data["wallet_transfer"]
    logs = wt.drop_duplicates(["network", "tx_hash", "log_index"]).groupby("tx_hash").size()
    assert (logs == 3).sum() == 2
    assert (logs == 2).sum() == 4


def test_fee_deduction_amount_equals_expected_minus_difference(data):
    k = of_type(data, "fee_deduction")
    pi = data["payment_instruction"].set_index("instruction_id")
    wt = data["wallet_transfer"].set_index("transfer_id")
    for _, r in k.iterrows():
        expected = Decimal(pi.loc[r.instruction_id, "expected_amount"])
        got = Decimal(wt.loc[r.transfer_ids, "amount"])
        assert expected - got == Decimal(r.difference)


def test_split_payments_sum_to_expected(data):
    k = of_type(data, "partial_split")
    pi = data["payment_instruction"].set_index("instruction_id")
    wt = data["wallet_transfer"].set_index("transfer_id")
    for _, r in k.iterrows():
        parts = [Decimal(wt.loc[t, "amount"]) for t in r.transfer_ids.split(";")]
        assert len(parts) == 2
        assert sum(parts) == Decimal(pi.loc[r.instruction_id, "expected_amount"])


def test_ambiguous_pairs_have_same_vendor_amount_and_blank_reference(data):
    k = of_type(data, "ambiguous_match")
    pi = data["payment_instruction"].set_index("instruction_id")
    assert k.pair_id.value_counts().eq(2).all()
    for _, grp in k.groupby("pair_id"):
        rows = pi.loc[grp.instruction_id]
        assert rows.vendor_ref.nunique() == 1
        assert rows.expected_amount.nunique() == 1
    assert (data["bank_line"].bank_reference == "").sum() == 6


def test_late_settlements_arrive_after_due_date(data):
    k = of_type(data, "late_settlement")
    pi = data["payment_instruction"].set_index("instruction_id")
    wt = data["wallet_transfer"].set_index("transfer_id")
    assert len(k) == 5
    for _, r in k.iterrows():
        paid = wt.loc[r.transfer_ids, "block_time_utc"][:10]
        assert paid > pi.loc[r.instruction_id, "due_date"]


def test_generator_is_deterministic(data):
    def digest():
        return {f: hashlib.md5(open(D + f + ".csv", "rb").read()).hexdigest() for f in FILES}
    first = digest()
    subprocess.run([sys.executable, "generator/generate.py"], check=True, capture_output=True)
    assert digest() == first
