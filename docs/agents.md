# How the agents work together

The agents never call each other. They share one folder per project, `sessions/<id>/workspace/project/`, and each reads the files that the others wrote. The server runs them, checks what they wrote, and marks work as out of date when its inputs change.

```
Requirements agent ──▶ requirements.json, epics.md, user-stories.md, technical-stories.md, test-plan.md
        │ approve
        ├──▶ Prototype agent ──▶ prototype/screens.md, prototype/site/
        │          │ (optional, and better done first)
        ├──▶ API agent ──▶ api/experience.openapi.json, api/systems/*.openapi.json, api/apis.json, api/api-requests.md
        │          │ approve
        ├──────────┴──▶ Production agent ──▶ build/ (code, tests, SECURITY.md, build-report.json)
        │
        └──▶ Sprint agent ──▶ sprints/plan.json, then the app makes sprint-plan.md, velocity.md and sprint reports
```

| Agent | Instructions | Checks by the server |
|---|---|---|
| Requirements | `extensions/intake-interview`, `extensions/intake-outputs` | `server/requirements.py` |
| Prototype | `agents/prototype.md` | Types, build, and every must-have functional requirement named in `screens.md` |
| API | `agents/api.md` | `server/contracts.py` |
| Production | `agents/build.md` | Every test in scope is in the report, and its file exists |
| Sprint | `agents/sprint.md` | `server/board.py`: each item planned once, and dependencies in order |

If a check fails, the agent is sent back to fix it, up to twice. To change how an agent works, edit its file in `agents/`. The change applies to the next run.

## API layers

The frontend calls only the **experience API (EAPI)**. The backend behind it calls the **system APIs (SAPI)**, which other departments own. There is no process API layer. `x-calls` in the experience contract shows which system operations each one needs.

## Replacing the prototype agent with another UI agent

Set `INTAKE_PROTOTYPE_COMMAND` to a command and restart the app. The app runs it in the project folder whenever someone presses **Make the prototype**. Its exit code must be 0.

**It reads** `requirements.json`, schema `speckit-intake/requirements@2`:

| Key | What it holds |
|---|---|
| `epics[]` | `id`, `name`, `summary`, `business_value`, `priority` |
| `requirements[]` | `id`, `type` (`functional`, `non-functional`, …), `category`, `statement`, `priority` (`must`, `should`, `could`), `status` (`decided`, `assumption`, `open`), `source`, `acceptance[]` |
| `user_stories[]` | `id`, `epic`, `as_a`, `i_want`, `so_that`, `acceptance_criteria[]`, `requirements[]` |
| `open_questions[]` | `id`, `question`, `blocks[]` |

**It writes:**
- `prototype/screens.md`. One `## S-1: <name>` section per screen: who uses it, the story and requirement IDs it shows, the data it shows, what the person can do, and the next screen. Then `## Not shown`, with each functional requirement that has no screen and why. Every must-have functional requirement ID must appear in this file.
- `prototype/site/index.html`, with its scripts, styles and images next to it in the same folder. The API and production agents read `screens.md`, not the site.

**The site runs locked down:** no network requests, cookies or `localStorage`, no inline scripts, and no scripts from other sites. Use ordinary scripts (`<script src="app.js">`), not modules.

Keep IDs the same between runs, because later agents refer to them.
