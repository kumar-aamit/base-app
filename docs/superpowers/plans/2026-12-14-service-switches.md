# AI Defense and Splunk Switches Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the lab participant switch AI Defense and Splunk off and on for their own screen runs from the System status tiles, remembered in their browser.

**Architecture:** A cookie lists the switched-off services. `status.py` takes that set and renders the tiles, summary, run path and chips from it; `main.py` sets the cookie from an htmx POST on the tile and passes the set into screen runs, where AI Defense is skipped with a reason and the Splunk event is not scheduled.

**Tech Stack:** Python 3.12, FastAPI, Jinja2, htmx, pytest with `TestClient` and the `Lab` fake in `tests/test_services.py`.

**Spec:** `docs/superpowers/specs/2026-12-14-service-switches-design.md`

## Global Constraints

- Standard library and existing dependencies only; no network calls or external URLs in code or HTML.
- Cookie name `baseapp_off`; value a comma-separated list of `aidefense` and/or `splunk`; `Path=/`, `SameSite=Lax`, `Max-Age=31536000`.
- Exact copy: tile status `Off`, tile metric `switched off in this browser`, skip reason `switched off on System status`, summary fragment `Switched off: <names>`, chip label `AI Defense`, chip value `Off`.
- Switch shown only when the service is configured and not mock mode.
- API runs (`/api/screens/{name}/run`) and the System status asks and load test ignore the cookie.
- `make check` and the full pytest suite pass before every commit.

## Review Focus

- A cookie with unknown names, spaces or an empty value: ignored parts are dropped and the service stays on. Test in Task 1 (`switched_off`).
- Switched off while the service is also unhealthy: the tile shows `Off` (the choice), not `Bypassed`; switched back on, it shows `Bypassed` again. Test in Task 1.
- A switch POST without `HX-Request`, or for a name other than `aidefense`/`splunk`: 403 and 404, cookie unchanged. Test in Task 2.
- A blocked or failed run with Splunk off: still no event sent and nothing counted as not sent. Test in Task 2.
- A browser that calls the API with the cookie: the API run still uses AI Defense. Test in Task 2.

---

### Task 1: Switch state in tiles, summary, run path and chips

**Files:**
- Modify: `platform/baseapp/status.py` (`Tile`, `_aidefense_tile`, `_splunk_tile`, `tiles`, `summary`, `chips`; new `switched_off`, `OFF_COOKIE`, `SWITCHABLE`, `OFF_REASON`)
- Test: `tests/test_status.py`

**Interfaces:**
- Produces:
  - `OFF_COOKIE = "baseapp_off"`, `SWITCHABLE = ("aidefense", "splunk")`, `OFF_REASON = "switched off on System status"`
  - `switched_off(cookie: str | None) -> frozenset[str]`: names from `SWITCHABLE` found in the comma list, stripped.
  - `Tile.switch: str = ""`: `"on"`, `"off"` or `""` (no switch).
  - `tiles(..., endpoints=(), off: frozenset[str] = frozenset()) -> list[Tile]`
  - `chips(..., endpoints=(), off: frozenset[str] = frozenset()) -> list[Chip]`
  - `summary(all_tiles, mock)` unchanged signature; reads tiles with status `Off`.

- [ ] **Step 1: Write the failing tests** in `tests/test_status.py`

```python
def test_switched_off_reads_only_known_services():
    from baseapp.status import switched_off
    assert switched_off(None) == frozenset()
    assert switched_off("") == frozenset()
    assert switched_off(" aidefense , bogus,splunk,") == {"aidefense", "splunk"}

def test_a_switched_off_service_tile_says_off_and_keeps_its_switch():
    # AI Defense and Splunk configured, not mock; checks ok and failing
    t = {x.id: x for x in tiles(s, "lab", Stats(), {}, {"AI Defense": ok, "Splunk": ok}, off=frozenset({"aidefense"}))}
    assert (t["aidefense"].status, t["aidefense"].metric, t["aidefense"].state, t["aidefense"].switch) == \
        ("Off", "switched off in this browser", "skip", "off")
    assert t["splunk"].switch == "on" and t["splunk"].status == "Streaming"
    down = {x.id: x for x in tiles(s, "lab", Stats(), {}, {"AI Defense": failing}, off=frozenset({"aidefense"}))}
    assert down["aidefense"].status == "Off"
    assert {x.id: x for x in tiles(s, "lab", Stats(), {}, {"AI Defense": failing})}["aidefense"].status == "Bypassed"

def test_no_switch_when_not_set_up_or_in_mock_mode():
    # unconfigured settings, and configured settings with LLM_MOCK=1: aidefense and splunk tiles have switch == ""

def test_summary_names_switched_off_services_without_asking_for_attention():
    # all models ok, AI Defense off: summary state "ok", title "Ready to build",
    # detail contains "Switched off: AI Defense"

def test_chip_shows_ai_defense_off_only_when_switched_off():
    # chips(..., off=frozenset({"aidefense"})) ends with Chip kind "aidefense", label "AI Defense", value "Off", state "skip";
    # without off, or with AI Defense not configured, no chip of kind "aidefense"
```

Build `s` with `Settings.from_env` (models, `AIDEFENSE_URL`/`AIDEFENSE_API_KEY`, `SPLUNK_HEC_URL`/`SPLUNK_HEC_TOKEN`), `ok = CheckResult(name, True, "reachable", 1)`, `failing = CheckResult(name, False, "HTTP 503", None)`.

- [ ] **Step 2: Run to verify they fail**

Run: `PYTHONPATH=platform .venv/bin/python -m pytest tests/test_status.py -q -k "switched_off or switch or chip_shows"`
Expected: FAIL (`switched_off` not defined, `off` unexpected keyword).

- [ ] **Step 3: Implement in `platform/baseapp/status.py`**

`_aidefense_tile` and `_splunk_tile` gain `off: bool`. After the not-set-up and mock returns, return `tile("Off", "switched off in this browser", state="skip", switch="off")` when `off`; every other configured, non-mock return gets `switch="on"`. The meanings gain one sentence: you can switch it off for your own runs here. `summary` adds `" Switched off: …"` from tiles whose status is `Off`, after the "Not connected" part. `chips` appends the AI Defense chip, meaning `"AI Defense is switched off on System status, so your runs are not checked. Switch it on there."`, when `"aidefense" in off` and AI Defense is configured and not mock. The run path needs no change: the hop already takes `off` and grey from the tile.

- [ ] **Step 4: Run to verify they pass, then the full suite and `make check`**

Run: `PYTHONPATH=platform .venv/bin/python -m pytest -q && make check`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add platform/baseapp/status.py tests/test_status.py
git commit -m "status: switch state for AI Defense and Splunk tiles, summary and chips"
```

### Task 2: Cookie, switch route, runs, tile markup and docs

**Files:**
- Modify: `platform/baseapp/main.py` (status pages, `screen_chips`, `run_recorded`, `screen_run`; new route)
- Modify: `platform/baseapp/templates/partials/tiles.html`, `platform/baseapp/static/css/base.css`
- Modify: `docs/decisions.md` (new row after Platform services), `GUIDE.md` (step 3 paragraph on AI Defense and Splunk)
- Test: `tests/test_services.py`

**Interfaces:**
- Consumes: `switched_off`, `OFF_COOKIE`, `SWITCHABLE`, `OFF_REASON`, `tiles(..., off=)`, `chips(..., off=)`, `Tile.switch` from Task 1.
- Produces: `POST /status/services/{name}` with form field `on` (`"1"` or `"0"`); `run_recorded(screen, inputs, example, background, off: frozenset[str] = frozenset())`.

- [ ] **Step 1: Write the failing tests** in `tests/test_services.py`

```python
def switch(c, name, on):
    return c.post(f"/status/services/{name}", data={"on": "1" if on else "0"}, headers={"hx-request": "1"})

def test_switching_ai_defense_off_skips_it_and_says_why():
    lab = Lab(); app, c = make(lab, **AID)
    r = switch(c, "aidefense", False)
    assert r.status_code == 200 and "baseapp_off=aidefense" in r.headers["set-cookie"]
    assert "Off" in tile(text(r), "AI Defense")
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert lab.inspections() == [] and "Not checked by AI Defense: switched off on System status" in frag
    assert "AI Defense" in text(c.get("/s/review")).split('id="status-chips"')[1].split("</div>")[0]
    switch(c, "aidefense", True)
    c.post("/s/review/run", data={"example": "0"})
    assert len(lab.inspections()) == 2

def test_api_runs_ignore_the_switch():
    lab = Lab(); app, c = make(lab, **AID)
    switch(c, "aidefense", False)
    assert c.post("/api/screens/review/run", json={"example": 0}).json()["aidefense_checks"] == 2

def test_splunk_off_sends_and_counts_nothing_even_for_blocked_runs():
    lab = Lab(inspect=(BLOCK,)); app, c = make(lab, **AID, **SPLUNK)
    switch(c, "splunk", False)
    c.post("/s/review/run", data={"example": "0"})
    assert [r for r in lab.to("splunk.lab") if r.url.path.endswith("/event")] == []
    s = app.state.stats
    assert (s.events_sent, s.events_failed, s.events_skipped) == (0, 0, 0)

def test_switch_route_refuses_plain_posts_and_unknown_services():
    app, c = make(Lab(), **AID)
    assert c.post("/status/services/aidefense", data={"on": "0"}).status_code == 403
    assert switch(c, "models", False).status_code == 404
    assert "baseapp_off" not in c.cookies
```

Use the existing `BLOCK` reply constant if present in the file; otherwise add one beside `SAFE` with `is_safe: False`.

- [ ] **Step 2: Run to verify they fail**

Run: `PYTHONPATH=platform .venv/bin/python -m pytest tests/test_services.py -q -k "switch or splunk_off or ignore_the_switch"`
Expected: FAIL (404 on `/status/services/...`).

- [ ] **Step 3: Implement**

- `main.py`: read `off = switched_off(request.cookies.get(OFF_COOKIE))` in `status_page`, `status_tiles`, `screen_page` and `screen_run`; pass it to `tiles`, `chips` (through `screen_chips(screen, off)`) and `run_recorded`. In `run_recorded`, `"aidefense" in off` sets `skip = OFF_REASON` before the health check (no health check then); `"splunk" in off` means the `finally` block does not schedule `send_event`. `api_run` passes nothing.
- New `POST /status/services/{name}`: 404 unless `name in SWITCHABLE`; 403 unless the `hx-request` header is present. Compute the new set from the current cookie and `on`, render `partials/tiles.html` with it, and set the cookie (delete it when the set is empty) with the attributes in Global Constraints.
- `tiles.html`: when `t.switch`, a button in the tile foot with `role="switch"`, `aria-checked`, `aria-label="{{ t.name }} for your runs"`, `hx-post="/status/services/{{ t.id }}"`, `hx-vals` with the opposite `on`, `hx-target=".tile-groups"`, `hx-swap="innerHTML"`. Style it in `base.css` as a small track and knob using the existing color variables.
- `docs/decisions.md`: a "Service switches (0.3.0)" row stating the cookie, the route and its 403/404, the copy above, and that API runs and the Try it panels ignore it. `GUIDE.md` step 3: one sentence that the AI Defense and Splunk tiles have a switch for your own runs.

- [ ] **Step 4: Run the full suite and `make check`, then look at it**

Run: `PYTHONPATH=platform .venv/bin/python -m pytest -q && make check`
Expected: all pass. Then start the local demo with fake services and check in a browser that flipping each switch changes the tile at once, the next screen run's answer shows the note, and the screen chip appears.

- [ ] **Step 5: Commit**

```bash
git add platform/baseapp/main.py platform/baseapp/templates/partials/tiles.html platform/baseapp/static/css/base.css \
        docs/decisions.md GUIDE.md tests/test_services.py docs/superpowers
git commit -m "status: switch AI Defense and Splunk off and on per browser"
```
