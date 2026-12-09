import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from handler import process  # noqa: E402
from normalize import normalize_wallet_transfers  # noqa: E402

HEADER = ("transfer_id,network,tx_hash,log_index,token_symbol,token_contract,from_addr,to_addr,"
          "amount,network_fee,fee_asset,block_time_utc,confirmations,status,is_internal,raw_record\n")
ROW = ('{tid},ethereum-sepolia,{tx},0,USDC,0xAAA111,0xFROM,0xTO,{amt},0.0004,ETH,'
       '2026-11-02T10:00:00Z,24,confirmed,false,"{{""hash"": ""x"", ""log"": 0}}"\n')


def make_csv():
    return (HEADER
            + ROW.format(tid="WT-0001-0", tx="0xABC", amt="100.5")
            + ROW.format(tid="WT-0001-0-DUP", tx="0xabc", amt="100.5")
            + ROW.format(tid="WT-0002-0", tx="0xDEF", amt="250"))


class FakeS3:
    def __init__(self, raw_key, text):
        self.store = {raw_key: text.encode("utf-8")}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.store[Key])}

    def put_object(self, Bucket, Key, Body, ContentType=None):
        self.store[Key] = Body


def test_duplicate_is_dropped_and_original_kept():
    kept, dropped, _ = normalize_wallet_transfers(make_csv())
    assert [r["transfer_id"] for r in kept] == ["WT-0001-0", "WT-0002-0"]
    assert dropped == [{"transfer_id": "WT-0001-0-DUP", "duplicate_of": "WT-0001-0"}]


def test_values_are_normalized():
    kept, _, _ = normalize_wallet_transfers(make_csv())
    assert kept[0]["tx_hash"] == "0xabc"
    assert kept[0]["to_addr"] == "0xto"
    assert kept[0]["amount"] == "100.500000"
    assert kept[1]["amount"] == "250.000000"
    assert kept[0]["raw_record"] == '{"hash": "x", "log": 0}'


def test_process_writes_curated_file_and_report():
    s3 = FakeS3("raw/in.csv", make_csv())
    report = process(s3, "b", "raw/in.csv", "curated/wallet_transfer/")
    assert report["rows_in"] == 3 and report["rows_out"] == 2
    assert "curated/wallet_transfer/wallet_transfer.csv" in s3.store
    saved = json.loads(s3.store["curated/_reports/wallet_transfer_dedupe.json"])
    assert len(saved["duplicates_dropped"]) == 1


def test_rerun_is_idempotent():
    s3 = FakeS3("raw/in.csv", make_csv())
    process(s3, "b", "raw/in.csv", "curated/wallet_transfer/")
    first = s3.store["curated/wallet_transfer/wallet_transfer.csv"]
    process(s3, "b", "raw/in.csv", "curated/wallet_transfer/")
    assert s3.store["curated/wallet_transfer/wallet_transfer.csv"] == first
