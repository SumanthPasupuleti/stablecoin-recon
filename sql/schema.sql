CREATE TABLE payment_instruction (
  instruction_id    TEXT PRIMARY KEY,
  invoice_number    TEXT NOT NULL,
  vendor_ref        TEXT NOT NULL,
  cost_center       TEXT NOT NULL,
  expected_asset    TEXT NOT NULL,
  expected_network  TEXT,
  expected_amount   NUMERIC(38,6) NOT NULL,
  destination_addr  TEXT,
  approved_by       TEXT,
  approved_at_utc   TIMESTAMPTZ,
  due_date          DATE,
  batch_id          TEXT,
  raw_record        JSONB NOT NULL
);

CREATE TABLE bank_line (
  bank_line_id      TEXT PRIMARY KEY,
  account_id        TEXT NOT NULL,
  currency          TEXT NOT NULL,
  amount            NUMERIC(38,2) NOT NULL,
  value_date        DATE NOT NULL,
  bank_reference    TEXT,
  counterparty      TEXT,
  onramp_order_id   TEXT,
  raw_record        JSONB NOT NULL
);

CREATE TABLE wallet_transfer (
  transfer_id       TEXT PRIMARY KEY,
  network           TEXT NOT NULL,
  tx_hash           TEXT NOT NULL,
  log_index         INTEGER NOT NULL,
  token_symbol      TEXT NOT NULL,
  token_contract    TEXT NOT NULL,
  from_addr         TEXT NOT NULL,
  to_addr           TEXT NOT NULL,
  amount            NUMERIC(38,6) NOT NULL,
  network_fee       NUMERIC(38,6),
  fee_asset         TEXT,
  block_time_utc    TIMESTAMPTZ NOT NULL,
  confirmations     INTEGER,
  status            TEXT NOT NULL DEFAULT 'confirmed',
  is_internal       BOOLEAN NOT NULL DEFAULT FALSE,
  raw_record        JSONB NOT NULL,
  UNIQUE (network, tx_hash, log_index)
);

CREATE TABLE match_decision (
  decision_id       TEXT PRIMARY KEY,
  instruction_id    TEXT REFERENCES payment_instruction(instruction_id),
  bank_line_id      TEXT REFERENCES bank_line(bank_line_id),
  transfer_id       TEXT REFERENCES wallet_transfer(transfer_id),
  rule_name         TEXT NOT NULL,
  confidence        TEXT NOT NULL,
  status            TEXT NOT NULL,
  amount_diff       NUMERIC(38,6),
  diff_breakdown    JSONB,
  exception_type    TEXT,
  decided_by        TEXT NOT NULL,
  decided_at_utc    TIMESTAMPTZ NOT NULL,
  supersedes_id     TEXT REFERENCES match_decision(decision_id),
  evidence          JSONB NOT NULL
);
