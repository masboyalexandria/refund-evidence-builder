# Refund Evidence Builder

A small, dependency-free Python CLI that turns a price drop into a
ready-to-file refund claim: it takes your purchase record, evidence of
the current price, and the retailer's price-adjustment policy, and
produces an **evidence bundle** — a human-readable claim summary you can
paste into the retailer's claim form, plus a machine-readable record
with SHA-256 hashes of every input.

**Evidence first, filing stays with you.** This tool never logs into
retailer accounts, never files claims, never touches money, and holds no
custody of anything. It assembles and checks evidence; you review it and
file the claim yourself. That keeps your accounts and payment methods
entirely in your hands — and keeps every claim honest, because the
bundle shows its sources and its math.

## What it computes

- Days since purchase, and whether you are inside the retailer's
  price-adjustment window
- Price difference and percentage drop
- Potential recovery amount
- A deterministic verdict — `ELIGIBLE`, `NOT_ELIGIBLE`, or
  `INSUFFICIENT_EVIDENCE` — with the exact reasons, from rules printed in
  every report

Same inputs always produce the same bundle (except the generation
timestamp). Invalid or missing input fields fail loudly with a specific
error — there are no silent defaults.

## Quick start

Requires Python 3.10+. No pip installs; standard library only.

```bash
python3 refund_evidence.py build \
    --purchase purchase.json \
    --price current_price.json \
    --policy policy.json \
    --out bundle

python3 refund_evidence.py verify --bundle bundle
```

`verify` re-hashes the original input files and compares them against
the hashes recorded in `bundle.json`, so tampered or swapped evidence is
detected. Input paths are recorded relative to the bundle directory, so
a bundle still verifies after its folder is moved, as long as the
inputs move with it.

## Inputs

**Purchase record** (`purchase.json`)

```json
{
  "item_name": "Keurig K-Elite Single-Serve K-Cup Pod Coffee Maker with Iced Coffee Setting - Brushed Slate",
  "retailer": "Target",
  "purchase_date": "2026-11-30",
  "price_paid": 209.99,
  "currency": "USD",
  "order_reference": "EXAMPLE-ORDER-0001",
  "receipt_file": "sample-receipt.txt"
}
```

`receipt_file` is optional; when given, the file is hashed into the
bundle. If the path is given but the file is missing, the verdict is
`INSUFFICIENT_EVIDENCE` — evidence claimed but absent.

**Current-price evidence** (`current_price.json`)

```json
{
  "current_price": 139.99,
  "source_url": "https://www.target.com/p/keurig-k-elite-single-serve-k-cup-pod-coffee-maker-with-iced-coffee-setting-brushed-slate/-/A-53205836",
  "observed_at": "2026-12-06T13:35:00Z",
  "currency": "USD"
}
```

`observed_at` must be an ISO 8601 datetime with a timezone. Evidence
observed on or before the purchase date yields
`INSUFFICIENT_EVIDENCE`.

**Retailer policy** (`policy.json`)

```json
{
  "window_days": 14,
  "policy_source_url": "https://www.target.com/help/article/000062256"
}
```

## Output bundle

- `report.md` — claim summary: purchase, current price evidence, policy,
  computation, verdict with reasons, a paste-ready claim paragraph, the
  decision rules, and evidence hashes.
- `bundle.json` — machine-readable: all inputs verbatim, computed
  values, SHA-256 of every input file and of the receipt file when
  provided, checker name + version, generation timestamp (UTC).

## Demo

`demo/` contains a complete run against live data fetched 2026-12-06:
Target's real current price (139.99 USD, "Sale, save $70.00") and
regular price (209.99 USD) for a Keurig K-Elite coffee maker, Target's
real 14-day Price Match Guarantee, and an illustrative purchase at the
regular price six days earlier. Verdict: `ELIGIBLE`, potential recovery
70.00 USD (33.33%). See `demo/DEMO-NOTES.md` for exactly what is real
and what is example — including that this run replaced a 2026-12-03
demo whose sale had ended.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Covers the eligible case, outside-window, price-increased,
insufficient-evidence triggers, loud validation failures, hash-mismatch
detection, and output determinism.

## Honest limits

- **Policies vary and change.** Windows, exclusions (clearance,
  third-party sellers, gift-card offers), and proof requirements differ
  per retailer and per season. The bundle records the policy source you
  supply; always confirm the current policy on the retailer's own page
  before filing.
- **The lower price must usually still be live** when you file, and some
  retailers (Target included) do not accept screenshots as proof — the
  bundle helps you prepare, but the retailer verifies the price
  themselves.
- **You file the claim.** This tool prepares evidence; it does not
  submit anything anywhere.
- **Not legal advice.** A verdict of `ELIGIBLE` means your evidence
  satisfies the stated policy window and price-drop conditions — the
  retailer makes the final decision.

## Why evidence bundles

Price-drop refund services that file claims for you need your retailer
logins and order history. An evidence bundle needs neither: it runs
locally on records you already have, shows every source and every
number, and leaves the filing — and the refund — with you.
