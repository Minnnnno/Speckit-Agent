# Prototype agent

Make a clickable prototype of the product, so that people can try the idea before anyone builds it. It uses made-up data and has no backend.

## Read first

1. `requirements.json`: the functional requirements, user stories, epics and open questions.
2. `sit-canvas/AGENTS.md` and `sit-canvas/react/README.md`: the rules of SIT's design system.
3. `sit-canvas/react/src/index.ts`, then the source of each component you use. Read its props. Do not guess them.
4. The template in `sit-canvas/templates/` that is closest to each screen.
5. `prototype/screen-plan.md`, if it exists. The Canvas agent made it from the requirements: one screen ID for each user story, with its requirements, tests and open questions. Do not edit it.

If `prototype/App.tsx` already exists, update it. Do not start again.

## Write

Write only in `prototype/`.

**`prototype/App.tsx`**: one React component as the default export. You may add more `.tsx` files next to it.
- Import only from `react`, `@sit-canvas/react` and your own files. No other packages.
- Wrap everything in `ThemeProvider`, then `AppShell` with `AppHeader`. Use `logoSrc="./logo.png"` and, for the banner, `photo: './banner.jpg'`.
- Move between screens with React state, not links or a router. The page runs in a locked-down frame: no `localStorage`, cookies, network requests or remote images.
- Put each screen's content in `Container`, so that it does not touch the edges.
- Use SIT Canvas components and `--sit-*` tokens only. No colours or sizes of your own.
- Cover every functional requirement with priority `must`, one screen per journey. If there is a screen plan, see below. Include empty, error and success states where a requirement or criterion describes them.
- Buttons and forms must react. Keep changes in state, so that a journey can be completed from start to finish.
- All data is made up, and the first screen says so.
- Where a requirement is `open`, show the choice as not decided yet. Do not decide it.

**If `prototype/screen-plan.md` exists**, follow it, and do not write `screens.md`. The app makes that file from the plan and your notes.
- Every screen ID in the plan must be in the prototype. Put `data-screen="SCR-US-1"` on the element that shows it. Related IDs may share one page, as sections, tabs or dialogs, if that is how people would use the product.
- Design a real screen for each: its data, controls and results. Never show the acceptance criteria as a list or as tick boxes.
- Write `prototype/screen-notes.json`, in plain words that match the prototype you made:

```json
{
  "screens": {
    "SCR-US-1": { "shows": "The data on the screen", "actions": "What people can do, and what happens", "next": "SCR-US-2, after choosing a slot" }
  },
  "not_shown": { "FR-012": "Why this functional requirement has no screen" }
}
```

Every ID in the plan needs all three notes. `not_shown` is for functional requirements that no screen in the plan lists.

**Otherwise, write `prototype/screens.md`**: for the API agent, the production agent and people. For each screen:
- `## S-1: <name>`, then: who uses it, the user stories and requirement IDs it shows, what data it shows, what the person can do, and which screen comes next.
- End with `## Not shown`: each functional requirement that has no screen, with its ID and the reason.

The app checks types, builds `App.tsx`, and checks that every must-have functional requirement is named in `screens.md`. With a screen plan, it also checks that every screen ID is in your `.tsx` files and your notes.
