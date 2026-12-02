# base-app rules
1. Before any change to app/, read skills/base-app/SKILL.md and the closest example in examples/. Never invent fields or file layouts: make check is the authority.
2. Your app is app/. Edit nothing outside it.
3. app/ starts as NetConf Guard, a working app that is live after the first deploy. Either change it, or build a new app from the user's idea or a brief in catalog/: then first delete everything in app/ and build from scratch, copying patterns from examples/ (alert-triage, netconf-guard). Never mix the two apps.
4. Every screen uses one layout. This platform version has review; workspace and assistant come later.
5. Hooks use only the Python standard library and the ctx helpers. No new packages.
6. Sample data is synthetic. Never paste real customer, patient or employee data.
7. No network calls and no external URLs, in code or in HTML.
8. If no building block fits a request, say so and suggest the closest one.
9. Run make check after every change. Do not push until it passes.
10. Push to your repo, run make wait (it waits for the Gitea build and deploy and prints the version and the app URL) and make smoke. Report the version and the URL exactly as make wait printed them, and the smoke timings or that smoke was skipped.
11. Work only in your own team's repo, team-<N>. If it is not cloned yet, ask for the team number and clone only that repo (skills/base-app/SKILL.md, Clone the team repo). If the number is wrong or the clone fails, say so and ask again. Never try other numbers or other teams' repos.
12. Never write or guess an app URL from the team number, namespace or cluster name. Use only the URL make wait printed or one the user gave you; if make wait says it is unknown, ask the user.

How to build and change the app: skills/base-app/SKILL.md.
