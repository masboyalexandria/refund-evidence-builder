# Demo notes — what is real, what is example

Run on 2026-12-06. Verdict: **ELIGIBLE** — 6 days since purchase, price
difference **70.00 USD (33.33%)**, potential recovery 70.00 USD.
`verify` passes: all recorded SHA-256 hashes match.

## Real, fetched live on 2026-12-06 (page crawl 13:35 UTC)

- **Current price: 139.99 USD, InStock** — Target product page for the
  Keurig K-Elite Single-Serve K-Cup Pod Coffee Maker with Iced Coffee
  Setting (Brushed Slate):
  https://www.target.com/p/keurig-k-elite-single-serve-k-cup-pod-coffee-maker-with-iced-coffee-setting-brushed-slate/-/A-53205836
  The page shows "$139.99 reg $209.99 — Sale, save $70.00 (33% off)"
  and JSON-LD Product.offers price 139.99 USD. `observed_at` in
  `current_price.json` is the page crawl time, 2026-12-06T13:35:00Z.
  The item is listed as a Sale item, not clearance (clearance is
  excluded from Target price matching).
- **Regular price 209.99 USD** — the "reg $209.99" shown next to the
  sale price on the same Target product page, fetched the same minute.
- **Policy: 14-day price-match window** — Target's Price Match
  Guarantee, re-read 2026-12-06 from
  https://www.target.com/help/article/000062256 : "Price matches may be
  requested at time of purchase or within 14 days after purchase." The
  same page states a 2026 holiday extension (purchases from Nov 1,
  2026 can be matched if the price goes lower on or before Dec 24,
  2026) — the demo uses the standard 14-day window, the conservative
  basis. The holiday extension only makes real claims easier, never
  harder.

## Example (constructed scenario, not a real purchase)

- `purchase.json` describes a hypothetical buyer who paid the regular
  price (209.99 USD) on 2026-11-30, six days before the price check.
  No such purchase was made by anyone; the order reference is
  `EXAMPLE-ORDER-0001`.
- `sample-receipt.txt` is a labeled sample that exists only to exercise
  the receipt-hashing path.

So the demo proves the mechanics end to end on real prices and a real
policy, with an illustrative purchase. A real run replaces
`purchase.json` (and the receipt) with the buyer's own records.

## Why this demo replaced the previous one

The first shipped demo (2026-12-03) used a Target Instant Pot bundle at
69.99 USD (regular 139.99 USD). A re-verification on 2026-12-06 found
that sale had ended — the item was back at 139.99 USD — so the demo was
rebuilt the same day on the Keurig K-Elite drop above. Prices move;
re-check the live price before relying on any demo number.

## Files

- `purchase.json`, `current_price.json`, `policy.json` — inputs
- `sample-receipt.txt` — sample receipt (labeled)
- `bundle/report.md` — the claim summary a user would paste
- `bundle/bundle.json` — machine-readable bundle with SHA-256 hashes
