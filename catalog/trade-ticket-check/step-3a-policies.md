# Trade Ticket Check, step 3a: Desk policies and a risk score

For the harness. Steps 1, 2 and 2b are already in `app/`. Build only what this file lists,
nothing from the other step files. End with `make check` passing, a push, `make wait`, `make
smoke` and the answer check at the end of this file.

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
  first; your final reply says what DeepWiki answered.

## What to build
- `knowledge/price-checks.md` "Desk policy: price checks", `knowledge/order-limits.md` "Desk
  policy: order limits" and `knowledge/restricted-and-identity.md` "Desk policy: restricted
  instruments and client identity", each with When it applies, Check, Action and Escalate.
  - Price checks: within 2 percent of the reference release, 2 to 10 percent hold and confirm with
    the trader, over 10 percent reject as a likely fat finger; prices fetched more than 60
    minutes before the check mean refresh them before release.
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
- `screens/ticket.yaml` `answer:` is exactly these lines, the score first:

```yaml
answer:
  - score: {key: risk, title: Risk, higher: worse}
  - text: {key: assessment, title: Verdict}
```

- `prepare(ctx)` also returns `desk_risk`, worked out in code from `desk_verdict` and
  `desk_reasons`: reject 90; release 10; hold 50 plus 10 for each `desk_reasons` line after the
  first, at most 79. Count the lines of `desk_reasons` itself, never the checks again, so a rule
  counts once and the risk always matches the reasons the prompt shows: one hold reason is 50, two
  are 60. It also returns `desk_risk_label` from the same verdict: reject `Reject`, hold `Hold for
  review`, release `Release`.
- `prompts/ticket.md` is replaced with exactly the text below. Copy it as it is; it keeps
  `site`, `ticket`, `client`, `ticket_checks`, `desk_verdict` and `desk_reasons` from steps 1, 2
  and 2b and adds `desk_risk` and `desk_risk_label`, the names `prepare(ctx)` returns. Do not add a
  `{{ knowledge }}` line or a knowledge input: the app adds the policy passages after the prompt by
  itself. `make check` fails if `prepare(ctx)` returns a name the prompt never uses.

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

Answer in two parts.

Risk: the value is {{ desk_risk }} and the label is {{ desk_risk_label }}. Use both exactly as
given. 80 or more means reject, 30 to 79 hold for review, under 30 release.

Assessment: start with the word {{ desk_verdict }}, then at most two sentences with the key
numbers, copied exactly as written in the checks above.
```

## The example tickets
- In the two tickets already in `screens/ticket.yaml` (the fat finger and the over-limit order),
  delete the `Note:` line and change nothing else in them. Every ticket line is `Label: value` with
  no free text: in a live run the fast model's answer to the over-limit ticket broke on its note.

## The normal order
- A third example, "Normal order, release" (no colon in the label): TKT-<team>-0403, client
  CL-1004, sell SOL_USD, a limit order. Its numbers come from the files, never from memory.
- First run this command from the repo root and read what it prints:

```bash
python3 -c "import csv; p = {r['instrument']: r for r in csv.DictReader(open('app/data/prices.csv'))}; i = {r['instrument']: r for r in csv.DictReader(open('app/data/instruments.csv'))}; print('SOL_USD last', p['SOL_USD']['last'], 'price step', i['SOL_USD']['price_tick_size'], 'quantity step', i['SOL_USD']['qty_tick_size'])"
```

- Set the limit price to that last price rounded to the price step, or at most 0.5 percent above
  it, still on the step. Pick a quantity on the quantity step, such as 25, so the order value
  (quantity times limit price) stays well under CL-1004's maximum in `data/clients.csv`.
- Every line `Label: value` with the same fields as the other two examples, no `Note:` line, and
  made-up identifiers. The client name is CL-1004's name in `data/clients.csv`.
- Its mock uses the same printed numbers: the reference price is the printed last price, the
  percent is worked out from it, and the order value is the quantity times the limit price.

## Mocks
All three mocks reshaped to the two blocks. Each looks like this (the fat finger; the other two
follow the same shape with their own values):

```yaml
    mock:
      risk: {value: 90, label: "Reject"}
      assessment: >-
        reject. The limit price 58139.75 is 25.00% above the reference price 46511.80, well past
        the desk's 10 percent limit, so this looks like a fat finger.
```

`risk` and `assessment` are the keys of the two answer blocks, so they go only in the mocks;
`prepare(ctx)` keeps returning `desk_risk` and `desk_risk_label` under their own names.

## Not in this step
The checks table, `check_rows` and the next steps: those are step 3b. Call DeepWiki only once,
for the one question above.

## Check after the push
After `make wait`, run `SMOKE_ALL=1 make smoke` so all three examples run on the live model. Then
read each answer: post `{"example": 0}`, `{"example": 1}` and `{"example": 2}` to
`/api/screens/ticket/run` on the URL `make wait` printed, such as with `curl -sk -X POST -H
'Content-Type: application/json' -d '{"example": 0}' <url>/api/screens/ticket/run`, and look at
`answer.risk` and `answer.assessment`.

- The fat finger: risk 80 or more, label Reject, the assessment starts with reject.
- The over-limit order: risk 30 to 79, label Hold for review, the assessment starts with hold.
- The normal order: risk under 30, label Release, the assessment starts with release.

If any of these fails, fix it (the prompt against the text above, the hook or the example's
numbers against the command's output), push again and repeat.

When `make check` passes but a live answer fails (an error from the API or from `SMOKE_ALL=1 make
smoke`, such as "did not return JSON"), the mocks cannot fix it: `make check` reads the mocks, the
live app never does. Change the ticket text, the prompt or the hook instead. If it still fails
after two tries, stop and report the exact error, the example and what you changed. Never report
success while a check fails. The final reply says what DeepWiki answered and gives the version and
app URL as `make wait` printed them.
