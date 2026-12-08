# Trade Ticket Check, step 3b: Next steps

Steps 1 to 3a are in `app/`. The analyst now also gets a short checklist of next steps from the
desk policies, each citing its policy as `[n]`.

- Add a checklist block after the verdict, as in `examples/alert-triage/app/screens/triage.yaml`.
- Give one step for each desk rule that fired, following the desk reasons `prepare(ctx)` returns, or
  one step to release the order when none did. The prompt asks for at most three steps.
- Each step is one action for the analyst from that policy's Action section, never a data line.
- The app shows the policy passages after the prompt, each headed `[n] <file>`, and n is different
  for each answer. The prompt tells the model to cite as `[n]` the n shown before the passage from
  the policy that covers that rule, never fixed numbers per file.
- Keep the risk and verdict as step 3a left them. The verdict text does not restate the risk value.
- Change only the screen, prompt and mocks; do not edit `knowledge/` files or `hooks.py`.
- A source is only `[n]`, like `[2]`, never a file name; steps from one policy may share its `[n]`.
  In the mocks n is each example's own search order; `make check` lists it when a source is wrong.

Done when every example keeps its risk and verdict and `make smoke` shows at most three steps for
each example, each an action whose source is the policy that covers that rule (wording may vary).
Every file cited in the `make smoke` steps lines is the policy that covers that step's rule; a wrong
file is a failure to fix, not minor. Your final reply lists the steps exactly as `make smoke`
printed them.

Build only this step; do not read or start the next step file.
Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. `make smoke` runs every example; report
only what its output shows. If a live run fails, the mocks cannot fix it, so change the prompt or
screen, never the copied hook. Never report success while a check fails.
