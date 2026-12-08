# Trade Ticket Check, step 2: Real prices and desk rules

Step 1 is in `app/`. The analyst now gets a verdict from the desk's rules applied to real market
prices, with the numbers that decided it.

- While building, call `get_ticker` on the mcporter server `cryptocom` once each for BTC_USD,
  ETH_USD, SOL_USD and XRP_USD, sending only the instrument name, never a ticket or client detail.
  If a call fails or is blocked, stop and tell the user. Never get prices elsewhere or make them up.
- Save them to `data/prices.csv` with the time you fetched them and the source Crypto.com Exchange,
  with no URL. The app itself makes no network calls.
- The tickets and `data/` files stay as step 1 copied them: never reprice or edit a ticket. A market
  order is valued at the saved price, a limit order at its limit price.
- Desk rules, strictest wins. Limit price over 10 percent from the saved price, reject; 2 to 10
  percent, hold; market orders skip this rule. Order value over the client's `max_order_usd`, hold.
  Restricted instrument in `data/restricted.csv`, reject. Instrument not in the client's
  `allowed_instruments` (separated by `;`), hold. Otherwise release.
- Work out the verdict and its reasons in `hooks.py` (standard library), not in the model, because
  the fast 8B model garbles numbers. Only `prepare(ctx)` runs: it works out the desk verdict and
  reasons from the saved prices, client limits and restricted list and returns them, such as
  `desk_verdict` and `desk_reasons`. The prompt starts the answer with that verdict and explains it.

Done when the fat finger is a reject, the over-limit order a hold and the normal order a release, each
quoting its key numbers and when the prices were fetched (wording may vary).

Build only this step; do not read or start the next step file.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt,
ticket or hook. Never report success while a check fails.
