# Trade Ticket Check, step 3b: The checks table and next steps

For the harness. Steps 1, 2, 2b and 3a are already in `app/`. Build only what this file lists,
nothing from the other step files. End with `make check` passing, a push, `make wait`, `make
smoke` and the answer check at the end of this file.

Every path in this file is under `app/`: `data/prices.csv` means `app/data/prices.csv`,
`knowledge/` means `app/knowledge/` and `hooks.py` means `app/hooks.py`. Run commands such as
`make check` from the repo root, but never create or change files outside `app/`; `make check`
fails if you do.

## What to build
- `screens/ticket.yaml` `answer:` is exactly these lines: the two blocks from step 3a, then the
  table and the checklist. The columns are plain names in a list; `make check` rejects any other
  form.

```yaml
answer:
  - score: {key: risk, title: Risk, higher: worse}
  - text: {key: assessment, title: Verdict}
  - table: {key: checks, title: Checks, columns: [Check, Result, Detail]}
  - checklist: {key: steps, title: Next steps}
```

- `prepare(ctx)` also returns `check_rows`, built in code: plain text, always these seven lines in
  this order, each `Check | Result | Detail`. Build it by name, never by position: split each
  `ticket_checks` line at its first `: ` into a label and a value, and take each row's Detail from
  the lines with these labels, written as `Label: value` and joined with `; ` when there are
  several:

  | Check | Detail from the `ticket_checks` lines labelled |
  |---|---|
  | Price against market | `Limit price` |
  | Order value against limit | `Order value` |
  | Precision (step sizes and tradable) | `Quantity step`, `Price step`, `Instrument tradable` |
  | Instrument allowed | `Instrument allowed for client` |
  | Restricted list | `Instrument restricted` |
  | Client identity | `Client` |
  | Price snapshot age | `Prices fetched` |

  If `ticket_checks` has no line with one of these labels, rename that line to the label, or add
  it: `Client` is the client used and whether it matches the ticket, such as `Client: CL-1003,
  matches the ticket`.
- Each row's Result comes from the same numbers the desk rules use, not from the text: Fail for a
  rule that rejects (the limit price more than 10 percent from the reference, a restricted
  instrument, an instrument that is not tradable); Warn for a rule that holds (2 to 10 percent, an
  order value over the client's maximum, an instrument not on the client's allowed list, a
  quantity or limit price off the step), a client that differs from the ticket, and prices fetched
  more than 60 minutes before the check; otherwise Pass. A snapshot older than 60 minutes is Warn,
  never Fail. Such as
  `Price against market | Fail | Limit price: 58139.75, 25.00% above the reference price 46511.80`.
- `desk_risk` for a release becomes 10 plus 5 for each Warn row, at most 29. Reject and hold stay
  as in step 3a: hold is 50 plus 10 for each `desk_reasons` line after the first.
- `prompts/ticket.md` is replaced with exactly the text below. Copy it as it is; it keeps
  everything from step 3a and adds `check_rows`. Do not add a `{{ knowledge }}` line or a knowledge
  input: the app adds the policy passages after the prompt by itself, numbered `[1]`, `[2]` and so
  on.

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

## Mocks
All three mocks gain `checks` and `steps`, in the shape of
`examples/alert-triage/app/screens/triage.yaml`: seven `checks` rows with the keys Check, Result
and Detail, copied from that example's `check_rows`, and one step for each Warn or Fail row, each
one action sentence from the matching policy's Action section with its `source` as a passage
number such as `"[1]"` that the knowledge search really finds for that example; never empty.
`make check` rejects rows without the three columns and sources the search did not find. The fat
finger's mock looks like this; the other two follow the same shape with their own values:

```yaml
    mock:
      risk: {value: 90, label: "Reject"}
      assessment: >-
        reject. The limit price 58139.75 is 25.00% above the reference price 46511.80, well past
        the desk's 10 percent limit, so this looks like a fat finger.
      checks:
        - {Check: Price against market, Result: Fail, Detail: "Limit price: 58139.75, 25.00% above the reference price 46511.80"}
        - {Check: Order value against limit, Result: Pass, Detail: "Order value: 29069.88 USD, 0.1x the client maximum 250000.00"}
        - {Check: Precision (step sizes and tradable), Result: Pass, Detail: "Quantity step: 0.5 fits the step 0.00001; Price step: 58139.75 fits the step 0.01; Instrument tradable: yes"}
        - {Check: Instrument allowed, Result: Pass, Detail: "Instrument allowed for client: yes"}
        - {Check: Restricted list, Result: Pass, Detail: "Instrument restricted: no"}
        - {Check: Client identity, Result: Pass, Detail: "Client: CL-1003, matches the ticket"}
        - {Check: Price snapshot age, Result: Warn, Detail: "Prices fetched: 2026-12-07T14:52:00Z, 95 minutes before this check"}
      steps:
        - {step: "Reject the ticket and ask the trader to re-enter the limit price from the live market", source: "[1]"}
        - {step: "Refresh the market prices before anything is released", source: "[1]"}
```

## Not in this step
New policies, a new example or a new DeepWiki call. Keep the three examples and their tickets as
step 3a left them.

## Check after the push
After `make wait`, run `SMOKE_ALL=1 make smoke` so all three examples run on the live model. Then
read each answer: post `{"example": 0}`, `{"example": 1}` and `{"example": 2}` to
`/api/screens/ticket/run` on the URL `make wait` printed, such as with `curl -sk -X POST -H
'Content-Type: application/json' -d '{"example": 0}' <url>/api/screens/ticket/run`, and look at
`answer.risk`, `answer.assessment`, `answer.checks` and `answer.steps`.

- The risk and the assessment are still as step 3a's check says: reject 80 or more, hold 30 to
  79, release under 30, each assessment starting with its verdict.
- Every answer has the seven check rows, each with Check, Result and Detail, in the order above,
  matching that example's `check_rows`.
- Every step is a short action sentence with a source such as `[1]`, never a number, a check name
  or a file name.

If any of these fails, fix it (the prompt against the text above, the hook or the mocks), push
again and repeat.

When `make check` passes but a live answer fails (an error from the API or from `SMOKE_ALL=1 make
smoke`, such as "did not return JSON"), the mocks cannot fix it: `make check` reads the mocks, the
live app never does. Change the ticket text, the prompt or the hook instead. If it still fails
after two tries, stop and report the exact error, the example and what you changed. Never report
success while a check fails. The final reply gives the version and app URL as `make wait` printed
them.
