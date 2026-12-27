# base-app: decisions and file tree

Where the base-app platform and each lab user's repo stand as of 2026-11-26 (branch `final`, created
from tag `phase-2`). The design paper is `base-app-paper.md`; where this file and the paper differ,
this file describes what is built.

## v2 (branch `v2`)

What changed from v1 on `main`, from the design review on 2026-11-26. Where this section and the
rest of this file differ, this section wins.

| Area | v2 |
|---|---|
| Default app | `app/` starts as NetConf Guard, `examples/netconf-guard/app/` with one sample, so the first deploy is a working demo. Building another app clears `app/` first (AGENTS.md rule 3, each brief's step 1). An app with no screens (**Mock App**) opens on the **System status** page. Ten tiles: App, Fast model, Smart model, Knowledge, Air-gapped, Private data, Token cost, Data residency, Under load, Model version. Each has an (i) with its meaning on hover or focus. |
| Live demos | *Ask the fast model* (classify a log line), *Ask the smart model* (why a hospital runs AI on-site) and *10 requests at once* to the fast model. Each shows time, tokens and $0. Mock mode says no model was called and shows no made-up timings. |
| Prompts | Not in the app. Each guided use case has a brief in `catalog/` with its prompts; the lab guide's appendix shows the same prompts. `start.py`, `usecases.yaml`, the start page and its script are removed. |
| Header | No Air-gap capable badge. A **System status** link with a live dot appears once the app has a screen; screen tabs move into the header. |
| Status chips | A row above each screen: `airgap`, `stored`, `runs`, `last`, `model`, `knowledge`, chosen and renamed with `status:` in the screen file, updated after every run. |
| Version | Footer: `<app> v<N> · build <commit> · deployed <time> · base-app <version>`. N is `APP_VERSION`, which the workflow sets to the Gitea Actions run number, else the trailing number of `OPENSHIFT_BUILD_NAME`, which OpenShift sets in Docker-strategy builds (to confirm on the cluster). Platform version 0.2.0. |
| Tokens | The model client reads `usage.total_tokens` (or estimates 4 characters a token) and strips `<think>` blocks. Counters live in memory and reset with each build. |
| Precision | `LLM_FAST_PRECISION` and `LLM_SMART_PRECISION` label the models on tiles and chips. Empty by default, so the page claims a precision only once someone has checked how the model is served. The earlier FP8 and NVFP4 defaults came from the paper's serving plan, not from a server. |
| JSON mode | `LLM_FAST_JSON` and `LLM_SMART_JSON`: `schema` (default, `response_format` `json_schema`), `object` (`json_object`, with the schema added to the prompt) or `prompt` (no `response_format`, schema in the prompt). The other two modes show the model a filled-in example built from the schema, because small models copy a raw schema instead of filling it, and read the outermost `{…}` if the reply has text around it. Measured on 2026-11-26 with the NetConf Guard review: the ai3 Nemotron Super NIM took 10 s in `prompt`, 12 s in `object` and 132 s in `schema` (97 against 9 tokens a second, same answer); the Nano 8B NIM rejected `json_schema`, stalled on `json_object` and answered in `prompt`; the Ray Serve Nemotron Super hung or failed on `json_schema`. The lab uses `object` for smart and `prompt` for fast. Every answer is still checked against the screen's blocks. |
| Answers | `score` takes `higher: worse` or `higher: better` for red, amber and green bands. Table columns named Severity, Risk or Priority show colored chips; Line, Fix, Command and Config line are monospace. |
| Lead network example | `examples/netconf-guard/app/`: NetConf Guard, screen Network Config Review, four sample configs, a 25-rule hardening standard. The starter in `app/` has only the last sample, "Lab switch, basic config" (Telnet and a clear-text enable password); the brief's prompts 1 to 3 each add one of the others, and prompts 4 and 4b show AI Defense blocking a config with a person's email and phone on its way to DeepWiki. Brief: `catalog/netconf-guard.md`. |
| Icons | Nine more Lucide icons vendored: zap, cpu, search, lock, coins, landmark, gauge, sliders-horizontal, info. Platform 0.3.0 adds shield-check and activity. |
| Platform services (0.3.0) | Cisco AI Defense and Splunk Observability, set in the Deployment's environment, never in `app/`. `AIDEFENSE_URL` (API base; `/api/v1/inspect/chat` is added) and `AIDEFENSE_API_KEY`: every screen run sends the prompt to the chat inspection API before the model and the prompt plus answer after it. A block shows *Blocked by AI Defense* with the rules and event ID, and the model is not called (prompt) or the answer is not shown (answer). AI Defense is used only while its health check passes: fail open. Its check is a GET of `AIDEFENSE_URL` (any reply under 500 counts, so it creates no inspection events); results are kept 30 s. A failed health check or a failed prompt inspection marks AI Defense down, the run goes on to the model unchecked and the answer says *Not checked by AI Defense* with the reason. A failed answer inspection says the same on the answer but does not mark it down, so the next prompt is still checked, and the tile shows amber *Prompts only* with the reason until an answer is checked again. Blocks still stop the run. The verdict follows `action`: *Block* blocks, and *Allow* lets the run through even when `is_safe` is false, which is how a rule set to Monitor replies; with any other or no `action`, `is_safe` false blocks. `AIDEFENSE_INSECURE_TLS=1` skips certificate checks for a self-signed service. `SPLUNK_REALM` (such as `us1`; lowercase letters and digits only, anything else counts as not set up) names the Splunk Observability Cloud realm the agentic harness on the lab VM sends its traces, token counts and metrics to. The app only checks that the realm answers, with a GET of `https://ingest.<realm>.observability.splunkcloud.com/healthz` (200 counts; no token, records nothing), and sends it nothing from runs, so it needs no token and a user cannot reach Splunk through the app. Since 0.3.1 it replaces the earlier Splunk HEC event per run (`SPLUNK_HEC_URL`, `SPLUNK_HEC_TOKEN`, `SPLUNK_INDEX`, `SPLUNK_INSECURE_TLS`, now ignored), since lab users have no Splunk Cloud or Enterprise access and the harness already reports to Observability. Two tiles after Knowledge: AI Defense (Not connected, Mock mode, Checking, Waiting, Inspecting with checked, blocked and unchecked counts, Prompts only, Bypassed) and Splunk Observability in Observability (Not connected, Mock mode, Checking, Reachable with the realm and check time, amber Unreachable). Each service's health joins `/api/checks` only when set up. With AI Defense set up, Data residency counts 4 hops, the answer route shows an AI Defense hop and the privacy note names it. Mock mode, and so `make check`, calls neither. The status-page asks and load test are not inspected. |
| Service switches (0.3.0) | When AI Defense is set up and mock mode is off, its tile has a switch, *Use for my runs*, so whoever builds the app can review it with or without AI Defense. Splunk Observability has none: runs send it nothing. The default follows health, as above; the switch only turns a service off. The choice is kept in this browser, in the `baseapp_off` cookie (switchable names joined by dots, since a comma would be quoted; only `aidefense` today, and an old `splunk` value is ignored; Path `/`, SameSite Lax, one year), not on the server, so pods stay stateless and other browsers are not affected; no cookie means on. htmx posts `on=0|1` to `/status/services/aidefense`, which sets or clears the cookie and returns the tiles fragment; a post without the `HX-Request` header gets 403, so a form or script on another site cannot switch a guardrail off, and any other name gets 404. It does not stop another host under the same parent domain, such as another app on the same cluster domain, from setting the cookie itself; the answer note and chip still show the run was not checked. Only screen runs read it: with AI Defense off the run is not inspected and the answer says *Not checked by AI Defense: switched off on System status* (counted as unchecked). API runs ignore the cookie. Switched off, a tile shows grey **Off**, *switched off in this browser*, the run path hop shows *off*, the summary adds *Switched off: …* without counting it as needing attention, the screen gets a grey *AI Defense Off* chip, the privacy note stops naming AI Defense, and the header dot ignores a switched-off service that is down. Health and switch are separate: switched back on, AI Defense when down shows **Bypassed** again. |
| Status page sections (0.3.0) | The twelve tiles sit in four labelled panels, set by `TILE_GROUPS` in `status.py`: App (App, Knowledge), Models (Fast model, Smart model, Model version), Security (AI Defense, App air-gapped, Private data, Data residency), Observability (Splunk Observability, Token cost, Under load). The asks and load test sit under a fifth label, Try it. Panels share a row when their tiles fit at about 210 px each, so App and Models share one on a desktop. Labels share one neutral colour, since red, amber and green mean status on this page. On a phone the tiles go two a row, the icon above the name, and an odd last tile takes the full row. Security's four tiles go four across or two by two (a container query), never three and one. The (i) sits in the tile's top-right corner so names stay on one line. |
| Checked air gap (0.3.0) | The tile is **App air-gapped**, and its meaning says the agentic harness is separate: its tool calls, such as MCP servers, go out through AI Defense. It no longer prints a fixed "0 external calls": `services.locate()` checks the host of every endpoint a run calls (fast and smart models, AI Defense). The Splunk Observability health check is the one call that leaves the site and runs never make it, so it is not counted; with a realm set the metric reads "0 external calls from runs" and the tile meaning and screen chip say the health check leaves the site and sends no data. A host counts as on-site if it is an IP that is not routable on the internet (Python's `is_global` is false: private, loopback, link-local, dCloud's 198.18.0.0/15, the documentation ranges and the shared address space 100.64.0.0/10 that some lab clusters use), is listed in `ONSITE_DOMAINS` (comma-separated domains, set in the Deployment), is a cluster name (no dot, or ending `.svc`, `.cluster.local`, `.local`, `.internal`), or resolves only to private addresses. Otherwise App air-gapped shows amber **Not confirmed** with each host and why. Private data and Data residency do the same for the endpoints that receive what users type, and so does the `airgap` chip on every screen. Mock mode calls nothing, so it checks nothing. |
| Status summary (0.3.0) | One line above the sections, sharing one card with the run path strip under it, part of the tiles fragment so it refreshes with them: amber "N need(s) attention" with the amber tiles' names; grey "Checking…" until the first checks finish; grey "Mock mode" with "The app is running without models, for rehearsals."; otherwise green "Ready to build" with "App and both models are answering.", then "AI Defense is not set up." (or "… and … are not set up.") for services not set up, since 0.3.1, and "Switched off: …" for services switched off on their tile. Each ends with the time of the check in UTC. Built by `summary()` in `status.py`. |
| Status heading (0.3.0) | The status page is what a fresh lab repo shows at `/`, so it opens with an `h1` "System status" and one line from `intro()` in `status.py`: "Describe what you need and the agentic harness builds the app. It runs in <site> on NVIDIA models and dedicated GPUs, with Cisco AI Defense checking prompts and answers and Splunk Observability watching the agentic harness." The harness stays generic, as the copy rule below asks. Since 0.3.1 the line is fixed: it says what the platform is, the same whatever is set up and in mock mode, and follows neither settings nor health; the tiles show whether AI Defense and Splunk Observability are set up and working, so a tile can say Not connected while the line names the service. It never says "every" and claims nothing about the air gap. The site is `SITE_NAME`, default "dCloud lab". |
| Mock mode tiles (0.3.0) | Mock mode calls no model, so tiles whose good news only a model call backs up show grey **Mock mode**, as the model tiles do: App air-gapped (nothing called), Private data and Data residency (nothing sent), Token cost (no tokens used) and Under load (no GPUs used). Set by `MOCK_METRICS` in `status.py`. The screen chips are unchanged. |
| Run path strip (0.3.0) | Under the summary line, part of the tiles fragment: Your browser → Your app → AI Defense → Models (NVIDIA models by the same `all_nvidia()` rule as the heading), each hop's dot taken from its tile (`route()` in `status.py`). The browser is on the user's own machine, so the note speaks only for the hops after it: "Every hop after your browser is inside <site>.", with "Needs attention: …" and in red when a hop is red; in red that a hop is not shown on-site (any of App air-gapped, Private data, Data residency amber); or in mock mode that no hop after the app is called. Stacks without arrows on a phone. |
| Status page links (0.3.0) | Beside the heading: *Try the models ↓* to the Try it section, and *Back to <first screen>* once the app has a screen. The Model version tile no longer repeats the model names from the Fast and Smart tiles: it shows the precisions when set, else "fixed until you change them"; the full IDs stay in its meaning. The ask and load fragments refresh `.tile-groups`: they used to target `.tiles`, which nested a second copy of every section inside App after the first Ask. |
| Product logos (0.3.0) | Tiles for a named product show its logo on a badge in the brand color instead of a line icon: Cisco on AI Defense, Splunk on Splunk Observability, and NVIDIA on Fast model and Smart model only when the model ID starts with `nvidia/`. Generic tiles keep their Lucide icons. The logos come from Simple Icons 16.41.0 (CC0; the marks stay their owners' trademarks), vendored in `static/vendor/logos/` by `scripts/vendor-assets.sh`, kept apart from `icons/` so they are not valid `mark:` values. `main.py` crops each 24 x 24 viewBox to the drawn area so the wordmarks fill the badge. |

Still as v1: review layout only, no streaming or chat, stateless pods, port 8742, `make check`,
`make wait`, `make smoke`. GUIDE.md still walks through Alert Triage and points to NetConf Guard
as the alternative; `base-app-paper.md` and the walkthrough under `docs/walkthrough/` describe v1.

## Decisions

### Locked

These are settled; reopen them only with the lab owner.

| Decision | Detail |
|---|---|
| Lead app | Alert Triage in the review layout, built in three prompts: Build, Ground it, Shape the answer. Event desk stays in the catalog only. |
| Kit scope | The review layout only. Workspace, assistant, streaming and chat stay in phase 3. |
| Generic terms in user-facing copy | Agentic harness (then "the harness"), code repo, Kubernetes cluster, k8s namespace, open-weights model (fast tier / smart tier), OpenAI-compatible API, app URL. Cisco AI Pod and dCloud keep their names. File names, env vars, model IDs, scripts, Make targets and workflow internals keep theirs. |

### Lab shape

| Decision | Detail |
|---|---|
| One platform, one folder per user | Every lab user's repo is the platform plus one `app/` folder. The agentic harness edits only `app/`. |
| Lead use case | Alert Triage (IT security), built in the Review layout in three prompts: Build, Ground it, Shape the answer. |
| Repo name | One repo per lab user, `user-<N>` from the lab user number (`user7` → `user-7`). The lab is single-user sessions: each user has their own repo, k8s namespace, app URL and harness. `start-lab.sh` derives the name today as `team-<N>`; rename it there. |
| Base image build | dCloud automation builds the base image once per lab from `platform/Containerfile` in a clone of `openclaw-lab-starter`, the same clone it seeds every user's repo from, so the image and the seeded `platform/` always match. The lab needs only the starter repo; base-app is where the platform is developed. Lab users never build it. |
| App image | The repo's `Dockerfile` is `FROM ${BASE_IMAGE}` plus `COPY app/` and `APP_COMMIT`. On the cluster the workflow sets `APP_COMMIT` as a BuildConfig env var before each build: binary builds (`--from-dir`) ignore `--build-arg`, which left every build reporting `dev` and `make wait` timing out. |
| Static file links | Templates link static files through `static_url()`, which adds `?v=` and the first 10 hex digits of the static folder's hash. A platform update changes the URL, so a browser that had the old page open can't keep the old stylesheet (seen on the v1 to v2 update: v2 tiles laid out with v1 CSS). |
| Seeding | `scripts/build-lab-repo.sh` writes `dist/lab-repo/` and `scripts/publish-lab-repo.sh` pushes it from a clean `main` to the GitHub repo `kumar-aamit/openclaw-lab-starter`, one commit per base-app commit. `start-lab.sh` commits a clone of that repo (`LAB_STARTER_DIR`) into each user's code repo through the repo server's Contents API. The starter is generated: never commit to it directly. |

### Repo layout

| Decision | Detail |
|---|---|
| The repo root is laid out as a lab user's repo | What you open is what each lab user gets, plus base-app tooling beside it. |
| `platform/baseapp/` is the source | Not a generated copy. The package is `baseapp`, not `platform`, which would shadow the standard library. |
| Seed by explicit list | `SEED` in `build-lab-repo.sh`: GUIDE.md, guide-images, AGENTS.md, Dockerfile, Makefile, lab.env.example, .gitignore, .gitea, app, catalog, examples, skills, platform. |
| Base-app only | .dockerignore, tests, scripts, docs, base-app-paper.md, pyproject.toml, requirements-test.txt. `tests/test_seed.py` fails if a new top-level path is in neither list. |
| `platform/PIN` | A hash of `platform/baseapp`, written only into the seeded copy. `make check` in a lab user's repo fails if `platform/` was edited; in this repo it skips the comparison. |
| Working copy | `/Users/amitkumar/PycharmProjects/hackathon-v2`. The older copy under `Documents/demo-guide/base-app` is stale. Remote `origin` is the public GitHub repo `kumar-aamit/base-app` (`main`, tags `phase-1` and `phase-2`); `final` is pushed too. |

### Stack and runtime

| Decision | Detail |
|---|---|
| Stack | Python 3.12, FastAPI, Jinja2 templates, htmx. No frontend build. |
| Dependencies | Seven pins: fastapi 0.165.0, uvicorn 0.54.0, jinja2 3.1.6, httpx 0.28.1, pyyaml 6.0.4, python-multipart 0.0.34, pypdf 7.1.1. Dev only: watchfiles 1.3.0, pytest 9.2.0. |
| Nothing from the internet | htmx 2.0.11, Atkinson Hyperlegible Next and Mono 5.3.0 and lucide-static 1.79.0 icons are vendored. FastAPI's `/docs` and `/redoc` are off. `make check` rejects external URLs in `app/`. |
| Port and health | Port 8742. `/health` and `/healthz` both answer `{"status": "ok"}`. `/api/version` reports the running commit for `make wait`. |
| Base image | Two stages, ubi9 python-312 into python-312-minimal; runs as any UID in group 0 with a read-only root and `/tmp` as emptyDir. Measured: ready in 247 ms, idle at 35.4 MiB. |
| Pod sizing | Requests 25m CPU / 64Mi, limits 500m / 256Mi, set in the Deployment template. |
| Stateless | No database. Knowledge is indexed in memory at startup. |
| Start page | `/` shows it until `app.yaml` lists a screen; `/start` always does, linked from every footer. Ten use cases from `platform/baseapp/usecases.yaml` (in the base image, since `catalog/` is not in the app image); Alert Triage's three prompts must match its brief word for word. Steps tick from what the app has: a screen, then `knowledge:` and a checklist, then a score and a table. It polls `/api/version` and reloads on a new build. No harness progress and no model call: the app cannot see the harness. |
| Lab user label | `LAB_USER` in the Deployment's environment shows `· user-7` beside the app name; unset, nothing shows. |

### Models

| Decision | Detail |
|---|---|
| Two tiers, both run | Open-weights models behind an OpenAI-compatible API. fast tier: an 8B instruct model. smart tier: a 120B mixture of experts, default ID `nvidia/nemotron-3.5-super`. Set with `LLM_FAST_URL`, `LLM_FAST_MODEL`, `LLM_SMART_URL`, `LLM_SMART_MODEL`, `LLM_API_KEY`. The fast URL is not supplied yet. |
| Use-case apps run on the local model | The guided apps (both examples and the three briefs) use `model: fast`, the Nano 8B NIM served in the lab's own cluster, so every answer shows on-site AI at work. The skill makes fast the default; smart stays available when the user or a brief asks for it. |
| Client | Plain httpx to the OpenAI-compatible `/chat/completions`; no SDK. Temperature 0.2, max 4096 tokens, 120 s timeout. |
| Structured answers | Each screen's answer blocks become a JSON schema sent as `response_format`; the reply is checked against it. |
| Reasoning switch | `reasoning: off` sends `chat_template_kwargs: {enable_thinking: false}`. |
| Mock mode | `LLM_MOCK=1`: no model is called; each example's `mock:` answer is returned, or a placeholder built from the blocks. The placeholder page shows model checks as grey "skipped: mock mode", not green. |

### What a user writes in app/

| Decision | Detail |
|---|---|
| Fixed files | `app.yaml`; `screens/<name>.yaml` and `prompts/<name>.md` for every name in `screens:`. |
| Optional | `knowledge/` (any folder inside `app/` a screen names; absolute paths, `..` and symlinks to anything outside `app/` are rejected), `data/` (convention; required only by `ctx.data` and `ctx.text`), `hooks.py`. |
| app.yaml fields | `name` (1 to 40 characters), `mark` (one letter or a vendored icon), `brand` (hex, at least 4.5:1 against white), `site`, `screens`. |
| Layouts | Only `review` in this platform version. `workspace` and `assistant` are rejected with a message saying so (phase 3). |
| Inputs | text, textarea, select (a list or the first column of a CSV), number, toggle, file (.txt .log .csv .md .json .pdf become text, up to 2 MB). |
| Answer blocks | text, score `{value 0-100, label}`, table (with `columns:`), checklist `{step, source}`. Charts, streaming and chat are phase 3. |
| Examples | Each is a chip in the UI and a test in `make check`. Every screen needs at least one. |
| Prompts | Jinja2 with undefined names as errors. They get every input, every hook value, `site` and `app_name`. |
| Knowledge search | BM25 in pure Python. Markdown splits at headings, and each section is also found by its document's title. The 4 best passages are appended as `[n] file — heading`; checklist sources cite them. |
| Hooks | `prepare(ctx)` returns a dict of new prompt values. Standard library only; `ctx.data()` and `ctx.text()` read only from `app/data/`. |
| Error messages | Name the file, the field and the fix, so a model can act on them. |

### Commands

| Command | What it does |
|---|---|
| `make dev` | Runs the app on port 8742 with live reload of `app/`. With no terminal on stdin it prints why and exits 0 (`DEV_FORCE=1` runs it anyway): agents blocked on it in lab runs 4 and 5, and `make check` already runs every example. |
| `make check` | Under 5 s, no GPU: platform PIN; external URLs; stdlib-only hook imports; app.yaml and every screen, with `knowledge:` confined to `app/`; brand contrast; every screen renders; every example runs end to end against the mock and renders. A mock citation that is not one of the example's `[n]` is a `note` line, not a failure. |
| `make wait` | With `GITEA_INSTANCE_URL` and `GITEA_TOKEN` (the lab VM, which cannot reach the app route): polls the repo's Gitea Actions tasks for the run of `HEAD`, up to 10 minutes, then prints `v<run number>` and the app URL from the repo's `APP_URL` variable or, without one, `APP_URL` in lab.env, and probes it once. Without them: polls `APP_URL/api/version` for the commit. |
| `make smoke` | Probes `/api/version` for 5 s and prints skipped if the app is unreachable; otherwise runs every example of each screen (`SMOKE_FIRST=1`: only the first) and prints timings, each answer's start and score, and `N examples, N ok`. It fails only when the live app did not load (config_error) or a run errors or returns an empty answer; for a live `must be text` or `did not return JSON` error it says to tell the prompt to answer in plain sentences without markdown or backslashes and never change the examples. Everything else is a `note:` line that changes neither the exit code nor the summary: an answer that repeats a personal identifier from its inputs (a value on a date of birth, national ID, IBAN, passport or account number line, or an IBAN-shaped token; the note names the label, never the value, and the ok line then omits the text preview), a text block under 6 words or holding JSON, and steps citing anything but `[n]` or saying nothing beyond one. Smoke reads each example's inputs from the local `app/screens/` (skipping the identifier note when the file is missing, unreadable or its example label differs from the deployed one), so it needs no change to the deployed image. In lab runs agents looped for minutes on the stricter answer-quality failures, so they became advice. |
| `make ship` | `MSG="what changed"`. The loop in one foreground command: `make check` (stops with its output), a commit of `app/` only, `git push` (no prompt, 120 s limit), `make wait` with all its guards and `make smoke`, then a `== ship summary` block with the wait line as printed, the smoke lines and `ship: v<N> live at <url>, N examples, N ok` or `ship: FAILED at <stage>: <first fail line>`; exit 1 on a failure. It prints a line at least every 30 s and masks `GITEA_TOKEN`, `LLM_API_KEY` and URL passwords. In lab runs agents lost most of their time between the four steps: they backgrounded `make wait`, killed `make smoke` early and reported smoke results they never saw. |
| `make restore` | `TO=netconf-guard`, `trade-ticket-1`, `trade-ticket-2` or `trade-ticket-3a`; without `TO` it lists them and changes nothing. Replaces everything in `app/` with the checkpoint in `catalog/` and runs `make ship` with `Restore checkpoint <name>`, so a stuck attendee recovers with one chat line. |

### Trust signals

| Signal | Where |
|---|---|
| Air-gap capable badge | Header of every page. |
| Privacy note | Under the inputs: "What you enter stays in {site}. It goes only to the {tier} model server on-site." |
| Response route | Under every answer: device to app to model, with the browser-measured total and the model time; "Mock answer: no model was called" in mock mode. |
| Footer | "Data stays in {site}", the platform version and the build commit. |

## Open items

- On-cluster acceptance run (phase 1 Task 8). Still to rename in the automation: `team-<N>` to `user-<N>` and `team.env` to `lab.env`. Found on the first manual run (`team-1`): the `project-resources` quota rejects build pods without `resources.limits`, and a BuildConfig without `dockerStrategy.from` looks up the `Dockerfile`'s `FROM base-app:latest` on public registries and fails.
- Done in openclaw-demo `a656f65` (phase 1 Task 7, changed from per-namespace to shared): bootstrap builds `base-app:latest` once per lab in `BASE_APP_NAMESPACE` (default `base-app`) with limits set, only when the tag is missing or `BASE_APP_REBUILD=1`, and grants each user namespace `system:image-puller`. Each user's BuildConfig sets `dockerStrategy.from` to that tag. The Deployment drops the PVC and old app env, sets the `LLM_*` tiers, `LAB_USER` and `SITE_NAME`, and probes `/healthz`. Since `b3150e9` the lab needs only an `openclaw-lab-starter` clone: the base image builds from its `platform/Containerfile` and `start-lab.sh` seeds from it, so the lab machine needs neither base-app nor Python.
- Decide whether the lab-start machine fetches the public GitHub repo or a copy on the lab's code repo server.
- Run the examples against the real models; every screenshot so far is mock mode.
- Phase 3: workspace and assistant layouts, streaming, follow-up chat, charts, image input. Phase 4: the other 26 catalog briefs and harness provisioning.
- A whole-branch code review has not been done.

Done on `final`:

- [x] Confine `knowledge:` to folders inside `app/`: absolute paths, `..` and symlinks out of `app/` fail at load time and in `make check`.
- [x] Add to the skill: quote YAML values that contain `, ? : #`. (`AGENTS.md` has no YAML section, so the rule is only in the skill.)
- [x] Update the paper: the repo's `Dockerfile`, review layout only, Alert Triage in three prompts, generic terms, and unbuilt features marked phase 3 or phase 4.
- [x] Create a git remote: `origin` on GitHub.
- [x] Single-user lab sessions: no "team" for the lab user anywhere. `lab.env` (`LAB_USER`), `build-lab-repo.sh`, `dist/lab-repo/`, repos named `user-<N>`, and the default app name "Your app".
- [x] Start page replaces the placeholder: ten use cases, copy buttons, live step ticks, reload on a new build, `/start` from every footer, `LAB_USER` label. Bundled fonts only.

## File tree

Tracked files on `final`. Vendored assets, plans and screenshots are collapsed (`…`), and so are the
gallery apps and walkthrough steps, which have the same shape as `examples/alert-triage/app/`.
Paths marked **seeded** are what `build-lab-repo.sh` copies into every lab user's repo.

```text
hackathon-v2/
├── .gitea/workflows/build-deploy-openshift.yml   seeded: build and deploy on push
├── app/                                          seeded: THE user's app; starts empty (the System status page)
│   └── app.yaml
├── catalog/                                      seeded: briefs a first prompt can name
│   ├── it-alert-triage.md
│   └── netconf-guard.md
├── docs/                                         base-app only
│   ├── decisions.md                              this file
│   ├── gallery/                                  one app per industry, mock screenshots
│   │   ├── alarm-flood/app/…
│   │   ├── aml-narrator/app/…
│   │   ├── clause-review/app/…
│   │   ├── config-auditor/app/…
│   │   ├── discharge/app/…
│   │   ├── line-assist/app/…
│   │   ├── records-release/app/…
│   │   ├── shrink-analyst/app/…
│   │   ├── *.png
│   │   └── README.md
│   ├── screenshots/…                             phase 1 placeholder screenshots, netconf-guard-v4.png
│   │   └── final/                                alert-triage-final.png, start-page*.png (v1)
│   ├── superpowers/…                             roadmap and phase plans
│   └── walkthrough/alert-triage/                 app/ after each of the three prompts
│       ├── step-1-build/app/…
│       ├── step-2-ground/app/…
│       ├── *.png
│       ├── app-yaml.md
│       └── README.md
├── examples/                                     seeded: finished apps to copy patterns from
│   ├── netconf-guard/app/                        network config review against a hardening standard
│   └── alert-triage/app/                         = step 3 of the walkthrough
│       ├── data/
│       │   ├── assets.csv
│       │   ├── vpn-lockout.log
│       │   └── vpn-spray.log
│       ├── knowledge/
│       │   ├── malware-beacon.md
│       │   ├── password-spray.md
│       │   └── phishing.md
│       ├── prompts/
│       │   └── triage.md
│       ├── screens/
│       │   └── triage.yaml
│       ├── app.yaml
│       └── hooks.py
├── platform/                                     seeded (+ PIN); read-only for users
│   ├── baseapp/                                  the platform source
│   │   ├── static/
│   │   │   ├── css/base.css
│   │   │   ├── js/review.js
│   │   │   └── vendor/…                          htmx, fonts, icons
│   │   ├── templates/
│   │   │   ├── layouts/review.html
│   │   │   ├── partials/
│   │   │   │   ├── answer.html
│   │   │   │   ├── ask.html                      status page: ask a model
│   │   │   │   ├── blocked.html                  a run AI Defense blocked
│   │   │   │   ├── checks.html
│   │   │   │   ├── chips.html                    per-screen status chips
│   │   │   │   ├── input.html
│   │   │   │   ├── load.html                     status page: 10 requests at once
│   │   │   │   ├── run_error.html
│   │   │   │   └── tiles.html                    status page tiles
│   │   │   ├── base.html
│   │   │   └── status.html                       the System status page
│   │   ├── __init__.py
│   │   ├── __main__.py                           python -m baseapp: uvicorn on APP_PORT
│   │   ├── appspec.py                            app.yaml
│   │   ├── blocks.py                             answer blocks: schema, placeholder, checks
│   │   ├── check.py                              make check
│   │   ├── config.py                             settings from the environment
│   │   ├── files.py                              uploads to text
│   │   ├── health.py                             model endpoint checks
│   │   ├── hookrunner.py                         hooks.py and ctx
│   │   ├── identifiers.py                        personal identifiers an answer repeats from its inputs
│   │   ├── knowledge.py                          BM25 search
│   │   ├── lab.py                                Gitea repo and app URL for make wait and make smoke
│   │   ├── llm.py                                model client
│   │   ├── main.py                               routes
│   │   ├── pin.py                                platform/PIN hash
│   │   ├── restore.py                            make restore
│   │   ├── runner.py                             one run: inputs → hooks → search → prompt → AI Defense → model
│   │   ├── services.py                           AI Defense inspection and the endpoint check
│   │   ├── screens.py                            screen files
│   │   ├── ship.py                               make ship
│   │   ├── smoke.py                              make smoke
│   │   ├── status.py                             System status page: tiles, ask, load test
│   │   └── wait.py                               make wait
│   ├── Containerfile                             the base image: podman build -f platform/Containerfile .
│   ├── requirements-dev.txt
│   └── requirements.txt
├── scripts/                                      base-app only
│   ├── build-lab-repo.sh                         writes dist/lab-repo/
│   ├── publish-lab-repo.sh                       pushes dist/lab-repo/ to openclaw-lab-starter
│   ├── vendor-assets.sh                          refreshes platform/baseapp/static/vendor/
│   └── verify-image.sh                           restricted-pod run: ready < 1 s, idle < 64 MiB
├── skills/                                       seeded: the harness skill
│   └── base-app/SKILL.md
├── tests/                                        base-app only; 111 tests
│   ├── test_appspec.py
│   ├── test_check_smoke.py
│   ├── test_config.py
│   ├── test_health.py
│   ├── test_knowledge_files_hooks.py
│   ├── test_llm_runner.py
│   ├── test_main.py
│   ├── test_review_web.py
│   ├── test_screens.py
│   ├── test_seed.py
│   ├── test_status.py
│   ├── test_wait.py
│   └── test_walkthrough.py
├── .dockerignore                                 base-app only
├── .gitignore                                    seeded
├── AGENTS.md                                     seeded: the 10 rules the harness follows
├── GUIDE.md                                      seeded: the lab user's step-by-step guide
├── guide-images/                                 seeded: the step screenshots GUIDE.md shows
├── base-app-paper.md                             base-app only: the design paper
├── Dockerfile                                    seeded: the app image
├── Makefile                                      seeded: dev, check, wait, smoke
├── pyproject.toml                                base-app only: pytest settings
├── requirements-test.txt                         base-app only
└── lab.env.example                               seeded
```
