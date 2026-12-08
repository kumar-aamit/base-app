# Trade Ticket Check, step 3a: Desk policies and a risk score

Steps 1 and 2 are in `app/`. The analyst now sees a risk score above the verdict, and the app
searches the desk's written policies.

- Before writing files, call `ask_wiki_question` once on the mcporter server `deepwiki` with repoName
  `ccxt/ccxt` and only this question, word for word: "In plain words and with no code: before an
  order is sent, what limits does CCXT describe for a market (amount min/max, price min/max, cost or
  notional min, precision), where do they come from, and what should a trading desk check against
  them?" Wait for that same call to finish, even if it takes a minute or two or runs in the
  background; never start a second call. Never retry or reword it.
- Use only `ask_wiki_question`, once; never call `read_wiki_structure` or `read_wiki_contents`.
- Write three short policies in `knowledge/` (price checks, order limits, restricted instruments and
  client identity) with When it applies, Check, Action and Escalate, matching the step 2 rules.
- The order-limits Check section sums up the DeepWiki answer in a few plain lines with no code or URL
  and ends `Source: CCXT documentation via DeepWiki`. If DeepWiki is missing or the call fails or is
  blocked for any reason (AI Defense or a bad argument), never call it again: say so in one line and
  write it from this brief, ending `Source: desk brief`.
- Wire the policies in as `examples/alert-triage/app/screens/triage.yaml` does.
- Put a risk score block first, higher is worse, showing `{{ desk_risk }}` from the copied hook.

Done when the fat finger scores 80 or more (reject), the over-limit order 30 to 79 (hold) and the
normal order under 30 (release), and your reply says what DeepWiki answered.

This is the last step; build only this step and start no other.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt or
screen, never the copied hook. Never report success while a check fails.
