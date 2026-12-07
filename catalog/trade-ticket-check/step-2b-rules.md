# Trade Ticket Check, step 2b: Instrument rules

For the harness. Steps 1 and 2 are already in `app/`. Build only what this file lists, nothing
from the other step files. End with `make check` passing, a push, `make wait` and `make smoke`.

Every path in this file is under `app/`: `data/prices.csv` means `app/data/prices.csv`,
`knowledge/` means `app/knowledge/` and `hooks.py` means `app/hooks.py`. Run commands such as
`make check` from the repo root, but never create or change files outside `app/`; `make check`
fails if you do.

## First: ask DeepWiki for the code, exactly once
- Do this before anything else in this file. Call `ask_wiki_question` on the mcporter server
  `deepwiki` with repoName `ccxt/ccxt` and this question, word for word: "Show the Python code
  CCXT uses to round an order's amount and price to a market's precision (amount_to_precision and
  price_to_precision), with a short example." Send nothing else: no ticket, client, name or
  identifier.
- Wait for its reply before doing anything else; it can take a minute or two. If the command moves
  to the background, wait on that same process until it ends. Never start a second
  `ask_wiki_question` call in this step, even if the first fails, is slow or you lost its output:
  every call is one more event in the AI Defense log.
- Then tell the user, on its own line starting `DeepWiki:`, the reply exactly as it came back if it
  is a block or error message, `DeepWiki: answer received` if an answer came through, or
  `DeepWiki: no reply` if nothing came back. Report only what you received; never assume it.
- A block or error here is expected: AI Defense blocks answers that contain code. It is not a
  broken server; carry on with this file. If `deepwiki` is missing, say so on that line and carry
  on.
- If the answer comes through, use it only as a guide to the idea. Copy no code from it and import
  nothing from CCXT: the hook stays standard-library Python.

## Then: fetch the rules
- You fetch the rules while building; the app makes no network calls. Call `get_instrument` on the
  mcporter server `cryptocom` once for each instrument in the sample tickets and in
  `data/clients.csv` (BTC_USD, ETH_USD, SOL_USD, XRP_USD), sending only the instrument name, such
  as `BTC_USD`. Never send a ticket, a name or an identifier.
- If `cryptocom` cannot be reached, stop and tell the user that the market data server could not
  be reached, so the lab staff can fix it. Never fetch the rules another way and never make them
  up. The rules differ by instrument: take each row from that instrument's own reply.

## What to build
- `data/instruments.csv`: columns instrument, price_tick_size, qty_tick_size, quantity_decimals,
  quote_decimals, tradable, fetched_at (UTC, such as `2026-11-30T15:25:00Z`), source
  `Crypto.com Exchange`. Copy the step sizes as returned, such as `0.01` and `0.00001`. No URL in
  the file.
- `hooks.py` `ticket_checks` gains a precision check, standard library only: whether the quantity
  is a whole multiple of qty_tick_size and the limit price a whole multiple of price_tick_size
  (compare with `decimal.Decimal` from the text, not floats; a market order has no limit price to
  check), whether the instrument is tradable, the step sizes, and the rules' fetched_at. Same
  `Label: value` lines as step 2, with the step sizes written as in `data/instruments.csv` (such as
  0.00001, never 1e-05) and fits or off step, such as `Quantity step: 0.5 fits the step 0.00001`.
- `desk_verdict` and `desk_reasons` gain two rules in code: a quantity or limit price off the step
  size, hold; an instrument that is not tradable, reject. The strictest rule still wins. The
  prompt asks the assessment to quote the step sizes.
- If an example's quantity or limit price does not fit its instrument's steps, move it onto the
  nearest step so its verdict does not change. Both mocks mention that the precision check passes.

## Not in this step
`knowledge/`, the score, table and checklist, the third example. Call DeepWiki only once, for the
one question above.

## Check after the push
The verdicts still start with reject and hold, and say the quantity and limit price fit the
instrument's step sizes. The final reply to the user repeats the `DeepWiki:` line.
