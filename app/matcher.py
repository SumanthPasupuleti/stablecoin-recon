"""Rule 2 matching chain: Python port of sql/rule2_chain.sql."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

FILES = ("payment_instruction", "bank_line", "onramp_order", "wallet_transfer")


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def dedupe_external(transfers):
    """Keep the first row per (network, tx_hash, log_index) by transfer_id, then drop internal."""
    kept = {}
    for t in sorted(transfers, key=lambda r: r["transfer_id"]):
        kept.setdefault((t["network"], t["tx_hash"], t["log_index"]), t)
    return [t for t in kept.values() if t["is_internal"] == "false"]


def build_links(instructions, bank_lines, orders):
    orders_by_id = {o["order_id"]: o for o in orders}
    links = defaultdict(list)
    for i in instructions:
        wire = "WIRE-" + i["instruction_id"][3:]
        batch = i["batch_id"] or ""
        for b in bank_lines:
            by_ref = (b["bank_reference"] or "") != "" and b["bank_reference"] == wire
            by_batch = batch != "" and b["onramp_order_id"] == "ORD-" + batch
            o = orders_by_id.get(b["onramp_order_id"])
            if (by_ref or by_batch) and o is not None:
                links[i["instruction_id"]].append((b, o))
    return links


def classify(has_link, bad_token_count, n_transfers, difference,
             last_paid_date, due_date, expected, fx_explained):
    if not has_link:
        return "no_bank_reference"
    if bad_token_count > 0:
        return "unsupported_token"
    if n_transfers == 0:
        return "no_transfer_found"
    if difference == 0 and last_paid_date > due_date:
        return "late"
    if difference == 0 and n_transfers > 1:
        return "exact_split"
    if difference == 0:
        return "exact"
    if abs(float(difference) - fx_explained) <= float(expected) * 0.0001:
        return "fx_explained"
    return "unexplained_difference"


def reconcile(instructions, bank_lines, orders, transfers):
    good_tokens = {o["token_contract"] for o in orders}
    external = dedupe_external(transfers)
    links = build_links(instructions, bank_lines, orders)
    results = []
    for i in instructions:
        iid = i["instruction_id"]
        expected = Decimal(i["expected_amount"])
        batch = i["batch_id"] or ""
        rows = links.get(iid, [])
        if not rows:
            results.append({"instruction_id": iid, "bank_line_id": None, "order_id": None,
                            "tx_hash": None, "n_transfers": 0, "expected_amount": expected,
                            "delivered_amount": None, "difference": None,
                            "result": "no_bank_reference"})
            continue
        n, delivered, bad, last_paid = 0, Decimal("0"), 0, None
        for _, o in rows:
            for t in external:
                if t["tx_hash"] != o["tx_hash"] or t["to_addr"] != i["destination_addr"]:
                    continue
                amount = Decimal(t["amount"])
                if batch != "" and amount != expected:
                    continue
                n += 1
                delivered += amount
                if t["token_contract"] not in good_tokens:
                    bad += 1
                day = t["block_time_utc"][:10]
                last_paid = day if last_paid is None or day > last_paid else last_paid
        difference = expected - delivered
        for b, o in rows:
            fx = float(expected) * (1 - float(o["executed_rate"]) / float(o["quoted_rate"]))
            results.append({
                "instruction_id": iid, "bank_line_id": b["bank_line_id"],
                "order_id": o["order_id"], "tx_hash": o["tx_hash"], "n_transfers": n,
                "expected_amount": expected, "delivered_amount": delivered,
                "difference": difference,
                "result": classify(True, bad, n, difference, last_paid,
                                   i["due_date"], expected, fx)})
    return results


def reconcile_dir(data_dir):
    data = {name: read_csv(Path(data_dir) / f"{name}.csv") for name in FILES}
    return reconcile(data["payment_instruction"], data["bank_line"],
                     data["onramp_order"], data["wallet_transfer"])
