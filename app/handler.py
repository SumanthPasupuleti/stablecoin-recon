import json
import logging
import os

from normalize import normalize_wallet_transfers, to_csv_text

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DEFAULT_RAW_KEY = "raw/wallet_transfer/wallet_transfer.csv"
DEFAULT_OUT_PREFIX = "curated/wallet_transfer/"
REPORT_KEY = "curated/_reports/wallet_transfer_dedupe.json"


def process(s3, bucket, raw_key, out_prefix):
    body = s3.get_object(Bucket=bucket, Key=raw_key)["Body"].read().decode("utf-8")
    kept, dropped, fieldnames = normalize_wallet_transfers(body)
    rows_in = len(kept) + len(dropped)
    s3.put_object(
        Bucket=bucket,
        Key=out_prefix + "wallet_transfer.csv",
        Body=to_csv_text(kept, fieldnames).encode("utf-8"),
        ContentType="text/csv",
    )
    report = {
        "source_key": raw_key,
        "rows_in": rows_in,
        "rows_out": len(kept),
        "duplicates_dropped": dropped,
    }
    s3.put_object(
        Bucket=bucket,
        Key=REPORT_KEY,
        Body=json.dumps(report, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    return report


def lambda_handler(event, context):
    import boto3

    try:
        bucket = os.environ["BUCKET"]
        raw_key = os.environ.get("RAW_KEY", DEFAULT_RAW_KEY)
        out_prefix = os.environ.get("OUT_PREFIX", DEFAULT_OUT_PREFIX)
        report = process(boto3.client("s3"), bucket, raw_key, out_prefix)
        logger.info("Normalized %s rows in, %s out, %s duplicates dropped",
                    report["rows_in"], report["rows_out"], len(report["duplicates_dropped"]))
        return {"statusCode": 200, "body": json.dumps({
            "rows_in": report["rows_in"],
            "rows_out": report["rows_out"],
            "duplicates_dropped": len(report["duplicates_dropped"]),
        })}
    except KeyError as e:
        logger.error("Missing environment variable: %s", e)
        return {"statusCode": 500, "body": json.dumps({"error": "Missing configuration"})}
    except Exception:
        logger.exception("Normalization failed")
        return {"statusCode": 500, "body": json.dumps({"error": "Internal error"})}
