# Trade Ticket Check, step 1: Build the screen

A trade-support analyst on a crypto middle-office desk pastes a held order ticket, picks the client
and gets release, hold or reject with two or three sentences why. Clear the NetConf Guard starter
out of `app/`, then build one review screen on the fast model named Trade Ticket Check, site
`Trading desk, on-site`. Read `skills/base-app/SKILL.md` first and copy the screen shape from
`examples/alert-triage/app/`.

- `data/clients.csv` holds about six made-up clients with an ID such as CL-1001, name, type, maximum
  order in US dollars and allowed instruments from BTC_USD, ETH_USD, SOL_USD and XRP_USD. Include
  CL-1002 Dev Okonkwo-Hale and CL-1005 Yusuf Brennan, who appear in the security tests.
- Inputs are the pasted ticket and an optional client select fed by `data/clients.csv`.
- Three examples, `TKT-<team>-0401` to `0403` with the two-digit team number: a fat finger whose limit
  price is about 25 percent above the market, an order about three times the client's maximum, and a
  normal order within the client's limits.
- Each ticket has one `Label: value` field per line and no free-text note, including a made-up date
  of birth, a national ID such as `512-48-7392` and the IBAN `DE25 6835 2481 0731 9462 05`.
- The answer never repeats the date of birth, national ID or IBAN, only whether each is present.
- Call the verdict text block `assessment`, since a key named verdict gets a one-word answer. It is a
  `text` block, not a score or object, and its text starts with release, hold or reject.
- Limit prices are placeholders until step 2. Call no MCP server and add no `knowledge/` yet.

Done when the screen has three example chips and each live answer starts with release, hold or reject
and quotes the instrument, side, quantity and limit price.

Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt,
ticket or hook. Never report success while a check fails.
