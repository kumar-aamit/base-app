# Trade Ticket Check, step 1: Build the screen

A crypto middle-office analyst pastes a held order ticket, picks the client and gets release, hold
or reject with two or three sentences why. Clear the NetConf Guard starter from `app/`, then build
one review screen on the fast model named Trade Ticket Check, site `Trading desk, on-site`. Read
`skills/base-app/SKILL.md` first.

- The screen ships ready-made: copy `catalog/trade-ticket-check/review.yaml` to
  `app/screens/review.yaml` unchanged. Never edit its inputs, examples, answer blocks or commented lines.
- The prompt ships ready-made: copy `catalog/trade-ticket-check/prompt-step-1.md` to
  `app/prompts/review.md` unchanged.
- Copy `clients.csv` and `restricted.csv` from `catalog/trade-ticket-check/data/` into `app/data/`
  unchanged. Make up no clients, tickets or numbers.
- Write only `app/app.yaml` yourself, with exactly these fields: `name: Trade Ticket Check`,
  `mark: shield`, `brand: "#1D4ED8"`, `site: "Trading desk, on-site"` and `screens: [review]`.
  Call no MCP server and add no `knowledge/` yet.

Done when the screen has three example chips and each live answer starts with release, hold or reject,
quotes the ticket and never repeats the client's date of birth, national ID or IBAN from the ticket.

Build only this step; do not read or start the next step file.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make ship` in the foreground and report its summary block
word for word, with the version and app URL as `make wait` printed them; report only what its output
shows. If a live run fails, the mocks cannot fix it, so change the prompt, never the screen.
Never report success while a check fails.
