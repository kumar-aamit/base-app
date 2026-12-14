# Splunk Observability health instead of Splunk HEC events

## Intent

Lab users never get Splunk Cloud access, but they do use Splunk Observability Cloud (O11y): the agentic
harness on the Alma VM already sends its traces, token counts and metrics there through the
`otelcol-openclaw` collector (realm `us1`, O11y ingest token). Keep one Splunk stack and keep it simple:
the System status page shows whether O11y is reachable, so a user can trust it before reviewing their
build's tokens and metrics there. The app's own runs send nothing to Splunk.

## Goals

- One Splunk stack for the lab: O11y, the one the harness already uses.
- A **Splunk Observability** tile that says whether O11y's ingest endpoint for the lab's realm answers.
- Remove Splunk HEC event sending and everything that only existed for it.

## Non-goals

- Checking that this lab's harness data is arriving (needs an O11y API token per app; not chosen).
- Sending app runs, metrics or traces to O11y.
- Links to O11y from the page (no external URLs in HTML).

## Approaches

- **O11y is reachable** (chosen): `GET https://ingest.<realm>.observability.splunkcloud.com/healthz`,
  healthy on 200. Needs only the realm; no token in the apps. Cannot tell whether this lab's data arrives.
- **This lab's data is arriving**: query O11y for recent metrics from the lab VM. End to end, but every
  app needs an O11y API token with read access and more code. Not chosen: more setup for a status tile.
- **Keep HEC alongside O11y**: two Splunk stacks; users have no Splunk Cloud access. Not chosen.

## Design

- **Setting:** `SPLUNK_REALM` (for example `us1`), the same name the harness setup uses. Lowercase
  letters and digits only; anything else counts as not set up. Replaces `SPLUNK_HEC_URL`,
  `SPLUNK_HEC_TOKEN`, `SPLUNK_INDEX` and `SPLUNK_INSECURE_TLS`.
- **Health check:** the URL above, healthy on 200, cached like the other service checks (30 s). It joins
  `/api/checks` only when set up. Mock mode calls nothing.
- **Tile** (Observability section, Splunk logo), id `o11y`, name **Splunk Observability**:
  Not connected (no realm), Mock mode, Checking, **Reachable** (`us1 · <ms> ms`), amber **Unreachable**
  (the error). Meaning: the agentic harness sends its traces, token counts and metrics from the lab VM to
  Splunk Observability Cloud, realm us1; this checks from the cluster that O11y answers, so you can review
  your build there; nothing from your app's runs is sent.
- **Air gap:** the check carries no app data, so it is not one of the endpoints the air-gap, Private data
  and Data residency tiles judge.
- **Run path:** the Splunk hop goes; a run ends at the models.
- **Switches:** only AI Defense has one. A `splunk` value left in the `baseapp_off` cookie is ignored.
- **Intro:** names "Splunk Observability watching the agentic harness" instead of "Splunk recording run
  timings", only when the realm is set.
- **Removed:** the per-run HEC event, its background task, the events sent / not sent counts, the
  Splunk switch and its tests.
- **openclaw-demo:** `lab-services.env(.example)`, `start-lab.sh`, `team.env.example`, the Deployment
  template, the render and bootstrap scripts and READMEs swap the HEC settings and the
  `splunk-hec-token` Secret key for `SPLUNK_REALM`.
- **Docs:** `docs/decisions.md` (Platform services, Service switches, Status summary rows), `GUIDE.md`,
  `lab.env.example`.

## Left to the builder

Exact tile copy within the meaning above, test names, and the order of removals.
