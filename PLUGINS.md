# Spec Kit plugins for this tool

Checked on 11 December 2026 with Spec Kit 1.4.7. I ran `specify extension search` inside a Spec Kit project, which listed 218 extensions. Spec Kit has four kinds of plugin:

| Kind | What it is | Command |
|---|---|---|
| Extension | Adds new slash commands (skills) and optional hooks around the core commands | `specify extension add <id>` or `--dev <folder>` |
| Preset | Replaces or layers over the core templates, such as the spec template | `specify preset add <id>` |
| Workflow | Chains commands into one run | `specify workflow ...` |
| Bundle | A named set of the above | `specify bundle ...` |

Most of the catalog is **community, discovery-only**. You can search those extensions, but Spec Kit will not install them from the catalog. To use one, you have to review its source and install it from an archive URL (`specify extension add <id> --from <url>`). Spec Kit calls this "the vetting boundary". Only the `default` catalog (core) installs directly.

## Installed in `engine/template`

| Extension | Source | Why |
|---|---|---|
| `assess` (Idea Assessment Pipeline 1.0.2) | Core catalog | Five commands for checking a rough idea before writing a spec: intake, research, define, shape and decide. A "go" decision hands off to `/speckit-specify`. It is installed but the app does not call it yet. It is the natural next step when the person's input is too vague to specify. |
| `intake-outputs` 0.1.0 | Local, in `extensions/intake-outputs` | Written for this tool. It adds `/speckit-intake-outputs-generate`, which writes `requirements.json`, `requirements.md`, `user-stories.md` and `technical-stories.md` from the clarified spec. |

## Worth a look (community, would need vetting first)

| Extension | What it does | Fit for us |
|---|---|---|
| MarkItDown Document Converter | Converts PDF, Word, PowerPoint and Excel to Markdown as reference material | Better document upload: PowerPoint and Excel support and more reliable PDF text. Needs the Python `markitdown` package. Today the app reads PDF and images through Claude and Word through its own text extractor. |
| EARS Requirements Syntax | Writes and checks requirements in the five EARS sentence patterns | Would make `requirements.md` stricter and easier to test |
| SpecKit Grill Me | Asks much more thorough clarification questions than the core 5-question clarify | Optional "thorough mode" for high-risk projects |
| Agent BDD / BDD | Turns acceptance criteria into Gherkin feature files | A fourth output for testers |
| Product Spec Extension | Writes a PRFAQ, a lean PRD and stakeholder summaries | Readable outputs for managers |
| Pre-Spec Cards | Card-based thinking on an idea before the spec | An alternative to `assess` for workshops |
| Intake (bigsmartben) | Normalises a PRD, design files and test cases into intake artifacts | Overlaps with document upload, so worth comparing |
| Jira / Azure DevOps / GitLab / Linear integrations | Push stories to a board | For when the user stories should become tickets |
| Red Team | Adversarial review of a spec before planning | Useful for compliance-heavy services (PDPA) |

Recommended next step: review MarkItDown and EARS (read their source), then install them with `--from <archive-url>` into `engine/template`. That needs a decision from the owner, because they are third-party code.
