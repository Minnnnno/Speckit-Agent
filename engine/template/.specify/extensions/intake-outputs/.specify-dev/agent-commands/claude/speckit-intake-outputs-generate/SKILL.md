---
name: speckit-intake-outputs-generate
description: Write requirements.md, requirements.json, user-stories.md and technical-stories.md from the current feature spec
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: speckit-intake (local)
  source: intake-outputs:commands/speckit.intake-outputs.generate.md
  version: 0.1.0
user-invocable: true
disable-model-invocation: false
---

# Generate intake outputs

Turn the current feature's `spec.md` (after `/speckit-specify` and, ideally, `/speckit-clarify`) into four files in `<feature dir>/intake/`:

| File | Reader | Purpose |
|---|---|---|
| `requirements.json` | software | The single source of truth. Every other file is generated from it. |
| `requirements.md` | software first, people second | Fixed structure with stable IDs and the same JSON embedded, so a tool can parse it without guessing. |
| `user-stories.md` | business users | Plain English stories with acceptance criteria. No technical terms. |
| `technical-stories.md` | developers, testers, architects | Technical work items that deliver the user stories, traced back to requirement IDs. |

## User Input

```text
$ARGUMENTS
```

Treat any user input as extra direction (for example "focus on the staff journey"). It never replaces the spec.

## Steps

1. **Find the feature.** Read `.specify/feature.json` and take `feature_directory`. If it is missing, use the most recently changed folder under `specs/`. If there is no `spec.md`, stop and say that `/speckit-specify` must run first. Do not invent a spec.
2. **Read the sources.** Read `spec.md` in full, including `## Clarifications`. Also read every file in `input-docs/` at the project root, if that folder exists (for a `.docx`, read the `.docx.md` text copy next to it; for a `.pdf`, read every page image in the `.pdf.pages` folder next to it). Read `clarifications.md` at the project root, if it exists: it holds the person's own answers, numbered C-1, C-2 and so on. Read `.specify/memory/constitution.md` if it holds real content rather than placeholders.
3. **Build `requirements.json`** with exactly this shape (all keys required; use `[]` when empty):

   ```json
   {
     "schema": "speckit-intake/requirements@1",
     "feature": { "id": "<feature dir name>", "title": "...", "summary": "<2 sentences>", "spec_path": "<feature dir>/spec.md", "generated": "<YYYY-MM-DD>" },
     "actors": [ { "id": "ACT-1", "name": "...", "description": "..." } ],
     "requirements": [
       { "id": "FR-001", "type": "functional | non-functional | constraint | data | compliance",
         "statement": "The system shall ...", "priority": "must | should | could",
         "status": "decided | assumption | open", "source": "description | input-docs/<file>, <page or section> | clarification C-2 | project rules: <heading> | assumption: <why>",
         "acceptance": ["Given ... when ... then ..."] }
     ],
     "user_stories": [
       { "id": "US-1", "title": "...", "actor": "ACT-1", "as_a": "...", "i_want": "...", "so_that": "...",
         "priority": "P1 | P2 | P3", "acceptance_criteria": ["Given ... when ... then ..."], "requirements": ["FR-001"] }
     ],
     "technical_stories": [
       { "id": "TS-1", "title": "...", "area": "frontend | backend | data | integration | security | infrastructure | testing",
         "description": "...", "tasks": ["..."], "acceptance_criteria": ["..."], "depends_on": ["TS-0"],
         "user_stories": ["US-1"], "requirements": ["FR-001"], "estimate": "S | M | L" }
     ],
     "assumptions": [ { "id": "A-1", "text": "...", "source": "..." } ],
     "open_questions": [ { "id": "Q-1", "question": "...", "proposed_answer": "...", "blocks": ["FR-003"], "sources": ["only for a conflict: the sources that disagree"] } ],
     "out_of_scope": ["..."],
     "decisions": [ { "id": "D-1", "question": "...", "answer": "...", "how": "chosen by user | recommended option accepted | default" } ]
   }
   ```

   Rules:
   - Keep the spec's own IDs (`FR-001`, `SC-001`, user story numbers) wherever they exist. Turn success criteria into `non-functional` requirements whose ID starts with `SC-`.
   - **Trace every requirement to its original source**, not to `spec.md`, which you wrote yourself. A source is `description` (what the person typed), `input-docs/<file>`, `clarification C-n`, or `project rules: <heading>` (the constitution). Open the source and check that it really says this before you cite it. For a PDF, give the page number from the image's file name.
   - `"status": "decided"` is only for a requirement whose whole statement a source supports. If you inferred it, or added a number, limit, role, state or default that no source gives, use `"status": "assumption"`, start `source` with `assumption:` and say why, and list it in `assumptions`. If only part is supported, split the requirement in two. Success criteria follow the same rule.
   - Use each answer in `clarifications.md` by its state:
     - **closed:** a source. Keep the person's exact values, names and wording. Do not round, widen or add to them.
     - **open:** not decided. Write what is known with `"status": "open"`, give no value, and add an open question that names its C-n.
     - **automatic:** not a source. Use `"status": "assumption"` and `"source": "assumption: recommended answer to clarification C-n, accepted automatically"`.
   - **Use every closed answer.** Go through `clarifications.md` one answer at a time. Each one must be cited, by its C-n, in a requirement, in `out_of_scope` or in an assumption. If an answer is only background, such as who approves what, put it in `decisions` and name its C-n there. When one answer holds several facts, cover every one.
   - **Turn behaviour into acceptance criteria.** Every rule, limit, message, exception and "what happens if" in the answers becomes a testable criterion in the story it belongs to, with the exact values. Write as many stories as there are separate things a person wants to do. Do not merge two roles or two goals into one story to keep the number down.
   - Do not put behaviour in a criterion that no requirement supports.
   - **Do not rank by your own judgement.** Anything a source puts in the first version is `must` and P1, including reminders, privacy and quality. Use a lower priority only when a source ranks it lower. If nothing says what is in the first version, rank it yourself and list the ranking in `assumptions`.
   - **Conflicts stay open.** When two sources disagree, or the person asks for something a source or project rule puts out of scope, do not pick a side. Add an open question that starts with `Conflict:`, says what each source says, and names them in `sources`. Give the affected requirements `"status": "open"` and list them in `blocks`. Only the person's own explicit answer settles a conflict. A request that a source simply does not mention is not a conflict. The project rules are about one product: if the description, a document or an answer says this is for a different product, its rules and limits do not apply, so they cannot conflict with anything. An open question about one thing does not reopen answers about another: only a requirement whose own content is undecided is open.
   - Each decision from `## Clarifications` goes in `decisions`. If the person accepted the recommended option, say so in `how`.
   - Write acceptance criteria that can be tested, and that do not just restate the requirement.
   - Technical stories propose an approach; mark technology choices as proposals ("Proposed: ..."), because `/speckit-plan` has not run. Every user story is covered by at least one technical story, and every technical story names the user stories and requirements it serves.
   - Never put personal data from the documents (names, emails, ID numbers) into the outputs. Refer to roles instead.
4. **Write `requirements.md`** in this fixed layout so a parser can rely on it:

   ````markdown
   ---
   schema: speckit-intake/requirements@1
   feature: <id>
   title: <title>
   generated: <YYYY-MM-DD>
   counts: { requirements: N, user_stories: N, technical_stories: N, open_questions: N }
   ---
   # Requirements: <title>

   ## FR-001
   - type: functional
   - priority: must
   - status: decided
   - source: input-docs/brief.md, Bookings
   - statement: The system shall ...
   - acceptance:
     - Given ... when ... then ...

   (one `## <ID>` section per requirement, in ID order, same keys in the same order)

   ## Machine-readable copy
   ```json
   <leave this as {}: the app copies requirements.json in for you>
   ```
   ````
5. **Write `user-stories.md`** for a business reader: a short intro, then each story as a heading `### US-1: <title>` with "As a ..., I want ..., so that ...", its priority in words (P1 = must have for launch), and acceptance criteria as a checklist. End any criterion that rests on an assumption with "(assumed)", and any that rests on an open question with "(to be decided)". Use the same wording, with these markers, in the story's `acceptance_criteria` in `requirements.json`. End with "Things we assumed" and "Questions still open", with conflicts first. Plain English, sentence case, no IDs other than the story ID, no technology names.
6. **Write `technical-stories.md`** for the delivery team: each `### TS-1: <title>` with area, description, tasks, acceptance criteria, dependencies, estimate, and "Delivers: US-1 · Requirements: FR-001, FR-002". Add a traceability table (requirement → user stories → technical stories) at the end and list any requirement with no technical story.
7. **Check your work.** Re-read `requirements.json` and make sure it parses as JSON, every ID it references exists, and the counts in `requirements.md` match. Go through every `decided` requirement once more and change it to `assumption` if its source does not say it. Fix any problem before you finish.
8. **Report.** Reply with the four paths and the counts. Do not paste the files.

Write files with the file-writing tool, not shell redirection.