"""Append-only decision log writer for the match_decision DynamoDB table."""

RULE_VERSION = "rule2-v1"
COMPARE_FIELDS = ("result", "bank_line_id", "order_id", "tx_hash",
                  "n_transfers", "delivered_amount", "difference")


def _text(value):
    return None if value is None else str(value)


def make_item(result, decided_at, supersedes_id=None):
    item = {
        "instruction_id": result["instruction_id"],
        "decision_id": f"{decided_at}#engine",
        "decided_at_utc": decided_at,
        "decided_by": "engine",
        "rule_version": RULE_VERSION,
        "result": result["result"],
        "bank_line_id": result["bank_line_id"],
        "order_id": result["order_id"],
        "tx_hash": result["tx_hash"],
        "n_transfers": int(result["n_transfers"]),
        "expected_amount": _text(result["expected_amount"]),
        "delivered_amount": _text(result["delivered_amount"]),
        "difference": _text(result["difference"]),
        "supersedes_id": supersedes_id,
    }
    return {k: v for k, v in item.items() if v is not None}


def latest_decision(table, instruction_id):
    resp = table.query(
        KeyConditionExpression="instruction_id = :i",
        ExpressionAttributeValues={":i": instruction_id},
        ScanIndexForward=False,
        Limit=1,
    )
    items = resp.get("Items", [])
    return items[0] if items else None


def same_outcome(previous, item):
    return all(previous.get(f) == item.get(f) for f in COMPARE_FIELDS)


def _is_conditional_failure(exc):
    code = getattr(exc, "response", {}).get("Error", {}).get("Code")
    return code == "ConditionalCheckFailedException"


def write_decisions(table, results, decided_at):
    counts = {"written": 0, "unchanged": 0, "conflict": 0}
    for r in results:
        previous = latest_decision(table, r["instruction_id"])
        item = make_item(r, decided_at, previous["decision_id"] if previous else None)
        if previous and same_outcome(previous, item):
            counts["unchanged"] += 1
            continue
        try:
            table.put_item(Item=item,
                           ConditionExpression="attribute_not_exists(instruction_id)")
            counts["written"] += 1
        except Exception as exc:
            if _is_conditional_failure(exc):
                counts["conflict"] += 1
            else:
                raise
    return counts
