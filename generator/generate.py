import csv, hashlib, json, os, random
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal, ROUND_HALF_UP
import yaml

CFG = yaml.safe_load(open("config/settings.yaml"))
rng = random.Random(CFG["random_seed"])
N = CFG["payment_count"]
NETWORK = CFG["network"]
OUT = "data/synthetic"
os.makedirs(OUT, exist_ok=True)

def h(label, n):
    return hashlib.sha256(label.encode()).hexdigest()[:n]
def addr(label): return "0x" + h("addr-" + label, 40)
def txh(label): return "0x" + h("tx-" + label, 64)
def q6(x): return Decimal(x).quantize(Decimal("0.000001"), ROUND_HALF_UP)
def q2(x): return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)
def iso(dt): return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

GOOD_USDC = "0x" + h("synthetic-usdc", 40)
FAKE_USDC = "0x" + h("impostor-usdc", 40)
COMPANY_WALLETS = [addr("company-hot"), addr("company-cold")]
VENDORS = [(f"V{i:03d}", f"Vendor {i}", addr(f"vendor-{i}")) for i in range(1, 9)]
COST_CENTERS = ["CC-100", "CC-200", "CC-300", "CC-400"]
APPROVERS = ["a.rivera", "m.chen", "s.okafor"]
PROVIDER = "SynthRamp"

PLAN = (["duplicate_delivery"]*5 + ["fee_deduction"]*8 + ["network_fee_other_asset"]*5
        + ["fx_difference"]*6 + ["multi_transfer_tx"]*6 + ["impostor_token"]*3
        + ["late_settlement"]*5 + ["partial_split"]*4 + ["ambiguous_match"]*6)
assert len(PLAN) <= N
slots = list(range(N)); rng.shuffle(slots)
kind_of = {}
multi_slots, amb_slots = [], []
it = iter(slots)
for kind in PLAN:
    i = next(it); kind_of[i] = kind
    if kind == "multi_transfer_tx": multi_slots.append(i)
    if kind == "ambiguous_match": amb_slots.append(i)

instr, bank, orders, transfers, key = [], [], [], [], []
base = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)

def new_instr(i, amount, vendor=None, when=None, due=None):
    v = vendor or rng.choice(VENDORS)
    when = when or base + timedelta(days=rng.randint(0, 26), minutes=rng.randint(0, 600))
    due = due or (when + timedelta(days=rng.randint(5, 10))).date()
    rec = dict(instruction_id=f"PI-{i+1:04d}", invoice_number=f"INV-{1000+i+1}", vendor_ref=v[0],
               cost_center=rng.choice(COST_CENTERS), expected_asset="USDC", expected_network=NETWORK,
               expected_amount=str(q6(amount)), destination_addr=v[2],
               approved_by=rng.choice(APPROVERS), approved_at_utc=iso(when - timedelta(hours=3)),
               due_date=due.isoformat(), batch_id="")
    return rec, when, v

def add_chain(rec, when, vendor, delivered_parts, fee_fiat=Decimal("1.50"), fx_quote=Decimal("1.0800"),
              fx_exec=None, expect=None, bank_ref="auto", token=None, net_fee=("0.0004", "ETH"),
              settle_delay=timedelta(minutes=12), order_id=None, bank_id=None, fiat=None, tx=None):
    fx_exec = fx_exec or fx_quote
    expect = Decimal(expect if expect is not None else rec["expected_amount"])
    k = rec["instruction_id"][3:]
    oid = order_id or f"ORD-{k}"
    bid = bank_id or f"BL-{k}"
    fiat = fiat if fiat is not None else q2(expect / fx_quote + fee_fiat)
    ref = f"WIRE-{k}" if bank_ref == "auto" else bank_ref
    bank.append(dict(bank_line_id=bid, account_id="OPS-EUR-01", currency="EUR", amount=str(-fiat),
        value_date=(when + timedelta(days=1)).date().isoformat(), bank_reference=ref or "",
        counterparty=PROVIDER, onramp_order_id=oid, raw_record=json.dumps({"ref": ref, "eur": str(fiat)})))
    settled = when + timedelta(days=1) + settle_delay
    orders.append(dict(order_id=oid, provider=PROVIDER, bank_reference=ref or "", fiat_currency="EUR",
        fiat_amount=str(fiat), provider_fee_fiat=str(fee_fiat), quoted_rate=str(fx_quote), executed_rate=str(fx_exec),
        asset="USDC", network=NETWORK, token_contract=GOOD_USDC, asset_amount_expected=str(q6(expect)),
        destination_addr=rec["destination_addr"], created_at_utc=iso(when + timedelta(days=1)),
        settled_at_utc=iso(settled), status="completed", tx_hash="",
        raw_record=json.dumps({"order": oid})))
    tx = tx or txh(rec["instruction_id"])
    ids = []
    for li, part in enumerate(delivered_parts):
        tid = f"WT-{k}-{li}"
        transfers.append(dict(transfer_id=tid, network=NETWORK, tx_hash=tx, log_index=li, token_symbol="USDC",
            token_contract=token or GOOD_USDC, from_addr=addr("provider-hot"),
            to_addr=rec["destination_addr"], amount=str(q6(part)), network_fee=net_fee[0], fee_asset=net_fee[1],
            block_time_utc=iso(settled + timedelta(minutes=3)), confirmations=24, status="confirmed",
            is_internal="false", raw_record=json.dumps({"hash": tx, "log": li})))
        ids.append(tid)
    orders[-1]["tx_hash"] = tx
    return ids, oid, bid, tx

def add_key(rec, kind, outcome, **extra):
    key.append(dict(instruction_id=rec["instruction_id"], exception_type=kind, expected_outcome=outcome,
                    **{k: v for k, v in extra.items()}))

def amount(): return Decimal(rng.choice([250, 500, 750, 1000, 1250, 2000, 3500, 5000])) + Decimal(rng.choice(["0", "0.25", "0.50", "0.75"]))

multi_groups = [multi_slots[0:3], multi_slots[3:6]]
amb_pairs = [amb_slots[0:2], amb_slots[2:4], amb_slots[4:6]]

def build(i):
    kind = kind_of.get(i, "clean")
    if kind == "multi_transfer_tx":
        return
    if kind == "ambiguous_match":
        return
    amt = amount()
    if kind == "late_settlement":
        when = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc) + timedelta(minutes=rng.randint(0, 600))
        rec, when, v = new_instr(i, amt, when=when, due=date(2026, 11, 30))
        ids, oid, bid, tx = add_chain(rec, when, v, [amt], settle_delay=timedelta(days=4, minutes=15))
        instr.append(rec); add_key(rec, kind, "match_with_late_flag", transfer_ids=";".join(ids)); return
    rec, when, v = new_instr(i, amt)
    instr.append(rec)
    if kind == "clean" or kind == "network_fee_other_asset":
        ids, oid, bid, tx = add_chain(rec, when, v, [amt], net_fee=("0.0006", "ETH"))
        add_key(rec, kind, "auto_match_high", transfer_ids=";".join(ids))
    elif kind == "duplicate_delivery":
        ids, oid, bid, tx = add_chain(rec, when, v, [amt])
        dup = dict(transfers[-1]); dup["transfer_id"] = ids[0] + "-DUP"
        dup["raw_record"] = json.dumps({"hash": tx, "log": 0, "redelivered": True}); transfers.append(dup)
        add_key(rec, kind, "match_once_drop_duplicate", transfer_ids=";".join(ids), duplicate_transfer_id=dup["transfer_id"])
    elif kind == "fee_deduction":
        fee = Decimal(rng.choice(["2.00", "5.00", "7.50", "10.00", "15.00"]))
        ids, oid, bid, tx = add_chain(rec, when, v, [amt - fee])
        add_key(rec, kind, "match_with_fee_difference", transfer_ids=";".join(ids), difference=str(fee))
    elif kind == "fx_difference":
        quote = Decimal("1.0800"); ex = quote * Decimal(rng.choice(["0.9950", "0.9930", "1.0060", "0.9900"]))
        delivered = q6(amt * ex / quote)
        ids, oid, bid, tx = add_chain(rec, when, v, [delivered], fx_quote=quote, fx_exec=ex.quantize(Decimal("0.0001")), fiat=q2(amt / quote + Decimal("1.50")))
        add_key(rec, kind, "match_with_fx_difference", transfer_ids=";".join(ids), difference=str(q6(amt - delivered)))
    elif kind == "impostor_token":
        ids, oid, bid, tx = add_chain(rec, when, v, [amt], token=FAKE_USDC)
        add_key(rec, kind, "reject_unsupported_token_unmatched", transfer_ids=";".join(ids))
    elif kind == "partial_split":
        first = (amt * Decimal("0.6")).quantize(Decimal("0.01")); second = amt - first
        ids, oid, bid, tx = add_chain(rec, when, v, [first, second])
        add_key(rec, kind, "match_split_sum_equals_expected", transfer_ids=";".join(ids))

for i in range(N): build(i)

for gi, grp in enumerate(multi_groups):
    v = VENDORS[gi]; when = datetime(2026, 11, 10 + gi * 5, 10, 0, tzinfo=timezone.utc)
    amts = [amount() for _ in grp]; total = sum(amts)
    recs = []
    for i, a in zip(grp, amts):
        rec, _, _ = new_instr(i, a, vendor=v, when=when); rec["batch_id"] = f"BATCH-{gi+1}"; recs.append(rec); instr.append(rec)
    first = recs[0]
    ids, oid, bid, tx = add_chain(first, when, v, amts, expect=total, net_fee=("0.0009", "ETH"),
        order_id=f"ORD-BATCH-{gi+1}", bank_id=f"BL-BATCH-{gi+1}", tx=txh(f"batch-{gi+1}"))
    for rec, tid in zip(recs, ids):
        add_key(rec, "multi_transfer_tx", "match_each_log_in_batch", transfer_ids=tid, batch_id=f"BATCH-{gi+1}")

for pi, pair in enumerate(amb_pairs):
    v = VENDORS[4 + pi]; a = Decimal(rng.choice([1000, 1500, 2500])) + Decimal("0.00")
    when = datetime(2026, 11, 16 + pi, 11, 0, tzinfo=timezone.utc)
    for j, i in enumerate(pair):
        rec, _, _ = new_instr(i, a, vendor=v, when=when + timedelta(minutes=j * 7)); instr.append(rec)
        ids, oid, bid, tx = add_chain(rec, when + timedelta(minutes=j * 7), v, [a], bank_ref="")
        add_key(rec, "ambiguous_match", "needs_review_do_not_guess", transfer_ids=";".join(ids), pair_id=f"AMB-{pi+1}")

for j in range(5):
    when = base + timedelta(days=3 + j * 4, hours=2)
    tid = f"WT-INT-{j+1:02d}"
    transfers.append(dict(transfer_id=tid, network=NETWORK, tx_hash=txh(f"internal-{j}"), log_index=0,
        token_symbol="USDC", token_contract=GOOD_USDC, from_addr=COMPANY_WALLETS[0], to_addr=COMPANY_WALLETS[1],
        amount=str(q6(rng.choice([5000, 10000, 20000]))), network_fee="0.0003", fee_asset="ETH",
        block_time_utc=iso(when), confirmations=30, status="confirmed", is_internal="true",
        raw_record=json.dumps({"internal": True})))
    key.append(dict(instruction_id="", exception_type="internal_wallet_transfer", expected_outcome="balance_sheet_move_no_invoice", transfer_ids=tid))

def write(name, rows):
    cols = []
    for r in rows:
        for c in r:
            if c not in cols: cols.append(c)
    with open(f"{OUT}/{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)

instr.sort(key=lambda r: r["instruction_id"])
write("payment_instruction", instr); write("bank_line", bank); write("onramp_order", orders)
write("wallet_transfer", transfers); write("answer_key", key)
print("instructions", len(instr), "bank", len(bank), "orders", len(orders), "transfers", len(transfers), "key", len(key))
