# MixWitness

**Prove the smallest population-weight change that reverses a standardized rate gap.**

[![GenVM checks](https://github.com/mahdidaawsh-commits/mix-witness/actions/workflows/checks.yml/badge.svg)](https://github.com/mahdidaawsh-commits/mix-witness/actions/workflows/checks.yml)

[Contract](contracts/mix_witness.py) · [Tests](tests/direct) · [Submission](SUBMISSION.md)

[StudioNet contract](https://explorer-studio.genlayer.com/address/0xCE6269345d45769692b5Ae09A377770809663374) · [Finalized proof](proofs/studionet.json) · [Hosted verification](https://github.com/mahdidaawsh-commits/mix-witness/actions/runs/49101823660)

MixWitness audits a public contingency table with two groups, two outcomes and up to twelve strata. It reports the crude rate gap, the gap at a common population mix, and a minimum-weight sign reversal. Analysts can reuse the verified table to compare different mixes and see how sensitive the result is to the weighting assumption.

```mermaid
flowchart LR
    S[CSV at a pinned GitHub commit] --> L[Leader fetches and normalizes counts]
    S --> V[Validators independently fetch and normalize]
    L --> W[Propose the smallest strict reversal]
    V --> P[Check the witness and bound every cheaper change]
    W --> P
    P --> A[Publish the table and exact rate calculations]
```

## Evidence and arithmetic

The deployment fixes a public GitHub repository, full commit SHA, CSV path, column names and comparison labels. Each validator fetches the CSV independently and reconstructs every cell. A stratum needs all four cells and positive denominators for both groups. The audit records the source and complete normalized table.

The crude gap subtracts group B's pooled success rate from group A's. Standardization instead computes the same difference inside each stratum and uses one shared set of weights for both groups. The default weights are the total counts in each stratum. Gaps are signed reduced fractions. The analysis describes arithmetic under a specified mix of the recorded groups. [R `UCBAdmissions` documentation](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/UCBAdmissions.html)

Moving one unit of weight preserves the total. The leader directs weight from the least favorable strata to the best stratum for an opposite-signed result. Validators check the new weights, exact cost, and strict sign change. They then bound every cheaper redistribution. Each transferred unit can gain at most the best score minus its source score, so summing the largest gains for one fewer transfer gives an upper bound. Equivalence accepts different witnesses with the same proven minimum. A tie and an impossible reversal have dedicated results. [GenLayer nondeterminism](https://docs.genlayer.com/developers/intelligent-contracts/features/non-determinism)

| Method | Result |
| --- | --- |
| Constructor `(repository, commit, path, columns, labels)` | Set four columns in stratum, group, outcome, count order. Set four labels in group A, group B, success, failure order. |
| `publish()` | Fetch, verify and publish the table and its pooled-mix audit. |
| `get_audit()` | Read the accepted table, exact rate gaps and minimum-change witness. |
| `reweight(weights)` | Evaluate a new shared mix in sorted stratum order using the verified table. |

## StudioNet demonstration

The demo uses the R `UCBAdmissions` table for six Berkeley departments in 1973. It compares the recorded female and male admission rates. The crude and standardized gaps have opposite signs. The independent verifier reconstructs the table and tries weight transfers one at a time to check the reported minimum. [Pinned CSV](https://raw.githubusercontent.com/vincentarelbundock/Rdatasets/cc03c29690889dbe83089f5206e2422db8c3f71f/csv/datasets/UCBAdmissions.csv)

| Measure | Result |
| --- | ---: |
| Crude gap, female minus male | −14.16 percentage points |
| Gap at pooled department weights | +4.26 percentage points |
| Minimum weight units for a strict reversal | 799 of 4,526 |

The minimum witness moves weight from department A to department E. These are changes to the analytical weights applied to fixed historical rates.

| Finalized StudioNet transaction | Agree votes |
| --- | ---: |
| [Deploy](https://explorer-studio.genlayer.com/tx/0x9bcc6e9cdb94a2fb9ebe511f5cdf688f8a3e3f3d4737d55ace4d788d0aad6de7) | 3/5 |
| [Publish Berkeley audit](https://explorer-studio.genlayer.com/tx/0xa6196e8bf73e92779be10619ac453d28e730ed51c5e58919e36ecbfa5f211384) | 4/5 |

## Reproduce

```sh
python -m pip install -r requirements-dev.txt
genvm-lint download --version v0.2.16
genvm-lint check contracts/mix_witness.py
python -m pytest tests/direct -q
npm ci
npm run preflight
npm run verify
```

`npm run verify` independently checks the CSV, deployed source, finalized receipts, exact rate gaps, the minimum witness and three live reweighting queries. [GenVM lint and six tests](https://github.com/mahdidaawsh-commits/mix-witness/actions/runs/49101626927)
