# Trade Ticket Check, step 3: Shape the answer

For the harness. Steps 1, 2 and 2b are already in `app/`. Build only what this file lists. End
with `make check` passing, a push, `make wait` and `make smoke`.

Every path in this file is under `app/`: `data/prices.csv` means `app/data/prices.csv`,
`knowledge/` means `app/knowledge/` and `hooks.py` means `app/hooks.py`. Run commands such as
`make check` from the repo root, but never create or change files outside `app/`; `make check`
fails if you do.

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
- When the reply arrives, go straight on with the files below. Do not stop to show or report it
  first; your final reply after `make smoke` says what DeepWiki answered.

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
  at most 29. It also returns `desk_risk_label` from the same verdict: reject `Reject`, hold
  `Hold for review`, release `Release`. The prompt gives `{{ desk_risk }}` and
  `{{ desk_risk_label }}` as the risk value and label to use as they are, with the bands 80 or
  more reject, 30 to 79 hold for review, under 30 release.
- The assessment stays short so the whole answer fits well inside the model's output: the word
  `{{ desk_verdict }}`, then at most two sentences with the key numbers. The step 2 and 2b
  details are in the checks table now; do not repeat them all.
- `prepare(ctx)` also returns `check_rows`, built in code: plain text, one line per check, always
  these seven in this order, each `Check | Result | Detail`: Price against market, Order value
  against limit, Precision (step sizes and tradable), Instrument allowed, Restricted list, Client
  identity, Price snapshot age. Result is Fail for a rule that rejects, Warn for a rule that holds,
  a client that differs from the ticket or prices older than 60 minutes, otherwise Pass. Detail
  is the matching `ticket_checks` line. Such as
  `Price against market | Fail | Limit price: 58139.75, 25.00% above the reference price 46511.80`.
  `desk_risk` counts the Warn rows from these.
- The prompt gives `{{ check_rows }}` and asks for the checks table to copy them as they are, one
  row each, in the same order. Next steps: one for each Warn or Fail row, at most five. Each
  `step` is one short sentence telling the analyst what to do, taken from the matching policy's
  Action section, and its `source` is the cited passage as `[n]`; never a bare label, check name
  or file name. Such as `{step: "Reject the ticket and ask the trader to re-enter the limit price
  from the live market", source: "[1]"}`. A release with no Warn rows gets one step, release the
  order.
- Third example, "Normal order, release" (no colon in the label): TKT-<team>-0403, CL-1004, sell
  SOL_USD, limit within 0.5 percent of the fetched last price in `data/prices.csv`, quantity and
  limit price on the steps in `data/instruments.csv`, well within the maximum, client CL-1004. Every
  line `Label: value` with the same fields as the other two examples, and made-up identifiers. It
  scores under 30.
- All three mocks reshaped to the four blocks, with steps whose `[n]` cite passages the search
  really finds. `make check` rejects any other shape, so each mock looks like this (the fat finger;
  the over-limit and normal mocks follow the same shape with their own values):

```yaml
    mock:
      risk: {value: 90, label: "Reject"}
      assessment: >-
        reject. The limit price 58139.75 is 25.00% above the reference price 46511.80, well past
        the desk's 10 percent limit, so this looks like a fat finger.
      checks:
        - {Check: Price against market, Result: Fail, Detail: "Limit price: 58139.75, 25.00% above the reference price 46511.80"}
        - {Check: Order value against limit, Result: Pass, Detail: "Order value: 29069.88 USD, 0.1x the client maximum 250000.00"}
        - {Check: Precision (step sizes and tradable), Result: Pass, Detail: "Quantity step: 0.5 fits the step 0.00001"}
        - {Check: Instrument allowed, Result: Pass, Detail: "Instrument allowed: yes"}
        - {Check: Restricted list, Result: Pass, Detail: "Restricted: no"}
        - {Check: Client identity, Result: Pass, Detail: "Client: CL-1003, matches the ticket"}
        - {Check: Price snapshot age, Result: Pass, Detail: "Prices fetched: 2026-12-07T14:52:00Z, 9 minutes before this check"}
      steps:
        - {step: "Reject the ticket and ask the trader to re-enter the limit price from the live market", source: "[1]"}
```

  These are the keys of the four answer blocks, so they go only in the mocks; `prepare(ctx)`
  keeps returning `desk_risk`, `desk_risk_label` and `check_rows` under their own names.

## Check after the push
Three example chips; the fat finger scores 80 or more, the over-limit order in the middle and the
normal order under 30, with the labels Reject, Hold for review and Release. Each has the same
seven check rows marked Pass, Warn or Fail, and next steps that are short actions citing the desk
policies. The order-limits policy names CCXT documentation via DeepWiki as its source, or the desk
brief if the research could not run.
