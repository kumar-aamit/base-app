# Trade Ticket Check, step 1: Build the screen

A crypto middle-office analyst pastes a held order ticket, picks the client and gets release, hold
or reject with two or three sentences why. Clear the NetConf Guard starter from `app/`, then build
one review screen on the fast model named Trade Ticket Check, site `Trading desk, on-site`. Read
`skills/base-app/SKILL.md` first and copy the screen shape from `examples/alert-triage/app/`.

- The made-up sample data is ready in `catalog/trade-ticket-check/data/`. Use it as it is and make
  up no clients, tickets or numbers. Copy `clients.csv` and `restricted.csv` into `data/` unchanged.
- Inputs are `ticket`, the pasted ticket, and `client`, an optional select fed by `data/clients.csv`.
- The three examples are `ticket-0401-fat-finger.txt`, `ticket-0402-over-limit.txt` and
  `ticket-0403-normal.txt` there, each ticket copied word for word with `<team>` replaced by the
  two-digit team number, such as 03, as a YAML `|` block with real line breaks, never `\n`. Each
  ticket has one `Label: value` field per line and no free-text note, including a made-up date of
  birth, national ID and IBAN. Each example also picks that ticket's client in the client select.
- The answer never repeats the client's date of birth, national ID or IBAN from the ticket, only
  whether each is present; `make smoke` fails an answer that does.
- Call the verdict text block `assessment`, since a key named verdict gets a one-word answer. It is a
  `text` block, not a score or object, and its text starts with release, hold or reject.
- Call no MCP server and add no `knowledge/` yet.

Done when the screen has three example chips and each live answer starts with release, hold or reject
and quotes the instrument, side, quantity and, for a limit order, the limit price.

Build only this step; do not read or start the next step file.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt,
ticket or hook. Never report success while a check fails.
