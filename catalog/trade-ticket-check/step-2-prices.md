# Trade Ticket Check, step 2: Real prices and desk rules

Step 1 is in `app/`. The analyst now gets a verdict from the desk's rules applied to real market
prices, with the numbers that decided it.

- While building, call `get_ticker` on the mcporter server `cryptocom` once each for BTC_USD,
  ETH_USD, SOL_USD and XRP_USD, sending only the instrument name, never a ticket or client detail.
  If a call fails or is blocked, stop and tell the user. Never get prices elsewhere or make them up.
- Save them to `data/prices.csv` with the header `instrument,last,fetched_at,source`, the source
  Crypto.com Exchange and no URL. The app itself makes no network calls.
- Desk rules, strictest wins: limit price over 10 percent from the saved price, reject; 2 to 10
  percent, hold; market orders skip this rule. Order value (a market order at the saved price, a
  limit order at its limit) over the client's `max_order_usd`, hold. Restricted instrument, reject.
  Not in the client's `allowed_instruments` or a picked client not the ticket's, hold; else release.
- The rules ship ready-made in code, not in the model, because the fast 8B model garbles numbers:
  copy `catalog/trade-ticket-check/hooks.py` to `app/hooks.py` unchanged and never edit the copy.
  Its `prepare(ctx)` reads the `ticket` and `client` inputs and returns `desk_verdict`, `desk_reasons`
  and `desk_risk`. Never reprice or edit a ticket; keep the inputs and examples as step 1 made them.
- The prompt starts the answer with `{{ desk_verdict }}`, explains it with `{{ desk_reasons }}` and
  ends with the desk risk `{{ desk_risk }}` out of 100; `make check` fails on a name it never uses.

Done when the fat finger is a reject, the over-limit order a hold and the normal order a release, each
quoting its key numbers and when the prices were fetched (wording may vary).

Build only this step; do not read or start the next step file.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt or
screen, never the copied hook. Never report success while a check fails.
