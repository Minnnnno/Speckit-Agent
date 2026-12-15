# Spec Kit intake

A web app for turning an idea, or a pile of documents, into requirements. It uses GitHub's open-source [Spec Kit](https://github.com/github/spec-kit) through Claude Code, so the person never touches a terminal.

The person can:
- type, or speak, what they need;
- upload documents for Claude to read;
- answer a detailed interview, one question at a time;
- receive three outputs.

There are two ways to run an intake:
- **Detailed interview** (the default, for accurate user stories). Claude works through a checklist and asks as many questions as the feature needs. Each question may show a recommended option, but nothing is chosen in advance. **I don't know yet** keeps a question open, so nothing is guessed.
- **Quick draft** (switch on **Follow all recommended options** before starting). Claude answers its own questions and the intake runs without stopping. Expect more guesses, marked as assumptions.

## Run it

```powershell
cd C:\Work\speckit-intake
.\setup.ps1     # once: Spec Kit template, extensions, UI build
.\start.ps1     # opens http://127.0.0.1:8765
```

Needs:
- Python 3.11+ (standard library only).
- Node 18+ (build only).
- About 500 MB of disk for whisper.cpp and its speech model, which `setup.ps1` downloads to `engine/whisper`.
- Claude Code, signed in.
- The Spec Kit CLI (`specify`). The default is the copy in `C:\Work\intake-test\.tools\uv-bin`; set `SPECIFY_BIN` to use another.
- The SIT Canvas repo at `C:\Work\SIT-Canvas`; set `SIT_CANVAS` to use another. The UI is built from SIT Canvas's own React source, esbuild and React, so this app installs no npm packages.

Optional settings:
- `CLAUDE_BIN`: the Claude Code executable.
- `INTAKE_MODEL`: the model to use. `start.ps1` defaults to `claude-sonnet-5-5`; set `claude-opus-5-5` for the most thorough drafts.
- `INTAKE_PORT`: the port to serve on (default 8765).
- `INTAKE_WHISPER_LANG`: the language people dictate in (default `en`; `auto` detects it).
- `INTAKE_WHISPER_MODEL`: the path of another whisper.cpp model file.
- `INTAKE_TURN_TIMEOUT`: how long one step may run, in seconds (default 1200).

A headless check, with the server running:
- `python scripts/e2e.py --empty-only`: the "no requirements" checks. Free.
- `python scripts/e2e.py`: a full intake from a sample brief, accepting every recommended option. It writes a report to `findings/`.

## How it works

```
Browser (React + SIT Canvas)  ──HTTP──▶  server/app.py (stdlib)  ──▶  claude -p / --resume  (per session)
                                                │                         │
                                     sessions/<id>/workspace  ◀── a copy of engine/template (a Spec Kit project)
                                       input-docs/   (uploads; .docx also gets a .docx.md text copy)
                                       specs/001-…/spec.md
                                       specs/001-…/intake/{requirements.md, requirements.json, user-stories.md, technical-stories.md}
```

Each intake goes through three steps, all in one Claude Code conversation.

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

## The outputs

| File | For | What is in it |
|---|---|---|
| `requirements.json` | Software | Schema `speckit-intake/requirements@1`. It holds actors, requirements (ID, type, priority, status, source, acceptance), user stories, technical stories, assumptions, open questions and decisions. It is the source the other three files are written from. |
| `requirements.md` | Software first | YAML front matter. Then one `## <ID>` section per requirement, with the same keys in the same order. Then the full JSON embedded. A parser can rely on the layout. |
| `user-stories.md` | Business users | "As a …, I want …, so that …" stories with acceptance criteria, in plain English. The UI shows them in the **User stories** tab. |
| `technical-stories.md` | The delivery team | Work items by area (frontend, backend, data and so on), with tasks, "done when", dependencies and estimates. Each traces back to user stories and requirement IDs. Technology choices are marked as proposals. |

The server checks `requirements.json` after every run:
- Does it parse?
- Does every reference point to an ID that exists?
- Does every user story have acceptance criteria and at least one technical story?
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

- `server/app.py`: the web server, the session runner and the output check.
- `server/speech.py`: dictation, through whisper.cpp.
- `ui/`: the React app. `src/App.tsx` holds the screens, `src/Dictate.tsx` the voice button and `src/Markdown.tsx` a safe renderer for Claude's messages. `build.mjs` builds it.
- `extensions/intake-interview/` and `extensions/intake-outputs/`: the local Spec Kit extensions.
- `engine/template/`: the Spec Kit project that each session copies, with `assess`, `intake-interview` and `intake-outputs` installed. After editing an extension, run `specify extension add --dev --force ..\..\extensions\<name>` in this folder.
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

- **It runs on one machine** for one user at a time. There is no sign-in and no access control, and it listens on 127.0.0.1 only. The SIT Canvas header still shows a **Sign in** button, which does nothing.
- **Uploads and specs stay on this machine**, in `sessions/`. The text is sent to Anthropic through Claude Code, so do not upload documents that cannot go to a cloud model under SIT policy.
- **Each intake costs money**: US$1.50 to US$2 for a detailed interview with Sonnet 5.5 in testing. The screen shows Claude Code's own estimate.
- **Accessibility:** the UI uses SIT Canvas components but has not had the full SIT Canvas test pass (axe, keyboard, 200% zoom). I checked it only with headless Chrome screenshots.
- **Hosting:** it cannot run on Vercel or similar, because each step runs for minutes, starts other programs and saves files. It needs a server that stays on, plus sign-in, HTTPS, an Anthropic API key and PDF reading that works without Windows.
- **Page numbers** quoted from a PDF are sometimes wrong, mostly when the printed numbers differ from the PDF's own. Check them before relying on them.
- **Not built yet:**
  - changing an answer afterwards and writing the stories again;
  - separate project rules for each app;
  - the `assess` extension, which is installed but not wired in for vague input;
  - PowerPoint and Excel uploads (see MarkItDown in `PLUGINS.md`);
  - pushing stories to Jira or Azure DevOps.
