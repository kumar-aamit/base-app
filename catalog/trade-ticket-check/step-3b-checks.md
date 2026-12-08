# Trade Ticket Check, step 3b: Next steps

Steps 1 to 3a are in `app/`. The analyst now also gets a short checklist of next steps from the
desk policies, each citing its policy as `[n]`.

- Add a checklist block after the verdict, as in `examples/alert-triage/app/screens/triage.yaml`.
- Give one step for each desk rule that fired, following the desk reasons `prepare(ctx)` returns, or
  one step to release the order when none did. The prompt asks for at most three steps.
- Each step is one action for the analyst from that policy's Action section, never a data line.
- Each step cites as `[n]` a passage the app lists under that answer, from the policy that covers
  that rule, and no other number.
- Keep the risk and verdict as step 3a left them. The verdict text does not restate the risk value.
- Change only the screen, prompt and mocks; do not edit `knowledge/` files or `hooks.py`.
- Mock sources must be passages the search really finds; `make check` says when one is not.

Done when every example keeps its risk and verdict and `make smoke` shows at most three steps for
each example, each an action whose source is the policy that covers that rule (wording may vary).
Your final reply lists the steps exactly as `make smoke` printed them.

Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt,
ticket or hook. Never report success while a check fails.
