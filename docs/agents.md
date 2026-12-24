# How the agents work together

The agents never call each other. They share one folder per project, `sessions/<id>/workspace/project/`, and each reads the files that the others wrote. The server runs them, checks what they wrote, and marks work as out of date when its inputs change.

```
Requirements agent ──▶ requirements.json, epics.md, user-stories.md, technical-stories.md, test-plan.md
        │ approve
        ├──▶ Canvas agent ──▶ prototype/screen-plan.md
        │          ▼
        ├──▶ Prototype agent ──▶ prototype/screens.md, prototype/site/
        │          │ (optional, and better done first)
        ├──▶ API agent ──▶ api/experience.openapi.json, api/systems/*.openapi.json, api/apis.json, api/api-requests.md
        │          │ approve
        ├──────────┴──▶ Production agent ──▶ build/ (code, tests, SECURITY.md, build-report.json)
        │
        │          └──▶ Deploy agent ──▶ deploy/ (Dockerfile, deploy.json), then the app runs it on Docker, Azure or AWS
        │
        └──▶ Sprint agent ──▶ sprints/plan.json, then the app makes sprint-plan.md, velocity.md and sprint reports

After the requirements, sprint and production agents, the app sends the changes to the project's board: Azure DevOps, GitLab or Jira.
The sprint agent can read the board, read-only, through Microsoft's Azure DevOps MCP server or Atlassian's Rovo MCP server for Jira. GitLab's MCP server needs a browser sign-in, so the app talks to GitLab's REST API itself.
The clickable HTML package needs no agent: the app bundles the production frontend itself.
```

| Agent | Instructions | Checks by the server |
|---|---|---|
| Requirements | `extensions/intake-interview`, `extensions/intake-outputs` | `server/requirements.py` |
| Prototype | `agents/prototype.md` | Types, build, and every must-have functional requirement named in `screens.md` |
| API | `agents/api.md` | `server/contracts.py` |
| Production | `agents/build.md` | Every test in scope is in the report, and its file exists |
| Deploy | `agents/deploy.md` | `server/deploy.py`: the files exist, then a real `docker build` |
| Sprint | `agents/sprint.md` | `server/board.py`: each item planned once, and dependencies in order |

If a check fails, the agent is sent back to fix it, up to twice. To change how an agent works, edit its file in `agents/`. The change applies to the next run.

## Canvas agent and prototype agent

The Canvas agent is a separate program, `canvas-agent.cjs`. It uses no AI and gives the same result for the same requirements. When it is installed, each prototype run starts with it:

1. The app runs it on a copy of `requirements.json` in a temporary folder. It gives every user story a screen ID, such as `SCR-US-1`, with its requirements, tests and open questions.
2. The app takes out the lines about the Canvas agent's own pages, and saves the rest as `prototype/screen-plan.md`.
3. The prototype agent designs the screens, and describes them in `prototype/screen-notes.json`.
4. The app checks that every planned screen is in the prototype, then writes `prototype/screens.md` from the plan and the notes.

If the Canvas agent is missing or fails, the prototype agent writes `screens.md` itself. A failure shows in the step's activity. `server/screens.py` has the code.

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
