# Trade Ticket Check, step 3b: Next steps

Steps 1 to 3a are in `app/`. The analyst now also gets a short checklist of next steps from the
desk policies, each citing its policy as `[n]`.

- Add a checklist block after the verdict, as in `examples/alert-triage/app/screens/triage.yaml`.
- Give one step for each desk rule that fired, or one step to release the order when none did.
- Each step is one action for the analyst from that policy's Action section, never a data line.
- Keep the risk and verdict as step 3a left them. The verdict text does not restate the risk value.
- Mock sources must be passages the search really finds; `make check` says when one is not.
- After `make wait`, run `SMOKE_ALL=1 make smoke` so all three examples run live.

Done when every example keeps its risk and verdict and has one to three next steps, each an action
citing a desk policy as `[n]` (wording may vary).

Every path here is under `app/`; never change files outside `app/` (`make check` fails if you do).
Build nothing beyond this brief. End with `make check` passing, a push, `make wait` and `make smoke`,
and give the version and app URL as `make wait` printed them. If a live run fails, the mocks cannot
fix it, so change the prompt, ticket or hook. Never report success while a check fails.
