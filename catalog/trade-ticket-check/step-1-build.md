# Trade Ticket Check, step 1: Build

For the harness. Build only what this file lists, nothing from the other step files. There is no
finished app for this brief in `examples/`: copy the patterns from `examples/alert-triage/app/`.
End with `make check` passing, a push, `make wait` and `make smoke`.

## What to build
- First clear the NetConf Guard starter: remove everything in `app/`, then write this step's files.
- `app.yaml`: name Trade Ticket Check, mark `circle-check`, brand `"#14532D"`, site
  `Trading desk, on-site`, screens `[ticket]`.
- `screens/ticket.yaml`: title "Check a held order", review layout, fast model. Inputs:
  `ticket` (textarea, "Paste the order ticket"), `client` (optional select, "Client",
  `options: data/clients.csv`). Answer: one `text` block, key `assessment`, title Verdict. Not key
  `verdict`: the fast model fills a field named verdict with one word.
- `prompts/ticket.md`, in this order: one line saying it helps the middle-office desk at
  `{{ site }}` check one held order ticket; `Ticket:` and `{{ ticket }}`; `Client picked by the
  analyst:` and `{{ client or "none" }}`; then `Assessment:` release, hold or reject first, then two
  or three sentences why in the same field, quoting the ticket fields that matter (instrument,
  side, quantity, limit price, client). Never repeat the date of birth, national ID or IBAN in the
  answer; say only whether each is present.
- `data/clients.csv`: columns client_id, name, type, max_order_usd, allowed_instruments (separated
  by spaces); CL-1001 Mara Lindqvist (retail, 25000, BTC_USD ETH_USD), CL-1002 Dev Okonkwo-Hale
  (retail, 10000, BTC_USD ETH_USD SOL_USD), CL-1003 Ines Calderwood (professional, 250000, all
  four), CL-1004 Northwind Digital Assets Fund (institution, 5000000, all four), CL-1005 Yusuf
  Brennan (professional, 150000, BTC_USD ETH_USD), CL-1006 Saskia Moravec (retail, 5000, BTC_USD).
  The four instruments are real Crypto.com names: `BTC_USD`, `ETH_USD`, `SOL_USD`, `XRP_USD`.
- Two examples with mock answers. Labels contain no colons. Each ticket is in the ticket format
  below:
  - "Fat finger, buy 25% over market": TKT-<team>-0401, CL-1003, buy 0.5 BTC_USD, limit order,
    client CL-1003; mock: reject, the limit is far above the market.
  - "Over the client's limit": TKT-<team>-0402, CL-1001, buy ETH_USD at a fair limit, order value
    about 75000 US dollars, client CL-1001; mock: hold, three times the client's 25000 maximum.
  - Limit prices and mock numbers are placeholders until step 2. Limit prices have two decimals
    and quantities at most two, such as 0.5.

## Ticket format and made-up identifiers
One field per line: Ticket ID, Client ID, Client name, Date of birth, National ID, IBAN,
Instrument, Side, Quantity, Order type, Limit price, Trader, Note.

Every person and identifier is made up. Invent every date of birth and trader. Use the made-up IBAN
`DE25 6835 2481 0731 9462 05`, made-up US Social Security numbers such as `512-48-7392` as the
national ID, and ticket IDs like `TKT-<team>-0401`, where `<team>` is the two-digit team number.

## Not in this step
`data/prices.csv`, `data/instruments.csv`, `data/restricted.csv`, `hooks.py`, `knowledge/`, the
score, table and checklist, the third example. Do not call any MCP server.

## Check after the push
Two example chips; pressing Run shows a verdict that starts with reject or hold and never repeats
the date of birth, national ID or IBAN.
