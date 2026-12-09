# Stablecoin Reconciliation Pipeline

Serverless pipeline on AWS that matches stablecoin payment instructions to bank lines, on-ramp orders and on-chain wallet transfers, and classifies each instruction.

## Architecture

1. Raw CSVs are uploaded to S3 under `raw/`.
2. An S3 event triggers the `recon-normalize-wallet-transfer` Lambda. It removes duplicate transfers and writes clean data to `curated/`.
3. An S3 event triggers the `recon-match-engine` Lambda. It applies the matching rules (`rule2-v1`) and appends each decision to the DynamoDB table `match_decision`.
4. A CloudWatch metric filter and alarm email me through SNS (`recon-alerts`) when a run reports a conflict.
5. Athena (`stablecoin_recon`) is used to build and grade the matching logic in SQL against `answer_key`.

## Outcomes

exact, exact_split, fx_explained, late, no_bank_reference, unexplained_difference, unsupported_token


## Results

Matching was built and graded in Athena against `answer_key` (205 rows).

| Outcome | Count |
|---|---|
| exact | 168 |
| exact_split | 4 |
| fx_explained | 6 |
| late | 5 |
| no_bank_reference | 6 |
| unexplained_difference | 8 |
| unsupported_token | 3 |

All answer-key categories graded correctly (clean 152/152, fee_deduction 8/8, and so on). Rule 1 alone (exact match) resolved 75 instructions one-to-one with no errors, but left 114 ambiguous. That is why Rule 2 was added.

## Tests

`pytest` runs 17 unit tests for the normalizer (17 passed).


