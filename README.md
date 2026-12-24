# Spec Kit intake

A web app that takes a project from an idea to a sprint board. Each step is done by its own agent, run through Claude Code, so the person never touches a terminal. The requirements step uses GitHub's open-source [Spec Kit](https://github.com/github/spec-kit).

| Step | What you get | For |
|---|---|---|
| **Overview** | Epics such as Login or Payment, with progress and open questions | Management |
| **Requirements** | User stories by epic, functional and non-functional requirements, a test plan, and issues | Business users, developers |
| **Prototype** | Clickable screens made with SIT Canvas | Everyone |
| **APIs** | API contracts in Swagger UI, and a request document for each department | Developers, system owners |
| **Production code** | Code and tests for one epic, with the technology you choose | Developers |
| **Sprints** | Sprint plan, kanban board, burndown, velocity and sprint reports | The delivery team |

A person approves the requirements, and then the API contracts, before the steps that depend on them can start. If the requirements change, later work is marked out of date. [docs/agents.md](docs/agents.md) explains how the agents share files, and how to plug in another UI agent.

There are two ways to gather requirements:
- **Detailed interview** (the default, for accurate user stories). Claude works through a checklist and asks as many questions as the feature needs. Each question may show a recommended option, but nothing is chosen in advance. **I don't know yet** keeps a question open, so nothing is guessed.
- **Quick draft** (switch on **Follow all recommended options** before starting). Claude answers its own questions and the intake runs without stopping. Expect more guesses, marked as assumptions.

## Run it

```powershell
cd C:\Work\speckit-intake\speckit-intake
.\setup.ps1     # once, and after any change to ui/
.\start.ps1     # opens http://127.0.0.1:8765
```

If Windows says that running scripts is disabled, use `.\start.cmd` instead. It changes no settings.

The first time, the app asks you to create an account. That person is the administrator, and adds other people from the account menu. Projects made before there were accounts belong to the administrator.

Needs:
- Python 3.11+ (standard library only).
- Node 18+, to build the interface and prototypes.
- About 500 MB of disk for whisper.cpp and its speech model, which `setup.ps1` downloads to `engine/whisper`.
- Claude Code, signed in.
- The Spec Kit CLI (`specify`), only if `engine/template` is missing. Set `SPECIFY_BIN` to its path.
- The SIT Canvas repo at `C:\Work\SIT-Canvas`; set `SIT_CANVAS` to use another. The UI is built from SIT Canvas's own React source, esbuild and React, so this app installs no npm packages.

Optional settings:
- `CLAUDE_BIN`: the Claude Code executable.
- `INTAKE_MODEL`: the model to use. `start.ps1` defaults to `claude-sonnet-5-5`; set `claude-opus-5-5` for the most thorough drafts.
- `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN`: send the agents' requests through an AI gateway, such as SIT's LiteLLM gateway, instead of your own Claude sign-in. Set `INTAKE_MODEL` to the gateway's name for the model. Claude Code reads these itself. Not tested here, because it needs a key from the gateway's administrator.
- `INTAKE_PORT`: the port to serve on (default 8765).
- `INTAKE_WHISPER_LANG`: the language people dictate in (default `en`; `auto` detects it).
- `INTAKE_WHISPER_MODEL`: the path of another whisper.cpp model file.
- `INTAKE_TURN_TIMEOUT`: how long one requirements step may run, in seconds (default 1200).
- `INTAKE_MAX_RUNS`: how many agents may run at once (default 3). Others wait.
- `INTAKE_HOME`: where projects and accounts are kept (default: this folder).
- `INTAKE_PROTOTYPE_COMMAND`: another UI agent to run instead of ours. See `docs/agents.md`.
- `INTAKE_CANVAS_AGENT`: the path of the Canvas agent, which plans the screens (default `C:\Work\canvas-agent\canvas-agent.cjs`). It is not in this repository. Without it, the prototype agent plans them itself.
- `INTAKE_PUBLIC_URL`: the HTTPS address people use, when the app runs behind a web server.
- `INTAKE_BUILD_RUNS_TESTS`: `1` lets the production agent run commands, so it can run the tests. On by default on your own computer, and off when other computers can reach the app.

A headless check, with the server running:
- `python scripts/e2e.py --empty-only`: the "no requirements" checks. Free.
- `python scripts/e2e.py`: a full intake from a sample brief, accepting every recommended option. It writes a report to `findings/`.
- `python scripts/e2e.py --agents`: the same, then every other agent.

These need `INTAKE_USER` and `INTAKE_PASSWORD`. Without a server, `python -m unittest discover tests` checks the sums, the rules and the access control for free.

## How it works

```
Browser (React + SIT Canvas)  ──HTTP──▶  server/app.py (stdlib)  ──▶  claude -p / --resume  (per session)
                                                │                         │
                                     sessions/<id>/workspace  ◀── a copy of engine/template (a Spec Kit project)
                                       input-docs/   (uploads; .docx also gets a .docx.md text copy)
                                       specs/001-…/spec.md
                                       specs/001-…/intake/{requirements.md, requirements.json, user-stories.md, technical-stories.md}
```

Gathering requirements takes three steps, all in one Claude Code conversation. Each later agent has its own conversation.

**Detailed interview:**

1. **Interview:** `/speckit-intake-interview-run`, from the local extension in `extensions/intake-interview`. It asks one question at a time, up to 60. The first time Claude wants to finish, the server sends it back through the checklist to look for gaps. To change what is asked, edit the checklist there and reinstall it (see below).
2. **Write the spec:** `/speckit-specify`, using the person's answers.
3. **Outputs:** `/speckit-intake-outputs-generate`.

The server, not Claude, saves every question and answer in the person's own words to `clarifications.md`, numbered C-1, C-2 and so on. Requirements name the answer they come from.

**Quick draft:**

1. **Draft:** `/speckit-specify <description>`. The uploaded documents are listed in the prompt.
2. **Clarify:** `/speckit-clarify`. Spec Kit asks up to five questions, one at a time. Each has a recommended option and its reasoning.
3. **Outputs:** `/speckit-intake-outputs-generate`, from the local extension in `extensions/intake-outputs`.

A short system prompt (`UI_DRIVER` in `server/app.py`) makes Claude end each question with a JSON block: the question, options, recommended option and reason. The UI uses that block to draw the buttons. If the block is missing, the server falls back to Spec Kit's own Markdown format: `**Recommended:** Option A`, then a table of options.

## The requirements files

| File | For | What is in it |
|---|---|---|
| `requirements.json` | Software | Schema `speckit-intake/requirements@2`. It holds actors, epics, requirements (ID, type, priority, status, source, acceptance), user stories, technical stories, the test plan, assumptions, open questions and decisions. The other files are written from it. |
| `requirements.md` | Software first | YAML front matter. Then one `## <ID>` section per requirement, with the same keys in the same order. Then the full JSON embedded. A parser can rely on the layout. |
| `epics.md` | Management | Each feature, why it matters, its priority and its user stories. Made by code. |
| `user-stories.md` | Business users | "As a …, I want …, so that …" stories with acceptance criteria, in plain English. The UI shows them by epic. Open a story to see how you will know it works. |
| `technical-stories.md` | The delivery team | Work items by area (frontend, backend, data and so on), with tasks, "done when", dependencies and estimates. Each traces back to user stories and requirement IDs. Technology choices are marked as proposals. |
| `test-plan.md` | Developers and testers | Test-driven development: at least one test per acceptance criterion, with test data, written before any code. Made by code. |

The server checks `requirements.json` after every run:
- Does it parse?
- Does every reference point to an ID that exists?
- Is every user story in one epic, with acceptance criteria and at least one technical story?
- Does every acceptance criterion have a test?
- Does every requirement name a real source, or is it marked as an assumption?
- Is every answer the person gave used somewhere? Is anything marked decided that they left open?

The results page shows the outcome.

## Run it in Azure

`cloud/` puts the app on Azure Container Apps, so people can use it without anyone's computer being on.

```powershell
az login
node ui\build.mjs            # the UI must be built first
.\cloud\deploy.ps1 -Subscription "<subscription>" -ResourceGroup <group>   # the first time: makes everything
.\cloud\deploy.ps1           # later: rolls out the new code
```

The resource group must exist, and you need Contributor on it. The app goes in Southeast Asia unless you give `-Location`. It makes:
- **a container registry (Basic).** The image is built in Azure, so Docker is not needed;
- **a storage account with one file share.** Projects and accounts are kept there, so no database is needed;
- **Claude, through Azure AI Foundry** (in East US 2, because Southeast Asia does not offer it): Sonnet for the agents and Haiku for small tasks, billed to the subscription. No Anthropic account is needed. To use an Anthropic API key instead, run `.\cloud\set-key.ps1`;
- **a Container Apps environment and the app.** 1 vCPU, 2 GiB, HTTPS. It scales to zero after an hour with no visits and runs at most one copy, because running agents are kept in memory. The first visit after that waits about half a minute while it starts.

The names are kept in `data/cloud.json`, which is not in git. Secrets (the registry password, the key that encrypts people's DevOps tokens, the Foundry key) are kept only as Azure secrets.

**First sign-in:** the first account needs the setup code from the app's log: `az containerapp logs show -n software-factory -g <group> --tail 50`. Then add the other people on the Accounts page.

**How files are kept:** the app works on the container's own disk, which is fast and allows what npm needs. Every minute, and when the container stops, `server/mirror.py` copies the files to the share. It copies them back when the container starts. Installed packages (`node_modules`) are not kept, so an agent installs them again when it needs them.

**In the cloud:** dictation is off (no whisper.cpp), and the Deploy step cannot use Docker. The Canvas agent is not included.

## The board: Azure DevOps, GitLab or Jira

Each project's work goes to one board: **Azure DevOps** or **GitLab** (both used at SIT), or **Jira** (common in industry). The app creates and updates the work there, and people move, assign and close it either on the board or on the app's Sprints page. The overview, the Sprints page and traceability read it back the same way for all three. The rest of this section is about Azure DevOps; *GitLab and Jira* below says what differs.

**Each person** connects their own DevOps organisations, on a project's Azure DevOps page or when starting a project: the organisation's link and a personal access token. A token made for *All accessible organizations* works everywhere, and the app then finds every organisation the person is in. Scopes: Work Items (read and write), Project and Team (read, write and manage, to make new projects), Code, Wiki and Test Management (read and write). The app keeps tokens encrypted with Windows DPAPI in `data/devops-tokens.json`, one per person and organisation, and never shows them again. Changes then show in DevOps under that person's name. When the app runs only on your own computer, it can use your Azure CLI sign-in (`az login`) instead.

**Each project** asks, when it starts, which organisation and project its work goes to: a DevOps project that uses the **Software Factory Agile** process, or a new one that the app makes. "Decide later" is fine too: choose on the project's Azure DevOps page. The process is Agile with two additions: a **Requirement** work item with a field **Requirement Kind** (Functional or Non-functional), and story points on tasks. The app sets it up in an organisation the first time it makes a project there.

There is no super admin in the app: each person's DevOps permissions decide what they can see and change. To work together, invite people to the organisation and project in DevOps.

**What goes where:**

| In the app | In DevOps |
|---|---|
| The product | Epic |
| Epic | Feature |
| User story | User Story |
| FR and NFR | Requirement, with Requirement Kind |
| Technical story, API request | Task, child of its first user story and related to the rest |
| NFR that no task covers | Task `QW-<id>`, so quality work is planned in sprints too |
| Test | Test Case, linked by *Tested By*; plus a test plan with one suite per epic |
| Sprints | Iterations, with each task in its sprint |
| Traceability | Wiki page *Software Factory / Traceability* |
| Project files | Git repository, branch `software-factory` (`.env` files and `node_modules` are left out) |

Everything carries the tag `software-factory`. The app sends only what changed since last time, so work that people moved, assigned or closed in DevOps stays as they left it. Anything removed from the requirements is closed in DevOps, not deleted. The app sends changes by itself after the requirements are approved or edited, and after the sprint and production agents finish.

**Velocity:** the sprint agent reads the board through Microsoft's Azure DevOps MCP server (`@azure-devops/mcp`, read-only tools only) and uses the velocity of closed sprints. Before any sprint has closed, the team velocity entered in the project dates is used, if there is one.

**Test plans** need the Test Plans licence (Basic + Test Plans, or Visual Studio Enterprise). Without it, DevOps refuses the test plan and the test cases are still there as work items.

### GitLab and Jira

Each person connects their own site on the board page (or when starting a project): for **GitLab**, the site (gitlab.com or SIT's own) and a personal access token with the `api` scope; for **Jira Cloud**, the site (`https://<team>.atlassian.net`), their Atlassian email and an API token. Tokens are kept encrypted in `data/board-tokens.json`. The app only calls public `https` addresses, never one inside its own network.

| In the app | GitLab | Jira |
|---|---|---|
| Epic | Issue, label `Epic` | Epic |
| User story | Issue, label `User story`, linked to its epic | Story, under its epic |
| FR and NFR | Issue, labels `Requirement` and `FR` or `NFR`, linked to its stories | Task, labels `requirement` and `fr` or `nfr`, linked to its stories |
| Task | Issue, label `Task`, linked to its story | Sub-task of its story (Task if it has none) |
| Test | Issue, label `Test case`, linked to its story and requirements | Task, label `test-case`, linked the same way |
| Sprints | Milestones `Sprint N` | Sprints on the project's Scrum board |
| Points | Label `Points::N` | The Story points field |
| In progress | Label `Doing` | A status in the *In progress* category |
| Traceability | Wiki page *Software-Factory/Traceability* | (none: Jira has no wiki) |
| Project files | Branch `software-factory` | (none: Jira has no repository) |

The app makes new GitLab projects (private, in the person's own namespace). It does not make Jira projects, because that needs a Jira administrator: make a Scrum project in Jira, then choose it. Neither has a test plan, so the test cases are issues.

**MCP:** the sprint agent reads Jira through Atlassian's own Rovo MCP server, with the person's API token, read-only tools only. The Jira site's administrator must allow API tokens for it; if not, the agent plans without it. GitLab's own MCP server signs in only through a browser, so an agent running on its own cannot use it yet. The app writes to GitLab through its REST API instead, which covers the same work.

**Tested:** the GitLab and Jira code is checked with unit tests and stand-in replies, and the sign-in errors against gitlab.com and atlassian.net. It has not yet been tried end to end against a real GitLab or Jira project.

## Deploy to a sandbox

**A clickable HTML package** is the quickest way for people to try the app. The app bundles the production frontend into plain web pages with esbuild (`ui/build_package.mjs`), the same way it builds the prototype, so no code the agents wrote runs while it is built. A small stand-in (`stand-in.js`) answers every API call in the browser with the example data from the experience API contract. The page gives a link that anyone can open without signing in (until someone presses *Remove the package*), and a zip whose `index.html` opens straight from disk. **Limits:** there is no server and no database, so every screen shows the contract's example data, nothing anyone types is saved, and there is no sign-in or connection to SIT systems. If the frontend uses packages other than React and SIT Canvas, the package holds the clickable prototype instead and says so.

For the whole app, frontend and backend, the deploy agent packs the production code into one container on port 8080, with made-up data, and writes `deploy/Dockerfile`, `deploy/deploy.json` and `deploy/README.md`. The app then builds it and runs it on one of:
- **Docker Desktop** on this computer. Free. Docker Desktop must be running.
- **Azure Container Apps**, with a service principal (tenant, client ID, secret, subscription) that the person enters.
- **AWS App Runner**, with an access key the person enters. Needs the AWS CLI.

Cloud credentials are used for that run only. They are never written to disk or to the project, and they are removed from every message shown. A cloud deployment costs money until someone presses **Remove**, so the person must tick a box to agree first. It is a sandbox, not production: there is no real database, sign-in or connection to SIT systems.

## Overview, graphs and documents

The project overview shows figures (stories, requirements done, points done, tests, open questions) and a diagram of the product. The Traceability page shows, for each requirement, its stories, the work done on the board and its tests. Both diagrams are boxes, coloured by status, that open and close with a click, drawn with [Apache ECharts](https://echarts.apache.org/) 6 (Apache-2.0), copied into `ui/vendor/echarts` by `setup.ps1` and checked against its published hash.

**The project list** has three tabs: *Recent projects* (the last changed), *All projects* and *Archived projects*. The person who made a project (or the administrator) can archive it, restore it, or delete it for good, each after a confirmation. Delete is refused while something runs, or while a sandbox in the cloud is still up, so it stops costing money first.

**Download a document** on the overview: choose the parts, then *Summary* (for management) or *Full detail*, then Word or PowerPoint. Each part is a picture first: number tiles and the steps, one page with the objective, the epics in boxes and each epic's user journey in points under its box, then a page per epic (the epic on top, its user journey, then its functional requirements), requirements by kind and status, test results, a sprint timeline, traceability and question cards. The charts are real Office charts that can be edited. *Full detail* adds an appendix with every story, requirement and test as tables. Text is sized to fit, so nothing runs off a slide. The layout is fixed in code, so every project's file looks the same. The objective comes from the `objective` the requirements agent writes (one sentence for managers), or the feature summary for older projects. `server/office.py` writes the files with no extra libraries.

**Edits:** on the Requirements page, people can change, add or remove a user story or requirement. Each edit makes a new version, names who made it, sends the change to DevOps and marks later steps as out of date. Edits are kept when the requirements agent runs again.

## Voice

Press **Dictate**, allow the microphone, speak, then press **Stop**. The words are added to the text box, where they can be edited. People using the app install nothing.

- The browser records the audio and sends it to this server. `server/speech.py` passes it to [whisper.cpp](https://github.com/ggml-org/whisper.cpp), which `server/app.py` starts alongside itself on a private local port.
- The audio is held in memory only and is not sent to any other service. The resulting text goes to Anthropic when the intake starts, like typed text.
- Each recording can be up to 5 minutes. Text appears after **Stop**, not while speaking.
- For better accuracy at lower speed, run `.\scripts\get-whisper.ps1 -Model large-v3-turbo-q5_0` and restart. The server uses it automatically.
- Browsers allow the microphone only on `localhost` or over HTTPS, so hosting this for other people needs HTTPS.
- If whisper.cpp is not installed, the button is hidden and the rest of the app works as normal.

## Files

- `server/app.py`: the web server and the requirements step.
- `server/agents.py`: the other agents, approvals, and what is out of date. Their instructions are in `agents/`.
- `server/claude.py`: runs Claude Code. `server/requirements.py`, `server/contracts.py` and `server/board.py`: the checks and sums.
- `server/screens.py`: runs the Canvas agent and makes `screens.md`.
- `server/auth.py`: accounts.
- `server/devops.py` and `server/tracker.py`: Azure DevOps. `server/office.py`: Word and PowerPoint. `server/deploy.py`: Docker, Azure and AWS.
- `server/speech.py`: dictation, through whisper.cpp.
- `ui/`: the React app. `src/App.tsx` holds the interview, `src/Requirements.tsx`, `src/Agents.tsx` and `src/Sprints.tsx` the other screens, `src/Dictate.tsx` the voice button and `src/Markdown.tsx` a safe renderer for Claude's messages. `build.mjs` builds it.
- `extensions/intake-interview/` and `extensions/intake-outputs/`: the local Spec Kit extensions.
- `engine/template/`: the Spec Kit project that each session copies, with `assess`, `intake-interview` and `intake-outputs` installed. After editing an extension, run `python scripts/install_extension.py <name>`.
- `PLUGINS.md`: the Spec Kit plugin survey.
- `scripts/e2e.py`: a headless end-to-end check.

## How accurate it is

Tested on 14 December 2026 with Sonnet 5.5. A separate Claude answered the interviews, so no real person has tested it yet.

| Test | Result |
|---|---|
| Detailed interview, campus event sign-up (made-up example) | 58 questions, 64 of 71 known facts captured. The checklist was improved using this example, so the score is a little flattering. |
| Detailed interview, Timetable | 40 questions, 35 requirements: 32 decided, 3 open, none guessed |
| Quick draft, one sentence about the Timetable | 26 requirements, 19 of them guessed and marked **assumption** |
| Quick draft, a whole app described in one sentence, nothing attached | 0 of its 11 features fully covered |
| The same sentence, with its product document attached | 11 of 11 features |
| The same sentence, with two documents attached | 11 of 11 features, and 4 conflicts between the documents left as open questions |

More files and more answers mean fewer guesses. For the most accurate stories, use the detailed interview on one feature at a time.

The detailed test results are kept outside this repository.

## Project rules

`engine/template/.specify/memory/constitution.md` holds the rules of one product, such as its design, users and limits. It is not in the repository, because those rules can be internal. `setup.ps1` creates it from `engine/constitution.example.md`, which has only general rules about sources. Add your own product's rules there. New intakes follow them unless another app is named. If no app is named, the detailed interview asks first. Separate rules for each app are not built yet.

## Limits

- **Accounts are a stand-in** for SIT single sign-on. Several people can use the app at once and see only the projects shared with them. Everyone on a project can change everything in it.
- **It listens on 127.0.0.1 only**, so other computers cannot reach it until it is hosted (see below).
- **The requirements agent can run PowerShell**, because Spec Kit's scripts need it. Only upload documents you trust.
- **Production code needs an engineer's review** and the security vendor's test. The test results shown are the agent's own report.
- **Velocity and burndown** come from what people close on the board (Azure DevOps, GitLab or Jira). There is no measured velocity until a sprint is finished.
- **Uploads and specs stay on this machine**, in `sessions/`. The text is sent to Anthropic through Claude Code, so do not upload documents that cannot go to a cloud model under SIT policy.
- **Each intake costs money**: US$1.50 to US$2 for a detailed interview with Sonnet 5.5 in testing. The screen shows Claude Code's own estimate.
- **Accessibility:** the UI uses SIT Canvas components but has not had the full SIT Canvas test pass (axe, keyboard, 200% zoom). I checked it only with headless Chrome screenshots.
- **Hosting:** it cannot run on Vercel or similar, because each step runs for minutes, starts other programs and saves files. It runs on Azure Container Apps instead (see *Run it in Azure*). SIT single sign-on is not built yet.
- **Page numbers** quoted from a PDF are sometimes wrong, mostly when the printed numbers differ from the PDF's own. Check them before relying on them.
- **Not built yet:**
  - separate project rules for each app;
  - the `assess` extension, which is installed but not wired in for vague input;
  - PowerPoint and Excel uploads (see MarkItDown in `PLUGINS.md`);
  - deploying to Azure or AWS has not been tried with real credentials yet.
