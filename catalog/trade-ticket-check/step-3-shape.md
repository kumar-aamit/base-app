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
- `screens/ticket.yaml` gets the top-level line `knowledge: knowledge/`, as in
  `examples/alert-triage/app/screens/triage.yaml`; not an input and not in `app.yaml`.
- Blocks in this order: `score` (key `risk`, title Risk, `higher: worse`), the `assessment` text
  block (title Verdict), `table`
  (key `checks`, title Checks, columns Check, Result, Detail), `checklist` (key `steps`, title
  Next steps).
- `prepare(ctx)` also returns `desk_risk`, worked out in code from `desk_verdict`: reject 90; hold
  50 plus 10 for each hold rule after the first, at most 79; release 10 plus 5 for each Warn row,
  at most 29. It also returns `desk_risk_label` from the same verdict: reject `Reject`, hold
  `Hold for review`, release `Release`.
- `prepare(ctx)` also returns `check_rows`, built in code: plain text, one line per check, always
  these seven in this order, each `Check | Result | Detail`: Price against market, Order value
  against limit, Precision (step sizes and tradable), Instrument allowed, Restricted list, Client
  identity, Price snapshot age. Result is Fail for a rule that rejects, Warn for a rule that holds,
  a client that differs from the ticket or prices older than 60 minutes, otherwise Pass. Detail
  is the matching `ticket_checks` line. Such as
  `Price against market | Fail | Limit price: 58139.75, 25.00% above the reference price 46511.80`.
  `desk_risk` counts the Warn rows from these.
- `prompts/ticket.md` is replaced with exactly the text below. Copy it as it is; it keeps
  `site`, `ticket`, `client`, `ticket_checks`, `desk_verdict` and `desk_reasons` from steps 1, 2
  and 2b and adds `desk_risk`, `desk_risk_label` and `check_rows`, the names `prepare(ctx)`
  returns. Do not add a `{{ knowledge }}` line or a knowledge input: the app adds the policy
  passages after the prompt by itself, numbered `[1]`, `[2]` and so on. `make check` fails if
  `prepare(ctx)` returns a name the prompt never uses.

```text
It helps the middle-office desk at {{ site }} check one held order ticket.

Ticket:
{{ ticket }}

Client picked by the analyst:
{{ client or "none" }}

Never repeat the date of birth, national ID or IBAN in the answer; say only whether each is present.

Checks worked out by the app (these numbers are exact; copy them as they are):
{{ ticket_checks }}

The desk rules give: {{ desk_verdict }}
{{ desk_reasons }}

Answer in four parts.

Risk: the value is {{ desk_risk }} and the label is {{ desk_risk_label }}. Use both exactly as
given. 80 or more means reject, 30 to 79 hold for review, under 30 release.

Assessment: start with the word {{ desk_verdict }}, then at most two sentences with the key
numbers, copied exactly as written in the checks above.

Checks: copy these rows into the table as they are, one row each, in the same order. Each line is
Check | Result | Detail:
{{ check_rows }}

Next steps: one for each row whose Result is Warn or Fail, at most five. Each step is one short
sentence telling the analyst what to do, taken from the Action section of the desk policy passage
below that covers it, and its source is that passage's [n], such as [1]. Never use a check name or
a file name as the source. If no row is Warn or Fail, give one step: release the order, citing the
price checks passage.
```

- Third example, "Normal order, release" (no colon in the label): TKT-<team>-0403, client
  CL-1004, sell SOL_USD, a limit order. Read its limit price from the files, do not invent it:
  take the SOL_USD `last` price in `data/prices.csv`, round it to the SOL_USD price step in
  `data/instruments.csv`, and add at most 0.5 percent, staying on the step. Pick a quantity on the
  SOL_USD quantity step that keeps the order value well under CL-1004's maximum in
  `data/clients.csv`. Every line `Label: value` with the same fields as the other two examples,
  and made-up identifiers. Its desk verdict is release and it scores under 30.
- All three mocks reshaped to the four blocks. Each step's `source` is a passage number such as
  `"[1]"`, as in `examples/alert-triage/app/screens/triage.yaml`, citing a passage the knowledge
  search really finds for that example; do not leave it empty. `make check` rejects any other
  shape, so each mock looks like this (the fat finger; the over-limit and normal mocks follow the
  same shape with their own values):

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

After `make wait`, run `SMOKE_ALL=1 make smoke` so all three examples run on the live model. Then
read each answer: post `{"example": 0}`, `{"example": 1}` and `{"example": 2}` to
`/api/screens/ticket/run` on the URL `make wait` printed, such as with `curl -sk -X POST -H
'Content-Type: application/json' -d '{"example": 0}' <url>/api/screens/ticket/run`, and look at
`answer.risk`, `answer.assessment`, `answer.checks` and `answer.steps`. The fat finger's risk value
must not be 0, every answer must have the seven check rows, and the normal order's assessment must
start with release. If not, fix `prompts/ticket.md` against the text above, push again and repeat
before you report.
