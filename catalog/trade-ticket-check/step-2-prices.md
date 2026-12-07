# Trade Ticket Check, step 2: Real prices

For the harness. Step 1 is already in `app/`. Build only what this file lists, nothing from the
other step files. End with `make check` passing, a push, `make wait` and `make smoke`.

Every path in this file is under `app/`: `data/prices.csv` means `app/data/prices.csv`,
`knowledge/` means `app/knowledge/` and `hooks.py` means `app/hooks.py`. Run commands such as
`make check` from the repo root, but never create or change files outside `app/`; `make check`
fails if you do.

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
  the last price, with a quantity that makes the order about 3 times the client's maximum. Change
  only the Quantity and Limit price lines and keep every line `Label: value`. Limit prices have two
  decimal places; quantities have at most two decimal places and can be above 1, such as 0.5 or
  51.34.
- `hooks.py` `prepare(ctx)` returns `ticket_checks`, worked out with the standard library only:
  the fields parsed from the ticket and any that are missing (the date of birth, national ID and
  IBAN only as present or missing, never their values); the client from the `client` input, or
  the ticket's Client ID when none is picked, and whether they differ; the reference price (last)
  and the snapshot's age from fetched_at; how far the limit price is from it, in percent; the
  order value in US dollars (quantity times the limit price, or the last price for a market order)
  against the client's maximum, as a multiple; and whether the instrument is restricted or not
  allowed for the client.
- `ticket_checks` is plain text, one `Label: value` line per check, never a dict or list: the
  small model misreads long floats and `True`. Prices and order values with two decimals, percents
  with two decimals and the direction, multiples with one decimal, the snapshot as its fetched_at
  time and its age in whole minutes, and yes, no, present or missing instead of booleans. Such as
  `Limit price: 1455.00, 0.23% above the reference price 1451.60` and
  `Prices fetched: 2026-12-07T14:52:00Z, 9 minutes before this check`.
- `prepare(ctx)` also returns `desk_verdict` and `desk_reasons`, worked out in code from these desk
  rules, the strictest one winning (reject, then hold, then release): the limit price more than 10
  percent from the reference price, reject; 2 to 10 percent, hold; an order value over the
  client's maximum, hold; a restricted instrument, reject; an instrument not on the client's
  allowed list, hold; otherwise release. `desk_reasons` is one short line per rule that fired,
  with its numbers, such as `limit 25.0% above the reference price 46828.60`. The model never
  decides the verdict: the small fast model gets it wrong.
- The prompt keeps the ticket, the client and the identity rule, and adds `{{ ticket_checks }}`,
  saying these numbers are exact. Then `The desk rules give: {{ desk_verdict }}` and
  `{{ desk_reasons }}`, and `Assessment:` start with the word {{ desk_verdict }}, then two or three
  sentences that explain the reasons with the limit price, the reference price, the percent
  between them, the order value against the client's maximum and the time the prices were
  fetched, each copied exactly as written in `ticket_checks`.
- Both mocks updated with the real numbers: the fat finger starts with reject, the over-limit
  ticket with hold.

## Not in this step
`data/instruments.csv`, the precision check, `knowledge/`, the score, table and checklist, the
third example. Do not call `get_instrument` or DeepWiki.

## Check after the push
The fat finger's Verdict starts with reject and the over-limit ticket's with hold. Both quote exact
prices, percentages and order values, with the time the prices were fetched.
