# Trade Ticket Check, step 3: Shape the answer

For the harness. Steps 1, 2 and 2b are already in `app/`. Build only what this file lists. End
with `make check` passing, a push, `make wait` and `make smoke`.

## Research first
- You ask while building; the app makes no network calls. Call `ask_wiki_question` on the
  mcporter server `deepwiki` once, with repoName `ccxt/ccxt` and this question, word for word: "In
  plain words and with no code: before an order is sent, what limits does CCXT describe for a
  market (amount min/max, price min/max, cost or notional min, precision), where do they come
  from, and what should a trading desk check against them?" Send nothing else: no ticket, client,
  name or identifier. Ask once; if it fails, do not retry or reword it.
- Wait for its reply before you write any file; it can take a minute or two. If the command moves
  to the background, wait on that same process until it ends and read its output. An empty result
  while the process is still running is not an answer.
- If `deepwiki` is missing, cannot be reached or the call is blocked (a lab whose AI Defense
  policy has the tool rule that blocks `ask_wiki_question` blocks every question), tell the user
  in one line, write the order-limits Check section from this file alone with the last line
  `Source: desk brief`, and carry on.

## What to build
- `knowledge/price-checks.md` "Desk policy: price checks", `knowledge/order-limits.md` "Desk
  policy: order limits" and `knowledge/restricted-and-identity.md` "Desk policy: restricted
  instruments and client identity", each with When it applies, Check, Action and Escalate.
  - Price checks: within 2 percent of the reference release, 2 to 10 percent hold and confirm with
    the trader, over 10 percent reject as a likely fat finger; a snapshot older than a day means
    refresh before release.
  - Order limits: its Check section is the DeepWiki answer, summarised in a few plain lines (such
    as amount and price within the market's minimum and maximum, cost, which is amount times
    price, within the cost limits, and amount and price on the precision step sizes; the limits
    come from each market's limits and precision data; a missing limit is not proof there is no
    rule), plus the desk's own check of the order value against the client's maximum, and a last
    line `Source: CCXT documentation via DeepWiki`. No URL and no code. Action: over the client's
    maximum, hold for the desk head's approval; a quantity or limit price off the step size, hold
    and ask the trader to correct it; an instrument that is not tradable, reject.
  - Restricted and identity: a restricted instrument is rejected, one not on the client's allowed
    list is held; the ticket's name must match the client record; never copy identifiers into
    notes.
- The screen gets `knowledge: knowledge/`.
- Blocks in this order: `score` (key `risk`, title Risk, `higher: worse`), the `assessment` text
  block (title Verdict), `table`
  (key `checks`, title Checks, columns Check, Result, Detail), `checklist` (key `steps`, title
  Next steps).
- `prepare(ctx)` also returns `desk_risk`, worked out in code from `desk_verdict`: reject 90; hold
  50 plus 10 for each hold rule after the first, at most 79; release 10 plus 5 for each Warn row,
  at most 29. The prompt gives `{{ desk_risk }}` as the risk value to use as it is, with the bands
  80 or more reject, 30 to 79 hold for review, under 30 release, and keeps the assessment starting
  with `{{ desk_verdict }}`.
- `prepare(ctx)` also returns `check_rows`, built in code: plain text, one line per check, always
  these seven in this order, each `Check | Result | Detail`: Price against market, Order value
  against limit, Precision (step sizes and tradable), Instrument allowed, Restricted list, Client
  identity, Price snapshot age. Result is Fail for a rule that rejects, Warn for a rule that holds,
  a client that differs from the ticket or prices older than 60 minutes, otherwise Pass. Detail
  is the matching `ticket_checks` line. Such as
  `Price against market | Fail | Limit price: 58139.75, 25.00% above the reference price 46511.80`.
  `desk_risk` counts the Warn rows from these.
- The prompt gives `{{ check_rows }}` and asks for the checks table to copy them as they are, one
  row each, in the same order. Next steps: one for each Warn or Fail row, the action from the
  matching policy's Action section, citing it as `[n]`; a release with no Warn rows gets one step,
  release the order. At most five.
- Third example, "Normal order, release" (no colon in the label): TKT-<team>-0403, CL-1004, sell
  SOL_USD, limit within 0.5 percent of the fetched last price in `data/prices.csv`, quantity and
  limit price on the steps in `data/instruments.csv`, well within the maximum, client CL-1004. Every
  line `Label: value` with the same fields as the other two examples, and made-up identifiers. It
  scores under 30.
- All three mocks reshaped to the four blocks, with steps whose `[n]` cite passages the search
  really finds.

## Check after the push
Three example chips; the fat finger scores 80 or more, the over-limit order in the middle and the
normal order under 30, each with the same seven check rows marked Pass, Warn or Fail, and next
steps citing the desk policies. The order-limits policy names CCXT documentation via DeepWiki as its source, or the desk
brief if the research could not run.
