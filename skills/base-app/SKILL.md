---
name: base-app
description: Build or change the user's app in app/. Use for every request about the app — build it, add a screen, input, answer block, knowledge, sample data or a hook — and before every push.
---

# base-app

The platform in `platform/` turns the files in `app/` into a web app. You write only `app/`: YAML,
Markdown, CSV and text files, plus an optional `hooks.py`. Read `AGENTS.md` first.

## Clone the team repo

Only when the team's repo is not on this machine yet. The repo is `team-<N>`, where N is the
user's team number. Work in exactly that one repo.

1. If the user has not said their team number, ask "What is your team number?". `7`, `team-7` and
   `team 7` all mean 7. Anything that is not a whole number: ask again. Never guess it.
2. Clone it into the folder your harness works in (for OpenClaw, `~/.openclaw/workspace/team-app`):
   ```bash
   git -c http.extraHeader="Authorization: token ${GITEA_TOKEN}" -c http.sslVerify=false \
     clone "${GITEA_INSTANCE_URL}/admin/team-<N>.git" ~/.openclaw/workspace/team-app
   git -C ~/.openclaw/workspace/team-app config credential.helper \
     '!f() { echo username=admin; echo "password=${GITEA_TOKEN}"; }; f'
   ```
   `GITEA_INSTANCE_URL` and `GITEA_TOKEN` are set on the lab machine; if either is missing, ask the
   user. Never print or save the token. The `credential.helper` line lets plain `git pull` and
   `git push` read `GITEA_TOKEN` when they run, without writing it to `.git/config`.
3. If the clone fails, stop. Tell the user that `team-<N>` was not found or not allowed, and ask
   them to check the number. Clone again only with a number they give you.
4. Never try a nearby number, list or search the server's repos, or clone a repo the user did not
   name. Another team's repo is never a fallback.
5. If the folder already exists, check `git -C <folder> remote get-url origin`. If it ends in
   `/team-<N>.git`, run the `credential.helper` line from step 2, `git pull` and use it. If it names another team, use and delete nothing: tell
   the user which team it belongs to and ask what to do.
6. Copy `lab.env.example` to `lab.env` (git-ignored) and keep `INSECURE_TLS=1`. Leave `APP_URL`
   empty: `make ship` reads it from the repo's `APP_URL` Actions variable, which
   the lab sets from the real route. Never compose a URL. Ask the user for it, and set it in
   `lab.env`, only if `make ship` says it is unknown.

## Starting point

`app/` starts as NetConf Guard with one sample, "Lab switch, basic config"; `examples/netconf-guard/app/`
is the same app with all four samples. It is live after the first deploy, so the first push is a
quick end-to-end demo. Then either:

- **Change it:** the user asks for something on NetConf Guard; follow the loop below.
- **Build a new app** from a brief in `catalog/` or the user's idea: first remove everything in
  `app/` (`app.yaml`, `screens/`, `prompts/`, `knowledge/`, `data/`, `hooks.py`), then build the
  new app, copying patterns from `examples/`. Never mix the two apps.

## The loop

1. Read the request, the brief in `catalog/` if one is named, and the finished app in `examples/`
   closest to it (`alert-triage` or `netconf-guard`). A new app starts with an empty `app/`
   (Starting point above).
   Use `examples/` silently: never tell the user what you compared, that files match, or that an
   example already has what they asked for. Report only what you changed and the `make ship` result.
   If the prompt names a step file, such as `catalog/trade-ticket-check/step-1-build.md`, read
   only that file and build only what it lists; do not read the other step files.
   Users type short prompts in their own words. If the brief has **What each prompt builds**, match
   the prompt to its step (usually the next one `app/` does not have yet), take every detail the
   prompt leaves out from that step, and build only that step. Later prompts in the same chat
   continue the same brief even when they do not name it.
2. Write or change files in `app/`. One request changes one building block. A file the brief
   ships ready-made, such as a screen, a prompt or `hooks.py`, is copied unchanged and edited only where a brief says.
3. Run `make check`. It lists every problem it finds in one run, each naming the file and the fix; fix them all, then run it again (`skip` lines run once the problems above are fixed).
   `make dev` is for a person at a terminal; never run it as an agent, `make check` already runs every example.
4. Run `make ship MSG="<what changed>"`. It is the whole loop in one command: `make check`, a commit
   of `app/` only, `git push`, `make wait` and `make smoke`, then a block that starts `== ship summary`.
   Run it in the foreground and let it finish: it usually takes 2 to 6 minutes and prints a line at least
   every 30 s. Never background it, kill it, put a timeout on it, or run `make wait` or `make smoke`
   beside it. If your harness moves a long command to the background, wait for that same run to exit
   and read its whole output.
   `make wait` inside it prints `v<N> live in <s> s at <url>` (the app serves your HEAD commit), or
   `deployed ... (this machine cannot reach the app ...)`. `make smoke` then runs every example of each
   screen against the deployed app, never the mocks or your local files, printing for each its time,
   any score and the start of its first text block, then `N examples, N ok`, or `skipped:`. It fails
   only a run that errors or returns an empty answer.
   make smoke notes are advice, not failures; once all examples are ok, stop and report.
   The last line is `ship: v<N> live at <url>, N examples, N ok`, or `ship: FAILED at <stage>: <why>`.
   On a failure, fix what it names in `app/` and run `make ship` again. If the live app did not load,
   it names the config_error (`... the app did not load: <why>`).
5. Report the `== ship summary` block word for word: the version and the URL exactly as `make wait`
   printed them, and the smoke lines, or that smoke was skipped. Report smoke results only after it has run and you
   have read its output; never predict them. Claim only what its output shows. If it says the URL is unknown, ask the user for it;
   never write one from the team number, namespace or cluster name.

## Reset or skip to a step

When the user asks to reset or restore the app, start over, or skip to a step, run
`make restore TO=<checkpoint>` (`make restore` alone lists them and changes nothing):

- `netconf-guard`: the NetConf Guard starter, the app the repo starts with
- `trade-ticket-1`, `trade-ticket-2`, `trade-ticket-3a`: Trade Ticket Check after prompt 1, 2 or 3a

It replaces everything in `app/` with that checkpoint, then runs `make ship` with the message
`Restore checkpoint <name>`; run it in the foreground and report its summary block like `make ship`.
The `trade-ticket-2` and `trade-ticket-3a` checkpoints hold made-up prices (source `checkpoint`), not
fetched ones; say so. Build nothing else in the same turn; the next prompt continues from there.

## app/ layout

```text
app/
├── app.yaml            name, mark, brand, site, screens
├── screens/<name>.yaml one file per screen listed in app.yaml
├── prompts/<name>.md   the prompt for that screen (Jinja2)
├── data/               synthetic data: CSV for select options and ctx.data, logs for examples
├── knowledge/          .md and .txt documents searched before each answer
└── hooks.py            optional: prepare(ctx) adds values to the prompt
```

## app.yaml

```yaml
name: Alert Triage     # 1 to 40 characters, shown in the header
mark: shield           # one letter, or an icon: shield, server, wifi-off, circle-check, triangle-alert
brand: "#1D4ED8"       # hex; must be dark enough for white text (4.5:1)
site: HQ data center   # where data stays; shown in the privacy note and footer
screens: [triage]      # each name needs screens/<name>.yaml and prompts/<name>.md
```

## Quoting in YAML

Quote any string value that contains `,` `?` `:` or `#`. Unquoted, `#` starts a comment, `: `
starts a new field, and inside `{...}` a `,` ends the value, so the file breaks or silently loses text.

```yaml
label: "Severity: high"
brand: "#0B6E99"
inputs: {alert: "212 failed logins, then a success at 02:14. Spray?"}
```

## screens/<name>.yaml

```yaml
title: Triage an alert
description: One sentence under the title.
layout: review          # review: inputs on the left, the answer on the right
model: fast             # fast: the local model, the default; smart only when asked
reasoning: on           # off sends enable_thinking false: faster, shallower
inputs:
  - {name: alert, type: textarea, label: Paste the alert, placeholder: "..."}
  - {name: logs, type: file, accept: ".log,.txt,.csv", optional: true}
  - {name: asset, type: select, options: data/assets.csv, optional: true}
knowledge: knowledge/   # omit if the screen has no documents
output: json
answer:                 # the blocks the model's JSON fills, in display order
  - score: {key: severity, title: Severity}
  - text: {key: verdict, title: Verdict}
  - table: {key: techniques, title: Attack techniques, columns: [Technique, ID, Evidence]}
  - checklist: {key: steps, title: Next steps}
examples:
  - label: Password spray, then a login
    inputs: {alert: "...", logs: data/vpn-spray.log, asset: vpn-gw-01}
    mock: {severity: {value: 88, label: "..."}, verdict: "...", techniques: [...], steps: [...]}
```

Use `model: fast` for every screen: it is the local model, running in the lab's own cluster, so
every answer shows on-site AI at work. `smart`, a larger model, stays available; use it only when
the user or the brief asks for it.

Input types: `text`, `textarea`, `select` (options: a list, or a CSV in data/ whose first column is
used), `number`, `toggle` (a true/false value in the prompt), `file` (.txt, .log, .csv, .md, .json and
.pdf become text, up to 2 MB). Names are lowercase with `_`.

Answer blocks and the JSON each one must produce; `key` defaults to the block name:

| Block | JSON value |
|---|---|
| `text` | `"a string; blank lines split paragraphs"` |
| `score` | `{"value": 0-100, "label": "one line"}` |
| `table` | `[{"<column>": "...", ...}]`, one key per column; `columns:` is required |
| `checklist` | `[{"step": "...", "source": "[n]" or ""}]`; the source becomes a citation chip |

Two display rules need no extra YAML beyond what is shown:
- `score: {key: risk, title: Risk, higher: worse}` colors the value red at 70 and up, amber at 40
  to 69, green below. Use `higher: better` for scores where high is good, such as compliance.
- In a table, a column named Severity, Risk or Priority shows High, Medium, Low and Critical as
  colored chips. Columns named Line, Fix, Command or Config line are set in monospace.

## Status chips

A row of chips above each screen shows the local-AI facts that matter for it. Each chip has a
meaning the user sees on hover. Without `status:` a screen shows airgap, stored, runs, last and
model, plus knowledge when it has `knowledge:`. Pick and rename them in the screen file:

```yaml
status:
  - airgap                  # Air-gapped: On
  - stored: Configs stored  # nothing is written to disk or logs
  - runs: Reviews           # answers since this build started, at $0
  - last: Last review       # time of the last answer
  - model                   # model and precision, such as nemotron-3.5-super · NVFP4
  - knowledge: Standard     # documents and sections searched; needs knowledge:
```

`status: off` hides the row. Labels are at most 24 characters. Numbers are measured by the
platform, so never write them in YAML.

The footer shows `<app name> v<N>`, the build commit and the deploy time. N goes up by one with
every push, so after `make ship` tell the user the new version number.

Examples are both the chips users click and the tests `make check` runs. Every screen needs at
least one. A file input in an example names a file in `data/`. Multi-line example inputs are YAML
`|` blocks with real line breaks, never `\n`. `mock` is the answer the mock model
returns in `make check`: write it as the ideal answer, in the
same shape as the blocks. A checklist `source` is only `[n]`, like `"[2]"`, never a file name, and
steps from one passage share its `[n]`. A mock's n is that example's search order, the same as live;
`make check` prints a `note` listing the passages when a source is wrong.

## prompts/<name>.md

Jinja2, rendered with every input by name, every value `prepare(ctx)` returns, `site` and `app_name`.
An undefined name is an error, so use `{% if logs %}` for optional inputs. The platform adds the
system message, the JSON schema for the answer blocks and the knowledge passages as `[1] file — heading`
after your prompt. Say in the prompt what each block should contain and to cite passages by `[n]`.
When an input carries personal identifiers (date of birth, national ID, IBAN, passport or account
number), the prompt asks only whether each is present and never repeats the value.

## knowledge/

Markdown files split at headings; each section is one passage, found by its heading, its text and
its document's `# title`. Give each document one `# title` and short `##` sections. The 4 best
passages for the inputs are sent with the prompt and listed under the answer.
`knowledge:` must name a folder inside `app/`: an absolute path, `..`, or a symlink to anything
outside `app/` fails `make check`. Copy the documents in instead.

## hooks.py

```python
def prepare(ctx):
    rows = ctx.data("assets.csv")          # list of dicts from app/data/assets.csv
    text = ctx.text("policy.txt")          # a file from app/data/
    logs = ctx.inputs["logs"]              # every input, by name ("" when empty)
    return {"login_summary": "..."}        # new names for the prompt; not an input name
```

Use it for what the model should not guess: counts, lookups, dates, totals. Standard library only.
Each key it returns is a new name used only in the prompt: never add an input or an example value
for it, and if it clashes with an input, rename the key and keep the input.
The platform calls only `prepare(ctx)`: any other function runs only if `prepare` calls it, and
`make check` fails on one nothing calls. `ctx` has only `inputs`, `data()`, `text()`, `screen`,
`site`, `app_dir` and `extra`. Errors name the line: `app/hooks.py line 12: KeyError: 'owner' (while running prepare(ctx))`.

## Recipes

- **Build an app from a brief:** remove the NetConf Guard starter from `app/`, then app.yaml, one
  screen with the brief's inputs and a `text` answer, its prompt, the brief's synthetic data, two
  examples with mocks.
- **Ground it in documents:** add `knowledge/` files and `knowledge: knowledge/`; add a `checklist`
  and tell the prompt to cite `[n]`; update the mocks with real `[n]` from the search.
- **Shape the answer:** add `score`, `table` or `checklist` blocks, describe each in the prompt,
  update every example's mock to the new shape.
- **Exact numbers:** add `hooks.py` with `prepare(ctx)` and use its values in the prompt.
- **New screen:** add it to `screens:` in app.yaml, then its screen file and prompt.
- **Show the right status:** add `status:` with the chips that matter for the use case, renamed in
  the user's words (Reviews, Alerts triaged, Notes summarized).

## Not in this platform version

Workspace and assistant layouts, streamed answers, follow-up chat, charts, image input, download
and history. If a request needs one, say so and offer the closest block: a `table` instead of a
chart, a `checklist` the analyst can tick instead of history.
