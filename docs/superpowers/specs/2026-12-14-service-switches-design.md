# AI Defense and Splunk switches on System status

Short design, approved in conversation on 2026-12-14.

## Intent

A lab participant builds and uses their own app. While they review it they want to run it with
and without the add-ons, Cisco AI Defense and Splunk, to see the difference. Today the services
are used whenever the lab set them up and they are healthy; nobody can switch them off.

## Goals

- A switch on the AI Defense tile and on the Splunk tile on System status.
- Default follows health: with no choice made, a service is used while healthy and skipped while
  down, exactly as today. A switch can turn a healthy service off; it cannot force on one that is
  down.
- The choice survives pushes and restarts, with nothing stored in the app.
- Switched off is never silent: tile, answer note, summary line and screen chips say so.

## Non-goals

- A setting in `app.yaml`, a global switch for all users, an operator lock. One person builds and
  uses each lab app, so a per-browser choice is that person's choice.
- The System status Try it panels (asks, load test): they never go through either service.
- API runs (`/api/screens/{name}/run`, used by `make smoke` and the harness): they always get the
  default.

## Approaches considered

1. Switch beside Run on every screen, remembered in the browser. Most direct for a
   with-and-without comparison, but adds controls to every screen.
2. A line in `app.yaml`. Deliberate and versioned, but a push per change.
3. **Picked:** switches on the System status tiles, remembered in the browser. One place, next to
   the tiles that already show whether each service works, and where people review. The cost is
   that a screen does not show the switch, so the answer note and a chip carry the reminder.
   Keeping the choice in app memory instead was rejected: every push restarts the app and would
   reset it silently.

## Design

- **Storage:** one cookie, `baseapp_off`, listing the switched-off services (`aidefense`,
  `splunk`) joined by dots, since a comma would make the cookie quoted. Path `/`, SameSite Lax, one year. No cookie: both on.
- **Switching:** `POST /status/services/{aidefense|splunk}` with `on=0|1`, sent by htmx from the
  tile. It sets the cookie and returns the tiles fragment. Requests without the `HX-Request` header
  are refused, so another site cannot switch AI Defense off with a plain form post.
- **Shown only when it can matter:** the switch appears when the service is set up and not in mock
  mode. Not set up or mock mode: no switch, tiles as today.
- **Runs:** the screen run route reads the cookie. AI Defense off: the run skips it with the
  reason "switched off on System status", so the answer shows *Not checked by AI Defense: switched
  off on System status*, and the run counts as unchecked. Splunk off: no event is sent and none is
  counted as not sent.
- **Tile:** switched off shows grey **Off**, "switched off in this browser", with the switch.
  Otherwise the tile is as today, with the switch on.
- **Summary line:** "Switched off: AI Defense" next to "Not connected: …"; not counted as needing
  attention. The run path hop shows grey with "off".
- **Screen chips:** an "AI Defense off" chip when switched off, so it is visible before a run.

## Left to the builder

Switch markup and styling (a real checkbox or button with an accessible label), cookie parsing,
and test layout, following `status.py`, `partials/tiles.html` and `tests/test_services.py`.
