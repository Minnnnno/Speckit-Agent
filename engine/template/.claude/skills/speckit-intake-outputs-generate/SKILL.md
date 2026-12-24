---
name: speckit-intake-outputs-generate
description: Write requirements.md, requirements.json, user-stories.md and technical-stories.md from the current feature spec
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: speckit-intake (local)
  source: intake-outputs:commands/speckit.intake-outputs.generate.md
  version: 0.3.0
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
| `technical-stories.md` | developers, testers, architects | Technical work items (issues) that deliver the user stories, traced back to requirement IDs. |

The app makes `epics.md` (for management) and `test-plan.md` (for testers) from `requirements.json`. Do not write those two.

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
     "schema": "speckit-intake/requirements@2",
     "feature": { "id": "<feature dir name>", "title": "...", "summary": "<2 sentences>", "objective": "<one sentence, at most 30 words: what the app is for and for whom, in words a manager understands>", "spec_path": "<feature dir>/spec.md", "generated": "<YYYY-MM-DD>" },
     "actors": [ { "id": "ACT-1", "name": "...", "description": "..." } ],
     "epics": [
       { "id": "EPIC-1", "name": "Login", "summary": "<one sentence: what people can do>", "business_value": "<one sentence: why it matters>",
         "priority": "P1 | P2 | P3" }
     ],
     "requirements": [
       { "id": "FR-001", "type": "functional | non-functional | constraint | data | compliance",
         "category": "<only for non-functional: security | privacy | accessibility | performance | availability | compatibility | usability | maintainability | success measure>",
         "statement": "The system shall ...", "priority": "must | should | could",
         "status": "decided | assumption | open", "source": "description | input-docs/<file>, <page or section> | clarification C-2 | project rules: <heading> | assumption: <why>",
         "acceptance": ["Given ... when ... then ..."] }
     ],
     "user_stories": [
       { "id": "US-1", "epic": "EPIC-1", "title": "...", "actor": "ACT-1", "as_a": "...", "i_want": "...", "so_that": "...",
         "priority": "P1 | P2 | P3", "acceptance_criteria": ["Given ... when ... then ..."], "requirements": ["FR-001"] }
     ],
     "technical_stories": [
       { "id": "TS-1", "title": "...", "area": "frontend | backend | data | integration | security | infrastructure | testing",
         "description": "...", "tasks": ["..."], "acceptance_criteria": ["..."], "depends_on": ["TS-0"],
         "user_stories": ["US-1"], "requirements": ["FR-001"], "estimate": "S | M | L" }
     ],
     "test_plan": [
       { "id": "TEST-001", "title": "Refuses a second booking", "level": "unit | integration | end-to-end | accessibility | performance | security",
         "story": "US-1", "criterion": 1, "requirements": ["FR-001"], "data": "<the exact example values to use>", "expected": "<what must be true at the end>" }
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
   - **Group the user stories into epics.** An epic is a feature that a manager would recognise, named in one to three everyday words, such as "Login", "Payment" or "Timetable". Every user story is in exactly one epic, and every epic has several stories: at least two, and usually three to six. An epic is the big feature and its stories are the separate things people do in it, such as "sign in", "reset my password" and "sign out" in "Login". If an epic has only one story, first check whether that story holds two goals or two roles that the sources describe, and split it. If it does not, put it in a wider epic with related stories and name that epic to fit. Never invent a story the sources do not support to fill an epic. Most products need 1 to 8 epics. Do not make an epic for technical work. Its priority is the highest priority of its stories.
   - **Write functional and non-functional requirements.** Besides what the sources say, go through security, privacy, accessibility, performance and availability. If no source covers one of them, add one `NFR-` requirement with `"status": "open"` that says what has to be decided, without a value, and an open question that blocks it.
   - **Plan the tests before any code exists** (test-driven development). Give every acceptance criterion of every user story at least one test: `story` is the story's ID and `criterion` is the criterion's position, counting from 1. Give each non-functional requirement that has a value a test with `"story": null, "criterion": null`. Use the person's own test examples as `data` when they gave some. Otherwise make up values at the limit, such as 49, 50 and 51 for a limit of 50. If the criterion is still to be decided, say so in `expected`.
   - **Do not rank by your own judgement.** Anything a source puts in the first version is `must` and P1, including reminders, privacy and quality. Use a lower priority only when a source ranks it lower. If nothing says what is in the first version, rank it yourself and list the ranking in `assumptions`.
   - **Conflicts stay open.** When two sources disagree, or the person asks for something a source or project rule puts out of scope, do not pick a side. Add an open question that starts with `Conflict:`, says what each source says, and names them in `sources`. Give the affected requirements `"status": "open"` and list them in `blocks`. Only the person's own explicit answer settles a conflict. A request that a source simply does not mention is not a conflict. The project rules are about one product: if the description, a document or an answer says this is for a different product, its rules and limits do not apply, so they cannot conflict with anything. An open question about one thing does not reopen answers about another: only a requirement whose own content is undecided is open.
   - Each decision from `## Clarifications` goes in `decisions`. If the person accepted the recommended option, say so in `how`.
   - Write acceptance criteria that can be tested, and that do not just restate the requirement.
   - Technical stories propose an approach; mark technology choices as proposals ("Proposed: ..."), because `/speckit-plan` has not run. Every user story is covered by at least one technical story, and every technical story names the user stories and requirements it serves.
   - Never put personal data from the documents (names, emails, ID numbers) into the outputs. Refer to roles instead.
4. **Write `requirements.md`** in this fixed layout so a parser can rely on it:

   ````markdown
   ---
   schema: speckit-intake/requirements@2
   feature: <id>
   title: <title>
   generated: <YYYY-MM-DD>
   counts: { epics: N, requirements: N, user_stories: N, technical_stories: N, open_questions: N }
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
5. **Write `user-stories.md`** for a business reader: a short intro, then a `## <epic name>` heading for each epic with its stories under it, each story as a heading `### US-1: <title>` with "As a ..., I want ..., so that ...", its priority in words (P1 = must have for launch), and acceptance criteria as a checklist. End any criterion that rests on an assumption with "(assumed)", and any that rests on an open question with "(to be decided)". Use the same wording, with these markers, in the story's `acceptance_criteria` in `requirements.json`. End with "Things we assumed" and "Questions still open", with conflicts first. Plain English, sentence case, no IDs other than the story ID, no technology names.
6. **Write `technical-stories.md`** for the delivery team: each `### TS-1: <title>` with area, description, tasks, acceptance criteria, dependencies, estimate, and "Delivers: US-1 · Requirements: FR-001, FR-002". Add a traceability table (requirement → user stories → technical stories) at the end and list any requirement with no technical story.
7. **Check your work.** Re-read `requirements.json` and make sure it parses as JSON, every ID it references exists, every story has an epic, every epic has at least two stories, every criterion has a test, and the counts in `requirements.md` match. Go through every `decided` requirement once more and change it to `assumption` if its source does not say it. Fix any problem before you finish.
8. **Report.** Reply with the four paths and the counts. Do not paste the files.

Write files with the file-writing tool, not shell redirection.