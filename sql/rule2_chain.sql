CREATE OR REPLACE VIEW stablecoin_recon.rule2_chain AS
WITH good_tokens AS (
  SELECT DISTINCT token_contract FROM stablecoin_recon.onramp_order
),
transfers AS (
  SELECT * FROM (
    SELECT w.*, row_number() OVER (PARTITION BY network, tx_hash, log_index ORDER BY transfer_id) AS rn
    FROM stablecoin_recon.wallet_transfer w
  ) x
  WHERE rn = 1 AND is_internal = 'false'
),
links AS (
  SELECT i.instruction_id, i.destination_addr, i.batch_id, i.due_date,
         CAST(i.expected_amount AS decimal(38,6)) AS expected_amount,
         b.bank_line_id, o.order_id, o.tx_hash,
         CAST(o.quoted_rate AS decimal(18,8)) AS quoted_rate,
         CAST(o.executed_rate AS decimal(18,8)) AS executed_rate
  FROM stablecoin_recon.payment_instruction i
  JOIN stablecoin_recon.bank_line b
    ON (coalesce(b.bank_reference,'') <> '' AND b.bank_reference = 'WIRE-' || substr(i.instruction_id, 4))
    OR (coalesce(i.batch_id,'') <> '' AND b.onramp_order_id = 'ORD-' || i.batch_id)
  JOIN stablecoin_recon.onramp_order o ON o.order_id = b.onramp_order_id
),
delivered AS (
  SELECT l.instruction_id,
         count(t.transfer_id) AS n_transfers,
         coalesce(sum(CAST(t.amount AS decimal(38,6))), CAST(0 AS decimal(38,6))) AS delivered_amount,
         count_if(t.transfer_id IS NOT NULL AND g.token_contract IS NULL) AS bad_token_count,
         max(substr(t.block_time_utc, 1, 10)) AS last_paid_date
  FROM links l
  LEFT JOIN transfers t
    ON t.tx_hash = l.tx_hash
   AND t.to_addr = l.destination_addr
   AND (coalesce(l.batch_id,'') = '' OR CAST(t.amount AS decimal(38,6)) = l.expected_amount)
  LEFT JOIN good_tokens g ON t.token_contract = g.token_contract
  GROUP BY l.instruction_id
),
scored AS (
  SELECT i.instruction_id, l.bank_line_id, l.order_id, l.tx_hash,
         coalesce(d.n_transfers, 0) AS n_transfers,
         l.expected_amount, d.delivered_amount,
         l.expected_amount - d.delivered_amount AS difference,
         CAST(l.expected_amount AS double) * (1 - CAST(l.executed_rate AS double) / CAST(l.quoted_rate AS double)) AS fx_explained,
         d.bad_token_count, d.last_paid_date, i.due_date,
         (l.bank_line_id IS NOT NULL) AS has_link
  FROM stablecoin_recon.payment_instruction i
  LEFT JOIN links l ON i.instruction_id = l.instruction_id
  LEFT JOIN delivered d ON i.instruction_id = d.instruction_id
)
SELECT instruction_id, bank_line_id, order_id, tx_hash, n_transfers,
       expected_amount, delivered_amount, difference,
       CASE
         WHEN NOT has_link THEN 'no_bank_reference'
         WHEN bad_token_count > 0 THEN 'unsupported_token'
         WHEN n_transfers = 0 THEN 'no_transfer_found'
         WHEN difference = 0 AND CAST(last_paid_date AS date) > CAST(due_date AS date) THEN 'late'
         WHEN difference = 0 AND n_transfers > 1 THEN 'exact_split'
         WHEN difference = 0 THEN 'exact'
         WHEN abs(CAST(difference AS double) - fx_explained) <= CAST(expected_amount AS double) * 0.0001 THEN 'fx_explained'
         ELSE 'unexplained_difference'
       END AS result
FROM scored
