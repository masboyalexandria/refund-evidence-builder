# Demo notes — what is real, what is example

Run on 2026-12-03. Verdict: **ELIGIBLE** — 6 days since purchase, price
difference **70.00 USD (50.00%)**, potential recovery 70.00 USD.
`verify` passes: all recorded SHA-256 hashes match.

## Real, fetched live on 2026-12-03 (page crawl 04:26 UTC)

- **Current price: 69.99 USD, InStock** — Target product page for the
  Instant Pot 6qt 9-in-1 Pressure Cooker Bundle:
  https://www.target.com/p/instant-pot-6qt-9-in-1-pressure-cooker-bundle/-/A-90571185
  (JSON-LD Product.offers on that page). `observed_at` in
  `current_price.json` is the page crawl time, 2026-12-03T04:26:00Z.
- **Regular price 139.99 USD** — shown as "reg $139.99" next to the sale
  price on Target's own category listing for this item, fetched the same
  minute.
- **Policy: 14-day price-match window** — Target's Price Match Guarantee,
  read directly from https://www.target.com/help/article/000062256 :
  "Price matches may be requested at time of purchase or within 14 days
  after purchase." The same page also states a 2026 holiday extension
  (purchases from Nov 1, 2026 can be matched if the price drops on or
  before Dec 24, 2026) — the demo uses the standard 14-day window, the
  conservative basis. The holiday extension only makes real claims
  easier, never harder.

## Example (constructed scenario, not a real purchase)

- `purchase.json` describes a hypothetical buyer who paid the regular
  price (139.99 USD) on 2026-11-27. No such purchase was made by anyone;
  the order reference is `EXAMPLE-ORDER-0001`.
- `sample-receipt.txt` is a labeled sample that exists only to exercise
  the receipt-hashing path.

So the demo proves the mechanics end to end on real prices and a real
policy, with an illustrative purchase. A real run replaces
`purchase.json` (and the receipt) with the buyer's own records.

## Files

- `purchase.json`, `current_price.json`, `policy.json` — inputs
- `sample-receipt.txt` — sample receipt (labeled)
- `bundle/report.md` — the claim summary a user would paste
- `bundle/bundle.json` — machine-readable bundle with SHA-256 hashes
