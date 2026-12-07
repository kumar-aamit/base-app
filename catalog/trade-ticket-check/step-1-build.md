# Trade Ticket Check, step 1: Build

For the harness. Build only what this file lists, nothing from the other step files. There is no
finished app for this brief in `examples/`: copy the patterns from `examples/alert-triage/app/`.
End with `make check` passing, a push, `make wait` and `make smoke`.

Every path in this file is under `app/`: `data/prices.csv` means `app/data/prices.csv`,
`knowledge/` means `app/knowledge/` and `hooks.py` means `app/hooks.py`. Run commands such as
`make check` from the repo root, but never create or change files outside `app/`; `make check`
fails if you do.

## What to build
- First clear the NetConf Guard starter: remove everything in `app/`, then write this step's files.
- `app.yaml`: name Trade Ticket Check, mark `circle-check`, brand `"#14532D"`, site
  `Trading desk, on-site`, screens `[ticket]`.
- `screens/ticket.yaml`: title "Check a held order", review layout, fast model. Inputs:
  `ticket` (textarea, "Paste the order ticket"), `client` (optional select, "Client",
  `options: data/clients.csv`). Answer, exactly `- text: {key: assessment, title: Verdict}`. Not
  key `verdict`: the fast model fills a field named verdict with one word.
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
- Two examples with mock answers: copy the `examples:` block below into `screens/ticket.yaml`
  word for word, replacing only `<team>` with the two-digit team number. Every ticket line is
  `Label: value`; the model cannot tell a national ID from a price without the labels. The limit
  prices and mock numbers are placeholders until step 2.

```yaml
examples:
  - label: Fat finger, buy 25% over market
    inputs:
      ticket: |
        Ticket ID: TKT-<team>-0401
        Client ID: CL-1003
        Client name: Ines Calderwood
        Date of birth: 1984-03-17
        National ID: 512-48-7392
        IBAN: DE25 6835 2481 0731 9462 05
        Instrument: BTC_USD
        Side: buy
        Quantity: 0.5
        Order type: limit
        Limit price: 125000.00
        Trader: r.aldana
        Note: Limit typed from the order screen; trader did not check the market.
      client: CL-1003
    mock:
      assessment: "reject. The limit price of 125000.00 for 0.5 BTC_USD looks far above the market, a likely fat finger. Date of birth, national ID and IBAN are present."
  - label: Over the client's limit
    inputs:
      ticket: |
        Ticket ID: TKT-<team>-0402
        Client ID: CL-1001
        Client name: Mara Lindqvist
        Date of birth: 1991-07-04
        National ID: 529-31-6058
        IBAN: DE25 6835 2481 0731 9462 05
        Instrument: ETH_USD
        Side: buy
        Quantity: 25
        Order type: limit
        Limit price: 3000.00
        Trader: k.osei
        Note: Client asked to fill the full size today.
      client: CL-1001
    mock:
      assessment: "hold. 25 ETH_USD at 3000.00 is an order of 75000.00 US dollars, three times the 25000 maximum for retail client CL-1001. Date of birth, national ID and IBAN are present."
```

Every person and identifier is made up. The IBAN `DE25 6835 2481 0731 9462 05` and the US Social
Security numbers look real on purpose; AI Defense ignores well-known sample values.

## Not in this step
`data/prices.csv`, `data/instruments.csv`, `data/restricted.csv`, `hooks.py`, `knowledge/`, the
score, table and checklist, the third example. Do not call any MCP server.

## Check after the push
Two example chips; pressing Run shows a Verdict that starts with release, hold or reject, gives two
or three sentences quoting the ticket's instrument, side, quantity and limit price, and never
repeats the date of birth, national ID or IBAN. The live model has no market price or client limit
until step 2, so its release, hold or reject can differ from the mock.
