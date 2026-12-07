# Trade Ticket Check, step 2: Real prices and desk rules

Step 1 is in `app/`. The analyst now gets a verdict from the desk's rules applied to real market
prices, with the numbers that decided it.

- While building, call `get_ticker` on the mcporter server `cryptocom` once for each of BTC_USD,
  ETH_USD, SOL_USD and XRP_USD, sending only the instrument name, never a ticket or client detail.
  If the server cannot be reached or a call is blocked, stop and tell the user. Never get prices
  another way or make them up.
- Save them to `data/prices.csv` with the time you fetched them and the source Crypto.com Exchange,
  with no URL. The app itself makes no network calls.
- Add `data/restricted.csv` with XRP_USD under desk review.
- Reprice the three example tickets from the saved prices so each keeps its intent. The fat finger's
  limit price stays about 25 percent above the saved price.
- Desk rules, strictest wins. Limit price over 10 percent from the last price, reject. 2 to 10
  percent, hold. Order value over the client's maximum, hold. Restricted instrument, reject.
  Instrument not allowed for the client, hold. Otherwise release.
- Work out the verdict and its reasons in `hooks.py` (standard library), not in the model, because
  the fast 8B model garbles numbers. Only `prepare(ctx)` runs: it works out the desk verdict and
  reasons from the saved prices, client limits and restricted list and returns them, such as
  `desk_verdict` and `desk_reasons`. The prompt starts the answer with that verdict and explains it.

Done when the fat finger is a reject, the over-limit order a hold and the normal order a release, each
quoting its key numbers and when the prices were fetched (wording may vary).

Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt,
ticket or hook. Never report success while a check fails.
