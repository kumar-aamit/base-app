# Trade Ticket Check, step 3b: Next steps

For the harness. Steps 1, 2, 2b and 3a are already in `app/`. Build only what this file lists,
nothing from the other step files. End with `make check` passing, a push, `make wait`, `make
smoke` and the answer check at the end of this file.

Every path in this file is under `app/`: `knowledge/` means `app/knowledge/` and `hooks.py` means
`app/hooks.py`. Run commands such as `make check` from the repo root, but never create or change
files outside `app/`; `make check` fails if you do.

## What to build
- `screens/ticket.yaml` `answer:` is exactly the two blocks from step 3a, then the checklist:

```yaml
answer:
  - score: {key: risk, title: Risk, higher: worse}
  - text: {key: assessment, title: Verdict}
  - checklist: {key: steps, title: Next steps}
```

- Do not change `hooks.py` and do not add new hook keys. The model writes the steps itself.
- `prompts/ticket.md` is replaced with exactly the text below, with nothing before or after it. It
  is the step 3a prompt with three parts and a Next steps paragraph. Do not add a `{{ knowledge }}`
  line: the app adds the policy passages after the prompt by itself, each headed with its number
  and file, such as `[1] price-checks.md`.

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

Answer in three parts.

Risk: the value is {{ desk_risk }} and the label is {{ desk_risk_label }}. Use both exactly as
given. 80 or more means reject, 30 to 79 hold for review, under 30 release.

Assessment: start with the word {{ desk_verdict }}, then at most two sentences with the key
numbers, copied exactly as written in the checks above.

Next steps: at most three, one for each desk rule line above, or one step to release the order if
there are none. Each step is one short sentence from the Action section of the desk policy
passage below that covers it, and its source is that passage's [n], such as [1]. Write only the
steps, no notes.
```

## Mocks
Each mock keeps `risk` and `assessment` from step 3a and gains `steps`, a list of `{step, source}`
as in `examples/alert-triage/app/screens/triage.yaml`. Each source is the `[n]` of the policy
passage the knowledge search really finds for that example; never empty. To see them, run
`LLM_MOCK=1 make dev` and post the example to `localhost:8742/api/screens/ticket/run`: each entry
in `sources` has its `n`, file and heading. The fat finger, `[1]` being its price-checks passage:

```yaml
    mock:
      risk: {value: 90, label: "Reject"}
      assessment: >-
        reject. The limit price 58139.75 is 25.00% above the reference price 46511.80, well past
        the desk's 10 percent limit, so this looks like a fat finger.
      steps:
        - {step: "Reject the ticket and ask the trader to re-enter the limit price", source: "[1]"}
```

## Not in this step
A checks table, any change to `hooks.py`, new policies, a new example or a DeepWiki call. Keep the
three examples' tickets as step 3a left them.

## Check after the push
Commit and push first: the live app runs only what is pushed. After `make wait`, the `commit` in
`<url>/api/version` must equal `git rev-parse HEAD`, or nothing below counts. Run `SMOKE_ALL=1
make smoke`, then post `{"example": 0}`, `{"example": 1}` and `{"example": 2}` to the URL `make
wait` printed, such as `curl -sk -X POST -H 'Content-Type: application/json' -d '{"example": 0}'
<url>/api/screens/ticket/run`.

- Risk and assessment are as in step 3a's check: reject 80 or more, hold 30 to 79, release under
  30, each assessment starting with its verdict.
- Every answer has 1 to 3 steps, each a short action sentence with a source such as `[1]` that
  appears as an `n` in that reply's `sources`.

If any of these fails, fix it and push again. When `make check` passes but a live answer fails (an
error from the API or from `SMOKE_ALL=1 make smoke`, such as "did not return JSON"), the mocks
cannot fix it: `make check` reads the mocks, the live app never does. Change the prompt instead.
If it still fails after two tries, stop and report the exact error, the example and what you
changed. Never report success while a check fails. The final reply gives the version and app URL
as `make wait` printed them.
