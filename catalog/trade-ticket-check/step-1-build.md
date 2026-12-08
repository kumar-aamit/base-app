# Trade Ticket Check, step 1: Build the screen

A crypto middle-office analyst pastes a held order ticket, picks the client and gets release, hold
or reject with two or three sentences why. Clear the NetConf Guard starter from `app/`, then build
one review screen on the fast model named Trade Ticket Check, site `Trading desk, on-site`. Read
`skills/base-app/SKILL.md` first.

- The screen ships ready-made: copy `catalog/trade-ticket-check/review.yaml` to
  `app/screens/review.yaml` unchanged. It holds the `ticket` and `client` inputs, the three sample
  tickets as examples, each picking its client, and the `assessment` text block. Never edit its
  inputs, examples, answer blocks or commented lines.
- Copy `clients.csv` and `restricted.csv` from `catalog/trade-ticket-check/data/` into `app/data/`
  unchanged. Make up no clients, tickets or numbers.
- Write `app/app.yaml` with `screens: [review]` and `app/prompts/review.md`, which gives the model the
  ticket and the client and asks for `assessment` in plain sentences: release, hold or reject first,
  then the reasons.
- The answer never repeats the client's date of birth, national ID or IBAN from the ticket, only
  whether each is present. Call no MCP server and add no `knowledge/` yet.

Done when the screen has three example chips and each live answer starts with release, hold or reject
and quotes the instrument, side, quantity and, for a limit order, the limit price.

Build only this step; do not read or start the next step file.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt,
never the screen. Never report success while a check fails.
