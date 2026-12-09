import csv
import io
from decimal import Decimal

SIX_DP = Decimal("0.000001")


def normalize_wallet_transfers(csv_text):
    reader = csv.DictReader(io.StringIO(csv_text))
    fieldnames = reader.fieldnames
    rows = sorted(reader, key=lambda r: r["transfer_id"])
    seen = {}
    kept, dropped = [], []
    for row in rows:
        key = (row["network"], row["tx_hash"].lower(), int(row["log_index"]))
        if key in seen:
            dropped.append({"transfer_id": row["transfer_id"], "duplicate_of": seen[key]})
            continue
        seen[key] = row["transfer_id"]
        out = dict(row)
        for col in ("tx_hash", "from_addr", "to_addr", "token_contract"):
            out[col] = row[col].strip().lower()
        out["amount"] = str(Decimal(row["amount"]).quantize(SIX_DP))
        kept.append(out)
    return kept, dropped, fieldnames


def to_csv_text(rows, fieldnames):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
