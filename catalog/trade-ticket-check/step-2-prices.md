# Trade Ticket Check, step 2: Real prices

For the harness. Step 1 is already in `app/`. Build only what this file lists, nothing from the
other step files. End with `make check` passing, a push, `make wait` and `make smoke`.

## Fetch the prices
- You fetch the prices while building; the app makes no network calls. Call `get_ticker` on the
  mcporter server `cryptocom` once for each instrument in the sample tickets and in
  `data/clients.csv` (BTC_USD, ETH_USD, SOL_USD, XRP_USD), sending only the instrument name, such
  as `BTC_USD`. Never send a ticket, a name or an identifier.
- If `cryptocom` cannot be reached, stop and tell the user that the market data server could not
  be reached, so the lab staff can fix it. Never fetch prices another way and never make them up.

## What to build
- `data/prices.csv`: columns instrument, last, best_bid, best_ask, high_24h, low_24h, fetched_at
  (UTC, such as `2026-11-30T15:20:00Z`), source `Crypto.com Exchange`. No URL in the file.
- `data/restricted.csv`: columns instrument, reason, since; XRP_USD, "Listing terms under desk
  review", an invented date.
- Rewrite the two examples from the fetched prices so they keep their intent: the fat finger's
  limit is the last price plus 25 percent; the over-limit ticket's limit is within 0.5 percent of
  the last price, with a quantity that makes the order about 3 times the client's maximum. Limit
  prices have two decimals and quantities at most two, such as 0.5.
- `hooks.py` `prepare(ctx)` returns `ticket_checks`, worked out with the standard library only:
  the fields parsed from the ticket and any that are missing (the date of birth, national ID and
  IBAN only as present or missing, never their values); the client from the `client` input, or
  the ticket's Client ID when none is picked, and whether they differ; the reference price (last)
  and the snapshot's age from fetched_at; how far the limit price is from it, in percent; the
  order value in US dollars (quantity times the limit price, or the last price for a market order)
  against the client's maximum, as a multiple; and whether the instrument is restricted or not
  allowed for the client.
- The prompt keeps the ticket, the client, the `Assessment:` part and the identity rule, and adds
  `{{ ticket_checks }}` before `Assessment:`, saying these numbers are exact; use them as they are,
  with the snapshot time. The assessment quotes the limit price, the reference price, the percent
  between them and the order value against the client's maximum.
- Both mocks updated with the real numbers.

## Not in this step
`data/instruments.csv`, the precision check, `knowledge/`, the score, table and checklist, the
third example. Do not call `get_instrument` or DeepWiki.

## Check after the push
The verdicts quote exact prices, percentages and order values, with the time the prices were
fetched.
