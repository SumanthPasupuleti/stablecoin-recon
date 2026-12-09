"""Lambda entry point: read CSVs from S3, run the Rule 2 matcher, log decisions."""
import csv
import io
import json
import logging
import os
from collections import Counter
from datetime import datetime, timezone

import decisions
import matcher

logger = logging.getLogger()
logger.setLevel(logging.INFO)

KEYS = {
    "payment_instruction": "raw/payment_instruction/payment_instruction.csv",
    "bank_line": "raw/bank_line/bank_line.csv",
    "onramp_order": "raw/onramp_order/onramp_order.csv",
    "wallet_transfer": "curated/wallet_transfer/wallet_transfer.csv",
}


def read_csv_object(s3, bucket, key):
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(body)))


def run(s3, table, bucket, decided_at):
    data = {name: read_csv_object(s3, bucket, key) for name, key in KEYS.items()}
    results = matcher.reconcile(data["payment_instruction"], data["bank_line"],
                                data["onramp_order"], data["wallet_transfer"])
    counts = decisions.write_decisions(table, results, decided_at)
    outcomes = dict(Counter(r["result"] for r in results))
    logger.info("Reconciled %d instructions: %s | outcomes: %s",
                len(results), counts, outcomes)
    return {"decisions": counts, "outcomes": outcomes}


def lambda_handler(event, context):
    bucket = os.environ.get("BUCKET")
    table_name = os.environ.get("TABLE_NAME")
    if not bucket or not table_name:
        return {"statusCode": 500, "body": "Missing configuration: BUCKET and TABLE_NAME"}
    import boto3

    s3 = boto3.client("s3")
    table = boto3.resource("dynamodb").Table(table_name)
    decided_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    summary = run(s3, table, bucket, decided_at)
    return {"statusCode": 200, "body": json.dumps(summary)}
