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
- `server/auth.py`: accounts.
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
- **Velocity and burndown** come from what people do on the board. There is no velocity until a sprint is finished.
- **Uploads and specs stay on this machine**, in `sessions/`. The text is sent to Anthropic through Claude Code, so do not upload documents that cannot go to a cloud model under SIT policy.
- **Each intake costs money**: US$1.50 to US$2 for a detailed interview with Sonnet 5.5 in testing. The screen shows Claude Code's own estimate.
- **Accessibility:** the UI uses SIT Canvas components but has not had the full SIT Canvas test pass (axe, keyboard, 200% zoom). I checked it only with headless Chrome screenshots.
- **Hosting:** it cannot run on Vercel or similar, because each step runs for minutes, starts other programs and saves files. It needs a server that stays on, plus HTTPS, SIT single sign-on, an Anthropic API key and PDF reading that works without Windows.
- **Page numbers** quoted from a PDF are sometimes wrong, mostly when the printed numbers differ from the PDF's own. Check them before relying on them.
- **Not built yet:**
  - separate project rules for each app;
  - the `assess` extension, which is installed but not wired in for vague input;
  - PowerPoint and Excel uploads (see MarkItDown in `PLUGINS.md`);
  - sending the board to Jira or Azure DevOps.
