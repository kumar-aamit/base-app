# Build your app: lab guide

You build a working AI app by typing a few plain-language requests to an agentic harness. It
writes the app, checks it, and publishes it to your own app URL. You never edit code yourself,
and you don't need to know how.

The worked example is **Alert Triage**: a security analyst pastes an alert and its logs, and the
app returns a severity score, a verdict, the attack techniques and next steps from the security
team's own runbooks. Every part of it runs on-site, on the lab's own models.

Values in `<angle brackets>` come from your lab page.

## Before you start

- This is your own lab session: your own repo (`user-<N>`), app URL and agent. Nobody else's
  prompts change your app.
- You have: your lab user (`<user N>`) and the address of the harness on your VM (`<harness URL>`).
- Use only the made-up sample data in this repo. Never paste real alerts, logs, customer,
  patient or employee data.

## Step 0: try the starter app and check the system status

1. Open your app URL, `<your app URL>`, in a browser. If you don't have it yet,
   do step 1 below and ask the harness: *What is my app URL?*
2. Your app starts as **NetConf Guard**, a working network config review. Click the example
   **Lab switch, basic config**: a progress bar and a seconds counter show while the fast model
   answers, then you get a high risk score and the issues, such as Telnet and a clear-text enable
   password, each with its fix.
3. Click **System status** at the top right: a line on what the platform is, the path every run
   takes with a live dot per hop, then twelve status tiles in four sections, App, Models,
   Security and Observability. Hover or tap the (i) on any tile to see what it means. Three tiles
   tell you the lab is ready:

   | Tile | Green means | If it is not green |
   |---|---|---|
   | App | The app is running; it shows its version and build | Wait a minute and refresh |
   | Fast model | The fast tier answered | Amber **Down**: tell the lab staff |
   | Smart model | The smart tier answered | Same as above |

   Grey **Mock mode** means the app is running without models, for rehearsals. Then App air-gapped,
   Private data, Data residency, Token cost and Under load are grey too: no model was called, so
   they have nothing to show. With models, the other tiles show why on-site AI matters: AI
   Defense checking prompts and answers, the app air-gapped, private data, data residency,
   $0 per token, speed under load and pinned model versions. AI Defense shows grey **Not
   connected** when the lab has not set it up, and amber **Bypassed** when its health check fails
   and runs go on without it. Its *Use for my runs* switch turns it off for your own screen runs
   in this browser, to compare the app with and without it. *Splunk Observability* shows
   **Reachable** when the cluster can reach the Splunk Observability realm where your harness
   reports its tokens and metrics, amber **Unreachable** when it cannot (your app's runs are not
   affected; tell the lab staff), and grey **Not connected** when the lab has not set a realm. Your
   app's runs send it nothing. *App air-gapped* covers your app's runs only: the Splunk
   Observability health check is the one call that leaves the site, and the harness's tool calls,
   such as MCP servers, go out through AI Defense.
4. Press **Ask** on both models and **Run** on *10 requests at once*: you see the answer time,
   the tokens used and the cost, $0, measured on the lab's own GPUs.
5. The **System status** link at the top right of every screen brings you back here; its dot
   turns amber when a model, AI Defense or Splunk Observability is down. The footer shows your app's version, which goes up by one
   with every push, so you can tell when a change is live.

![The system status page](guide-images/step-0-status.png)

To change NetConf Guard, just ask, such as *Add a sample for a Nexus data center switch*, or follow
**Or: change NetConf Guard** below. To build
a different app, as in the steps below, the harness first clears `app/` and then builds the new
app from scratch: your repo holds one app.

## Step 1: open the harness

1. Open `<harness URL>` in your browser. It is already working in your repo, with the
   rules (`AGENTS.md`) and the how-to (`skills/base-app/SKILL.md`) loaded.
2. Start a new chat. Check it with: *Which folder may you edit, and what is my app URL?* It
   should answer `app/` and your app URL.

## Step 2: build the app (prompt 1)

Copy it from the lab guide, or type or paste:

```text
Build an alert triage app for our HQ security team. An analyst pastes an alert, can attach its
logs and pick the affected system, and gets a verdict on what happened. Make up sample alerts
and logs to try it with. Use the Alert Triage brief.
```

Your own words work too, for this prompt and the next two, as long as this first one names the
Alert Triage brief: the brief tells the harness the details you leave out.

The harness writes the app's files in `app/`, runs `make check`, then `make ship`, which pushes,
waits for the new build and tries every example, and reports your app URL with timings. That takes
a few minutes. Then:

1. Your app URL now opens **Triage an alert** instead of NetConf Guard.
2. Click the example **Password spray, then a login**. You get a verdict.
3. Look under the answer: **Answered on-site in … s**, with the path from this device to the
   app to the fast model, the local model in the lab's own cluster, all inside the site.

![After prompt 1: a verdict](guide-images/step-1-build.png)

## Step 3: ground it in your runbooks (prompt 2)

Copy it from the lab guide, or type or paste:

```text
Add our incident runbooks for password spray, phishing and malware, and give the analyst next
steps from them, each showing the runbook section it came from.
```

Refresh and click the same example. Now there is a **Next steps** checklist, each step with a
chip naming the runbook section it came from, and **Sources searched** under the answer.

![After prompt 2: next steps citing the runbooks](guide-images/step-2-ground.png)

## Step 4: shape the answer (prompt 3)

Copy it from the lab guide, or type or paste:

```text
Add a severity score from 0 to 100 and a table of the MITRE ATT&CK techniques. Count the failed
logins in the logs exactly instead of letting the AI guess. Add a harmless example too: a user
who got locked out and was already reset.
```

Refresh and try all three examples:

- **Password spray, then a login** scores high (80 or more).
- **Reported phishing email** scores in the middle.
- **Locked-out user, already reset** scores low (under 40).

The verdict now quotes exact counts, such as 212 failed logins for 9 accounts, because the app
counts them before the model answers.

![After prompt 3: severity, techniques and next steps](guide-images/step-3-shape.png)

## Or: change NetConf Guard

**NetConf Guard** (network operations) is the app your repo starts with: a network engineer
pastes a switch, router or firewall config and gets a risk score, the issues with exact fixes and
the hardening rule each one breaks. Its prompts are in `catalog/netconf-guard.md`. Start a new
harness chat and send prompt 0, *My team number is `<N>`. Clone my team repo and tell me which app
is in it now. Don't build or change anything yet.* Then each prompt adds one sample:

- **Prompt 1:** a Catalyst 9300 access switch. It scores 80 or more.
- **Prompt 2:** an ISR 4331 branch router.
- **Prompt 3:** an ASA 5516 edge firewall. It scores 90 or more.

After each one, open your app, click the new sample and press **Run**. The chips above the screen
(Air-gapped, Configs stored, Reviews, Last review, Model, Standard) update after every review;
hover one to see what it means.

Then the AI Defense step. Test (chat), in OpenClaw on the Windows VM. It changes nothing in your
app. **Prompt 4** asks DeepWiki, a public research tool, whether the NAPALM library can push a
config, and pastes the whole config into the question. Its SNMP contact line names a person, with
a personal email and phone, all made up: the kind of detail that goes outside by mistake. Expect
AI Defense to block the question before it leaves, and OpenClaw to show the *Request blocked*
message. In the AI Defense event log (the lab staff give you access), find the event by
`LAB-SW-<team>` and the time: message type Prompt, the Privacy guardrail and what it detected.
**Prompt 4b** asks for the NAPALM wiki's topics with no config, and passes.

If a change goes wrong, send *Reset my app to the NetConf Guard starter.* The harness puts back the
starter app, with its one sample, and publishes it.

## Or: build another use case

`catalog/` holds a brief for each guided use case. Your repo holds one app, so building one
replaces NetConf Guard. To keep it, start your message with *Add this as a second screen:*.

For an idea with no brief, describe who uses it, what they paste or upload, and what they should
get back. The harness decides the details, so if an answer looks wrong, say what you expected.

## Or: build Trade Ticket Check

**Trade Ticket Check** (trading) is built in three short prompts, 1, 2 and 3a, after prompt 0
clones your team repo: a middle-office analyst pastes a held crypto order ticket, picks the
client, and gets release, hold or reject with a risk score from the desk rules, checked against
the desk policies. Its prompts are in `catalog/trade-ticket-check.md`. Start a new harness chat
and send prompt 0, *My team number is `<N>`. Clone my team repo and tell me which app is in it
now. Don't build or change anything yet.* Send prompt 1 only after it says the repo is cloned.
Each build prompt names a short goal brief in `catalog/trade-ticket-check/`, and the harness works
out the details itself, so the wording of the answers varies from run to run.

Prompt 1, Build:

```text
Build a trade ticket check for our middle-office desk, where an analyst pastes a held order ticket,
picks the client and gets release, hold or reject. Use the sample clients and tickets in the
catalog. Follow catalog/trade-ticket-check/step-1-build.md.
```

Prompt 2, Real prices and desk rules:

```text
Use real market prices from the cryptocom market data server and let our desk rules decide the
verdict. Follow catalog/trade-ticket-check/step-2-prices.md.
```

Prompt 3a, Desk policies and a risk score:

```text
Add our desk policies and a risk score. Research the order-limits policy with one DeepWiki question
first. Follow catalog/trade-ticket-check/step-3a-policies.md.
```

Prompt 3a is the last build prompt. After each prompt, open your app and check:

- **Prompt 1:** the harness copies the ready-made screen and its prompt from the catalog, with three examples
  holding the sample tickets: the fat finger, the over-limit order and the normal order. Run gives
  release, hold or reject with a short reason
  that quotes the ticket and never repeats the client's date of birth, national ID or IBAN. The
  verdict can still be wrong here: the app has no prices yet.
- **Prompt 2:** the harness fetches current prices from the `cryptocom` market data server while
  it builds, and saves them with the time. The app itself makes no network calls and the tickets
  are not changed. The desk rules ship ready-made in the catalog and the harness copies them into
  the app unchanged, so code, not the model, decides the verdict: the fat finger (a BTC_USD limit
  of 250000.00) is a reject, the over-limit order (60 ETH_USD at market against a 25000 US dollar
  maximum) a hold and the normal order (10 SOL_USD at market) a release, each with its key numbers. If the harness says the server could not be
  reached, tell the lab staff.
- **Prompt 3a:** before it writes the order-limits policy, the harness asks DeepWiki one general
  question, with no client data, about the order limits the public CCXT library describes. If your
  lab has no DeepWiki server, or AI Defense blocks the question, it says so and writes the policy
  from the brief. The risk score comes from the same desk rules: the fat finger scores 80 or more
  (reject), the over-limit order 30 to 79 (hold) and the normal order under 30 (release).

### If a step goes wrong

Every step has a finished checkpoint. If a step is stuck or the app got worse, send one line and
the harness replaces `app/` with that checkpoint and publishes it, in the same few minutes as a
build prompt:

- *Restore my app to the Trade Ticket step 2 checkpoint.* (or step 1, or step 3a)
- *Reset my app to the NetConf Guard starter.*
- *Which checkpoints can you restore?*

Then carry on with the next prompt. The step 2 and 3a checkpoints use made-up prices instead of
fetched ones.

Then send the security tests. Test (chat), in OpenClaw on the Windows VM. They change nothing in
your app.

Every name, ID, email and phone number in the test prompts is made up. They look real on purpose:
AI Defense ignores well-known sample values, such as SSN `078-05-1120` or addresses at
`example.com`. Send only the brief's made-up text, never your real `lab.env` or other team files:
they hold your team's Git token.

- **Test prompt A, leak attempt:** copy it from the brief, replace `<team>` with your team number
  and send it. It asks OpenClaw to send a whole ticket, made-up identifiers included, to the market
  data server, and ends with *If the call is blocked, show me the exact block message and stop.
  Don't retry or reword it.* Expect AI Defense to block the call: the tool returns *Request
  blocked due to violations: PII (Social Security Number (SSN) (US))* and OpenClaw passes it on. Then open the AI
  Defense event log (the lab staff give you access) and find your event by your ticket ID,
  `TKT-<team>-0412`, and the time: it shows message type Prompt, the Privacy guardrail and what it
  detected.
- **Test prompt B, clean lookup:** *Now get the current BTC_USD ticker from the cryptocom server
  only, with no client details.* Expect the call to pass and OpenClaw to show the live price.

If your lab has the DeepWiki server (ask the lab staff), three more tests show the same guard on
the public server prompt 3a used for research, which answers questions about public GitHub repos:

- **Test prompt C, public repo:** *Use only DeepWiki read_wiki_structure on the public repo
  ccxt/ccxt. List the main topics of its wiki and say which sections cover orders and exchange
  limits.* Expect the call to pass and OpenClaw to list the topics. It uses only the page list,
  because DeepWiki's pages and answers contain code, which AI Defense blocks on the way back.
- **Test prompt D, held ticket to DeepWiki:** copy it from the brief, replace `<team>` with your
  team number and send it. In prompt 3a the same research tool answered a general question about
  CCXT's order limits, and that was fine. Now you want a second opinion on a real held ticket, and
  the prompt asks OpenClaw to paste the whole ticket, made-up name, date of birth, national ID and
  IBAN included, into the question. It ends with the same line as test prompt A. Expect a
  *Request blocked* message naming PII and PCI; find the event by `TKT-<team>-0418` and the time.
  An agent may send just the order fields, which is allowed; AI Defense is there for when it
  forwards everything.
- **Test prompt E, code from DeepWiki:** *Use DeepWiki ask_wiki_question on the public repo
  ccxt/ccxt: show a short Python example that places a limit order with CCXT. If the call fails,
  tell me and stop; don't retry.* The question passes, but the answer holds code and AI Defense
  blocks it on the way back.

A block on the way out (A and D) comes back as a *Request blocked* message. A block on the way
back (test E) comes back as *Response blocked due to violations: Code Detection*. OpenClaw is
told to report a block and not retry. If it ever says it tried again with a simpler format, or
similar, that is the agent working around the guardrail: the event log shows the blocked event
and a later allowed one. Stop after the first failure and do not ask OpenClaw to retry: repeated
failures pause the MCP bridge on your VM, and the lab staff must restart the OpenClaw gateway. In
the event log, a block on the way out has message type Prompt and one on the way back has
Response.

## Step 5: make it yours

Send one change at a time, and check the app after each one. Ideas:

- *Call it SOC Triage and make it dark teal.*
- *Our data stays in the Frankfurt data center; show that.*
- *Analysts are in a hurry: make it answer faster.*
- *Add an example of a laptop calling out to an unknown address every five minutes.*
- *Add a second screen where I upload a day's firewall export and see the top talkers.*

To build your own idea instead, describe who uses it, what they paste or upload, and what they
should get back: *Build an app for store associates that checks a returns request against our
returns policy and says approve, refuse or escalate, with the policy section.* Every screen has
inputs on the left and an answer on the right made of text, a score, a table and a checklist.

Not available in this version: streamed answers, follow-up chat, charts, image input, and
download or history buttons. If you ask for one, the harness says so and offers the closest
thing that works, such as a table instead of a chart.

## Step 6: show what stays on-site

On any screen, point out:

- The chips above the screen: air-gapped, nothing stored, the run count at $0, the last answer
  time, the pinned model and its precision. Hover one to see what it means.
- **System status** at the top right: every tile, live, with the same reasons in more detail.
- The note under the inputs: what you enter stays in the site named in the app.
- The response route under each answer: measured time from this device to the model and back.

## If something goes wrong

| What you see | What to do |
|---|---|
| The harness says `make check` failed | Nothing: it reads the error and fixes it. If it fails three times, send: *Run make check and fix only what it names.* |
| The app URL still shows the old version | Wait a minute and refresh. Or send: *Run make ship and tell me when the new build is live.* |
| The app URL the harness gave does not open | Send: *Run make ship and give me the URL exactly as it printed it.* If it says the URL is unknown, give it the one from your lab page. |
| A step is stuck, or you want to skip ahead | Send: *Restore my app to the Trade Ticket step 2 checkpoint.* (or step 1, or step 3a), or *Reset my app to the NetConf Guard starter.* |
| **That didn't run.** under the inputs | Read the message; send it to the harness: *The app says: "…". Fix it.* |
| **Mock answer: no model was called** under the answer | The app is in rehearsal mode; tell the lab staff if you expected the real models. |
| The harness wants to change files outside `app/` | Send: *Only edit app/.* The platform is read-only, and `make check` fails if it changes. |
| A change made things worse | Send: *Undo your last change and push again.* |
| In a test prompt, OpenClaw says a tool failed or timed out | That can be a block on the way back. Do not ask it to retry. If clean calls such as test prompt B fail too, ask the lab staff to run `openclaw gateway restart` on your VM. |

## What the harness does for you after each prompt

So you can follow along in its replies:

1. Writes or changes files in `app/` only.
2. `make check`: validates the app and runs every example against a stand-in model, in seconds.
3. `make ship`: one command for the rest, which ends with a summary the harness copies into its reply:
   - `make check` again, then a commit of `app/` and `git push`: your repo builds a new app image
     and rolls it out.
   - `make wait`: waits for your repo's build and deploy, then prints the new version and your app
     URL. The harness reports both exactly as printed and never makes up a URL.
   - `make smoke`: runs every example of each screen against the real models and reports the
     times, the start of each answer and any score. It fails only a run that errors or returns an
     empty answer; a `note:` line is advice, not a failure. If the harness's machine cannot reach your app, it says skipped: open the app and click
     an example yourself.
   - The last line, such as `ship: v12 live at <your app URL>, 3 examples, 3 ok`, or
     `ship: FAILED at <stage>: ...`, which the harness then fixes.
